"""Reconstruct a box-grid census from a scrolling screen recording.

We track the vertical scroll between frames with cheap numpy cross-correlation, give every
OCR'd grid cell a stable *global* Y (in-frame position + accumulated scroll), cluster cells
into distinct physical cells, and majority-vote each cell's species/CP across the frames that
saw it. The redundancy of a scroll (and any re-scroll) becomes error-correction against OCR
noise. reconcile() needs only the resulting multiset of (species, CP), so we never need a
globally-sorted census — just distinct cells with correct counts.

Everything except column_profile is pure (numpy/data in, data out).
"""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from PIL import Image

from . import roster

_PROFILE_SIZE = (32, 512)  # (width, height) downscale before profiling
# Fraction of full frame height that actually scrolls. Cropping out the static UI (status bar,
# tabs, owned-counter, search bar, bottom nav) is essential: averaged into the profile, those
# fixed rows pin the cross-correlation at zero shift and the scroll is never detected.
_SCROLL_REGION = (0.18, 0.90)
_SCREEN = _SCROLL_REGION[1] - _SCROLL_REGION[0]  # fraction of full height that is one visible screen of cells


@dataclass(frozen=True)
class PlacedCell:
    species_id: str
    cp: int
    favorite: bool
    shadow: bool
    global_y: float   # in-frame top-fraction + the frame's cumulative offset (normalized,
                      # downward-positive); constant for a fixed physical cell across frames
    col: int


def column_profile(frame_path: str | Path) -> np.ndarray:
    """Per-row brightness profile of the *scrolling* region (mean over x), top-origin.

    The frame is resized to _PROFILE_SIZE then sliced to _SCROLL_REGION, so the returned profile
    is a window of the full-frame 512-row profile (its row unit stays 1/512 of the full height —
    accumulate_offsets relies on that to normalize offsets to full-frame fractions)."""
    with Image.open(frame_path) as im:
        small = im.convert("L").resize(_PROFILE_SIZE)
    prof = np.asarray(small, dtype=np.float32).mean(axis=1)
    h = _PROFILE_SIZE[1]
    return prof[int(_SCROLL_REGION[0] * h): int(_SCROLL_REGION[1] * h)]


def scroll_offset(prof_a: np.ndarray, prof_b: np.ndarray, max_shift: int) -> float:
    """Vertical shift (profile rows) aligning prof_a onto prof_b, via normalized cross-correlation
    with parabolic sub-pixel refinement. Positive = scrolled down (content moved up); 0.0 static."""
    a = prof_a - prof_a.mean()
    b = prof_b - prof_b.mean()
    n = len(a)
    scores: dict[int, float] = {}
    best_s, best_score = 0, -np.inf
    for s in range(-max_shift, max_shift + 1):
        if s >= 0:
            av, bv = a[s:], b[: n - s]
        else:
            av, bv = a[: n + s], b[-s:]
        if len(av) < n // 2:  # too little overlap to trust
            continue
        denom = float(np.linalg.norm(av) * np.linalg.norm(bv)) + 1e-9
        score = float(np.dot(av, bv)) / denom
        scores[s] = score
        if score > best_score:
            best_s, best_score = s, score
    if best_s - 1 in scores and best_s + 1 in scores:  # parabolic sub-pixel peak
        y0, y1, y2 = scores[best_s - 1], scores[best_s], scores[best_s + 1]
        curv = y0 - 2 * y1 + y2
        if curv != 0:
            return best_s + 0.5 * (y0 - y2) / curv
    return float(best_s)


def accumulate_offsets(profiles: list[np.ndarray], max_shift: int) -> list[float]:
    """Cumulative scroll per frame, normalized to fraction of full frame height. offsets[0] = 0.0.

    Profiles are windows of a _PROFILE_SIZE[1]-row full-frame resize, so a shift is in those
    full-frame row units; dividing by _PROFILE_SIZE[1] yields a full-frame fraction that adds
    coherently to a cell's (1 - y)."""
    if not profiles:
        return []
    acc = [0.0]
    for i in range(1, len(profiles)):
        acc.append(acc[-1] + scroll_offset(profiles[i - 1], profiles[i], max_shift) / _PROFILE_SIZE[1])
    return acc


