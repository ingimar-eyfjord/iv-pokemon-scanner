# Smart `pokedex video` dispatcher + grid-scroll census — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make `pokedex video <file>` ingest any screen recording — appraisals, detail pages, a box-grid scroll, or a mix — by completing the grid route with a scroll-tracking, vote-based census that feeds the existing reconcile machinery.

**Architecture:** A new pure-numpy `grid_census` module tracks vertical scroll between frames (cross-correlation), gives every OCR'd grid cell a stable global-Y, clusters cells into distinct physical cells, and majority-votes each cell's species/CP across the frames that saw it. The coordinator's existing run-segmentation already separates grid runs from appraisal/detail runs; we route merged grid spans through `grid_census` and into the existing `reconcile` + `db.record_roster_scan` + `keeper_sync`, shared with the folder-based `pokedex roster` command.

**Tech Stack:** Python 3, numpy, Pillow, sqlite3, `uv` for running, `pytest`. OCR via `ocr.recognize` (Apple Vision on Mac; backend-agnostic). ffmpeg for frame extraction (already wired).

## Global Constraints

- For-fun personal project; keep scope light; built in ~1hr sessions. YAGNI.
- **Handle any casual video:** the scroll may go up, down, pause, re-scroll, or jump. The census must survive all of these.
- **Order-independence:** `reconcile()` consumes only the *multiset* of (species, CP). The census must produce **distinct physical cells with correct counts**, not a globally-sorted list.
- **Safety:** transfers are *reported, never auto-deleted*. Only level power-ups auto-apply, and only through the existing `reconcile.keeper_sync` IV-consistency guard.
- **Checksum is advisory:** the box "X/425" owned-count header may warn on mismatch but must never fail a run.
- **Purity for testability:** all `grid_census` functions except `column_profile` are pure (numpy/data in, data out) — unit-testable without video, ffmpeg, OCR, or a GPU. OCR-touching paths are darwin-gated or fake-injected, mirroring the existing skip pattern in `tests/test_roster.py` and `tests/test_video.py`.
- **bbox convention** (from `ocr.recognize`): each fragment is `(text, confidence, bbox)` with `bbox = (x, y, w, h)` normalized, **bottom-origin** (`y = 1.0` is the top of the image, `y = 0.0` the bottom).
- **Run tests with:** `uv run pytest <path> -v`.

---

## File Structure

- **Modify** `src/pokedex/roster.py` — add `LocatedCell` + `read_cells()`; make `parse_grid()` delegate to it then CP-sort (folder path unchanged). *(Task 1)*
- **Create** `src/pokedex/grid_census.py` — scroll tracking, frame selection, placement, voting, orchestration. *(Tasks 2–5)*
- **Modify** `src/pokedex/coordinator.py` — `record_and_report_census()` shared helper; `_merge_spans()`; `_record_grid_segments()`; complete the grid route in `ingest_video()`. *(Tasks 6–7)*
- **Modify** `src/pokedex/cli.py` — `_print_census_report()` shared printer; refactor `_roster()` to use the helper; print census blocks in `_video()`. *(Tasks 6–7)*
- **Create** `tests/test_grid_census.py` — pure unit tests for the new module. *(Tasks 2–5)*
- **Modify** `tests/test_roster.py` — `read_cells` test + `parse_grid` regression. *(Task 1)*
- **Modify** `tests/test_coordinator.py` — helper + grid-segment + `_merge_spans` tests; gated real-frames integration test. *(Tasks 6–7)*

---

## Task 1: `roster.read_cells` refactor (located cells, no global sort)

**Files:**
- Modify: `src/pokedex/roster.py` (add `LocatedCell` after `Cell` ~line 37; add `read_cells`; rewrite `parse_grid` lines 76-106)
- Test: `tests/test_roster.py`

**Interfaces:**
- Consumes: existing `ocr.recognize`, `_yellow_mask`, `_has_star`, `_column`, `_cp_value`, `_name_index`, `_HEADER_Y`.
- Produces:
  - `LocatedCell(species_id: str, cp: int, favorite: bool, shadow: bool, y: float, col: int)` — frozen dataclass; `y` is the name fragment's normalized bottom-origin y; `col` ∈ {0,1,2}.
  - `read_cells(image_path) -> list[LocatedCell]` — cells with in-frame position, no global ordering.
  - `parse_grid(image_path) -> list[Cell]` — unchanged behavior (CP-descending, species-id tiebreak).

- [ ] **Step 1: Write the failing tests**

Add to `tests/test_roster.py`:

