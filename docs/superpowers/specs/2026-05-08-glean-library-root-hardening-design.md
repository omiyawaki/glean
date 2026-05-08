# Glean Library Root Hardening Design

Date: 2026-05-08

## Summary

Move backend-critical Glean record YAML out of iCloud Drive while preserving
the useful iCloud workflows for PDFs. The new canonical library root will be a
single directory at `~/data/glean`. YAML records will live directly under that
root and will be backed by git. PDF attachments and the PDF intake queue will
remain iCloud-backed because they serve human browsing and bulk transfer use
cases that iCloud handles better than direct Tailscale upload in some network
conditions.

The goal is not to remove iCloud from Glean entirely. The goal is to remove
iCloud File Provider state from the backend startup and indexing path.

## Current State

Today Glean uses `~/Documents/glean` as the library root:

```text
~/Documents/glean/
  records/       # YAML source of truth
  attachments/   # canonical PDFs
  intake/        # transient PDF dropbox and unmatched queue
```

The CLI supports `GLEAN_LIBRARY`, but `glean serve` currently constructs its
library from `~/Documents/glean` directly. The macOS frontend receives record
metadata from `mm:8766`, but the PDF viewer/open behavior currently resolves
attachment paths against the local `~/Documents/glean`.

The power-failure incident showed why this is fragile: after reboot, `mm` could
reach the machine and the backlog service was running, but the Glean library
API repeatedly crashed during startup refresh while reading YAML from iCloud
Drive. Once iCloud/File Provider settled, the same YAML files became readable
again.

## Shared App Recipe Review

This design should feed back into the local Apple app building recipes instead
of living only as a Glean-specific lesson. Before implementation, review the
shared app architecture materials:

- `~/tools/apple-app-tools/README.md`
- `~/tools/apple-app-tools/docs/migrating-existing-apps.md`
- `~/tools/apple-app-tools/docs/macos-design-system.md`
- Glean Mac's `AppleAppBlueprint.yaml`
- Glean Mac's generated `APPLE_APP_MAP.md`

The reusable rule to preserve is that app data placement should be a first-class
architecture decision for local apps. A recipe or checklist in
`apple-app-tools` should ask each app to classify durable data before choosing a
location:

- Backend-critical source of truth: local, available after reboot, backed up by
  git or another explicit backup path.
- Bulky human-facing files: may live in iCloud when Finder/iCloud access is
  part of the product behavior.
- Transfer queues: may live in iCloud when iCloud is intentionally acting as a
  transport layer, but must be treated as eventually consistent.
- Derived caches and indexes: local-only and rebuildable.
- App code and build metadata: stay in the app/tooling repositories, not in the
  user data repository.

If implementation reveals a general pattern that applies to more than Glean,
update `apple-app-tools` documentation or blueprint guidance in the same
implementation branch. If the change remains app-specific, keep it in Glean's
docs and `AppleAppBlueprint.yaml`/`APPLE_APP_MAP.md` only.

## Approved Storage Model

Use a single canonical Glean root:

```text
~/data/glean/
  records/        # local, git-tracked YAML source of truth
  attachments -> ~/Documents/glean/attachments
  intake -> ~/Documents/glean/intake
  .gitignore
```

`records/` is backend-critical state. It must be local, git-backed, and usable
immediately after reboot without waiting for iCloud.

`attachments/` contains canonical PDFs. It remains iCloud-backed because PDFs
are large, useful from Finder and iCloud Drive, and useful on machines that are
not running the backend.

`intake/` is transient PDF transport and triage state. It remains iCloud-backed
because the mb-local paper-intake frontend intentionally writes large PDFs to
iCloud so they can arrive on `mm` faster than a direct Tailscale upload across
slow or indirect network paths. `intake/` is not required for Glean API startup.

`index.sqlite` remains local derived state under `~/Library/Caches/glean`.

## Git Policy

`~/data/glean` will be a private git repository. The repository tracks metadata
and ignores bulky or transient data:

```gitignore
attachments
intake
migration/
*.sqlite
.DS_Store
```

The main branch history of this repository is the backup and audit log for
YAML records. It is separate from the `~/tools/glean` software repository so
normal paper ingestion does not dirty the code checkout.

PDF backups are a separate concern. They remain backed by iCloud Drive for now.
If a second backup target is desired later, it should be added as a PDF-focused
backup job rather than by placing PDFs in the YAML git repo.

## Backend Configuration

All backend processes that read or write the Glean library should agree on one
library root:

```text
GLEAN_LIBRARY=/Users/miyawaki/data/glean
```

The implementation should make `glean serve` use the same root resolution path
as the CLI instead of hardcoding `~/Documents/glean`. LaunchAgents on `mm` that
invoke Glean or paper-intake processes should set `GLEAN_LIBRARY` explicitly.

