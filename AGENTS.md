# glean — agent notes

## What it is

A CLI/TUI reference manager with a citation-graph layer. Source of truth is one YAML file per record in `~/Documents/glean/records/`. SQLite FTS5 index lives at `~/Library/Caches/glean/index.sqlite` and is derived from the YAMLs.

Full design: `DESIGN.md`. Read it before making structural changes.

## Repo layout

```
glean/              # the Python package
├── cli.py          # argparse entrypoints
├── store.py        # YAML read/write, attachment naming
├── index.py        # SQLite FTS5 build/query
├── schema.py       # dataclasses + validation
├── citekey.py      # citekey generation
├── bibtex.py       # pybtex wrapper for export
├── import_bookends.py
├── tui/app.py
└── graph/
    ├── openalex.py
    ├── crossref.py
    └── queries.py
tests/              # pytest, fixtures in tests/fixtures/
install/install.sh  # symlinks ~/.local/bin/glean, pip-installs the package
DESIGN.md           # authoritative design spec
PARKED.md           # decided-but-not-yet-implemented work
```

## Conventions

- Follow the tools-dir convention: repo at `~/tools/glean/`, executable on PATH via pip entry point symlinked to `~/.local/bin/glean`.
- YAML serializer is `ruamel.yaml` with a fixed key order (see `store.py` when it exists).
- `modified_at` in the YAML body is authoritative for index staleness, not filesystem mtime.
- Citekeys are renameable only through `glean rename <old> <new>`, not by editing the YAML.
- PDF filenames follow the author/year/title policy in `DESIGN.md#attachment-filenames`. Citekey-based filenames are deprecated.

## Downstream consumers

- `paper_intake/worker.py` will call `glean add --quiet <doi>` (exit codes: 0 added, 4 duplicate, 5 resolve/network, 6 validation).
- `bibmatch` will consume `glean export --format json --all`. The JSON format is a stable interface; the YAML layout is not.

## Things to check before changing

- `DESIGN.md` is the design spec. If you change a data-model or interface decision, update the doc in the same commit.
- `PARKED.md` holds decisions (e.g., the TUI keymap) that are settled but not yet implemented. Consult it when entering the relevant build phase.

# Python environment

Load skill `python-env` (or read `policies/python-env.md` via `agent-policies`)
when creating or changing Python environments or dependencies. Do not paste
full env SOPs into this file.