```python
def test_read_cells_returns_located_cells(monkeypatch):
    import numpy as np
    from PIL import Image as PILImage
    # one full row: name fragments sit just below their CP fragments (higher y = nearer top)
    frags = [
        ("CP533", 0.9, (0.05, 0.80, 0.1, 0.03)),
        ("Pikachu", 0.9, (0.05, 0.74, 0.1, 0.03)),
        ("CP960", 0.9, (0.40, 0.80, 0.1, 0.03)),
        ("Eevee", 0.9, (0.40, 0.74, 0.1, 0.03)),
    ]
    monkeypatch.setattr(roster.ocr, "recognize", lambda p: frags)
    monkeypatch.setattr(roster, "_yellow_mask", lambda a: np.zeros((10, 10), bool))
    monkeypatch.setattr(roster.Image, "open", lambda p: PILImage.new("RGB", (4, 4)))
    monkeypatch.setattr(roster, "_name_index", lambda: {"pikachu": "pikachu", "eevee": "eevee"})
    cells = roster.read_cells("x.png")
    by_name = {c.species_id: c for c in cells}
    assert by_name["pikachu"].cp == 533 and by_name["pikachu"].col == 0
    assert by_name["eevee"].cp == 960 and by_name["eevee"].col == 1
    assert all(0.0 <= c.y <= 1.0 for c in cells)


def test_parse_grid_still_cp_sorted(monkeypatch):
    located = [
        roster.LocatedCell("pikachu", 533, False, False, 0.74, 0),
        roster.LocatedCell("eevee", 960, True, False, 0.74, 1),
        roster.LocatedCell("aron", 280, False, False, 0.50, 2),
    ]
    monkeypatch.setattr(roster, "read_cells", lambda p: located)
    cells = roster.parse_grid("x.png")
    assert [(c.species_id, c.cp) for c in cells] == [("eevee", 960), ("pikachu", 533), ("aron", 280)]
    assert cells[0].favorite is True  # flags preserved through the delegation
```

- [ ] **Step 2: Run them to verify they fail**

Run: `uv run pytest tests/test_roster.py::test_read_cells_returns_located_cells tests/test_roster.py::test_parse_grid_still_cp_sorted -v`
Expected: FAIL — `AttributeError: module 'pokedex.roster' has no attribute 'read_cells'` / `LocatedCell`.

- [ ] **Step 3: Add `LocatedCell` and `read_cells`, delegate `parse_grid`**

In `src/pokedex/roster.py`, add after the `Cell` dataclass (around line 37):

```python
@dataclass(frozen=True)
class LocatedCell:
    species_id: str
    cp: int
    favorite: bool
    shadow: bool
    y: float    # normalized, bottom-origin (the name fragment's y)
    col: int    # 0..2
```

Replace the current `parse_grid` (lines 76-106) with:

```python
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
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `uv run pytest tests/test_roster.py -v`
Expected: PASS (including the pre-existing `test_stitch_*` and the gated `test_parse_grid_real_screenshot`, which still skips off-darwin).

- [ ] **Step 5: Commit**

```bash
git add src/pokedex/roster.py tests/test_roster.py
git commit -m "Extract roster.read_cells: located grid cells without the CP-sort"
```

---

## Task 2: `grid_census` scroll tracking

**Files:**
- Create: `src/pokedex/grid_census.py`
- Test: `tests/test_grid_census.py`

**Interfaces:**
- Produces:
  - `column_profile(frame_path) -> np.ndarray` — length-512 top-origin per-row brightness profile.
  - `scroll_offset(prof_a, prof_b, max_shift: int) -> float` — vertical shift in profile-row units aligning `a` onto `b`; positive = scrolled down (content moved up); 0.0 when static.
  - `accumulate_offsets(profiles: list[np.ndarray], max_shift: int) -> list[float]` — cumulative scroll per frame, normalized to fraction-of-screen-height (downward positive); `[0] == 0.0`.

- [ ] **Step 1: Write the failing tests**

Create `tests/test_grid_census.py`:

```python
"""Grid-scroll census: pure scroll-tracking, frame-selection, placement and voting.

Everything except column_profile is pure (numpy/data in, data out) so the tests need
neither a video, ffmpeg, nor OCR.
"""

import numpy as np
import pytest

from pokedex import grid_census, roster


def _profile_with_bump(length, center, sigma=6.0, amp=100.0):
    x = np.arange(length, dtype=np.float32)
    return amp * np.exp(-((x - center) ** 2) / (2 * sigma ** 2))


def test_scroll_offset_recovers_known_shift():
    a = _profile_with_bump(512, 100)
    b = _profile_with_bump(512, 70)   # feature moved up 30 rows -> scrolled down
    assert grid_census.scroll_offset(a, b, max_shift=256) == pytest.approx(30.0, abs=1.0)


def test_scroll_offset_zero_and_sign():
    a = _profile_with_bump(512, 100)
    assert grid_census.scroll_offset(a, a, 256) == pytest.approx(0.0, abs=0.5)
    down = _profile_with_bump(512, 140)  # feature moved down -> negative offset
    assert grid_census.scroll_offset(a, down, 256) < 0


