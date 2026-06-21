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
