"""Metadata cleanup for records already in the library and for new adds.

The rules are the ones a library survey could apply without guessing:
strip markup, drop a shouted running head glued on after a sentence, clear
``n/a-n/a`` pages, turn an abbreviation-plus-expansion journal into the
expansion, and fill a journal only when the DOI prefix identifies it.
Damaged names, split collective authors, and one truncated journal are an
explicit table. Duplicate DOIs collapse onto one kept citekey.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass, field
import html
import re
import unicodedata
from pathlib import Path

from glean.schema import Author, Record, ReferenceID, ValidationError, normalize_tag
from glean.store import attachment_filename


_TAG_PAIR = re.compile(
    r"<([A-Za-z][A-Za-z0-9]*)\b[^<>]*>(.*?)</\1\s*>",
    re.DOTALL,
)
# A tag that never reaches '>'. Broecker's title ends in ``<sup>1</sup``.
_UNCLOSED_TAG = re.compile(r"</?[A-Za-z][A-Za-z0-9]*\b(?![^<>]*>)")
_LEFTOVER_TAG = re.compile(r"</?[A-Za-z][^<>]*>")
_BRACED_SUB = re.compile(r"\{sub\s+([0-9]+)\}", re.IGNORECASE)
_BRACED_SUP = re.compile(r"\{sup\s+([0-9]+)\}", re.IGNORECASE)
_BROKEN_APOSTROPHE = re.compile(r"#39;")
_MARKUP = re.compile(r"<[A-Za-z/]|#39;|&(?:#?[A-Za-z0-9]+);")
_ARXIV_BRACKETS = re.compile(r"^arXiv\s+\[([^\]]+)\]$", re.IGNORECASE)
_ARXIV_PREPRINT = re.compile(r"^arXiv preprint arXiv:\S+$", re.IGNORECASE)
_WEB_SITE = re.compile(r"\s*\[web site\]\s*$", re.IGNORECASE)
_TRAILING_ABBREV = re.compile(r":\s*[A-Z][A-Z.]{1,8}$")
_COLLISION_INDEXES = (None, 2, 3, 4, 5, 6, 7, 8, 9, 10)

_SUB_DIGITS = str.maketrans("0123456789", "₀₁₂₃₄₅₆₇₈₉")
_SUP_DIGITS = str.maketrans("0123456789", "⁰¹²³⁴⁵⁶⁷⁸⁹")

# Majority spellings already used as a single-line journal, filled in when
# the library has not yet recorded that expansion on its own.
BUILTIN_SPELLINGS = {
    "journal of climate": "Journal of Climate",
    "monthly weather review": "Monthly Weather Review",
    "bulletin of the american meteorological society": (
        "Bulletin of the American Meteorological Society"
    ),
    "atmospheric chemistry and physics": "Atmospheric Chemistry and Physics",
    "atmospheric chemistry and physics discussions": (
        "Atmospheric Chemistry and Physics Discussions"
    ),
    "geoscientific model development discussions": (
        "Geoscientific Model Development Discussions"
    ),
    "climate of the past discussions": "Climate of the Past Discussions",
    "the cryosphere discussions": "The Cryosphere Discussions",
    "hydrology and earth system sciences discussions": (
        "Hydrology and Earth System Sciences Discussions"
    ),
    "global change biology": "Global Change Biology",
    "geological society of america bulletin": (
        "Geological Society of America Bulletin"
    ),
    "environmental research letters": "Environmental Research Letters",
    "earth system monitor": "Earth System Monitor",
    "smithsonian miscellaneous collections": (
        "Smithsonian Miscellaneous Collections"
    ),
    "canadian journal of sociology": "Canadian Journal of Sociology",
}

# Journal-articles whose container is a book, not a missing journal name.
BOOK_CITEKEYS = frozenset({
    "Bender1999Advanced",
    "Boyd1998Weakly",
    "Holton1975Dynamic",
    "Goody1989Atmospheric",
    "Kessler1969Distributiona",
    "Wallace2006Atmospheric",
})

# Same DOI, two citation orders. Moon, Druckenmiller, and Thoman are the
# editors the chapter is cited under.
EXPLICIT_KEEPERS = {
    "10.1175/bams-d-26-0123.1": "Moon2026Arctic",
}

_FAMILY_FIXES = {
    "llndzen": "Lindzen",
    "o#39;sullivan": "O'Sullivan",
    "o'sullivan": "O'Sullivan",
    "j\ufffdger": "Jäger",
    "tjernstr\ufffdm": "Tjernström",
    "h\ufffdgstr\ufffdm": "Högström",
}

_CONCEPTUAL_ROLES = frozenset({
    ("conceptual", "team"),
    ("deij", "writing leads"),
    ("geoscience", "education practice writing leads"),
    ("geoscience", "education research writing leads"),
    ("deij", "writing team"),
    ("geoscience", "education practice writing team"),
    ("geoscience", "education research writing team"),
})


def clean_markup(text: str, *, collapse: str = "all") -> str:
    """Unescape entities, drop tags, and collapse whitespace.

    ``collapse="all"`` folds every whitespace run, including thin spaces.
    ``collapse="horizontal"`` leaves paragraph breaks alone.
    """
    value = text.replace("\xa0", " ")
    value = _BROKEN_APOSTROPHE.sub("'", value)
    for _ in range(3):
        unescaped = html.unescape(value)
        if unescaped == value:
            break
        value = unescaped
    value = _BRACED_SUB.sub(lambda match: match.group(1).translate(_SUB_DIGITS), value)
    value = _BRACED_SUP.sub(lambda match: match.group(1).translate(_SUP_DIGITS), value)
    previous = None
    while previous != value:
        previous = value
        value = _UNCLOSED_TAG.sub(lambda match: match.group(0) + ">", value)
        value = _TAG_PAIR.sub(_replace_tag, value)
    value = _LEFTOVER_TAG.sub("", value)
    if collapse == "horizontal":
        value = re.sub(r"[ \t]*\n[ \t]+", " ", value)
        value = re.sub(r"[ \t]{2,}", " ", value)
        return value.strip()
    return re.sub(r"\s+", " ", value).strip()


def _replace_tag(match: re.Match[str]) -> str:
    name = match.group(1).lower()
    inner = match.group(2)
    token = inner.strip()
    if name == "sup" and token.isdigit():
        return ""
    if name == "sub" and token.isdigit():
        return token.translate(_SUB_DIGITS)
    return inner


def clean_abstract(text: str | None) -> str | None:
    """Strip markup from an abstract. Leave ordinary prose, including newlines."""
    if not text:
        return None
    if not _MARKUP.search(text):
        return text
    cleaned = clean_markup(text, collapse="horizontal")
    return cleaned or None


def clean_stored_title(title: str) -> str:
    """Clean a title already in the library.

    A thin space before a unit is left alone. Markup, newlines, braced
    subscripts, and doubled ASCII spaces are cleaned, and a shouted running
    head is removed either way.
    """
    if (
        _MARKUP.search(title)
        or "\n" in title
        or "\r" in title
        or "{sub" in title.lower()
        or "{sup" in title.lower()
        or re.search(r" {2,}", title)
    ):
        title = clean_markup(title)
    return polish_title(title)


def polish_title(title: str) -> str:
    """Drop glued section labels and a shouted running head."""
    if title.startswith("NOTES AND CORRESPONDENCE;"):
        title = title.split(";", 1)[1].strip()
    if title.startswith("CORRIGENDUM:"):
        title = "Corrigendum:" + title[len("CORRIGENDUM:"):]
    if title.startswith("The Tragedy of the Commons."):
        title = "The Tragedy of the Commons"
    return _strip_running_head(title)


def _strip_running_head(title: str) -> str:
    cut = title.rfind(". ")
    if cut < 0:
        return title
    left, right = title[:cut].rstrip(), title[cut + 2:].strip()
    if len(left) < 12 or not re.search(r"[a-z]", left):
        return title
    if re.match(r"(comment\b|reply\b|erratum\b|editorial\b)", left, re.IGNORECASE):
        return title
    if len(right) < 8 or len(right) > len(left):
        return title
    if not _is_running_head(right):
        return title
    return left


def _is_running_head(right: str) -> bool:
    words = right.split()
    if len(words) < 2:
        return False
    letters = [char for char in right if char.isalpha()]
    if sum(char.isupper() for char in letters) < 8:
        return False
    for word in words:
        lowers = sum(char.islower() for char in word)
        uppers = sum(char.isupper() for char in word)
        if lowers and not uppers:
            return False
        if lowers > 3:
            return False
    return True


def clean_pages(pages: str | None) -> str | None:
    if pages is None:
        return None
    if pages.strip().casefold() == "n/a-n/a":
        return None
    return pages


def journal_spellings(journals: list[str | None]) -> dict[str, str]:
    """Map a casefolded journal name to the spelling used most often."""
    counts: Counter[str] = Counter()
    for journal in journals:
        if not journal or "\n" in journal:
            continue
        spelling = journal.strip()
        if spelling:
            counts[spelling] += 1
    best: dict[str, str] = {}
    for spelling, count in counts.items():
        key = spelling.casefold()
        current = best.get(key)
        if current is None or count > counts[current]:
            best[key] = spelling
    for key, spelling in BUILTIN_SPELLINGS.items():
        best.setdefault(key, spelling)
    return best


def clean_journal(journal: str | None, spellings: dict[str, str]) -> str | None:
    """Simplify an abbreviation written above its expansion. Leave book series."""
    if journal is None:
        return None
    text = journal.strip()
    if not text:
        return None
    if text == "Bulletin of the":
        return "Bulletin of the American Meteorological Society"
    if "\n" not in text:
        return _clean_arxiv_journal(text)
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if len(lines) != 2 or "." not in lines[0]:
        return journal
    expansion = _WEB_SITE.sub("", lines[1]).strip()
    if " = " in expansion:
        expansion = expansion.split(" = ", 1)[0].strip()
    expansion = _TRAILING_ABBREV.sub("", expansion).strip()
    spelling = spellings.get(expansion.casefold())
    return spelling or expansion or journal


def _clean_arxiv_journal(journal: str) -> str:
    brackets = _ARXIV_BRACKETS.match(journal.strip())
    if brackets:
        return f"arXiv ({brackets.group(1).strip()})"
    if _ARXIV_PREPRINT.match(journal.strip()):
        return "arXiv"
    return journal


def recover_container(
    record_type: str,
    journal: str | None,
    doi: str | None,
    citekey: str = "",
) -> tuple[str, str | None]:
    """Fill an empty journal, or mark a preprint, only from an unambiguous DOI."""
    doi_l = (doi or "").lower()
    journal_text = (journal or "").strip()
    empty = not journal_text

    if citekey in BOOK_CITEKEYS and record_type == "journal-article" and empty:
        return "book", None

    if record_type != "journal-article":
        return record_type, journal_text or None

    if (
        doi_l.startswith("10.48550/arxiv")
        and (empty or journal_text.casefold().startswith("arxiv"))
    ):
        cleaned = _clean_arxiv_journal(journal_text) if journal_text else "arXiv"
        if not cleaned.casefold().startswith("arxiv"):
            cleaned = "arXiv"
        return "preprint", cleaned

    if not empty:
        return record_type, journal_text

    fills = (
        ("10.1175/jcli-", "journal-article", "Journal of Climate"),
        ("10.1175/mwr-", "journal-article", "Monthly Weather Review"),
        ("10.1175/bams-", "journal-article", "Bulletin of the American Meteorological Society"),
        ("10.5194/egusphere", "preprint", "EGUsphere"),
        ("10.22541/essoar", "preprint", "ESS Open Archive"),
        ("10.5194/acpd", "journal-article", "Atmospheric Chemistry and Physics Discussions"),
    )
    for prefix, new_type, name in fills:
        if doi_l.startswith(prefix):
            if new_type != "journal-article":
                return new_type, name
            if record_type == "journal-article":
                return record_type, name
    return record_type, None


def _clean_name_part(value: str | None, *, incoming: bool) -> str | None:
    if not value:
        return value
    if incoming or _MARKUP.search(value) or "\ufffd" in value:
        return clean_markup(value)
    return value


def clean_person(
    family: str,
    given: str | None,
    *,
    incoming: bool = False,
) -> tuple[str, str | None]:
    cleaned_family = _clean_name_part(family, incoming=incoming) or family
    cleaned_given = _clean_name_part(given, incoming=incoming) if given else given
    if cleaned_given == "":
        cleaned_given = None
    replacement = _FAMILY_FIXES.get(cleaned_family.casefold())
    if replacement:
        cleaned_family = replacement
    return cleaned_family, cleaned_given


def clean_authors(citekey: str, authors: list[Author]) -> list[Author]:
    cleaned: list[Author] = []
    for author in authors:
        family, given = clean_person(author.family, author.given)
        if citekey == "Conceptual2022Geoscience":
            if (family.casefold(), (given or "").casefold()) in _CONCEPTUAL_ROLES:
                continue
        if (
            citekey == "The2011Hadgem2"
            and family == "The"
            and given
            and given.startswith("HadGEM2 Development Team")
        ):
            cleaned.append(Author("HadGEM2 Development Team"))
            cleaned.append(Author("Martin", "G. M."))
            continue
        if (
            citekey == "Mountain2015Elevationdependent"
            and family == "Mountain"
            and given
            and "EDW" in given
        ):
            cleaned.append(Author("Mountain Research Initiative EDW Working Group"))
            continue
        cleaned.append(Author(family, given))
    if not cleaned:
        return authors
    return cleaned


def prepare_incoming(
    *,
    title: str,
    abstract: str | None = None,
    journal: str | None = None,
    pages: str | None = None,
    doi: str | None = None,
    record_type: str = "journal-article",
) -> tuple[str, str | None, str | None, str | None, str]:
    """Clean fields on a record that is about to be saved for the first time."""
    cleaned_title = polish_title(clean_markup(title or "") or "")
    cleaned_journal = clean_journal(journal, dict(BUILTIN_SPELLINGS))
    record_type, cleaned_journal = recover_container(
        record_type, cleaned_journal, doi
    )
    return (
        cleaned_title,
        clean_abstract(abstract),
        cleaned_journal,
        clean_pages(pages),
        record_type,
    )


@dataclass
class FieldChange:
    citekey: str
    field: str
    old: str
    new: str


@dataclass
class Plan:
    records: list[Record]
    dirty: set[str] = field(default_factory=set)
    drop: set[str] = field(default_factory=set)
    changes: list[FieldChange] = field(default_factory=list)
    renames: list[tuple[str, str, str]] = field(default_factory=list)
    deletes: list[tuple[str, str]] = field(default_factory=list)
    merges: list[tuple[str, str]] = field(default_factory=list)
    retargets: list[tuple[str, str, str]] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)

    @property
    def changed(self) -> bool:
        return bool(self.dirty or self.drop or self.renames or self.deletes)


def build_plan(records: list[Record]) -> Plan:
    """Mutate ``records`` in memory and describe every write the command would make."""
    plan = Plan(records=records)
    snapshots = {record.citekey: _snapshot(record) for record in records}
    spellings = journal_spellings([record.journal for record in records])
    for record in records:
        _clean_record(record, spellings, plan)
    _merge_duplicates(records, snapshots, plan)
    survivors = [record for record in records if record.citekey not in plan.drop]
    _retarget(survivors, plan)
    _plan_renames(survivors, snapshots, plan)
    plan.changes = [
        change for change in plan.changes if change.citekey not in plan.drop
    ]
    return plan


def format_plan(plan: Plan, *, dry_run: bool) -> str:
    lines: list[str] = []
    for change in plan.changes:
        lines.append(f"{change.citekey} {change.field}")
        lines.append(f"  {_one_line(change.old)}")
        lines.append(f"  {_one_line(change.new)}")
    for keeper, dropped in plan.merges:
        lines.append(f"merge {keeper} <= {dropped}")
    for citekey, old_key, new_key in plan.retargets:
        lines.append(f"retarget {citekey} {old_key} -> {new_key}")
    for citekey, old_path, new_path in plan.renames:
        lines.append(f"{citekey} attachment")
        lines.append(f"  {Path(old_path).name}")
        lines.append(f"  {Path(new_path).name}")
        lines.append(f"local-rename\t{old_path}\t{new_path}")
    for citekey, path in plan.deletes:
        lines.append(f"{citekey} delete attachment")
        lines.append(f"  {Path(path).name}")
        lines.append(f"local-delete\t{path}")
    for message in plan.skipped:
        lines.append(f"skip {message}")
    verb = "would change" if dry_run else "updated"
    attach_verb = "would rename" if dry_run else "renamed"
    delete_verb = "would delete" if dry_run else "deleted"
    merge_verb = "would merge" if dry_run else "merged"
    lines.append(f"{_count(plan, 'title')} title(s) {verb}")
    lines.append(f"{_count(plan, 'abstract')} abstract(s) {verb}")
    lines.append(f"{_count(plan, 'journal')} journal(s) {verb}")
    lines.append(f"{_count(plan, 'pages')} pages field(s) {verb}")
    lines.append(f"{_count(plan, 'type')} type(s) {verb}")
    lines.append(f"{_count(plan, 'author')} author(s) {verb}")
    lines.append(f"{len(plan.merges)} duplicate(s) {merge_verb}")
    lines.append(f"{len(plan.retargets)} reference(s) {verb}")
    lines.append(f"{len(plan.renames)} attachment(s) {attach_verb}")
    lines.append(f"{len(plan.deletes)} attachment(s) {delete_verb}")
    return "\n".join(lines) + "\n"


def apply_plan(lib, plan: Plan) -> None:
    """Write the plan. Call only when it was built from ``lib``'s records."""
    from glean.store import rename_attachment

    delete_paths = {path for _, path in plan.deletes}
    kept_paths = {
        attachment.path
        for record in plan.records
        if record.citekey not in plan.drop
        for attachment in record.attachments
    }
    with lib.mutation_lock():
        for citekey, old_path, new_path in plan.renames:
            record = _record(plan, citekey)
            source = lib.root / old_path
            destination = lib.root / new_path
            if (
                new_path in delete_paths
                and destination.is_file()
                and source.is_file()
                and source.resolve() != destination.resolve()
            ):
                destination.unlink()
                delete_paths.discard(new_path)
            if source.is_file():
                try:
                    rename_attachment(source, destination)
                except FileExistsError:
                    replacement = _free_attachment(lib, record, _kind(record, old_path), new_path)
                    _set_path(record, old_path, replacement)
                    new_path = replacement
                    rename_attachment(source, lib.root / new_path)
        for path in list(delete_paths):
            if path in kept_paths:
                continue
            target = lib.root / path
            if target.is_file() and lib.validated_attachment_relative(path):
                target.unlink()
        for record in plan.records:
            if record.citekey in plan.drop:
                yaml_path = lib.path_for(record.citekey)
                if yaml_path.is_file():
                    yaml_path.unlink()
                continue
            if record.citekey in plan.dirty:
                lib._save_unlocked(record)