def test_accumulate_offsets_cumulative_and_normalized(monkeypatch):
    profiles = [np.zeros(100, np.float32) for _ in range(3)]
    shifts = iter([10.0, -4.0])
    monkeypatch.setattr(grid_census, "scroll_offset", lambda a, b, m: next(shifts))
    acc = grid_census.accumulate_offsets(profiles, max_shift=50)
    assert acc[0] == 0.0
    assert acc[1] == pytest.approx(10.0 / 100)
    assert acc[2] == pytest.approx((10.0 - 4.0) / 100)
```

- [ ] **Step 2: Run them to verify they fail**

Run: `uv run pytest tests/test_grid_census.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'pokedex.grid_census'`.

- [ ] **Step 3: Create the module with the scroll-tracking functions**

Create `src/pokedex/grid_census.py`:

```python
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
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `uv run pytest tests/test_grid_census.py -v`
Expected: PASS (3 tests).

- [ ] **Step 5: Commit**

```bash
git add src/pokedex/grid_census.py tests/test_grid_census.py
git commit -m "Add grid_census scroll tracking (column profile, cross-correlation offset)"
```

---

## Task 3: `grid_census` frame selection + coverage gaps

**Files:**
- Modify: `src/pokedex/grid_census.py`
- Test: `tests/test_grid_census.py`

**Interfaces:**
- Consumes: cumulative `offsets: list[float]` from Task 2.
- Produces:
  - `select_census_frames(offsets, *, advance=0.5) -> list[int]` — frame indices to OCR so coverage is complete with overlap; skips pauses; always includes first and last.
  - `coverage_gaps(offsets) -> list[tuple[float, float]]` — global-Y ranges never on screen (a single-frame jump > 1 screen).

- [ ] **Step 1: Write the failing tests**

Add to `tests/test_grid_census.py`:

```python
def test_select_steady_scroll_spaces_by_advance():
    offsets = [i * 0.1 for i in range(11)]  # 0.0 .. 1.0
    picks = grid_census.select_census_frames(offsets, advance=0.5)
    assert picks == [0, 5, 10]


def test_select_skips_pause():
    assert grid_census.select_census_frames([0.0, 0.0, 0.0, 0.0, 0.0], advance=0.5) == [0, 4]


def test_select_handles_up_then_down():
    offsets = [0.0, 0.3, 0.6, 0.3, 0.0]  # down then back up
    picks = grid_census.select_census_frames(offsets, advance=0.5)
    assert picks == [0, 2, 4]


def test_coverage_gaps_detects_jump():
    gaps = grid_census.coverage_gaps([0.0, 0.2, 1.8, 2.0])  # 0.2 -> 1.8 jumps a full screen
    assert len(gaps) == 1
    lo, hi = gaps[0]
    assert lo == pytest.approx(1.2) and hi == pytest.approx(1.8)


def test_coverage_gaps_none_when_smooth():
    assert grid_census.coverage_gaps([i * 0.4 for i in range(6)]) == []
```

- [ ] **Step 2: Run them to verify they fail**

Run: `uv run pytest tests/test_grid_census.py -k "select or coverage" -v`
Expected: FAIL — `AttributeError: module 'pokedex.grid_census' has no attribute 'select_census_frames'`.

- [ ] **Step 3: Add the two functions**

Append to `src/pokedex/grid_census.py`:

```python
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
    Each frame shows one screen, so a jump of d>1 leaves [prev+1, prev+d] unseen."""
    gaps: list[tuple[float, float]] = []
    for i in range(1, len(offsets)):
        d = offsets[i] - offsets[i - 1]
        if d > 1.0:
            gaps.append((offsets[i - 1] + 1.0, offsets[i]))
        elif d < -1.0:
            gaps.append((offsets[i] + 1.0, offsets[i - 1]))
    return gaps
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `uv run pytest tests/test_grid_census.py -v`
Expected: PASS (8 tests total).

- [ ] **Step 5: Commit**

```bash
git add src/pokedex/grid_census.py tests/test_grid_census.py
git commit -m "Add grid_census frame selection + coverage-gap detection"
```

---

## Task 4: `grid_census` placement + voting

**Files:**
- Modify: `src/pokedex/grid_census.py`
- Test: `tests/test_grid_census.py`

**Interfaces:**
- Consumes: `roster.LocatedCell` (Task 1); cumulative `offsets` (Task 2); `PlacedCell` (Task 2).
- Produces:
  - `place_cells(located_by_frame: dict[int, list[roster.LocatedCell]], offsets: list[float]) -> list[PlacedCell]` — `global_y = offsets[i] + (1.0 - cell.y)`.
  - `consolidate(placed: list[PlacedCell], *, row_band: float) -> list[roster.Cell]` — cluster by (col, global-Y band), majority-vote species then CP, OR the favorite/shadow flags.

- [ ] **Step 1: Write the failing tests**

Add to `tests/test_grid_census.py`:

```python
def _lc(species, cp, y, col, fav=False, shadow=False):
    return roster.LocatedCell(species, cp, fav, shadow, y, col)


