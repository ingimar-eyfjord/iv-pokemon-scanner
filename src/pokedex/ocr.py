"""On-device OCR of Pokémon GO screenshots via Apple's Vision framework (ocrmac).

The appraisal screen alone carries name, CP, HP, and a caught sentence with the date and
place — combined with the IV bars (screenshot.py) and ivsolver, one appraisal screenshot
is enough to build a keeper record.
"""

from __future__ import annotations

import re
from pathlib import Path

_CP_RE = re.compile(r"CP\s*([0-9]{1,5})", re.IGNORECASE)
_HP_RE = re.compile(r"(\d{1,4})\s*/\s*(\d{1,4})\s*HP", re.IGNORECASE)
_CAUGHT_RE = re.compile(
    r"This\s+(?P<name>.+?)\s+was caught on\s+(?P<date>\d{1,2}/\d{1,2}/\d{4})"
    r"(?:\s+around\s+(?P<loc>.+?))?\.",
    re.IGNORECASE | re.DOTALL,
)


def recognize(image_path: str | Path) -> list[tuple[str, float, tuple]]:
    """Return (text, confidence, bbox) fragments from Apple Vision OCR."""
    from ocrmac import ocrmac

    return ocrmac.OCR(str(image_path)).recognize()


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

    if m := _CP_RE.search(joined):
        out["cp"] = int(m.group(1))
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


def parse_detail(fragments: list[str], species_id: str | None = None) -> dict:
    """Parse CP and moves from detail-screenshot OCR fragments."""
    from .refdata import get_species, load_moves

    joined = " ".join(fragments)
    out: dict = {}

    if m := _CP_RE.search(joined):
        out["cp"] = int(m.group(1))

    name_to_id = {mv["name"].lower(): mid for mid, mv in load_moves().items()}
    matched: list[tuple[str, str]] = []  # (move_name, move_id), in OCR order
    for frag in fragments:
        key = frag.strip().lower()
        if key in name_to_id and (frag.strip(), name_to_id[key]) not in matched:
            matched.append((frag.strip(), name_to_id[key]))

    if species_id and matched:
        sp = get_species(species_id)
        fast = [name for name, mid in matched if mid in sp["fast_moves"]]
        charged = [name for name, mid in matched if mid in sp["charged_moves"]]
        if fast:
            out["fast_move"] = fast[0]
        if charged:
            out["charged_moves"] = charged
    elif matched:
        out["moves"] = [name for name, _ in matched]

    return out


def extract_detail(image_path: str | Path, species_id: str | None = None) -> dict:
    """Parse CP and moves from a detail screenshot."""
    return parse_detail(texts(image_path), species_id)