def _clean_record(record: Record, spellings: dict[str, str], plan: Plan) -> None:
    title = clean_stored_title(record.title)
    if title and title != record.title:
        plan.changes.append(FieldChange(record.citekey, "title", record.title, title))
        record.title = title
        plan.dirty.add(record.citekey)

    abstract = clean_abstract(record.abstract)
    if abstract != record.abstract:
        plan.changes.append(FieldChange(
            record.citekey, "abstract", record.abstract or "", abstract or ""
        ))
        record.abstract = abstract
        plan.dirty.add(record.citekey)

    pages = clean_pages(record.pages)
    if pages != record.pages:
        plan.changes.append(FieldChange(record.citekey, "pages", record.pages or "", ""))
        record.pages = pages
        plan.dirty.add(record.citekey)

    journal = clean_journal(record.journal, spellings)
    record_type, journal = recover_container(
        record.type, journal, record.doi, record.citekey
    )
    if journal != record.journal:
        plan.changes.append(FieldChange(
            record.citekey, "journal", record.journal or "", journal or ""
        ))
        record.journal = journal
        plan.dirty.add(record.citekey)
    if record_type != record.type:
        plan.changes.append(FieldChange(record.citekey, "type", record.type, record_type))
        record.type = record_type
        plan.dirty.add(record.citekey)

    authors = clean_authors(record.citekey, record.authors)
    if [(author.family, author.given) for author in authors] != [
        (author.family, author.given) for author in record.authors
    ]:
        for old, new in _author_diffs(record.authors, authors):
            plan.changes.append(FieldChange(record.citekey, "author", old, new))
        record.authors = authors
        plan.dirty.add(record.citekey)


