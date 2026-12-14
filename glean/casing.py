"""Recase all-caps article titles into current journal style.

Old deposits often store the printed title in full capitals. A title is
recased only when it has no lowercase letters. Mixed-case titles are left
alone, including titles that already follow a journal's house style.

Two styles are used:

- Title case, for societies whose article titles still capitalize the main
  words (AMS, AGU, AAS, Annual Reviews). Short articles, conjunctions, and
  prepositions stay lower except at the start of a title or subtitle.
- Sentence case, for the modern default (Nature, Science, PNAS, EGU,
  Springer, Elsevier, and other journals that capitalize only the first
  word, proper names, and acronyms).

Acronyms, roman numerals, and chemical formulas stay uppercase in both styles.
"""

from __future__ import annotations

import re
from typing import Optional


Style = str  # "title" or "sentence"

_WORD = re.compile(r"[A-Za-z0-9]+(?:['’][A-Za-z0-9]+)?")

# APA-style minor words: articles, coordinating conjunctions, and
# prepositions of three letters or fewer. Longer prepositions (Over,
# During, Across) are capitalized, matching current AMS and AGU titles.
_SMALL = frozenset({
    "a", "an", "the",
    "and", "but", "or", "nor", "for", "so", "yet", "as", "if",
    "of", "in", "on", "to", "at", "by", "off", "out", "up", "per", "via", "vs",
})

_ROMAN = frozenset({
    "II", "III", "IV", "VI", "VII", "VIII", "IX",
    "XI", "XII", "XIII", "XIV", "XV", "XVI", "XVII", "XVIII", "XIX",
    "XX", "XXI", "XXII", "XXIII", "XXIV", "XXV",
})

_ACRONYMS = frozenset({
    "ABL", "ACC", "AGCM", "AGU", "AIRS", "AL", "AMIP", "AMO", "AMOC", "AMS",
    "AO", "AOGCM", "APE", "ARW", "BAMS", "BSISO", "CAM", "CAM6", "CAPE",
    "CCEW", "CDF", "CERES", "CESM", "CESM2", "CFC", "CFCS", "CFSR", "CH4",
    "CIN", "CLIVAR", "CLM", "CMIP", "CMIP5", "CMIP6", "CO2", "CPC", "CRPS",
    "CSIRO", "CSU", "DNS", "DOE", "DYAMOND", "EA", "ECMWF", "ECS", "EKE",
    "ENSO", "EOF", "EPV", "ERA", "ERA5", "ERF", "ESD", "EU", "GCM", "GFDL",
    "GFS", "GHG", "GISS", "GNSS", "GPCP", "GPM", "GPS", "H2O", "HRRR", "ICON",
    "IFS", "IOD", "IPCC", "IPO", "IPV", "IR", "ISCCP", "ITCZ", "ITF", "JAS",
    "JCLI", "JMA", "JPL", "JRA", "KE", "LCL", "LES", "LFC", "LGM", "LW",
    "MAE", "MCA", "MERRA", "MIT", "MITGCM", "MJO", "MODIS", "MOM", "MOM6",
    "MPAS", "MSLP", "N2", "N2O", "NAO", "NAM", "NARR", "NASA", "NCAR", "NCEP",
    "NEMO", "NH", "NH3", "NIR", "NO2", "NOAA", "NPGO", "NSF", "NSIDC", "O2",
    "O3", "OGCM", "OH", "OLR", "PBL", "PCA", "PDF", "PDO", "PE", "PI",
    "PIOMAS", "PM25", "PMOC", "PNA", "PNAS", "POL", "POP", "POP2", "PSA",
    "PV", "QBO", "QG", "RAP", "RCM", "RCP", "REOF", "RF", "RH", "RMSE",
    "ROMS", "SAM", "SAO", "SCA", "SH", "SIA", "SIC", "SIE", "SLP", "SO2",
    "SOA", "SPCZ", "SSH", "SSP", "SSS", "SST", "SSW", "SVD", "SW", "T2M",
    "TCR", "TKE", "TOA", "TRMM", "UCLA", "UK", "UKMO", "UN", "US", "USA",
    "UTC", "UV", "VOC", "WCRP", "WHOI", "WMO", "WP", "WRF", "Z500",
})

_PROPER = frozenset({
    "africa", "african", "alaska", "alps", "amazon", "america", "american",
    "andes", "antarctic", "antarctica", "appalachian", "appalachians",
    "arctic", "asia", "asian", "atlantic", "australia", "australian",
    "brazil", "britain", "california", "canada", "caribbean", "china",
    "earth", "england", "eurasia", "europe", "european", "finland", "florida",
    "france", "germany", "greenland", "hawaii", "himalaya", "himalayas",
    "iceland", "india", "indian", "italy", "japan", "jupiter", "jupiters",
    "london", "mars", "mediterranean", "mexico", "neptune", "norway",
    "pacific", "paris", "queensland", "rockies", "russia", "sahara",
    "saturn", "scandinavia", "siberia", "siberian", "spain", "sweden",
    "tibet", "tibetan", "tokyo", "venus",
})

