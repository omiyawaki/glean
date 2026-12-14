from __future__ import annotations

from pathlib import Path

import pytest

from glean.cleanup import (
    apply_plan,
    build_plan,
    clean_journal,
    clean_markup,
    clean_stored_title,
    format_plan,
    journal_spellings,
    polish_title,
    prepare_incoming,
)
from glean.cli import main
from glean.remote_library import apply_local_attachment_edits
from glean.schema import Attachment, Author, Record, ReferenceID
from glean.store import Library, attachment_filename


@pytest.fixture
def cli_env(lib: Library, tmp_path: Path, monkeypatch):
    monkeypatch.setenv("GLEAN_LIBRARY", str(lib.root))
    monkeypatch.setenv("GLEAN_INDEX", str(tmp_path / "index.sqlite"))
    return lib


def _record(**overrides) -> Record:
    fields = dict(
        citekey="Example2020Paper",
        type="journal-article",
        title="An ordinary title",
        authors=[Author("Ada", "Lovelace")],
        year=2020,
    )
    fields.update(overrides)
    return Record(**fields)


def _pdf(library: Library, record: Record, name: str | None = None) -> str:
    library.attachments_dir.mkdir(parents=True, exist_ok=True)
    filename = name or attachment_filename(record)
    path = library.attachments_dir / filename
    path.write_bytes(b"%PDF-1.4\n")
    relative = f"attachments/{filename}"
    record.attachments = [Attachment(path=relative, kind="main")]
    return relative


def test_markup_strips_tags_entities_and_whitespace():
    title = clean_markup(
        "How interference between the\n                    <scp>North Atlantic Oscillation</scp>\n"
        "                    and the jet"
    )
    assert title == "How interference between the North Atlantic Oscillation and the jet"
    assert clean_markup("Comparison of <scp>ECMWF</scp> and <i>MOSAiC</i>") == (
        "Comparison of ECMWF and MOSAiC"
    )
    assert clean_markup("John Wiley &amp; Sons") == "John Wiley & Sons"
    assert clean_markup("rates between air and sea<sup>1</sup") == "rates between air and sea"
    assert clean_markup("increasing atmospheric CO{sub 2}") == "increasing atmospheric CO₂"
    assert clean_markup("O#39;sullivan") == "O'sullivan"


def test_running_head_and_section_labels():
    assert polish_title(
        "How sensitive is climate sensitivity?. CLIMATE SENSITIVITY"
    ) == "How sensitive is climate sensitivity?"
    assert polish_title(
        "Assessment of MODIS retrievals over the Pacific. MODIS VALIDATION DURING VOCALS-REx"
    ) == "Assessment of MODIS retrievals over the Pacific"
    assert polish_title(
        "The response of the jet in CMIP5. CEPPI ET AL."
    ) == "The response of the jet in CMIP5"
    assert polish_title(
        "The Tragedy of the Commons. The population problem has no technical solution."
    ) == "The Tragedy of the Commons"
    assert polish_title(
        "NOTES AND CORRESPONDENCE; Extraction of Major Teleconnection Patterns"
    ) == "Extraction of Major Teleconnection Patterns"
    assert polish_title(
        "CORRIGENDUM: How scientists’ collective climate advocacy affects trust"
    ).startswith("Corrigendum:")
    kept = "Comment on a paper by Smith. This reply keeps its sentence."
    assert polish_title(kept) == kept
    comment = "Comment on the seasonal cycle of stability. MIDLATITUDE STATIC STABILITY"
    assert polish_title(comment) == comment


def test_journal_abbrev_snaps_and_book_series_stay():
    spellings = journal_spellings(["Journal of Climate", "Journal of Climate"])
    assert clean_journal("J. Clim.\nJournal of climate", spellings) == "Journal of Climate"
    assert clean_journal(
        "Environ. Res. Lett.\nEnvironmental research letters: ERL [Web site]",
        spellings,
    ) == "Environmental Research Letters"
    assert clean_journal(
        "Can. J. Sociol.\nCanadian journal of sociology = Cahiers canadiens de sociologie",
        spellings,
    ) == "Canadian Journal of Sociology"
    book = "Advances in Geophysics\nAnomalous Atmospheric Flows and Blocking"
    assert clean_journal(book, spellings) == book
    assert clean_journal("Bulletin of the", spellings) == (
        "Bulletin of the American Meteorological Society"
    )
    assert clean_journal("arXiv [physics.ao-ph]", spellings) == "arXiv (physics.ao-ph)"
    assert clean_journal("arXiv preprint arXiv:2601.23268", spellings) == "arXiv"
    assert clean_journal("arXiv", spellings) == "arXiv"
    assert clean_journal("Journal of Climate", spellings) == "Journal of Climate"