def _merge_duplicates(
    records: list[Record],
    snapshots: dict[str, Record],
    plan: Plan,
) -> None:
    groups: dict[str, list[Record]] = defaultdict(list)
    for record in records:
        if record.doi:
            groups[record.doi.strip().lower()].append(record)
    for doi, group in groups.items():
        unique = {record.citekey: record for record in group}
        if len(unique) < 2:
            continue
        members = list(unique.values())
        titles = {_title_key(record.title) for record in members}
        if len(titles) != 1:
            plan.skipped.append(
                f"merge {doi}: titles differ ({', '.join(record.citekey for record in members)})"
            )
            continue
        keeper = _choose_keeper(doi, members)
        if keeper is None:
            plan.skipped.append(
                f"merge {doi}: no keeper ({', '.join(record.citekey for record in members)})"
            )
            continue
        for other in members:
            if other.citekey == keeper.citekey:
                continue
            _merge_into(keeper, other, snapshots[keeper.citekey], plan)
            plan.merges.append((keeper.citekey, other.citekey))
            plan.drop.add(other.citekey)
            plan.dirty.add(keeper.citekey)
            plan.dirty.discard(other.citekey)


def _choose_keeper(doi: str, members: list[Record]) -> Record | None:
    explicit = EXPLICIT_KEEPERS.get(doi)
    if explicit:
        for record in members:
            if record.citekey == explicit:
                return record
    unsuffixed = [
        record for record in members
        if any(other.citekey == record.citekey + "a" for other in members)
    ]
    if len(unsuffixed) == 1:
        return unsuffixed[0]
    years = {record.year for record in members}
    if len(years) > 1:
        latest = max(years)
        chosen = [record for record in members if record.year == latest]
        if len(chosen) == 1:
            return chosen[0]
    return None