def test_consolidate_votes_out_noise():
    # one physical cell seen across 3 frames; the middle frame misreads the species.
    # offsets chosen so the cell holds a constant global_y = 0.5 (y = 0.5 + offset).
    located_by_frame = {
        0: [_lc("pikachu", 533, 0.50, 0), _lc("eevee", 960, 0.20, 0)],
        1: [_lc("pichu", 533, 0.55, 0), _lc("eevee", 960, 0.25, 0)],
        2: [_lc("pikachu", 533, 0.52, 0), _lc("eevee", 960, 0.22, 0)],
    }
    offsets = [0.0, 0.05, 0.02]
    census = grid_census.consolidate(
        grid_census.place_cells(located_by_frame, offsets), row_band=0.1)
    keys = sorted((c.species_id, c.cp) for c in census)
    assert keys == [("eevee", 960), ("pikachu", 533)]  # 'pichu' outvoted; 2 distinct cells


def test_consolidate_preserves_genuine_duplicate():
    located_by_frame = {0: [_lc("pidgey", 500, 0.70, 1), _lc("pidgey", 500, 0.30, 1)]}
    census = grid_census.consolidate(
        grid_census.place_cells(located_by_frame, [0.0]), row_band=0.1)
    assert [(c.species_id, c.cp) for c in census].count(("pidgey", 500)) == 2


def test_consolidate_ors_flags():
    located_by_frame = {
        0: [_lc("snorlax", 1900, 0.5, 2, fav=False)],
        1: [_lc("snorlax", 1900, 0.5, 2, fav=True)],
    }
    census = grid_census.consolidate(
        grid_census.place_cells(located_by_frame, [0.0, 0.0]), row_band=0.1)
    assert len(census) == 1 and census[0].favorite is True
```

- [ ] **Step 2: Run them to verify they fail**

Run: `uv run pytest tests/test_grid_census.py -k consolidate -v`
Expected: FAIL — `AttributeError: ... has no attribute 'place_cells'`.

- [ ] **Step 3: Add placement + voting**

Append to `src/pokedex/grid_census.py`:

```python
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
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `uv run pytest tests/test_grid_census.py -v`
Expected: PASS (11 tests total).

- [ ] **Step 5: Commit**

```bash
git add src/pokedex/grid_census.py tests/test_grid_census.py
git commit -m "Add grid_census placement + majority-vote consolidation"
```

---

## Task 5: `grid_census.build_census` orchestration

**Files:**
- Modify: `src/pokedex/grid_census.py`
- Test: `tests/test_grid_census.py`

**Interfaces:**
- Consumes: all Task 2–4 functions; `roster.read_cells`.
- Produces:
  - `build_census(frame_paths, read_cells_fn=None, *, advance=0.5, row_band=0.1, max_shift=None) -> tuple[list[roster.Cell], list[tuple[float, float]]]` — returns `(census, gaps)`. `read_cells_fn` defaults to `roster.read_cells`; `max_shift` defaults to half the profile length.

- [ ] **Step 1: Write the failing test**

Add to `tests/test_grid_census.py`:

```python
def test_build_census_orchestration(monkeypatch):
    from pathlib import Path
    frames = [Path(f"f{i}.png") for i in range(5)]
    monkeypatch.setattr(grid_census, "column_profile", lambda p: np.zeros(100, np.float32))
    monkeypatch.setattr(grid_census, "accumulate_offsets",
                        lambda profs, ms: [0.0, 0.25, 0.5, 0.75, 1.0])

    def fake_read(path):  # each frame is a 1-screen window over two physical cells
        off = {"f0.png": 0.0, "f1.png": 0.25, "f2.png": 0.5, "f3.png": 0.75, "f4.png": 1.0}[path.name]
        out = []
        for species, cp, gy in [("pikachu", 533, 0.5), ("eevee", 960, 0.9)]:
            if 0.0 <= gy - off <= 1.0:  # on screen in this frame
                out.append(roster.LocatedCell(species, cp, False, False, 1.0 - (gy - off), 0))
        return out

    census, gaps = grid_census.build_census(frames, read_cells_fn=fake_read, row_band=0.1)
    assert sorted((c.species_id, c.cp) for c in census) == [("eevee", 960), ("pikachu", 533)]
    assert gaps == []
```

- [ ] **Step 2: Run it to verify it fails**

Run: `uv run pytest tests/test_grid_census.py::test_build_census_orchestration -v`
Expected: FAIL — `AttributeError: ... has no attribute 'build_census'`.

- [ ] **Step 3: Add the orchestrator**

Append to `src/pokedex/grid_census.py`:

```python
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
```

- [ ] **Step 4: Run the full module tests**

Run: `uv run pytest tests/test_grid_census.py -v`
Expected: PASS (12 tests total).

- [ ] **Step 5: Commit**

```bash
git add src/pokedex/grid_census.py tests/test_grid_census.py
git commit -m "Add grid_census.build_census orchestrator"
```

---

## Task 6: Shared `record_and_report_census` + refactor `pokedex roster`