def test_prepare_incoming_fills_an_unambiguous_container():
    title, _abstract, journal, pages, record_type = prepare_incoming(
        title="Tropical temperature distributions",
        doi="10.1175/jcli-d-25-0262.1",
    )
    assert title == "Tropical temperature distributions"
    assert journal == "Journal of Climate"
    assert record_type == "journal-article"
    assert pages is None

    _title, _abstract, journal, pages, record_type = prepare_incoming(
        title="A preprint",
        doi="10.5194/egusphere-2026-1165",
        pages="n/a-n/a",
    )
    assert journal == "EGUsphere"
    assert record_type == "preprint"
    assert pages is None

    _title, _abstract, journal, pages, record_type = prepare_incoming(
        title="NASA Downscaling Project",
        doi=None,
        record_type="journal-article",
    )
    assert journal is None
    assert record_type == "journal-article"

    _title, _abstract, journal, _pages, record_type = prepare_incoming(
        title="Already a preprint",
        doi="10.5194/egusphere-2026-1",
        record_type="preprint",
    )
    assert journal is None
    assert record_type == "preprint"
    assert clean_stored_title("Extreme heat waves under 1.5\u2009°C and 2\u2009°C") == (
        "Extreme heat waves under 1.5\u2009°C and 2\u2009°C"
    )


def test_explicit_repairs_and_duplicate_merge(tmp_path: Path):
    library = Library(tmp_path / "library")
    damaged = _record(
        citekey="Blake1973Effect",
        title="Effect of photochemical models",
        year=1973,
        authors=[Author("Blake", "D."), Author("LlNDZEN", "Richard S.")],
        doi="10.1000/blake",
    )
    keeper = _record(
        citekey="Trossman2016Largescale",
        title="Large-scale ocean circulation",
        year=2016,
        doi="10.1016/j.gloplacha.2022.103848",
        pages="13848",
        authors=[Author("Trossman", "D. S."), Author("Palter", "J. B.")],
    )
    extra = _record(
        citekey="Trossman2016Largescalea",
        title="Large-scale ocean circulation",
        year=2016,
        doi="10.1016/j.gloplacha.2022.103848",
        pages="103848",
        tags=["aircraft-data"],
        read=True,
        authors=[Author("Trossman", "D. S."), Author("Palter", "J. B.")],
    )
    later = _record(
        citekey="Kaluza2026Climatology",
        title="Climatology of turbulence",
        year=2026,
        doi="10.1002/qj.70073",
        authors=[Author("Kaluza", "Thorsten")],
    )
    earlier = _record(
        citekey="Kaluza2025Climatology",
        title="Climatology of turbulence",
        year=2025,
        doi="10.1002/qj.70073",
        authors=[Author("Kaluza", "Thorsten")],
    )
    moon = _record(
        citekey="Moon2026Arctic",
        title="The Arctic",
        year=2026,
        doi="10.1175/bams-d-26-0123.1",
        authors=[Author("Moon", "Twila A."), Author("Andreassen", "Liss Marie")],
    )
    andreassen = _record(
        citekey="Andreassen2026Arctic",
        title="The Arctic",
        year=2026,
        doi="10.1175/BAMS-D-26-0123.1",
        authors=[Author("Andreassen", "Liss Marie"), Author("Moon", "Twila A.")],
    )
    citer = _record(
        citekey="Citer2024Uses",
        title="A paper that cites the duplicate",
        year=2024,
        references=[
            ReferenceID("citekey", "Trossman2016Largescalea"),
            ReferenceID("citekey", "Kaluza2025Climatology"),
        ],
    )
    shared = "attachments/Niezgodzki et al (2022) Simulation.pdf"
    keeper.attachments = [Attachment(shared, "main")]
    extra.attachments = [Attachment(shared, "main")]
    _pdf(library, later)
    earlier_path = _pdf(library, earlier)
    moon_path = _pdf(library, moon)
    andreassen_path = _pdf(library, andreassen)
    (library.attachments_dir / Path(shared).name).write_bytes(b"%PDF-1.4\n")
    for record in (damaged, keeper, extra, later, earlier, moon, andreassen, citer):
        library.save(record)

    plan = build_plan([
        library.load(record.citekey)
        for record in (damaged, keeper, extra, later, earlier, moon, andreassen, citer)
    ])
    text = format_plan(plan, dry_run=True)
    assert "Blake1973Effect author" in text
    assert "Lindzen, Richard S." in text
    assert "merge Trossman2016Largescale <= Trossman2016Largescalea" in text
    assert "merge Kaluza2026Climatology <= Kaluza2025Climatology" in text
    assert "merge Moon2026Arctic <= Andreassen2026Arctic" in text
    assert "retarget Citer2024Uses Trossman2016Largescalea -> Trossman2016Largescale" in text
    assert "retarget Citer2024Uses Kaluza2025Climatology -> Kaluza2026Climatology" in text
    assert f"local-delete\t{earlier_path}" in text
    assert f"local-delete\t{andreassen_path}" in text
    assert f"local-delete\t{shared}" not in text
    assert f"local-delete\t{moon_path}" not in text

    apply_plan(library, plan)
    kept = library.load("Trossman2016Largescale")
    assert kept.pages == "103848"
    assert kept.tags == ["aircraft-data"]
    assert kept.read is True
    assert library.load("Blake1973Effect").authors[1].family == "Lindzen"
    assert library.load("Citer2024Uses").references == [
        ReferenceID("citekey", "Trossman2016Largescale"),
        ReferenceID("citekey", "Kaluza2026Climatology"),
    ]
    assert not library.exists("Trossman2016Largescalea")
    assert not library.exists("Kaluza2025Climatology")
    assert not library.exists("Andreassen2026Arctic")
    assert library.exists("Moon2026Arctic")
    assert (library.root / shared).is_file()
    assert not (library.root / earlier_path).exists()
    assert (library.root / moon_path).is_file()

    again = build_plan(list(library.iter_records()))
    assert again.changed is False


