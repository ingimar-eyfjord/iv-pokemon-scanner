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
