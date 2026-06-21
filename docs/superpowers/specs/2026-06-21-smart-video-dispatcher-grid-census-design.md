# Smart `pokedex video` dispatcher + grid-scroll census — Design Spec

- **Date:** 2026-06-21
- **Status:** Design approved (shape). Next step: `writing-plans`.
- **Type:** for-fun personal project (Pokédex). Keep scope light; built in ~1hr sessions.

## 1. Goal & motivation

Make `pokedex video <file>` smart enough that the user never has to declare what *kind*
of recording it is. One command ingests any screen recording — per-mon **appraisals**,
per-mon **detail** pages, a **box-grid scroll**, or any **mix** of those in one video — and
routes each segment to the right handler.

The trigger: a real 3-minute recording (`data/raw/ScreenRecording_06-21-2026 09-42-12_1.MP4`)
that is a single continuous scroll through the box grid. The current pipeline produces
**nothing** from it — it detects "1 grid scene" and defers the census. Two confirmed causes:

1. **Segmentation is built for the swipe flow.** It cuts scenes at sharp motion spikes
   (frame-diff ≥ 0.08). A smooth scroll never spikes (measured max diff in this video: 0.064),
   so all 355 frames collapse into one run.
2. **The grid-census path is unimplemented.** Grid runs are counted, never turned into an
   inventory (`coordinator.ingest_video` appends a `"census deferred"` note).

The reconciliation machinery to report new / evolved / transferred / powered-up already exists
(`reconcile.py`, `db.record_roster_scan`, `reconcile.keeper_sync`) and is wired into the
folder-based `pokedex roster` command. The missing piece is turning a **scrolling video** into
an accurate census that feeds that machinery.

## 2. Key decisions (from brainstorming)

- **Capture contract: handle any casual video.** No required protocol. The recording may
  scroll up then down, pause, re-scroll, or jump. The census reconstruction must survive all of
  these. (This is why a naïve overlap-stitch is rejected — see §7.)
- **One smart command, mixed-mode aware.** A single video may contain appraisals *and* details
  *and* a grid scroll in any order. The dispatcher detects mode transitions (they are large
  motion = run cuts) and routes each run by its own classification.
- **Census reconstruction = Approach A: scroll-offset tracking + global-cell voting.** Track the
  vertical scroll between frames with cheap numpy cross-correlation, give every OCR'd cell a
  stable global-Y, cluster into distinct physical cells, and **majority-vote** each cell's
  species + CP across every frame that saw it.
- **Order-independence.** `reconcile()` consumes only the *multiset* of (species, CP). The census
  therefore needs **distinct physical cells with correct counts**, not a globally sorted list.
  This is what lets voting work without solving the (hard, sort-dependent) global-ordering
  problem.

## 3. The seam (why this is cleanly bounded)

- `coordinator.ingest_video` already: extracts frames, builds cheap signatures, segments runs,
  picks settled keyframes, OCRs them, and classifies each run's dominant kind
  (`appraisal` / `detail` / `roster`). Today the `roster` branch only increments a counter.
- `reconcile.reconcile(prev, new)`, `db.record_roster_scan(entries, header, conn)`, and
  `reconcile.keeper_sync(new_cells, conn)` already implement the full new/evolved/gone/power-up
  diff over `{species_id, cp, favorite, shadow}` dict entries. They are reused **unchanged**.
- `roster.parse_grid` already reads a single grid screenshot into `Cell(species_id, cp,
  favorite, shadow)` via `ocr.recognize` + a yellow-star CV mask. It reads the video frames
  accurately (verified during exploration).

So the new work is: (a) a `grid_census` module that reconstructs a census from a frame span, and
(b) completing the dispatcher routing in `ingest_video`. Everything downstream is untouched.

## 4. Components & interfaces

### 4.1 `roster.read_cells` (targeted refactor of `roster.py`)

The existing `parse_grid` sorts cells **CP-descending** (it assumes the box is CP-sorted). The
video box is sorted some other way (this one looked like "Recents"), so that re-sort scrambles
the on-screen order. Extract the located-cell extraction so callers can get cells *with their
in-frame position*, no global sort:

```python
@dataclass(frozen=True)
class LocatedCell:
    species_id: str
    cp: int
    favorite: bool
    shadow: bool
    y: float    # normalized, bottom-origin (matches ocr bbox convention)
    col: int    # 0..2

def read_cells(image_path) -> list[LocatedCell]:
    """Cells with in-frame y + column, in no particular global order."""
```

`parse_grid` becomes: `cells = read_cells(p); cells.sort(key=lambda c: (-c.cp, c.species_id));
return [Cell(...)]`. The folder-based `roster` path is behaviorally unchanged.

### 4.2 `grid_census.py` (new — mostly pure numpy)