def test_policy_filename_follows_the_cleaned_title(tmp_path: Path):
    library = Library(tmp_path / "library")
    record = _record(
        citekey="Hardin1968Tragedy",
        title=(
            "The Tragedy of the Commons. The population problem has no technical "
            "solution; it requires a fundamental extension in morality."
        ),
        year=1968,
        authors=[Author("Hardin", "Garrett")],
        doi="10.1126/science.162.3859.1243",
    )
    old_path = _pdf(library, record)
    manual = _record(
        citekey="Manual2020Name",
        title="Gas exchange rates between air and sea<sup>1</sup",
        year=1974,
        authors=[Author("Broecker", "W. S."), Author("Peng", "T. H.")],
    )
    manual.attachments = [Attachment("attachments/my-scan.pdf", "main")]
    (library.attachments_dir / "my-scan.pdf").write_bytes(b"%PDF-1.4\n")
    library.save(record)
    library.save(manual)

    plan = build_plan([library.load("Hardin1968Tragedy"), library.load("Manual2020Name")])
    apply_plan(library, plan)
    kept = library.load("Hardin1968Tragedy")
    assert kept.title == "The Tragedy of the Commons"
    assert kept.attachments[0].path == (
        "attachments/" + attachment_filename(kept)
    )
    assert not (library.root / old_path).exists()
    assert (library.root / kept.attachments[0].path).is_file()
    assert library.load("Manual2020Name").title == "Gas exchange rates between air and sea"
    assert library.load("Manual2020Name").attachments[0].path == "attachments/my-scan.pdf"


