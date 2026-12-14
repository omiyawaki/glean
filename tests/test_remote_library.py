from __future__ import annotations

import os
from pathlib import Path

import pytest

from glean.remote_library import (
    apply_local_case_renames,
    attachment_relpath,
    local_attachment_path,
    should_delegate,
)


RECORD = """\
citekey: Gilbert2025Observed
attachments:
  - path: attachments/Gilbert et al (2025) Observed winds.pdf
    kind: main
  - path: attachments/notes.pdf
    kind: supplement
"""


def test_attachment_relpath_picks_kind():
    assert attachment_relpath(RECORD, "main").endswith("Observed winds.pdf")
    assert attachment_relpath(RECORD, "supplement").endswith("notes.pdf")
    assert attachment_relpath(RECORD, "missing") is None


def test_local_attachment_path_stays_inside_library(tmp_path: Path):
    path = local_attachment_path("attachments/paper.pdf", root=tmp_path)
    assert path == (tmp_path / "attachments" / "paper.pdf").resolve()
    assert local_attachment_path("../outside.pdf", root=tmp_path) is None


def test_delegate_catalog_commands_on_the_mac(monkeypatch):
    monkeypatch.delenv("GLEAN_LIBRARY", raising=False)
    monkeypatch.delenv("GLEAN_LOCAL", raising=False)
    monkeypatch.setattr("glean.remote_library.sys.platform", "darwin")
    assert should_delegate(["add", "10.1029/2025gl116175"])
    assert should_delegate(["search", "arctic"])
    assert not should_delegate(["open", "Gilbert2025Observed"])
    assert not should_delegate(["--help"])


def test_explicit_library_stays_local(monkeypatch):
    monkeypatch.setenv("GLEAN_LIBRARY", "/tmp/glean")
    monkeypatch.setattr("glean.remote_library.sys.platform", "darwin")
    assert not should_delegate(["add", "10.1029/2025gl116175"])


def test_linux_host_stays_local(monkeypatch):
    monkeypatch.delenv("GLEAN_LIBRARY", raising=False)
    monkeypatch.delenv("GLEAN_LOCAL", raising=False)
    monkeypatch.setattr("glean.remote_library.sys.platform", "linux")
    assert not should_delegate(["add", "10.1029/2025gl116175"])


def test_apply_local_case_renames(tmp_path: Path, capsys):
    folder = tmp_path / "attachments"
    folder.mkdir()
    old = "Charney (1947) THE DYNAMICS.pdf"
    new = "Charney (1947) The Dynamics.pdf"
    (folder / old).write_bytes(b"%PDF-1.4\n")
    missing_old = "Missing (1966) GONE.pdf"
    missing_new = "Missing (1966) Gone.pdf"
    output = (
        "Charney1947Dynamics attachment\n"
        f"local-rename\tattachments/{old}\tattachments/{new}\n"
        f"local-rename\tattachments/{missing_old}\tattachments/{missing_new}\n"
        "1 attachment(s) renamed\n"
    )

    renamed, missing = apply_local_case_renames(output, root=tmp_path)

    assert (renamed, missing) == (1, 1)
    assert os.listdir(folder) == [new]
    assert "local attachments: 1 renamed, 1 not on this Mac" in capsys.readouterr().out


def test_apply_local_case_renames_ignores_other_lines(tmp_path: Path, capsys):
    output = (
        "local-rename\tattachments/../outside.pdf\tattachments/../Outside.pdf\n"
        "not a rename line\n"
    )

    assert apply_local_case_renames(output, root=tmp_path) == (0, 0)
    assert capsys.readouterr().out == ""


@pytest.mark.parametrize("argv", [["serve"], ["tui"], ["attach", "Key", "a.pdf"]])
def test_local_only_commands_are_not_delegated(monkeypatch, argv):
    monkeypatch.delenv("GLEAN_LIBRARY", raising=False)
    monkeypatch.delenv("GLEAN_LOCAL", raising=False)
    monkeypatch.setattr("glean.remote_library.sys.platform", "darwin")
    assert not should_delegate(argv)