**Files:**
- Modify: `src/pokedex/coordinator.py` (imports line 18; add `record_and_report_census`)
- Modify: `src/pokedex/cli.py` (add `_print_census_report`; refactor `_roster` lines 117-167)
- Test: `tests/test_coordinator.py`

**Interfaces:**
- Consumes: `db.recent_scan_ids`, `db.scan_cells`, `db.record_roster_scan`, `reconcile.reconcile`, `reconcile.keeper_sync`.
- Produces:
  - `coordinator.record_and_report_census(entries: list[dict], header: int | None, conn, *, dry_run=False) -> dict` — returns `{"count", "header", "first_scan", "report", "powerups"}`. `entries` are `{species_id, name, cp, favorite, shadow}` dicts. Records the scan + runs `keeper_sync` unless `dry_run`; `reconcile` runs read-only against the prior scan.
  - `cli._print_census_report(species, res, *, dry_run=False, gaps=None, source="")` — prints counts, advisory warnings, the reconcile report, and power-ups.

- [ ] **Step 1: Write the failing test**

Add to `tests/test_coordinator.py` (it already does `from pokedex import coordinator`; ensure `db` is imported — add `from pokedex import db` if absent):

```python
def test_record_and_report_census_records_and_diffs(monkeypatch, tmp_path):
    from pokedex import coordinator, db
    conn = db.connect(tmp_path / "t.db")
    first = [{"species_id": "pidgey", "name": "Pidgey", "cp": 300, "favorite": False, "shadow": False}]
    res1 = coordinator.record_and_report_census(first, 1, conn)
    assert res1["first_scan"] is True and res1["count"] == 1 and res1["powerups"] == []

    second = first + [{"species_id": "gible", "name": "Gible", "cp": 900,
                       "favorite": False, "shadow": False}]
    res2 = coordinator.record_and_report_census(second, 2, conn)
    assert res2["first_scan"] is False
    assert ("gible", 1) in res2["report"]["new_species"]
    conn.close()


def test_record_and_report_census_dry_run_writes_nothing(tmp_path):
    from pokedex import coordinator, db
    conn = db.connect(tmp_path / "t.db")
    entries = [{"species_id": "pidgey", "name": "Pidgey", "cp": 300, "favorite": False, "shadow": False}]
    coordinator.record_and_report_census(entries, 1, conn, dry_run=True)
    assert db.recent_scan_ids(1, conn) == []  # nothing persisted
    conn.close()
```

- [ ] **Step 2: Run them to verify they fail**

Run: `uv run pytest tests/test_coordinator.py -k record_and_report -v`
Expected: FAIL — `AttributeError: module 'pokedex.coordinator' has no attribute 'record_and_report_census'`.

- [ ] **Step 3: Add the helper + imports**

In `src/pokedex/coordinator.py`, change the import line (line 18) from:

```python
from . import collection, db, matcher, ocr, refdata, screenshot, video
```

to:

```python
from . import collection, db, grid_census, matcher, ocr, reconcile, refdata, roster, screenshot, video
```

Add this function near the end of `coordinator.py` (after `_match_and_record`):

```python
def record_and_report_census(entries: list[dict], header: int | None, conn,
                             *, dry_run: bool = False) -> dict:
    """Record a census scan (unless dry_run), diff it against the previous scan, and auto-advance
    powered-up keepers. Returns a structured report for the caller to print. `conn` is required
    (caller owns its lifecycle); dry_run still reads the prior scan for the diff."""
    prev_ids = db.recent_scan_ids(1, conn)
    prev_cells = db.scan_cells(prev_ids[0], conn) if prev_ids else None
    if not dry_run:
        db.record_roster_scan(entries, header, conn)
    rep = reconcile.reconcile(prev_cells, entries) if prev_cells is not None else None
    powerups = [] if dry_run else reconcile.keeper_sync(entries, conn)
    return {"count": len(entries), "header": header, "first_scan": prev_cells is None,
            "report": rep, "powerups": powerups}
```

- [ ] **Step 4: Run to verify the helper tests pass**

Run: `uv run pytest tests/test_coordinator.py -k record_and_report -v`
Expected: PASS (2 tests).

- [ ] **Step 5: Add the shared printer and refactor `_roster`**

In `src/pokedex/cli.py`, add this function (above `_roster`):

