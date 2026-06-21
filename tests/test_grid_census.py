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
