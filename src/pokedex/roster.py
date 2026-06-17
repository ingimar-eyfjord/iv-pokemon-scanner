"""Roster census: OCR the box-grid screenshots into a (species, CP) inventory.

The storage grid is 3 columns; each cell shows CP above the species name. We pair each
recognized species name with the nearest CP above it in the same column, then dedupe across
the overlapping scroll screenshots by (species, CP). This is a lightweight 'what do I have'
snapshot — not the durable per-Pokémon identity, which needs the appraisal detail capture.
"""

from __future__ import annotations

import functools
import re
from pathlib import Path

from . import ocr
from .refdata import load_species

_IMAGE_EXTS = {".png", ".jpg", ".jpeg"}
_HEADER_Y = 0.85  # ignore the status bar / TAGS-POKÉMON-EGGS / counters above this


@functools.lru_cache(maxsize=1)
def _name_index() -> dict[str, str]:
    return {s["name"].lower(): sid for sid, s in load_species().items()}


def _column(x: float) -> int:
    return 0 if x < 0.33 else (1 if x < 0.66 else 2)


def _cp_value(text: str) -> int | None:
    digits = re.sub(r"\D", "", text)
    if len(digits) > 4:  # a merged 'CP' glyph adds a leading digit
        digits = digits[-4:]
    if len(digits) < 3:
        return None
    value = int(digits)
    return value if 50 <= value <= 6000 else None


def parse_grid(image_path: str | Path) -> list[tuple[str, int]]:
    """Return (species_id, cp) pairs read from one box-grid screenshot."""
    names_idx = _name_index()
    names: list[tuple[str, int, float]] = []   # (species_id, column, y)
    cps: list[tuple[int, int, float]] = []      # (cp, column, y)
    for text, _conf, bbox in ocr.recognize(image_path):
        x, y, _w, _h = bbox
        if y > _HEADER_Y or "/" in text:
            continue
        clean = text.strip().lstrip("•").strip()
        if clean.lower() in names_idx:
            names.append((names_idx[clean.lower()], _column(x), y))
            continue
        if (cp := _cp_value(text)) is not None:
            cps.append((cp, _column(x), y))

    pairs = []
    for species_id, col, ny in names:
        above = [(cy, cp) for cp, ccol, cy in cps if ccol == col and cy > ny]
        if above:
            _, cp = min(above, key=lambda t: t[0] - ny)  # nearest CP above
            pairs.append((species_id, cp))
    return pairs


def scan_folder(folder: str | Path) -> list[dict]:
    """All grid screenshots → deduped census (by species_id+CP), sorted by CP desc."""
    paths = sorted(p for p in Path(folder).iterdir() if p.suffix.lower() in _IMAGE_EXTS)
    seen: set[tuple[str, int]] = set()
    for path in paths:
        seen.update(parse_grid(path))
    species = load_species()
    return sorted(
        ({"species_id": sid, "name": species[sid]["name"], "cp": cp} for sid, cp in seen),
        key=lambda e: -e["cp"],
    )
