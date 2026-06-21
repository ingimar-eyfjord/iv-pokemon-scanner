"""Roster census: OCR the box-grid screenshots into an ordered (species, CP) inventory.

The storage grid is 3 columns sorted by CP descending, so reading order (row-major) is the
same global CP-descending sequence. Each screenshot is an ordered window into that sequence;
we stitch consecutive screenshots by their overlap to reconstruct the full multiset
(genuine duplicates preserved), rather than set-deduping (which collapses real duplicates).

Per cell we also capture the favorite star (CV) and a shadow hint (the "•" the OCR prefixes
onto shadow/purified names), to help the reconciler disambiguate individuals.
"""

from __future__ import annotations

import functools
import re
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from PIL import Image

from . import ocr
from .refdata import load_species

_IMAGE_EXTS = {".png", ".jpg", ".jpeg"}
_HEADER_Y = 0.85  # ignore status bar / tabs / counters above this (bottom-origin y)
_COL_BOUNDS = [(0.03, 0.34), (0.35, 0.66), (0.67, 0.99)]  # normalized x per column
_TOTAL_RE = re.compile(r"\b(\d{1,4})\s*/\s*\d{3,4}\b")  # the "271/375" box counter


@dataclass(frozen=True)
class Cell:
    species_id: str
    cp: int
    favorite: bool = False
    shadow: bool = False


@dataclass(frozen=True)
class LocatedCell:
    species_id: str
    cp: int
    favorite: bool
    shadow: bool
    y: float    # normalized, bottom-origin (the name fragment's y)
    col: int    # 0..2


@functools.lru_cache(maxsize=1)
def _name_index() -> dict[str, str]:
    return {s["name"].lower(): sid for sid, s in load_species().items()}


def _column(x: float) -> int:
    for i, (lo, hi) in enumerate(_COL_BOUNDS):
        if lo <= x <= hi:
            return i
    return 0 if x < 0.33 else (1 if x < 0.66 else 2)


def _cp_value(text: str) -> int | None:
    digits = re.sub(r"\D", "", text)
    if len(digits) > 4:  # a merged 'CP' glyph adds a leading digit
        digits = digits[-4:]
    if len(digits) < 3:
        return None
    value = int(digits)
    return value if 50 <= value <= 6000 else None


def _yellow_mask(a: np.ndarray) -> np.ndarray:
    R, G, B = a[:, :, 0], a[:, :, 1], a[:, :, 2]
    return (R > 200) & (G > 150) & (B < 120) & (R - B > 110)


def _has_star(ymask: np.ndarray, col: int, cp_y: float, cp_h: float) -> bool:
    """A favorite star sits at the cell's top-right, level with the CP text."""
    H, W = ymask.shape
    _lo, hi = _COL_BOUNDS[col]
    x0, x1 = int((hi - 0.08) * W), int(hi * W)
    y_top = max(0, int((1 - (cp_y + cp_h + 0.015)) * H))
    y_bot = int((1 - (cp_y - 0.01)) * H)
    return ymask[y_top:y_bot, x0:x1].sum() > 30


def read_cells(image_path: str | Path) -> list[LocatedCell]:
    """Cells with in-frame y + column, in no particular global order (no CP sort)."""
    fragments = ocr.recognize(image_path)
    ymask = _yellow_mask(np.asarray(Image.open(image_path).convert("RGB")).astype(int))
    names_idx = _name_index()

    names: list[tuple[str, int, float, bool]] = []   # species_id, col, y, shadow
    cps: list[tuple[int, int, float, float]] = []      # cp, col, y, h
    for text, _conf, bbox in fragments:
        x, y, _w, h = bbox
        if y > _HEADER_Y or "/" in text:
            continue
        clean = text.strip().lstrip("•").strip()
        if clean.lower() in names_idx:
            shadow = text.strip().startswith("•")
            names.append((names_idx[clean.lower()], _column(x), y, shadow))
        elif (cp := _cp_value(text)) is not None:
            cps.append((cp, _column(x), y, h))

    located: list[LocatedCell] = []
    for species_id, col, ny, shadow in names:
        above = [(cy, cp, ch) for cp, ccol, cy, ch in cps if ccol == col and cy > ny]
        if not above:
            continue
        cy, cp, ch = min(above, key=lambda t: t[0] - ny)  # nearest CP above
        located.append(LocatedCell(species_id, cp, _has_star(ymask, col, cy, ch), shadow, ny, col))
    return located


def parse_grid(image_path: str | Path) -> list[Cell]:
    """Ordered cells (row-major / CP-descending) read from one box-grid screenshot."""
    cells = [Cell(c.species_id, c.cp, c.favorite, c.shadow) for c in read_cells(image_path)]
    # The box is sorted by CP descending, so that's the global reading order — and the
    # consistent order stitching needs. (species_id breaks same-CP ties deterministically.)
    cells.sort(key=lambda c: (-c.cp, c.species_id))
    return cells


def read_total(image_path: str | Path) -> int | None:
    """The 'X/375' owned count from the box header, as a checksum."""
    for text, _conf, bbox in ocr.recognize(image_path):
        if bbox[1] > _HEADER_Y and (m := _TOTAL_RE.search(text)):
            return int(m.group(1))
    return None


def _key(c: Cell) -> tuple[str, int]:
    return (c.species_id, c.cp)


def stitch(sequences: list[list[Cell]]) -> list[Cell]:
    """Merge ordered windows by overlap, preserving genuine duplicates.

    Overlap is matched on (species, CP) only — favorite/shadow can flicker between shots
    (CV/OCR threshold noise), so they're OR-ed across the overlap rather than required equal.
    """
    if not sequences:
        return []
    merged = list(sequences[0])
    for seq in sequences[1:]:
        if not seq:
            continue
        mkeys = [_key(c) for c in merged]
        skeys = [_key(c) for c in seq]
        overlap = 0
        for k in range(min(len(merged), len(seq)), 0, -1):
            matches = sum(1 for a, b in zip(mkeys[-k:], skeys[:k]) if a == b)
            # accept the largest overlap that mostly matches (tolerate a flickered boundary cell)
            if matches == k or (k >= 3 and matches >= k - 1):
                overlap = k
                break
        for i in range(overlap):
            mc, sc = merged[len(merged) - overlap + i], seq[i]
            merged[len(merged) - overlap + i] = Cell(
                mc.species_id, mc.cp, mc.favorite or sc.favorite, mc.shadow or sc.shadow
            )
        merged.extend(seq[overlap:])
    return merged


def scan_folder(folder: str | Path) -> list[Cell]:
    """Stitched full census (ordered, duplicates preserved) from all grid screenshots."""
    paths = sorted(p for p in Path(folder).iterdir() if p.suffix.lower() in _IMAGE_EXTS)
    return stitch([parse_grid(p) for p in paths])
