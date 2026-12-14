"""Mac clients use the miya-apps library.

Records live on miya-apps. The Mac keeps PDFs under ~/Documents/glean/attachments.
When GLEAN_LIBRARY is unset on macOS, catalog commands run on miya-apps over
SSH. Set GLEAN_LOCAL=1 to force the on-disk default library.
"""

from __future__ import annotations

import os
import re
import shlex
import subprocess
import sys
from pathlib import Path

from ruamel.yaml import YAML

HOST = os.environ.get("GLEAN_HOST", "miya-apps")
REMOTE_RECORDS = "/home/debian/glean/records"
LOCAL_PDF_ROOT = Path("~/Documents/glean").expanduser()

# These commands need a local file, a local editor, or a process on this Mac.
LOCAL_COMMANDS = frozenset({
    "open",
    "attach",
    "edit",
    "serve",
    "tui",
    "import",
    "reconcile-attachments",
})


def remote_catalog_enabled() -> bool:
    if os.environ.get("GLEAN_LIBRARY"):
        return False
    if os.environ.get("GLEAN_LOCAL") == "1":
        return False
    return sys.platform == "darwin"


def command_name(argv: list[str]) -> str | None:
    for arg in argv:
        if arg == "--":
            continue
        if arg.startswith("-"):
            continue
        return arg
    return None


def should_delegate(argv: list[str]) -> bool:
    if not remote_catalog_enabled():
        return False
    cmd = command_name(argv)
    if cmd is None or cmd in LOCAL_COMMANDS:
        return False
    return True


def remote_shell(script: str) -> list[str]:
    """One remote command. A login shell so `glean` is on PATH."""
    return [
        "ssh",
        "-o", "BatchMode=yes",
        HOST,
        f"bash -lc {shlex.quote(script)}",
    ]


def delegate(argv: list[str]) -> int:
    script = "glean " + shlex.join(argv)
    return subprocess.call(remote_shell(script))


def push_record_file(citekey: str, yaml_path: Path) -> int:
    """Install one record YAML on miya-apps and refresh its index."""
    destination = f"{REMOTE_RECORDS}/{citekey}.yaml"
    copied = subprocess.call([
        "scp", "-o", "BatchMode=yes",
        str(yaml_path),
        f"{HOST}:{destination}",
    ])
    if copied != 0:
        return copied
    return subprocess.call(remote_shell("glean reindex"))


def fetch_record_text(citekey: str) -> str | None:
    path = f"{REMOTE_RECORDS}/{citekey}.yaml"
    result = subprocess.run(
        remote_shell("cat " + shlex.quote(path)),
        capture_output=True,
        text=True,
    )
    if result.returncode != 0 or not result.stdout.strip():
        return None
    return result.stdout


def attachment_relpath(record_text: str, kind: str) -> str | None:
    data = YAML(typ="safe").load(record_text) or {}
    for item in data.get("attachments") or []:
        if not isinstance(item, dict):
            continue
        if item.get("kind") == kind and item.get("path"):
            return str(item["path"])
    return None


def local_attachment_path(relpath: str, root: Path = LOCAL_PDF_ROOT) -> Path | None:
    root = root.expanduser().resolve()
    target = (root / relpath).resolve()
    if not target.is_relative_to(root):
        return None
    return target


_LOCAL_RENAME_LINE = re.compile(
    r"^local-rename\t(attachments/[^\t/]+\.pdf)\t(attachments/[^\t/]+\.pdf)$"
)


def _case_rename_path(root: Path, relpath: str) -> Path | None:
    """Path under ``root`` that keeps the filename case in ``relpath``.

    ``Path.resolve`` on a case-insensitive volume rewrites the leaf to the
    name already stored on disk. Using that for the destination would make
    a case-only rename a no-op.
    """
    if Path(relpath).is_absolute():
        return None
    parts = Path(relpath).parts
    if not parts or any(part in ("", ".", "..") for part in parts):
        return None
    root = root.expanduser().resolve()
    parent = root.joinpath(*parts[:-1]).resolve()
    if not parent.is_relative_to(root):
        return None
    return parent / parts[-1]


_LOCAL_DELETE_LINE = re.compile(
    r"^local-delete\t(attachments/[^\t/]+\.pdf)$"
)


def apply_local_attachment_edits(output: str, root: Path | None = None) -> tuple[int, int]:
    """Apply ``local-rename`` and ``local-delete`` lines to Mac PDFs.

    A rename may change more than letter case. A missing file is counted
    and skipped. Returns ``(edited, missing)``.
    """
    from glean.store import rename_attachment

    base = LOCAL_PDF_ROOT if root is None else root
    renames: list[tuple[Path, Path]] = []
    deletes: list[Path] = []
    missing = 0
    seen = False
    for line in output.splitlines():
        renamed = _LOCAL_RENAME_LINE.match(line)
        deleted = _LOCAL_DELETE_LINE.match(line)
        if renamed is None and deleted is None:
            continue
        seen = True
        if renamed is not None:
            src = _case_rename_path(base, renamed.group(1))
            dst = _case_rename_path(base, renamed.group(2))
            if src is None or dst is None or src.parent != dst.parent:
                continue
            renames.append((src, dst))
            continue
        assert deleted is not None
        target = _case_rename_path(base, deleted.group(1))
        if target is not None:
            deletes.append(target)
    delete_names = {path.name.casefold() for path in deletes}
    edited = 0
    consumed: set[str] = set()
    for src, dst in renames:
        if not src.is_file():
            missing += 1
            continue
        # The destination can be the duplicate PDF this plan also deletes.
        if dst.name.casefold() in delete_names and dst.is_file() and src.name.casefold() != dst.name.casefold():
            dst.unlink()
            consumed.add(dst.name.casefold())
        try:
            rename_attachment(src, dst)
        except FileExistsError:
            missing += 1
            continue
        edited += 1
    renamed_away = {src.name.casefold() for src, _dst in renames}
    for target in deletes:
        if target.name.casefold() in consumed:
            continue
        if target.name.casefold() in renamed_away and not target.is_file():
            continue
        if not target.is_file():
            missing += 1
            continue
        target.unlink()
        edited += 1
    if seen:
        print(f"local attachments: {edited} edited, {missing} not on this Mac")
    return edited, missing


def apply_local_case_renames(output: str, root: Path | None = None) -> tuple[int, int]:
    """Rename Mac PDFs listed as ``local-rename`` lines in remote output.

    ``glean recase-titles`` on the library host prints one line per attachment
    whose filename matched the naming policy except for letter case. A missing
    source is counted and skipped. Returns ``(renamed, missing)``.
    """
    from glean.store import rename_case_only

    base = LOCAL_PDF_ROOT if root is None else root
    renamed = 0
    missing = 0
    seen = False
    for line in output.splitlines():
        match = _LOCAL_RENAME_LINE.match(line)
        if match is None:
            continue
        seen = True
        src = _case_rename_path(base, match.group(1))
        dst = _case_rename_path(base, match.group(2))
        if src is None or dst is None or src.parent != dst.parent:
            continue
        if not src.is_file():
            missing += 1
            continue
        rename_case_only(src, dst)
        renamed += 1
    if seen:
        print(f"local attachments: {renamed} renamed, {missing} not on this Mac")
    return renamed, missing
