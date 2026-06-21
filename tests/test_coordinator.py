"""Coordinator grouping logic (pure) + a macOS-only end-to-end batch check."""

import sys
from pathlib import Path

import pytest

from pokedex import coordinator


def _r(kind: str) -> dict:
    return {"kind": kind}


def test_group_splits_on_appraisal():
    reads = [_r("detail"), _r("appraisal"), _r("detail"), _r("detail"), _r("appraisal")]
    groups = coordinator._group(reads)
    assert [len(g) for g in groups] == [2, 3]
    assert all(g[-1]["kind"] == "appraisal" for g in groups)


def test_group_trailing_details_without_appraisal():
    reads = [_r("detail"), _r("appraisal"), _r("detail")]
    groups = coordinator._group(reads)
    assert len(groups) == 2
    assert groups[1][-1]["kind"] != "appraisal"  # orphan -> flagged downstream


# --- end-to-end (Apple Vision OCR; macOS + personal screenshots only) ---

pytestmark_shots = Path(__file__).resolve().parents[1] / "data" / "raw" / "screenshots"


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


@pytest.mark.skipif(sys.platform != "darwin", reason="Apple Vision OCR is macOS-only")
def test_batch_dry_run_groups_seven():
    if not (pytestmark_shots / "IMG_3875.png").exists():
        pytest.skip("personal screenshots not present")
    pytest.importorskip("ocrmac")
    results = coordinator.ingest_folder(pytestmark_shots, dry_run=True)
    names = sorted(r["keeper"].name for r in results if r.get("keeper"))
    assert names == sorted(
        ["Hydreigon", "Charizard", "Jolteon", "Metagross", "Machamp", "Annihilape", "Lugia"]
    )
    assert all(r["status"] == "dry" for r in results)