def test_collective_authors_and_container_types():
    conceptual = _record(
        citekey="Conceptual2022Geoscience",
        authors=[
            Author("Conceptual", "Team"),
            Author("Fortner", "Sarah K."),
            Author("DEIJ", "Writing Team"),
            Author("Ryker", "Katherine"),
        ],
    )
    team = _record(
        citekey="The2011Hadgem2",
        authors=[Author("The", "HadGEM2 Development Team: G. M. Martin"), Author("Bellouin", "N.")],
    )
    mountain = _record(
        citekey="Mountain2015Elevationdependent",
        authors=[Author("Mountain", "Research Initiative EDW Working Group")],
    )
    article = _record(
        citekey="Duffield2026Tropical",
        doi="10.1175/jcli-d-25-0262.1",
        journal=None,
    )
    preprint = _record(
        citekey="Gomez2026Tcbench",
        doi="10.48550/arXiv.2601.23268",
        journal="arXiv preprint arXiv:2601.23268",
    )
    book = _record(
        citekey="Wallace2006Atmospheric",
        doi="10.1016/c2009-0-00034-8",
        journal=None,
    )
    grainger = _record(citekey="Grainger2020Current", journal="Bulletin of the")
    plan = build_plan([conceptual, team, mountain, article, preprint, book, grainger])
    by_key = {record.citekey: record for record in plan.records}
    assert [author.family for author in by_key["Conceptual2022Geoscience"].authors] == [
        "Fortner",
        "Ryker",
    ]
    assert [author.family for author in by_key["The2011Hadgem2"].authors] == [
        "HadGEM2 Development Team",
        "Martin",
        "Bellouin",
    ]
    assert by_key["Mountain2015Elevationdependent"].authors[0].family == (
        "Mountain Research Initiative EDW Working Group"
    )
    assert by_key["Duffield2026Tropical"].journal == "Journal of Climate"
    assert by_key["Gomez2026Tcbench"].type == "preprint"
    assert by_key["Gomez2026Tcbench"].journal == "arXiv"
    assert by_key["Wallace2006Atmospheric"].type == "book"
    assert by_key["Grainger2020Current"].journal == (
        "Bulletin of the American Meteorological Society"
    )


def test_clean_metadata_command_is_a_dry_run_until_asked(cli_env, capsys):
    record = cli_env.load("Miyawaki2024Attention")
    record.pages = "n/a-n/a"
    record.journal = "J. Clim.\nJournal of climate"
    cli_env.save(record)

    assert main(["clean-metadata", "--dry-run"]) == 0
    dry = capsys.readouterr().out
    assert "Miyawaki2024Attention pages" in dry
    assert "Miyawaki2024Attention journal" in dry
    assert "would change" in dry
    assert cli_env.load("Miyawaki2024Attention").pages == "n/a-n/a"

    assert main(["clean-metadata"]) == 0
    assert cli_env.load("Miyawaki2024Attention").pages is None
    assert cli_env.load("Miyawaki2024Attention").journal == "Journal of Climate"
    assert main(["clean-metadata"]) == 0
    assert "0 journal(s) updated" in capsys.readouterr().out


def test_local_attachment_edits_rename_and_delete(tmp_path: Path):
    folder = tmp_path / "attachments"
    folder.mkdir()
    source = folder / "Old Name.pdf"
    source.write_bytes(b"%PDF-1.4\n")
    extra = folder / "Extra.pdf"
    extra.write_bytes(b"%PDF-1.4\n")
    output = "\n".join([
        "local-rename\tattachments/Old Name.pdf\tattachments/New Name.pdf",
        "local-delete\tattachments/Extra.pdf",
        "local-delete\tattachments/Missing.pdf",
    ])
    edited, missing = apply_local_attachment_edits(output, root=tmp_path)
    assert edited == 2
    assert missing == 1
    assert (folder / "New Name.pdf").read_bytes().startswith(b"%PDF")
    assert not source.exists()
    assert not extra.exists()


def test_shared_policy_pdf_is_renamed_once(tmp_path: Path):
    library = Library(tmp_path / "library")
    dirty = "Seasonal cyclone variability at 70&#x00B0;N and its impact"
    authors = [Author("Sorteberg", "Asgeir"), Author("Walsh", "John E.")]
    first = _record(
        citekey="Sorteberg2008Seasonal",
        title=dirty,
        year=2008,
        authors=authors,
    )
    second = _record(
        citekey="Sorteberg2008Seasonala",
        title=dirty,
        year=2008,
        authors=list(authors),
    )
    shared = _pdf(library, first)
    second.attachments = [Attachment(shared, "main")]
    library.save(first)
    library.save(second)

    plan = build_plan([
        library.load("Sorteberg2008Seasonal"),
        library.load("Sorteberg2008Seasonala"),
    ])
    assert len(plan.renames) == 1
    apply_plan(library, plan)
    kept = library.load("Sorteberg2008Seasonal")
    other = library.load("Sorteberg2008Seasonala")
    assert kept.attachments[0].path == other.attachments[0].path
    assert " (2)" not in kept.attachments[0].path
    assert (library.root / kept.attachments[0].path).is_file()
    assert not (library.root / shared).exists()


def test_mismatched_duplicate_titles_are_not_merged():
    first = _record(citekey="One2020Paper", doi="10.1000/same", title="First title")
    second = _record(citekey="Two2020Paper", doi="10.1000/same", title="Second title")
    plan = build_plan([first, second])
    assert plan.drop == set()
    assert plan.skipped
