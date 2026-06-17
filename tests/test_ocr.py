"""On-device OCR (Apple Vision). macOS-only and depends on personal screenshots,
so the whole module skips otherwise."""

import sys
from pathlib import Path

import pytest

pytest.importorskip("ocrmac")
if sys.platform != "darwin":
    pytest.skip("Apple Vision OCR is macOS-only", allow_module_level=True)

from pokedex import ocr  # noqa: E402

SHOTS = Path(__file__).resolve().parents[1] / "data" / "raw" / "screenshots"


def _require(name: str) -> Path:
    p = SHOTS / name
    if not p.exists():
        pytest.skip(f"{name} not present (personal screenshot)")
    return p


def test_extract_appraisal_core_fields():
    d = ocr.extract_appraisal(_require("IMG_3885.png"))
    assert d["name"] == "Machamp"
    assert d["cp"] == 2489
    assert d["hp"] == 158
    assert d["caught_date"] == "2026-05-26"
    assert "Kongens Lyngby" in d["caught_location"]


def test_extract_appraisal_date_isoformat():
    d = ocr.extract_appraisal(_require("IMG_3887.png"))
    assert d["name"] == "Annihilape"
    assert d["caught_date"] == "2018-09-19"  # old catch, M/D/YYYY -> ISO


def test_extract_detail_moves_classified():
    d = ocr.extract_detail(_require("IMG_3877.png"), "charizard")
    assert d.get("fast_move") == "Fire Spin"
    assert "Overheat" in d.get("charged_moves", [])
