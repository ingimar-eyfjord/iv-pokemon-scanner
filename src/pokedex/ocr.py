"""On-device OCR of Pokémon GO screenshots via Apple's Vision framework (ocrmac).

The appraisal screen alone carries name, CP, HP, and a caught sentence with the date and
place — combined with the IV bars (screenshot.py) and ivsolver, one appraisal screenshot
is enough to build a keeper record.
"""

from __future__ import annotations

import re
from pathlib import Path

_CP_RE = re.compile(r"CP\s*([0-9]{1,5})", re.IGNORECASE)
# Fuzzy fallback: Apple Vision sometimes reads the "P" of "CP" as "F" (e.g. "CF2566").
_CP_FUZZY = re.compile(r"\bC[PF]\s*([0-9]{1,5})", re.IGNORECASE)
_HP_RE = re.compile(r"(\d{1,4})\s*/\s*(\d{1,4})\s*HP", re.IGNORECASE)
_CAUGHT_RE = re.compile(
    r"This\s+(?P<name>.+?)\s+was caught on\s+(?P<date>\d{1,2}/\d{1,2}/\d{4})"
    r"(?:\s+around\s+(?P<loc>.+?))?\.",
    re.IGNORECASE | re.DOTALL,
)

# Detail screens print the caught date without the "caught on" sentence — sometimes as a
# whole "M/D/YYYY" fragment, sometimes split into a "M/D" fragment plus a standalone year.
_FULL_DATE_RE = re.compile(r"\b(\d{1,2})/(\d{1,2})/(\d{4})\b")
_MD_RE = re.compile(r"^\s*(\d{1,2})/(\d{1,2})\s*$")
_YEAR_RE = re.compile(r"^\s*(20\d{2})\s*$")
_CANDY_RE = re.compile(r"(.+?)\s+CANDY\b", re.IGNORECASE)
_MAX_LEVEL_RE = re.compile(r"LEVEL\s*([0-9])", re.IGNORECASE)


def _read_cp(text: str) -> int | None:
    """CP from text, tolerating the common 'CP'->'CF' OCR confusion."""
    m = _CP_RE.search(text) or _CP_FUZZY.search(text)
    return int(m.group(1)) if m else None


def _detail_date(fragments: list[str]) -> str | None:
    """ISO caught-date from detail-screen fragments (full M/D/YYYY, or M/D + a year fragment)."""
    for frag in fragments:
        if m := _FULL_DATE_RE.search(frag):
            mm, dd, yy = int(m.group(1)), int(m.group(2)), int(m.group(3))
            if 1 <= mm <= 12 and 1 <= dd <= 31:
                return f"{yy:04d}-{mm:02d}-{dd:02d}"
    md = year = None
    for frag in fragments:
        if md is None and (m := _MD_RE.match(frag)):
            mm, dd = int(m.group(1)), int(m.group(2))
            if 1 <= mm <= 12 and 1 <= dd <= 31:
                md = (mm, dd)
        if year is None and (m := _YEAR_RE.match(frag)):
            year = int(m.group(1))
    if md and year:
        return f"{year:04d}-{md[0]:02d}-{md[1]:02d}"
    return None


def _match_species(fragments: list[str]) -> tuple[str | None, str | None, str | None]:
    """Best (species_id, family_key, name) from detail fragments.

    `family_key` is the evolution family id, or the species id when a species has no family
    (standalone legendaries like Mewtwo) — mirroring the fingerprint's `family_id or species_id`.

    A bare species-name fragment ('Metagross') yields the exact species. Failing that, a
    '<X> CANDY' fragment yields the candy's base form: if that base has a family the actual
    species is ambiguous (Beldum candy → could be Metang/Metagross) so we return family only;
    if it's standalone the candy name *is* the species.
    """
    from . import collection
    from .refdata import load_species

    idx = collection._name_index()  # lowercased name -> species_id
    species = load_species()

    def fam_key(sid: str) -> str:
        return species[sid].get("family_id") or sid

    for frag in fragments:
        sid = idx.get(frag.strip().lower())
        if sid:
            return sid, fam_key(sid), species[sid]["name"]
    for frag in fragments:
        if m := _CANDY_RE.match(frag.strip()):
            sid = idx.get(m.group(1).strip().lower())
            if sid:
                if species[sid].get("family_id"):
                    return None, species[sid]["family_id"], None
                return sid, sid, species[sid]["name"]  # standalone: candy == species
    return None, None, None


def recognize(image_path: str | Path) -> list[tuple[str, float, tuple]]:
    """Return (text, confidence, bbox) fragments from the selected OCR backend."""
    from .ocr_backends import select_backend
    return select_backend().recognize(image_path)


def texts(image_path: str | Path) -> list[str]:
    """Just the recognized text fragments."""
    return [t for t, _conf, _bbox in recognize(image_path)]


