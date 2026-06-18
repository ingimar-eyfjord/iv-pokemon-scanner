"""Video front-end: frame diffing, scene segmentation, and scene→read merge.

The numpy/segmentation core is pure and tested everywhere. The scene-read tests monkeypatch
OCR / bar-reading so they need neither a real video, ffmpeg, nor macOS; the two that parse a
species (needs the gamemaster) are guarded.
"""

from pathlib import Path

import numpy as np
import pytest

from pokedex import coordinator, ocr, screenshot, video


# --- pure: diffing -------------------------------------------------------

def test_frame_diff_bounds():
    a = np.zeros(10, dtype=np.float32)
    b = np.full(10, 255.0, dtype=np.float32)
    assert video.frame_diff(a, a) == 0.0
    assert video.frame_diff(a, b) == pytest.approx(1.0)


def test_diff_series_first_is_zero():
    sigs = [np.zeros(4, np.float32), np.full(4, 255.0, np.float32), np.full(4, 255.0, np.float32)]
    diffs = video.diff_series(sigs)
    assert diffs[0] == 0.0
    assert diffs[1] == pytest.approx(1.0)
    assert diffs[2] == 0.0
    assert video.diff_series([]) == []


# --- pure: segmentation --------------------------------------------------

def test_segment_runs_splits_on_spikes():
    diffs = [0.0, 0.01, 0.0, 0.9, 0.0, 0.01, 0.8, 0.0, 0.0]
    assert video.segment_runs(diffs, transition_thr=0.08) == [(0, 3), (3, 6), (6, 9)]


def test_segment_runs_gradual_ramp_stays_one_run():
    # a slow scroll / animation: changes present but each below the swipe threshold
    diffs = [0.0, 0.03, 0.04, 0.05, 0.03, 0.0]
    assert video.segment_runs(diffs, transition_thr=0.08) == [(0, 6)]


def test_segment_runs_empty():
    assert video.segment_runs([]) == []


def test_pick_settled_spreads_top_and_bottom():
    # long settled run -> sample includes first and last (detail top CP/HP + bottom moveset)
    diffs = [0.0] * 8
    idxs = video.pick_settled_indices((0, 8), diffs, settle=0.02, max_frames=3)
    assert idxs[0] == 0 and idxs[-1] == 7 and len(idxs) == 3


def test_pick_settled_skips_motion_frames():
    # frame 0 is the swipe-in spike; only the settled tail is eligible
    diffs = [0.9, 0.0, 0.01, 0.0]
    assert video.pick_settled_indices((0, 4), diffs, settle=0.02) == [1, 2, 3]


def test_pick_settled_fallback_when_nothing_settles():
    diffs = [0.5, 0.4, 0.3]
    assert video.pick_settled_indices((0, 3), diffs, settle=0.02, max_frames=2) == [0, 2]


# --- coordinator helpers -------------------------------------------------

def test_dominant_kind():
    assert coordinator._dominant_kind(["unknown", "detail", "detail"]) == "detail"
    assert coordinator._dominant_kind(["unknown", "unknown"]) is None
    assert coordinator._dominant_kind(["appraisal"]) == "appraisal"


def test_best_bar_read_takes_max_total(monkeypatch):
    reads = {"k0.png": (13, 1, 1), "k1.png": (15, 3, 2), "k2.png": (15, 2, 2)}
    monkeypatch.setattr(screenshot, "read_iv_bars", lambda p: reads[Path(p).name])
    got = coordinator._best_bar_read([Path("k0.png"), Path("k1.png"), Path("k2.png")])
    assert got == (15, 3, 2)  # most-animated (largest total) frame wins


def test_best_bar_read_skips_failures(monkeypatch):
    def fake(p):
        if Path(p).name == "bad.png":
            raise ValueError("no bars")
        return (10, 10, 10)
    monkeypatch.setattr(screenshot, "read_iv_bars", fake)
    assert coordinator._best_bar_read([Path("bad.png"), Path("ok.png")]) == (10, 10, 10)


def test_scene_read_all_unknown_returns_none(monkeypatch):
    monkeypatch.setattr(ocr, "texts", lambda p: ["random", "ui", "text"])
    assert coordinator._scene_read([Path("a.png")], [0]) is None