The default CLI behavior can remain `~/Documents/glean` for compatibility, but
installed services on `mm` should not depend on that default.

## PDF Viewing In The Mac App

The Mac app should continue treating iCloud as the local PDF availability
layer. It should not introduce a separate app-managed PDF cache while PDFs are
still intentionally stored in iCloud.

When a user views or opens a PDF, the app should:

1. Resolve the attachment path against the configured Glean library root.
2. If the path is a symlink into iCloud, follow it normally.
3. Check whether the PDF is already downloaded and readable.
4. If it is an iCloud item that is not currently downloaded, ask macOS to start
   downloading it.
5. Show a clear downloading or unavailable state.
6. Open or display the PDF once the file is readable.

This mirrors the Finder "Download Now" behavior and avoids duplicating iCloud's
cache. It does not guarantee that macOS will keep a PDF downloaded forever.

## Intake Flow

The current iCloud-backed intake path remains valid:

1. The mb-local paper-intake frontend accepts a PDF upload from the user.
2. It writes the PDF into `~/Documents/glean/intake`.
3. iCloud syncs that file to `mm`.
4. The `mm` inbox watcher waits for the file to be current and size-stable.
5. The watcher extracts a DOI or reads a `.citekey` sidecar.
6. On match, it runs `glean attach --move`, which writes the final PDF into
   `attachments/` and updates the YAML in `records/`.
7. On no match, it moves the file to `intake/unmatched/`.

This path remains intentionally eventually consistent. A delay in `intake/`
should delay attachment, not take down the library API.

The native Glean Mac app can continue uploading directly to `mm:8765/attach`.
That path is useful when direct transfer is acceptable. The mb-local iCloud
bridge remains useful when direct transfer is too slow.

## Migration Plan

1. Create `~/data/glean`.
2. Copy or move `~/Documents/glean/records` to `~/data/glean/records`.
3. Add symlinks:

   ```text
   ~/data/glean/attachments -> ~/Documents/glean/attachments
   ~/data/glean/intake -> ~/Documents/glean/intake
   ```

4. Initialize git in `~/data/glean`, add `.gitignore`, commit the YAML records,
   and configure the private remote.
5. Update Glean backend root resolution so `glean serve` honors
   `GLEAN_LIBRARY`.
6. Review the shared app-building recipes and decide whether this storage
   policy belongs in `apple-app-tools` docs/blueprint guidance as a reusable
   local-app data placement checklist.
7. Update LaunchAgents on `mm` to set `GLEAN_LIBRARY=/Users/miyawaki/data/glean`.
8. Update docs that currently call `~/Documents/glean` the canonical library
   root.
9. Update the Mac app PDF locator so it can resolve against the new root and
   can trigger iCloud downloads for missing local PDFs.
10. Run `glean reindex --force` with the new root.
11. Restart `com.miyawaki.glean-web` and paper-intake services.
12. Verify `/health`, `/api/papers`, detail fetches, PDF viewing, PDF opening,
    direct upload to `mm:8765/attach`, and the iCloud-backed mb intake bridge.

## Error Handling

If `records/` is missing or unreadable, `glean serve` should bind and expose a
health response that makes the root problem visible. It should not crash in a
launchd restart loop because of a transient read failure.

If `attachments/` is unavailable or a PDF is not downloaded, record metadata
should still load. PDF-specific UI should show an actionable unavailable or
downloading state.

If `intake/` is unavailable or slow to sync, the watcher should log the problem
and retry later. This should not affect the library API.

If the `~/data/glean` git repository has uncommitted record changes, that is a
backup/status concern, not a runtime failure. Glean should not require git to be
clean in order to operate.

## Testing And Verification

Backend tests should cover:

- `glean serve` and CLI root resolution agree when `GLEAN_LIBRARY` is set.
- Index refresh reads records from the configured root.
- Attachment paths remain relative to the library root even when
  `attachments/` is a symlink.
- `glean attach --move` writes to the symlinked attachment directory and updates
  YAML under the local `records/` directory.

Mac app tests should cover:

- PDF locator resolves against a configurable library root.
- Missing PDFs disable open/display until available.
- iCloud download request logic is invoked for not-downloaded ubiquitous items.

Manual verification should cover:

- Reboot behavior on `mm`.
- Library API startup before iCloud has fully settled.
- `apple-app-tools` recipe or blueprint documentation still captures the
  reusable app data placement decision, if the implementation changes shared
  guidance.
- PDF open/view from a previously evicted iCloud attachment.
- mb-local upload through iCloud `intake/`.
- Native Mac app direct upload to `mm:8765/attach`.

## Out Of Scope

- Moving PDFs out of iCloud.
- Adding a custom app-managed PDF cache.
- Making iCloud guarantee permanent local retention of every PDF.
- Replacing the mb-local iCloud transfer bridge with direct upload only.
- Changing the YAML schema.
- Making git cleanliness a runtime requirement.