def _merge_into(keeper: Record, other: Record, keeper_before: Record, plan: Plan) -> None:
    if not keeper.abstract and other.abstract:
        _note(plan, keeper.citekey, "abstract", "", other.abstract)
        keeper.abstract = other.abstract
    if keeper.published_at is None and other.published_at is not None:
        _note(plan, keeper.citekey, "published_at", "", other.published_at.isoformat())
        keeper.published_at = other.published_at
    if not keeper.references and other.references:
        _note(plan, keeper.citekey, "references", "0", str(len(other.references)))
        keeper.references = list(other.references)
    merged_tags = _union_tags(keeper.tags, other.tags)
    if merged_tags != keeper.tags:
        _note(plan, keeper.citekey, "tags", ", ".join(keeper.tags), ", ".join(merged_tags))
        keeper.tags = merged_tags
    if other.read and not keeper.read:
        _note(plan, keeper.citekey, "read", "false", "true")
        keeper.read = True
    if not (keeper.notes or "").strip() and (other.notes or "").strip():
        _note(plan, keeper.citekey, "notes", "", other.notes or "")
        keeper.notes = other.notes
    if not keeper.journal and other.journal:
        _note(plan, keeper.citekey, "journal", "", other.journal)
        keeper.journal = other.journal
    merged_pages = _prefer_pages(keeper.pages, other.pages, keeper.doi)
    if merged_pages != keeper.pages:
        _note(plan, keeper.citekey, "pages", keeper.pages or "", merged_pages or "")
        keeper.pages = merged_pages
    before_authors = [(author.family, author.given) for author in keeper.authors]
    _prefer_author_spelling(keeper, other)
    after_authors = [(author.family, author.given) for author in keeper.authors]
    if after_authors != before_authors:
        for old, new in _author_diffs(
            [Author(family, given) for family, given in before_authors],
            keeper.authors,
        ):
            _note(plan, keeper.citekey, "author", old, new)
    adopted = _adopt_plain_attachment(keeper, other, keeper_before)
    if adopted:
        plan.deletes.append((other.citekey, adopted))
    keeper_paths = {attachment.path for attachment in keeper.attachments}
    for attachment in other.attachments:
        if attachment.path not in keeper_paths:
            plan.deletes.append((other.citekey, attachment.path))