_PHRASES: tuple[tuple[str, ...], ...] = (
    ("united", "states"),
    ("united", "kingdom"),
    ("el", "nino"),
    ("el", "niño"),
    ("la", "nina"),
    ("la", "niña"),
    ("new", "york"),
    ("new", "zealand"),
    ("new", "england"),
    ("north", "america"),
    ("south", "america"),
    ("central", "america"),
    ("south", "china"),
    ("north", "atlantic", "oscillation"),
    ("southern", "oscillation"),
)

_DIRECTIONALS = frozenset({
    "north", "south", "east", "west",
    "northern", "southern", "eastern", "western", "central",
    "northeastern", "northwestern", "southeastern", "southwestern",
    "northeast", "northwest", "southeast", "southwest",
})

_NAMED_TAILS = frozenset({"oscillation", "dipole"})
_PHRASE_SKIP = frozenset({"and", "of", "the"})

# Distinctive journal names. Longer and more specific names are checked
# by containment on the normalized journal string.
_TITLE_JOURNALS = (
    "journal of the atmospheric sciences",
    "journal of climate",
    "journal of physical oceanography",
    "journal of hydrometeorology",
    "journal of atmospheric and oceanic technology",
    "journal of applied meteorology and climatology",
    "journal of applied meteorology",
    "journal of meteorology",
    "monthly weather review",
    "bulletin of the american meteorological society",
    "weather and forecasting",
    "weather climate and society",
    "artificial intelligence for the earth systems",
    "earth interactions",
    "meteorological monographs",
    "reviews of geophysics",
    "geophysical research letters",
    "journal of geophysical research",
    "journal of advances in modeling earth systems",
    "global biogeochemical cycles",
    "water resources research",
    "paleoceanography",
    "earth s future",
    "agu advances",
    "astrophysical journal",
    "astronomical journal",
    "annual review",
)

_SENTENCE_JOURNALS = (
    "weather and climate dynamics",
    "atmospheric chemistry and physics",
    "geoscientific model development",
    "earth system dynamics",
    "international journal of climatology",
    "quarterly journal of the royal meteorological society",
    "atmospheric science letters",
    "meteorological applications",
    "climatic change",
    "climate dynamics",
    "nature climate change",
    "nature geoscience",
    "nature communications",
    "proceedings of the national academy",
    "physical geography",
    "progress in physical geography",
    "functional ecology",
    "ecology and society",
    "journal of fluid mechanics",
    "tellus",
)

_TITLE_PUBLISHERS = (
    "american meteorological society",
    "american geophysical union",
    "american astronomical society",
    "annual reviews",
)

_SENTENCE_PUBLISHERS = (
    "elsevier",
    "springer",
    "copernicus publications",
    "copernicus",
    "european geosciences union",
    "cambridge university press",
    "national academy of sciences",
)

_TITLE_PREFIXES = frozenset({"10.1175", "10.1029", "10.3847", "10.1146"})
_SENTENCE_PREFIXES = frozenset({
    "10.5194", "10.1038", "10.1126", "10.1073", "10.1007", "10.1016",
    "10.1017", "10.1023", "10.1080", "10.1098", "10.1103", "10.1063",
    "10.1021", "10.1890",
})


def _norm(value: Optional[str]) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (value or "").lower()).strip()


def _contains(blob: str, phrase: str) -> bool:
    return f" {phrase} " in f" {blob} "


def _doi_prefix(doi: Optional[str]) -> str:
    text = (doi or "").strip().lower()
    if not text.startswith("10."):
        return ""
    return text.split("/", 1)[0]


def casing_style(
    *,
    journal: Optional[str] = None,
    publisher: Optional[str] = None,
    doi: Optional[str] = None,
) -> Style:
    """Return ``title`` or ``sentence`` for this venue.

    Journal name wins, then publisher, then DOI prefix. Unknown scientific
    venues use sentence case, which is the current default outside the
    title-case societies listed above.
    """
    journal_norm = _norm(journal)
    publisher_norm = _norm(publisher)
    if any(_contains(journal_norm, name) for name in _TITLE_JOURNALS):
        return "title"
    if journal_norm == "ecology":
        return "sentence"
    if any(_contains(journal_norm, name) for name in _SENTENCE_JOURNALS):
        return "sentence"
    if journal_norm == "weather":
        return "sentence"
    if any(_contains(publisher_norm, name) for name in _TITLE_PUBLISHERS):
        return "title"
    if publisher_norm in {"ams", "agu", "aas"}:
        return "title"
    if any(_contains(publisher_norm, name) for name in _SENTENCE_PUBLISHERS):
        return "sentence"
    prefix = _doi_prefix(doi)
    if prefix in _TITLE_PREFIXES:
        return "title"
    if prefix in _SENTENCE_PREFIXES:
        return "sentence"
    return "sentence"


def is_shouted(title: str) -> bool:
    """True when a title is stored in full capitals.

    A single short acronym (``ENSO``) is not a shouted title. A title with
    any lowercase letter is already cased and is left alone.
    """
    letters = [c for c in title if c.isalpha()]
    if len(letters) < 8 or any(c.islower() for c in letters):
        return False
    words = re.findall(r"[A-Za-z]+", title)
    if any(len(word) >= 5 for word in words):
        return True
    return len(words) >= 4