# --- detail-scene merge (pure: collapses a scrolled page's fragments) -----

def _dr(**kw) -> dict:
    base = dict(kind="detail", file="d.png", frags=[], species_id=None, family_key=None,
                raw_name=None, caught_date=None, cp=None, hp=None)
    base.update(kw)
    return base


def test_merge_collapses_scrolled_detail():
    reads = [
        _dr(file="top", frags=["CP982", "147 / 147 HP"], family_key="electabuzz", cp=982),
        _dr(file="mid", frags=["POWER UP"], family_key="electabuzz"),
        _dr(file="bot", frags=["Thunder Shock", "Thunderbolt", "6/7", "2026"], caught_date="2026-06-07"),
    ]
    out = coordinator._merge_detail_runs(reads)
    assert len(out) == 1
    m = out[0]
    assert m["cp"] == 982 and m["caught_date"] == "2026-06-07"
    assert "CP982" in m["frags"] and "Thunderbolt" in m["frags"]  # top + bottom unioned
    assert m["source_files"] == ["top", "mid", "bot"]


def test_merge_splits_on_cp_change():
    reads = [_dr(family_key="x", cp=982), _dr(family_key="y", cp=975)]
    assert len(coordinator._merge_detail_runs(reads)) == 2


def test_merge_splits_on_date_change():
    reads = [_dr(caught_date="2026-06-07"), _dr(caught_date="2026-05-15")]
    assert len(coordinator._merge_detail_runs(reads)) == 2


def test_merge_appraisal_breaks_the_group():
    reads = [_dr(file="d1", cp=982), {"kind": "appraisal", "file": "a"}, _dr(file="d2", cp=982)]
    out = coordinator._merge_detail_runs(reads)
    assert [r["kind"] for r in out] == ["detail", "appraisal", "detail"]


def test_merge_same_family_blank_frames_collapse():
    reads = [_dr(family_key="x", cp=982), _dr(family_key="x"), _dr(family_key="x")]
    assert len(coordinator._merge_detail_runs(reads)) == 1


# --- scene merge (needs the gamemaster for species/move parsing) ----------

def _refdata_ready() -> bool:
    try:
        from pokedex.refdata import load_species
        return bool(load_species())
    except Exception:
        return False


requires_refdata = pytest.mark.skipif(not _refdata_ready(), reason="reference data unavailable")


@requires_refdata
def test_scene_read_detail_merges_scrolled_frames(monkeypatch):
    # top frame has CP/HP/date; bottom (scrolled) frame has the moveset — neither alone is complete
    frags = {
        "top.png": ["CP1475", "147 / 147 HP", "6/14", "2026", "Meganium"],
        "bot.png": ["MEGANIUM", "Meganium CANDY", "Vine Whip", "Frenzy Plant", "POWER UP"],
    }
    monkeypatch.setattr(ocr, "texts", lambda p: frags[Path(p).name])
    read = coordinator._scene_read([Path("top.png"), Path("bot.png")], [0, 1])
    assert read["kind"] == "detail"
    assert read["cp"] == 1475 and read["hp"] == 147
    assert read["caught_date"] == "2026-06-14"
    assert read["family_key"]  # resolved from "Meganium CANDY"
    assert "Vine Whip" in read["frags"] and "Frenzy Plant" in read["frags"]


@requires_refdata
def test_scene_read_appraisal_uses_stabilized_bars(monkeypatch):
    monkeypatch.setattr(ocr, "texts", lambda p: [
        "CP1475", "147 / 147 HP", "Attack", "Defense", "HP",
        "This Meganium was caught on 6/14/2026 around Test City, Denmark.",
    ])
    bars = {"early.png": (10, 1, 1), "late.png": (15, 14, 13)}  # stars still popping in vs settled
    monkeypatch.setattr(screenshot, "read_iv_bars", lambda p: bars[Path(p).name])
    read = coordinator._scene_read([Path("early.png"), Path("late.png")], [0, 1])
    assert read["kind"] == "appraisal"
    assert read["raw_name"] == "Meganium"
    assert read["cp"] == 1475 and read["hp"] == 147
    assert read["approx_ivs"] == (15, 14, 13)  # not the half-animated (10,1,1)