def select_census_frames(offsets: list[float], *, advance: float = 0.5) -> list[int]:
    """Indices to OCR: emit a frame whenever cumulative travel since the last pick exceeds
    `advance` screens (either direction). Skips pauses, densifies fast scrolls; first + last
    always included so the ends are covered."""
    if not offsets:
        return []
    picks = [0]
    last = offsets[0]
    for i in range(1, len(offsets)):
        if abs(offsets[i] - last) >= advance:
            picks.append(i)
            last = offsets[i]
    if picks[-1] != len(offsets) - 1:
        picks.append(len(offsets) - 1)
    return picks


def coverage_gaps(offsets: list[float]) -> list[tuple[float, float]]:
    """Global-Y bands no frame showed: any consecutive-frame jump beyond one screen of overlap.
    Each frame shows one screen, so a jump of d>_SCREEN leaves [prev+_SCREEN, prev+d] unseen."""
    gaps: list[tuple[float, float]] = []
    for i in range(1, len(offsets)):
        d = offsets[i] - offsets[i - 1]
        if d > _SCREEN:
            gaps.append((offsets[i - 1] + _SCREEN, offsets[i]))
        elif d < -_SCREEN:
            gaps.append((offsets[i] + _SCREEN, offsets[i - 1]))
    return gaps


def place_cells(located_by_frame: dict[int, list["roster.LocatedCell"]],
                offsets: list[float]) -> list[PlacedCell]:
    """Lift each frame's located cells into global-Y space (downward-positive, normalized)."""
    placed: list[PlacedCell] = []
    for i, cells in located_by_frame.items():
        off = offsets[i]
        for c in cells:
            placed.append(PlacedCell(c.species_id, c.cp, c.favorite, c.shadow,
                                     off + (1.0 - c.y), c.col))
    return placed


def _vote(cluster: list[PlacedCell]) -> "roster.Cell":
    species = Counter(p.species_id for p in cluster).most_common(1)[0][0]
    cp = Counter(p.cp for p in cluster if p.species_id == species).most_common(1)[0][0]
    return roster.Cell(species, cp, any(p.favorite for p in cluster),
                       any(p.shadow for p in cluster))


def consolidate(placed: list[PlacedCell], *, row_band: float) -> list["roster.Cell"]:
    """Cluster placed cells by (column, global-Y band) into distinct physical cells and vote each.

    Within a column, cells of one physical cell share a global_y (sub-band jitter); adjacent grid
    rows differ by ~one row height. `row_band` (< a row height, > the jitter) separates rows while
    merging a cell's repeated views. Genuine (species,CP) duplicates live in different rows, so
    they cluster separately and are preserved.
    """
    census: list[roster.Cell] = []
    by_col: dict[int, list[PlacedCell]] = defaultdict(list)
    for p in placed:
        by_col[p.col].append(p)
    for items in by_col.values():
        items.sort(key=lambda p: p.global_y)
        cluster: list[PlacedCell] = []
        anchor: float | None = None
        for p in items:
            if anchor is None or p.global_y - anchor <= row_band:
                cluster.append(p)
                if anchor is None:
                    anchor = p.global_y
            else:
                census.append(_vote(cluster))
                cluster, anchor = [p], p.global_y
        if cluster:
            census.append(_vote(cluster))
    return census


def build_census(frame_paths, read_cells_fn=None, *, advance: float = 0.5,
                 row_band: float = 0.1, max_shift: int | None = None):
    """Frames of a grid-scroll segment -> (census cells, coverage gaps).

    OCR (read_cells_fn) runs only on the selected subset; scroll tracking runs on every frame.
    """
    fn = read_cells_fn or roster.read_cells
    if not frame_paths:
        return [], []
    profiles = [column_profile(p) for p in frame_paths]
    ms = max_shift if max_shift is not None else len(profiles[0]) // 2
    offsets = accumulate_offsets(profiles, ms)
    picks = select_census_frames(offsets, advance=advance)
    located_by_frame = {i: fn(frame_paths[i]) for i in picks}
    census = consolidate(place_cells(located_by_frame, offsets), row_band=row_band)
    return census, coverage_gaps(offsets)