def _key(word: str) -> str:
    text = word.lower().replace("’", "'")
    text = re.sub(r"'s$", "", text)
    return re.sub(r"[^a-z0-9ñáéíóú]+", "", text)


def _is_acronym(word: str) -> bool:
    key = _key(word).upper()
    if key in _ACRONYMS or key in _ROMAN:
        return True
    letters = "".join(c for c in key if c.isalpha())
    digits = any(c.isdigit() for c in key)
    if digits and letters and (letters in _ACRONYMS or len(letters) <= 4):
        return True
    return False


def _is_single_initial(word: str) -> bool:
    letters = [c for c in word if c.isalpha()]
    return len(letters) == 1 and not any(c.isdigit() for c in word)


def _sentence_caps(keys: list[str]) -> set[int]:
    capped = {i for i, key in enumerate(keys) if key in _PROPER}
    for phrase in _PHRASES:
        width = len(phrase)
        for start in range(0, len(keys) - width + 1):
            if tuple(keys[start:start + width]) != phrase:
                continue
            for offset, token in enumerate(phrase):
                if token not in _PHRASE_SKIP and token not in _SMALL:
                    capped.add(start + offset)
    for index in range(len(keys) - 1, -1, -1):
        if keys[index] not in _DIRECTIONALS or index in capped:
            continue
        nxt = index + 1
        while nxt < len(keys) and keys[nxt] in _PHRASE_SKIP:
            nxt += 1
        if nxt < len(keys) and (nxt in capped or keys[nxt] in _PROPER):
            capped.add(index)
    for index, key in enumerate(keys):
        if key != "hemisphere" or index == 0:
            continue
        if keys[index - 1] in _DIRECTIONALS:
            capped.add(index)
            capped.add(index - 1)
        elif (
            index >= 2
            and keys[index - 1] in _PHRASE_SKIP
            and keys[index - 2] in _DIRECTIONALS
        ):
            capped.add(index)
            capped.add(index - 2)
    for index, key in enumerate(keys):
        if key not in _NAMED_TAILS or index == 0:
            continue
        prev = index - 1
        if keys[prev] in _SMALL or keys[prev] in _PHRASE_SKIP:
            if prev == 0:
                continue
            prev -= 1
        if prev in capped:
            capped.add(index)
    return capped


def _starts(title: str, matches: list[re.Match[str]]) -> set[int]:
    starts = {0}
    for index, match in enumerate(matches):
        if index == 0:
            continue
        separator = title[matches[index - 1].end():match.start()]
        if any(mark in separator for mark in (":", "?", "!", "—")):
            starts.add(index)
    return starts


def _render(word: str, level: str) -> str:
    if not any(c.isalpha() for c in word):
        return word
    if level == "upper":
        return "".join(c.upper() if c.isalpha() else c for c in word)
    lower = "".join(c.lower() if c.isalpha() else c for c in word)
    if level == "lower":
        return lower
    possessive = re.fullmatch(r"([a-z0-9]+)(['’])s", lower)
    if possessive and possessive.group(1)[-1].isalpha():
        stem = possessive.group(1)
        return stem[:1].upper() + stem[1:] + possessive.group(2) + "s"
    chars = list(lower)
    cap_next = True
    for index, char in enumerate(chars):
        if char.isalpha():
            if cap_next:
                chars[index] = char.upper()
                cap_next = False
        elif char in "'’":
            cap_next = True
    return "".join(chars)


def apply_casing(title: str, style: Style) -> str:
    """Recase one shouted title. ``style`` is ``title`` or ``sentence``."""
    matches = list(_WORD.finditer(title))
    if not matches:
        return title
    words = [match.group(0) for match in matches]
    keys = [_key(word) for word in words]
    starts = _starts(title, matches)
    proper = _sentence_caps(keys) if style != "title" else set()
    last = len(words) - 1
    levels: list[str] = []
    for index, word in enumerate(words):
        if _is_acronym(word) or (_is_single_initial(word) and keys[index] != "a"):
            levels.append("upper")
            continue
        if style == "title":
            if index in starts or index == last or keys[index] not in _SMALL:
                levels.append("cap")
            else:
                levels.append("lower")
            continue
        if index in starts or index in proper:
            levels.append("cap")
        else:
            levels.append("lower")
    pieces: list[str] = []
    cursor = 0
    for match, level in zip(matches, levels):
        pieces.append(title[cursor:match.start()])
        pieces.append(_render(match.group(0), level))
        cursor = match.end()
    pieces.append(title[cursor:])
    return "".join(pieces)


def recase_title(
    title: str,
    *,
    journal: Optional[str] = None,
    publisher: Optional[str] = None,
    doi: Optional[str] = None,
) -> str:
    """Return ``title`` in house style when it is all caps, else unchanged."""
    if not title or not is_shouted(title):
        return title
    style = casing_style(journal=journal, publisher=publisher, doi=doi)
    return apply_casing(title, style)