def classify(fragments: list[str]) -> str:
    """Best guess at a screenshot's type from its OCR text: appraisal | detail | roster | unknown."""
    joined = " ".join(fragments)
    low = joined.lower()
    if _CAUGHT_RE.search(joined) or ("attack" in low and "defense" in low and "hp" in low):
        return "appraisal"
    if any(w in low for w in ("stardust", "power up", "candy", "new attack")):
        return "detail"
    cp_count = len(re.findall(r"\bCP\s*\d", joined, re.IGNORECASE)) + len(re.findall(r"\b\d{3,4}\b", joined))
    if cp_count >= 6:
        return "roster"
    return "unknown"


def _iso_date(mdy: str) -> str:
    m, d, y = (int(x) for x in mdy.split("/"))
    return f"{y:04d}-{m:02d}-{d:02d}"


def parse_appraisal(fragments: list[str]) -> dict:
    """Parse name, cp, hp, caught_date, caught_location from appraisal OCR fragments."""
    joined = " ".join(fragments)
    out: dict = {}

    if (cp := _read_cp(joined)) is not None:
        out["cp"] = cp
    if m := _HP_RE.search(joined):
        out["hp"] = int(m.group(2))  # the max-HP value
    if m := _CAUGHT_RE.search(joined):
        out["name"] = m.group("name").strip()
        out["caught_date"] = _iso_date(m.group("date"))
        if loc := m.group("loc"):
            out["caught_location"] = re.sub(r"\s+", " ", loc).strip()

    return out


def extract_appraisal(image_path: str | Path) -> dict:
    """Parse name, cp, hp, caught_date, caught_location from an appraisal screenshot."""
    return parse_appraisal(texts(image_path))


def parse_max_moves(fragments: list[str]) -> list[dict]:
    """Parse the 'Max Moves' section into [{name, level}] (level 0 = LOCKED).

    The detail screen lists each slot as a level token then the move name, e.g.
    'Max Moves', 'LEVEL 2', 'Max Knuckle', 'LEVEL 1', 'Max Guard', 'LOCKED', 'Max Spirit'.
    """
    start = next((i for i, f in enumerate(fragments) if f.strip().lower() == "max moves"), None)
    if start is None:
        return []
    out: list[dict] = []
    pending: int | None = None
    for f in fragments[start + 1:]:
        s = f.strip()
        if m := _MAX_LEVEL_RE.match(s):
            pending = int(m.group(1))
            continue
        if s.upper() == "LOCKED":
            pending = 0
            continue
        if s.lower().startswith("max ") and s.lower() != "max moves":
            out.append({"name": s, "level": pending if pending is not None else 0})
            pending = None
    return out


def parse_detail(fragments: list[str], species_id: str | None = None) -> dict:
    """Parse CP, HP, caught date, species, and moves from detail-screenshot OCR fragments.

    The species_id arg (when known) is used only to split matched moves into fast/charged;
    the screen's own name/CP/HP/date are extracted regardless so the matcher can pair shots.
    """
    from .refdata import get_species, load_moves

    joined = " ".join(fragments)
    out: dict = {}

    if (cp := _read_cp(joined)) is not None:
        out["cp"] = cp
    if m := _HP_RE.search(joined):
        out["hp"] = int(m.group(2))
    if date := _detail_date(fragments):
        out["caught_date"] = date
    sid, fam, nm = _match_species(fragments)
    if sid:
        out["species_id"] = sid
    if fam:
        out["family_key"] = fam
    if nm:
        out["name"] = nm

    low = joined.lower()
    if "gigantamax" in low or "g-max" in low:
        out["gigantamax"] = True
    if "dynamax" in low or "max moves" in low or out.get("gigantamax"):
        out["dynamax"] = True
    if mm := parse_max_moves(fragments):
        out["max_moves"] = mm

    name_to_id = {mv["name"].lower(): mid for mid, mv in load_moves().items()}
    matched: list[tuple[str, str]] = []  # (move_name, move_id), in OCR order
    for frag in fragments:
        key = frag.strip().lower()
        if key in name_to_id and (frag.strip(), name_to_id[key]) not in matched:
            matched.append((frag.strip(), name_to_id[key]))

    moves = load_moves()
    if species_id and matched:
        sp = get_species(species_id)
        fast = [moves[mid]["name"] for _, mid in matched if mid in sp["fast_moves"]]
        charged = [moves[mid]["name"] for _, mid in matched if mid in sp["charged_moves"]]
        if fast:
            out["fast_move"] = fast[0]
        if charged:
            out["charged_moves"] = charged
    elif matched:
        out["moves"] = [moves[mid]["name"] for _, mid in matched]

    return out


def extract_detail(image_path: str | Path, species_id: str | None = None) -> dict:
    """Parse CP and moves from a detail screenshot."""
    return parse_detail(texts(image_path), species_id)