```python
@dataclass(frozen=True)
class PlacedCell:
    species_id: str
    cp: int
    favorite: bool
    shadow: bool
    global_y: float   # in-frame y combined with the frame's cumulative offset (both normalized;
                      # sign chosen so a fixed physical cell holds a constant global_y)
    col: int

def column_profile(frame_path) -> np.ndarray:
    """Per-row brightness profile of a frame (mean over x), at moderate vertical resolution."""

def scroll_offset(prof_a: np.ndarray, prof_b: np.ndarray, max_shift: int) -> float:
    """Vertical shift in profile-row units that best aligns prof_a onto prof_b, via
    cross-correlation with parabolic sub-pixel peak interpolation. Sign encodes direction;
    0.0 when static. `max_shift` bounds the search (rows; ~half a profile length). Pure."""

def accumulate_offsets(profiles: list[np.ndarray], max_shift: int) -> list[float]:
    """Cumulative scroll offset per frame, normalized to fraction-of-frame-height (divide the
    summed per-frame row shifts by the profile length). offsets[0] = 0.0. Pure."""

def select_census_frames(offsets: list[float], *, advance: float = 0.5) -> list[int]:
    """Indices of frames to OCR so every scroll position is covered with overlap: emit a frame
    whenever cumulative travel since the last emitted frame exceeds `advance` screens. Skips
    pauses (no travel), densifies fast scrolls. Always includes first + last. Pure."""

def place_cells(located_by_frame: dict[int, list["roster.LocatedCell"]],
                offsets: list[float]) -> list[PlacedCell]:
    """Lift each frame's located cells into global-Y space. Pure given parsed cells."""

def consolidate(placed: list[PlacedCell], *, row_band: float) -> list["roster.Cell"]:
    """Cluster placed cells by (global-Y row band, col) into distinct physical cells; for each,
    majority-vote species_id + cp and OR the favorite/shadow flags. Returns the census as
    roster.Cell list. Pure."""

def coverage_gaps(offsets: list[float], selected: list[int]) -> list[tuple[float, float]]:
    """Global-Y ranges where the scroll jumped more than one screen between covered frames
    (rows nobody saw). Pure — used to warn the user. """
```

Cross-correlation (`column_profile` + `scroll_offset`) runs on **all** extracted frames (cheap).
OCR (`roster.read_cells`) runs only on `select_census_frames(...)`.

### 4.3 Dispatcher wiring (`coordinator.ingest_video`)

After segmenting runs and classifying each:
- appraisal/detail runs → existing `_scene_read` + `_match_and_record` path (unchanged).
- consecutive **grid** runs → merge into grid *segments* (each = a contiguous `[start, end)`
  frame span). For each segment:
  1. `profiles = [grid_census.column_profile(frames[i]) for i in span]`
  2. `offsets = grid_census.accumulate_offsets(profiles, max_shift)`
  3. `picks = grid_census.select_census_frames(offsets)`
  4. `located = {i: roster.read_cells(frames[span[i]]) for i in picks}`
  5. `placed = grid_census.place_cells(located, offsets)`
  6. `census_cells = grid_census.consolidate(placed, row_band=R)` — `R` ≈ one cell-row height in
     normalized units (derived from the grid geometry; the plan pins the exact value via the fixture)
  7. read header checksum: `roster.read_total` on any picked frame
  8. record + report via the shared helper (§4.4)

A grid segment of 1–2 frames falls back to a single `roster.parse_grid` (no voting) and is
flagged low-confidence.

### 4.4 Shared census-record-and-report helper

The reconcile + record + power-up-sync + report logic currently lives inline in `cli._roster`.
Extract it so both the folder path and the video path call the same code:

```python
# in coordinator (or reconcile), reused by cli._roster and ingest_video
def record_and_report_census(entries: list[dict], header: int | None, conn) -> dict:
    """Record a roster scan, diff vs the previous scan, auto-advance powered-up keepers.
    Returns {report, powerups, checksum_ok, ...} for the caller to print."""
```

`entries` are `{species_id, name, cp, favorite, shadow}` dicts (the shape
`db.record_roster_scan` + `reconcile` already expect), built from the census `Cell`s.

### 4.5 Output

`pokedex video` prints, in one run:
- the existing per-keeper lines for appraisal/detail content (via `_print_dump_results`), and
- a census block for each grid segment: counts + the new/evolved/transferred/powered-up report
  (same format as `pokedex roster`), plus any checksum / coverage-gap warnings.

`--dry-run` still records nothing; `--frames-out` still keeps frames + the per-scene summary.

## 5. Data flow