def _prefer_pages(current: str | None, other: str | None, doi: str | None) -> str | None:
    if not current:
        return other
    if not other or current == other:
        return current
    if other.startswith(current) and len(other) > len(current):
        return other
    if current.startswith(other) and len(current) > len(other):
        return current
    # An article number is sometimes truncated. Prefer the one the DOI contains.
    if current.isdigit() and other.isdigit() and doi:
        doi_l = doi.lower()
        current_in = current in doi_l
        other_in = other in doi_l
        if other_in and not current_in:
            return other
        if current_in and not other_in:
            return current
    return current


def _prefer_author_spelling(keeper: Record, other: Record) -> None:
    if len(keeper.authors) != len(other.authors):
        return
    for kept, candidate in zip(keeper.authors, other.authors):
        if _name_fold(kept.family) != _name_fold(candidate.family):
            return
        if _name_fold(kept.given or "") != _name_fold(candidate.given or ""):
            return
    for kept, candidate in zip(keeper.authors, other.authors):
        if _richness(candidate.family) > _richness(kept.family):
            kept.family = candidate.family
        if _richness(candidate.given or "") > _richness(kept.given or ""):
            kept.given = candidate.given


def _adopt_plain_attachment(
    keeper: Record,
    other: Record,
    keeper_before: Record,
) -> str | None:
    """Point the keeper at the collision-free PDF when it currently holds the ``(2)`` copy."""
    kept = keeper.main_attachment()
    dropped = other.main_attachment()
    if kept is None or dropped is None or kept.path == dropped.path:
        return None
    plain = "attachments/" + attachment_filename(keeper_before, kind="main")
    second = "attachments/" + attachment_filename(keeper_before, kind="main", collision_index=2)
    if dropped.path != plain or kept.path != second:
        return None
    old_path = kept.path
    kept.path = dropped.path
    return old_path


