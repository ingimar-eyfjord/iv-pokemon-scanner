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
    """Per-row brightness profile of a frame (mean over x), top-origin, length _PROFILE_SIZE[1]."""
    with Image.open(frame_path) as im:
        small = im.convert("L").resize(_PROFILE_SIZE)
    return np.asarray(small, dtype=np.float32).mean(axis=1)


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
        denom = y0 - 2 * y1 + y2
        if denom != 0:
            return best_s + 0.5 * (y0 - y2) / denom
    return float(best_s)


def accumulate_offsets(profiles: list[np.ndarray], max_shift: int) -> list[float]:
    """Cumulative scroll per frame, normalized to fraction-of-screen-height. offsets[0] = 0.0."""
    if not profiles:
        return []
    plen = len(profiles[0])
    acc = [0.0]
    for i in range(1, len(profiles)):
        acc.append(acc[-1] + scroll_offset(profiles[i - 1], profiles[i], max_shift) / plen)
    return acc