```
frames ──(all)──> column_profiles ──> scroll_offsets ──> select_census_frames
                                                              │
                          OCR (roster.read_cells) on subset ──┘
                                   │
                              place_cells (global-Y)
                                   │
                              consolidate (vote)  ──> list[Cell] census
                                   │
                       {species_id,name,cp,favorite,shadow} entries
                                   │
        reconcile + db.record_roster_scan + keeper_sync  (existing, unchanged)
                                   │
                          new / evolved / transferred / powered-up report
```

## 6. Error handling / edge cases

- **Drift** (accumulated offset error over a long scroll): sub-pixel correlation +
  `row_band` clustering tolerance absorb small drift. The box "X/425" owned-count header is a
  free checksum — compare to census size; on mismatch beyond tolerance, **warn** (advisory; the
  in-game count can lag reality, so never fail on it).
- **Coverage gap** (fast jump skips rows nobody saw): `coverage_gaps` flags the global-Y ranges;
  warn "≈N rows may be unseen."
- **Too-short grid segment** (1–2 frames): single-frame `parse_grid` fallback, low-confidence flag.
- **Transfers reported, never auto-deleted.** Mirrors today's `roster` behavior — safe under
  ~8% OCR noise. Only level power-ups auto-apply, gated by `keeper_sync`'s IV-consistency check
  (a misread CP fails `infer_level`, so noise can't trigger a false advance).
- **Mode misclassification** of a run (grid read as detail or vice versa): dominant-kind voting
  over a run's keyframes already mitigates; low risk, no special handling.
- **Empty video / no grid frames:** current behavior (no census) is correct.

## 7. Rejected alternatives

- **B — reuse `roster.stitch` with sparse re-sampling.** Pick ~1-screen-apart frames, parse in
  screen order, stitch by overlap. Minimal code, but **cannot survive a direction change or
  re-scroll** — exactly the casual-video case the user chose. A throwaway run over-counted
  722 cells vs ~310 expected. Rejected.
- **C — content-graph global ordering.** Build a precedence graph from within-frame cell
  orderings, topologically sort, run-length-collapse. Direction-agnostic like A, but genuine
  duplicates + OCR noise make the graph ambiguous/cyclic and fiddly to stabilize. More complex
  than A with no advantage. Rejected.

## 8. Non-goals (v1)

- A required capture protocol or mandated box sort order (explicitly rejected — must handle any
  casual video).
- CV detection of shiny/lucky/purified from icons/background (separate, deferred follow-up).
- Containerizing OCR / GPU acceleration for the census (that arrives via the separate
  cross-platform-OCR plans; this feature is engine-agnostic and benefits automatically).
- Auto-deleting transferred mons (reported only).

## 9. Testing

Pure unit tests (no video, no OCR, no GPU):
- `scroll_offset`: synthetic profiles shifted by a known amount → recovered within tolerance;
  positive, negative, and zero shifts.
- `accumulate_offsets`: a sequence of known per-frame shifts → correct cumulative series.
- `select_census_frames`: synthetic offset series for steady / paused / fast / up-then-down
  scrolls → coverage complete, overlap maintained, pauses skipped, first+last included.
- `place_cells` + `consolidate`: synthetic located cells across overlapping frames with
  injected OCR noise + a genuine (species, CP) duplicate + a re-scroll → correct distinct-cell
  multiset; duplicate preserved; noise outvoted; favorite/shadow OR-ed.
- `coverage_gaps`: an offset series with a one-screen jump → the gap is reported.
- `roster.read_cells`: a fixture grid screenshot → located cells with plausible y/col, and
  `parse_grid` still returns the same CP-sorted result as before (regression guard).

Gated integration test (darwin, mirrors existing skip pattern):
- A tiny committed **non-personal** fixture clip (a few seconds of a synthetic/sample grid
  scroll) → end-to-end census; assert census size ≈ header within tolerance and a couple of
  known mons present.
- Dev-time validation uses the real 06-21 frames already extracted under
  `data/video_frames_0621/` (gitignored), not committed.

## 10. Build order (incremental, ~1hr chunks)

1. **`grid_census` core + `roster.read_cells` refactor.** All pure functions
   (`column_profile`, `scroll_offset`, `accumulate_offsets`, `select_census_frames`,
   `place_cells`, `consolidate`, `coverage_gaps`) + the located-cell refactor, fully unit-tested.
   No coordinator wiring yet. Independently testable and reviewable.
2. **Dispatcher wiring + shared report helper + output + integration test.** Complete the grid
   route in `ingest_video`, extract `record_and_report_census`, update CLI output, add the gated
   end-to-end test, and validate on the real 06-21 frames.

`writing-plans` may keep this as one plan with two task groups or split into two plans; either
is fine. Each step ends with a green, independently testable deliverable.

## 11. Resume instructions

Read this spec, then invoke `writing-plans` to turn §4–§10 into a step-by-step plan. Execute via
`subagent-driven-development` (user's chosen execution method). Brainstorming is complete and
approved — do not re-brainstorm.