def _retarget(records: list[Record], plan: Plan) -> None:
    mapping = {dropped: keeper for keeper, dropped in plan.merges}
    if not mapping:
        return
    for record in records:
        seen: set[tuple[str, str]] = set()
        rewritten: list[ReferenceID] = []
        changed = False
        for reference in record.references:
            updated = reference
            if reference.kind == "citekey" and reference.value in mapping:
                updated = ReferenceID("citekey", mapping[reference.value])
                plan.retargets.append((record.citekey, reference.value, updated.value))
                changed = True
            key = (updated.kind, updated.normalized_value)
            if key in seen:
                changed = True
                continue
            seen.add(key)
            rewritten.append(updated)
        if changed:
            record.references = rewritten
            plan.dirty.add(record.citekey)


def _plan_renames(
    records: list[Record],
    snapshots: dict[str, Record],
    plan: Plan,
) -> None:
    taken = {
        attachment.path
        for record in records
        for attachment in record.attachments
    }
    # One file can be named on two records. Rename it once and point both
    # records at the path the bytes actually moved to.
    moved: dict[str, str] = {}
    for record in records:
        before = snapshots[record.citekey]
        for attachment in list(record.attachments):
            old_path = attachment.path
            if old_path in moved:
                if attachment.path != moved[old_path]:
                    attachment.path = moved[old_path]
                    plan.dirty.add(record.citekey)
                continue
            target = _policy_rename(before, record, old_path, attachment.kind)
            if target is None or target == old_path:
                continue
            if target in taken and target != old_path:
                target = _next_free(record, attachment.kind, taken)
                if target is None:
                    continue
            taken.discard(old_path)
            taken.add(target)
            moved[old_path] = target
            plan.renames.append((record.citekey, old_path, target))
            attachment.path = target
            plan.dirty.add(record.citekey)


