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
    # offsets normalize by the full-frame profile height (profiles are scroll-region windows of it)
    full_h = grid_census._PROFILE_SIZE[1]
    assert acc[0] == 0.0
    assert acc[1] == pytest.approx(10.0 / full_h)
    assert acc[2] == pytest.approx((10.0 - 4.0) / full_h)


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
    assert lo == pytest.approx(0.2 + grid_census._SCREEN) and hi == pytest.approx(1.8)


def test_coverage_gaps_none_when_smooth():
    assert grid_census.coverage_gaps([i * 0.4 for i in range(6)]) == []


def _lc(species, cp, y, col, fav=False, shadow=False):
    return roster.LocatedCell(species, cp, fav, shadow, y, col)


def test_consolidate_votes_out_noise():
    # one physical cell seen across 3 frames; the middle frame misreads the species.
    # offsets + y chosen so each cell holds a constant global_y (= offset + (1-y)); pikachu's cell sits at 0.5.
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