```python
def _print_census_report(species, res, *, dry_run=False, gaps=None, source=""):
    where = f" ({source})" if source else ""
    hdr = f" (box header says {res['header']} owned)" if res["header"] else ""
    print(f"Census{where}: {res['count']} entries{hdr}.")
    if gaps:
        print(f"  ⚠ {len(gaps)} coverage gap(s) — some rows may not have been on screen.")
    if res["header"] and abs(res["count"] - res["header"]) > max(5, int(0.05 * res["header"])):
        print(f"  ⚠ census size {res['count']} differs from header {res['header']} — possible misreads.")
    if res["first_scan"]:
        print("  First scan — nothing to compare against yet.")
    else:
        rep = res["report"]
        print("  Since the last scan:")
        for sid, n in rep["new_species"]:
            print(f"    + new: {n}× {species[sid]['name']}")
        for src, dst, n in rep["evolutions"]:
            print(f"    ↗ evolved: {n}× {species[src]['name']} → {species[dst]['name']}")
        for fam, pt, nt in rep["family_deltas"]:
            print(f"    ~ {species.get(fam, {}).get('name', fam)} family: {pt} → {nt}")
        for sid, n in rep["gone_species"]:
            print(f"    - gone (transferred?): {n}× {species[sid]['name']}")
        if not any(rep.values()):
            print("    no changes detected.")
    for u in res["powerups"]:
        print(f"    ⤴ powered up: {u['name']} CP{u['from_cp']} → CP{u['to_cp']} (now L{u['level']})")
    if dry_run:
        print("  (dry run — nothing saved)")
```

Replace the body of `_roster` (lines 117-167) — keep cell scanning + the worklist, route the reconcile/sync through the helper:

```python
def _roster(args) -> int:
    from pathlib import Path

    cells = roster.scan_folder(args.folder)
    if not cells:
        print(f"No grid screenshots found in {args.folder}/")
        return 0
    species = refdata.load_species()
    entries = [{"species_id": c.species_id, "name": species[c.species_id]["name"],
                "cp": c.cp, "favorite": c.favorite, "shadow": c.shadow} for c in cells]
    shots = sorted(p for p in Path(args.folder).iterdir() if p.suffix.lower() in roster._IMAGE_EXTS)
    header = roster.read_total(shots[0]) if shots else None

    conn = db.connect()
    try:
        print(f"Roster scan from {args.folder}/: {len(entries)} entries.")
        print(f"  favorited: {sum(e['favorite'] for e in entries)}  | shadow: "
              f"{sum(e['shadow'] for e in entries)}\n")
        res = coordinator.record_and_report_census(entries, header, conn)
        _print_census_report(species, res, source=args.folder)

        current = db.current_collection(conn)
        captured = {(k["species_id"], k["cp"]) for k in current}
        needs_appraisal = [e for e in entries if (e["species_id"], e["cp"]) not in captured]
        needs_moveset = [k for k in current if not k["fast_move"]]
        print(f"\nWorklist: {len(needs_appraisal)} need appraisal · "
              f"{len(needs_moveset)} captured but missing moves")
        print("Highest-CP still needing appraisal:")
        for e in sorted(needs_appraisal, key=lambda e: -e["cp"])[:8]:
            print(f"   CP{e['cp']:<5} {e['name']}")
    finally:
        conn.close()
    return 0
```

`cli.py` line 9 already imports `coordinator`, `db`, `refdata`, `roster`, and `reconcile`. After this refactor `_roster` no longer calls `reconcile` directly (it goes through the helper), so **remove `reconcile`** from that import line to avoid an unused import:

```python
from . import collection, coordinator, cp, db, ivsolver, ocr, refdata, roster, screenshot
```

(Confirm with `grep -n "reconcile" src/pokedex/cli.py` that no other use remains before removing.)

- [ ] **Step 6: Verify the full suite still passes**

Run: `uv run pytest -q`
Expected: PASS (all previously-passing tests + the 2 new coordinator tests). The folder `pokedex roster` output is equivalent (now via the shared helper).

- [ ] **Step 7: Commit**

```bash
git add src/pokedex/coordinator.py src/pokedex/cli.py tests/test_coordinator.py
git commit -m "Share census record/report helper; route pokedex roster through it"
```

---

## Task 7: Dispatcher wiring — route grid segments in `ingest_video`

**Files:**
- Modify: `src/pokedex/coordinator.py` (`ingest_video` lines 305-352; add `_merge_spans`, `_record_grid_segments`; `_print_dump_results` grid line ~211)
- Modify: `src/pokedex/cli.py` (`_video` lines 228-237)
- Test: `tests/test_coordinator.py`

**Interfaces:**
- Consumes: `grid_census.build_census` (Task 5), `record_and_report_census` (Task 6), `roster.read_total`.
- Produces:
  - `coordinator._merge_spans(spans: list[tuple[int, int]]) -> list[tuple[int, int]]` — merge contiguous/overlapping `[start, end)` spans.
  - `coordinator._record_grid_segments(frames, spans, dry_run) -> list[dict]` — per segment: build census, record+report, return a result dict `{"status": "grid", "bucket": "grid", "images": [], "census": <res>, "gaps": [...], "low_confidence": bool}`.
  - `ingest_video` now appends these grid results instead of the "census deferred" note.

- [ ] **Step 1: Write the failing tests**

Add to `tests/test_coordinator.py`:

```python
def test_merge_spans_joins_contiguous():
    from pokedex import coordinator
    assert coordinator._merge_spans([(0, 5), (5, 9), (12, 15)]) == [(0, 9), (12, 15)]
    assert coordinator._merge_spans([]) == []


def test_record_grid_segments_builds_and_records(monkeypatch, tmp_path):
    from pathlib import Path
    from pokedex import coordinator, db, grid_census, roster
    frames = [Path(f"f{i}.png") for i in range(6)]
    monkeypatch.setattr(grid_census, "build_census",
                        lambda seg, **k: ([roster.Cell("pikachu", 533), roster.Cell("eevee", 960)], []))
    monkeypatch.setattr(roster, "read_total", lambda p: 2)
    monkeypatch.setattr(coordinator.refdata, "load_species",
                        lambda: {"pikachu": {"name": "Pikachu"}, "eevee": {"name": "Eevee"}})
    real_connect = db.connect  # capture before patching to avoid recursion
    monkeypatch.setattr(coordinator.db, "connect", lambda *a, **k: real_connect(tmp_path / "t.db"))

    out = coordinator._record_grid_segments(frames, [(0, 6)], dry_run=False)
    assert len(out) == 1 and out[0]["bucket"] == "grid"
    assert out[0]["census"]["count"] == 2 and out[0]["low_confidence"] is False
    conn = real_connect(tmp_path / "t.db")
    assert db.recent_scan_ids(1, conn)  # a scan was persisted
    conn.close()
```

- [ ] **Step 2: Run them to verify they fail**

Run: `uv run pytest tests/test_coordinator.py -k "merge_spans or record_grid_segments" -v`
Expected: FAIL — `AttributeError: ... has no attribute '_merge_spans'`.

- [ ] **Step 3: Add `_merge_spans` and `_record_grid_segments`**

In `src/pokedex/coordinator.py`, add (near the other video helpers):

```python
def _merge_spans(spans: list[tuple[int, int]]) -> list[tuple[int, int]]:
    """Join contiguous/overlapping [start, end) frame spans (a fast scroll can spike mid-grid
    and split one scroll into several grid runs)."""
    merged: list[tuple[int, int]] = []
    for s in spans:
        if merged and s[0] <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], s[1]))
        else:
            merged.append(s)
    return merged


def _record_grid_segments(frames: list[Path], spans: list[tuple[int, int]],
                          dry_run: bool) -> list[dict]:
    """Build a census per grid segment and record+report it via the shared helper."""
    species = refdata.load_species()
    out: list[dict] = []
    conn = db.connect()
    try:
        for start, end in spans:
            seg = frames[start:end]
            census, gaps = grid_census.build_census(seg)
            entries = [{"species_id": c.species_id, "name": species[c.species_id]["name"],
                        "cp": c.cp, "favorite": c.favorite, "shadow": c.shadow} for c in census]
            header = roster.read_total(seg[len(seg) // 2]) if seg else None
            res = record_and_report_census(entries, header, conn, dry_run=dry_run)
            out.append({"status": "grid", "bucket": "grid", "images": [], "census": res,
                        "gaps": gaps, "low_confidence": len(seg) < 4})
    finally:
        conn.close()
    return out
```

- [ ] **Step 4: Wire the grid route into `ingest_video`**

In `src/pokedex/coordinator.py`, in `ingest_video`, replace the grid-counting parts. Change the loop's grid branch (lines 337-340) from:

```python
            if read["kind"] == "roster":
                grid_scenes += 1
                summary.append(f"scene {si:>3}  grid       kf={kf_names}")
                continue
```

to:

```python
            if read["kind"] == "roster":
                grid_runs.append(run)
                summary.append(f"scene {si:>3}  grid       kf={kf_names}")
                continue
```

Change the initialization (line 323) from `grid_scenes = 0` to `grid_runs: list[tuple[int, int]] = []`.

Replace the post-loop block (lines 345-349) from:

```python
        reads = _merge_detail_runs(reads)
        results = _match_and_record(reads, dry_run)
        if grid_scenes:
            results.append({"status": "grid", "bucket": "grid", "images": [],
                            "reason": f"{grid_scenes} box/grid scene(s) seen — census deferred"})
```

to:

```python
        reads = _merge_detail_runs(reads)
        results = _match_and_record(reads, dry_run)
        results.extend(_record_grid_segments(frames, _merge_spans(grid_runs), dry_run))
```

- [ ] **Step 5: Make `_print_dump_results` tolerate grid results without a `reason`**

In `src/pokedex/cli.py`, change the grid lookup in `_print_dump_results` (line ~211) from:

```python
    grid = next((r["reason"] for r in results if r.get("bucket") == "grid"), None)
    if grid:
        print(f"  ({grid})")
```

to:

```python
    grid = next((r.get("reason") for r in results if r.get("bucket") == "grid" and r.get("reason")), None)
    if grid:
        print(f"  ({grid})")
```

- [ ] **Step 6: Print census blocks in `_video`**

In `src/pokedex/cli.py`, replace `_video` (lines 228-237) with:

```python
def _video(args) -> int:
    results = coordinator.ingest_video(args.video, dry_run=args.dry_run, fps=args.fps,
                                       frames_out=args.frames_out)
    if not results:
        print(f"No usable scenes extracted from {args.video}.")
        return 0
    _print_dump_results(results, args.dry_run, unit="scene image")
    grid_results = [r for r in results if r.get("bucket") == "grid" and "census" in r]
    if grid_results:
        species = refdata.load_species()
        for r in grid_results:
            print()
            _print_census_report(species, r["census"], dry_run=args.dry_run,
                                 gaps=r.get("gaps"), source="grid scroll")
            if r.get("low_confidence"):
                print("  ⚠ short grid segment — low confidence (no voting).")
    if args.frames_out:
        print(f"\nPer-scene keyframe summary → {args.frames_out}/scenes.txt")
    return 0
```

- [ ] **Step 7: Run the suite**

Run: `uv run pytest tests/test_coordinator.py tests/test_grid_census.py tests/test_roster.py -v`
Expected: PASS (new `_merge_spans` + `_record_grid_segments` tests pass; all prior tests still pass).

- [ ] **Step 8: Add the gated real-frames integration test**

Add to `tests/test_coordinator.py` (top of file needs `import sys` and `from pathlib import Path` — add if absent):

```python
@pytest.mark.skipif(sys.platform != "darwin", reason="Apple Vision OCR is macOS-only")
def test_grid_census_reconstructs_real_scroll():
    """End-to-end on the dev 06-21 grid-scroll frames (~310 owned per the box header)."""
    from pokedex import grid_census
    frames_dir = Path("data/video_frames_0621")
    if not frames_dir.exists():
        pytest.skip("dev grid frames not present")
    pytest.importorskip("ocrmac")
    frames = sorted(frames_dir.glob("f_*.png"))
    census, _gaps = grid_census.build_census(frames)
    assert 250 <= len(census) <= 360  # not the naïve 722; close to the ~310 header
    keys = {(c.species_id, c.cp) for c in census}
    assert ("machamp", 2468) in keys  # a known high-CP mon from the end of the scroll
```

- [ ] **Step 9: Run the gated integration test (Mac, dev frames present)**

Run: `uv run pytest tests/test_coordinator.py::test_grid_census_reconstructs_real_scroll -v`
Expected: PASS on the dev Mac (it is slow — profiles every frame + ~40 OCR calls; ~1–2 min). Skips elsewhere / when frames absent.

- [ ] **Step 10: Smoke-test the real command end-to-end (dry run)**

Run: `uv run pokedex video "data/raw/ScreenRecording_06-21-2026 09-42-12_1.MP4" --dry-run`
Expected: a `Census (grid scroll): ~310 entries (box header says 310 owned).` block with a new/evolved/transferred report and no crash. (Dry run writes nothing.)

- [ ] **Step 11: Commit**

```bash
git add src/pokedex/coordinator.py src/pokedex/cli.py tests/test_coordinator.py
git commit -m "Route grid-scroll segments through grid_census in pokedex video"
```

---

## Self-Review (planner checklist — completed)

**1. Spec coverage:**
- §4.1 `roster.read_cells` → Task 1. §4.2 `grid_census` (column_profile, scroll_offset, accumulate_offsets, select_census_frames, place_cells, consolidate, coverage_gaps, build_census) → Tasks 2–5. §4.3 dispatcher routing + grid-run merge → Task 7. §4.4 shared `record_and_report_census` → Task 6. §4.5 output (keepers + census blocks) → Tasks 6–7. §6 error handling (checksum warn, coverage gaps, short-segment low-confidence, transfers reported not deleted) → Task 6 printer + Task 7 results. §9 testing (pure unit + gated integration + read_cells regression) → every task's tests + Task 7 step 8.
- *Deviation from spec §4.2:* `coverage_gaps(offsets)` (the spec sketched `coverage_gaps(offsets, selected)`); the single-arg form is sufficient and is used consistently — noted here intentionally.

**2. Placeholder scan:** No TBD/TODO/"handle edge cases"/"similar to Task N". Every code step shows complete code. `row_band=0.1`, `advance=0.5`, `_PROFILE_SIZE=(32,512)` are concrete defaults (validated/tunable via the Task 7 integration test).

**3. Type consistency:** `LocatedCell(species_id, cp, favorite, shadow, y, col)` defined in Task 1 and consumed identically in Tasks 4–5. `PlacedCell(... global_y, col)` defined Task 2, used Task 4. `build_census(...) -> (list[roster.Cell], list[tuple])` defined Task 5, consumed Task 7. `record_and_report_census(entries, header, conn, *, dry_run)` defined Task 6, called Task 7. `entries` dict shape `{species_id, name, cp, favorite, shadow}` matches `db.record_roster_scan` / `reconcile` everywhere.

## Execution order

Tasks 1–5 are the pure `grid_census` core + `roster` refactor (no behavior change to existing commands). Tasks 6–7 wire it into the coordinator and CLI. Each task ends green and independently reviewable.