def _policy_rename(before: Record, after: Record, path: str, kind: str) -> str | None:
    stored = Path(path).name
    parent = Path(path).parent
    for index in _COLLISION_INDEXES:
        old_name = attachment_filename(before, kind=kind, collision_index=index)
        if old_name.casefold() != stored.casefold():
            continue
        new_name = attachment_filename(after, kind=kind, collision_index=index)
        if new_name == stored:
            return None
        if str(parent) in ("", "."):
            return f"attachments/{new_name}"
        return str(parent / new_name)
    return None


def _next_free(record: Record, kind: str, taken: set[str]) -> str | None:
    for index in _COLLISION_INDEXES:
        candidate = f"attachments/{attachment_filename(record, kind=kind, collision_index=index)}"
        if candidate not in taken:
            return candidate
    return None


def _snapshot(record: Record) -> Record:
    return Record(
        citekey=record.citekey,
        type=record.type,
        title=record.title,
        authors=[Author(author.family, author.given) for author in record.authors],
        year=record.year,
        doi=record.doi,
        journal=record.journal,
        attachments=[],
    )


def _author_diffs(old: list[Author], new: list[Author]) -> list[tuple[str, str]]:
    if len(old) == len(new):
        return [
            (_author_label(before), _author_label(after))
            for before, after in zip(old, new)
            if (before.family, before.given) != (after.family, after.given)
        ]
    old_pairs = {(author.family, author.given) for author in old}
    new_pairs = {(author.family, author.given) for author in new}
    diffs = [
        (_author_label(author), "(removed)")
        for author in old
        if (author.family, author.given) not in new_pairs
    ]
    diffs.extend(
        ("(added)", _author_label(author))
        for author in new
        if (author.family, author.given) not in old_pairs
    )
    return diffs


def _author_label(author: Author) -> str:
    if author.given:
        return f"{author.family}, {author.given}"
    return author.family


def _union_tags(current: list[str], extra: list[str]) -> list[str]:
    merged = list(current)
    seen = set(current)
    for tag in extra:
        try:
            slug = normalize_tag(tag)
        except ValidationError:
            continue
        if slug not in seen:
            merged.append(slug)
            seen.add(slug)
    return merged


def _name_fold(value: str) -> str:
    folded = unicodedata.normalize("NFKD", value)
    folded = "".join(char for char in folded if not unicodedata.combining(char))
    folded = folded.replace("—", "-").replace("–", "-")
    while "--" in folded:
        folded = folded.replace("--", "-")
    return folded.casefold()


def _richness(value: str) -> int:
    return sum(1 for char in value if ord(char) > 127)


def _title_key(title: str) -> str:
    return re.sub(r"\s+", " ", title).casefold().strip()


def _one_line(value: str) -> str:
    text = value.replace("\n", "\\n")
    if len(text) > 240:
        return text[:240] + "…"
    return text


def _count(plan: Plan, field_name: str) -> int:
    return sum(1 for change in plan.changes if change.field == field_name)


def _record(plan: Plan, citekey: str) -> Record:
    for record in plan.records:
        if record.citekey == citekey:
            return record
    raise KeyError(citekey)


def _kind(record: Record, path: str) -> str:
    for attachment in record.attachments:
        if attachment.path == path:
            return attachment.kind
    return "main"


def _set_path(record: Record, old: str, new: str) -> None:
    for attachment in record.attachments:
        if attachment.path == old:
            attachment.path = new
            return


def reserve_rename_destinations(lib, plan: Plan) -> None:
    """Pick a free filename when the policy name is already another PDF.

    A destination that belongs to the duplicate being deleted is left in
    place; apply removes that file before the rename.
    """
    delete_paths = {path for _, path in plan.deletes}
    for index, (citekey, old_path, new_path) in enumerate(list(plan.renames)):
        destination = lib.root / new_path
        source = lib.root / old_path
        busy = destination.exists() and not _same_file(source, destination)
        if not busy or new_path in delete_paths:
            continue
        record = _record(plan, citekey)
        replacement = _free_attachment(lib, record, _kind(record, new_path), new_path)
        _set_path(record, new_path, replacement)
        plan.renames[index] = (citekey, old_path, replacement)


def _same_file(source: Path, destination: Path) -> bool:
    if source.parent == destination.parent and source.name.casefold() == destination.name.casefold():
        return True
    try:
        return source.exists() and destination.exists() and source.resolve() == destination.resolve()
    except OSError:
        return False


def _note(plan: Plan, citekey: str, field_name: str, old: str, new: str) -> None:
    plan.changes.append(FieldChange(citekey, field_name, old, new))


def _free_attachment(lib, record: Record, kind: str, blocked: str) -> str:
    for index in _COLLISION_INDEXES:
        candidate = f"attachments/{attachment_filename(record, kind=kind, collision_index=index)}"
        if candidate == blocked:
            continue
        if not (lib.root / candidate).exists():
            return candidate
    raise RuntimeError(f"too many attachment names for {record.citekey}")
