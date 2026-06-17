"""Roster grid parsing: CP/column helpers (pure) + a macOS-only OCR check."""

import sys
from pathlib import Path

import pytest

from pokedex import roster

SHOTS = Path(__file__).resolve().parents[1] / "data" / "raw" / "roster"


def test_cp_value_strips_merged_glyph_and_range():
    assert roster._cp_value("83364") == 3364   # merged 'CP' glyph -> drop leading
    assert roster._cp_value("CP 2731") == 2731
    assert roster._cp_value("$2923") == 2923
    assert roster._cp_value("CP 2") is None    # truncated bottom-row cell
    assert roster._cp_value("99999") is None    # out of plausible CP range


def test_column_buckets():
    assert (roster._column(0.09), roster._column(0.41), roster._column(0.72)) == (0, 1, 2)


@pytest.mark.skipif(sys.platform != "darwin", reason="Apple Vision OCR is macOS-only")
def test_parse_grid_real_screenshot():
    if not (SHOTS / "IMG_3848.png").exists():
        pytest.skip("personal roster screenshots not present")
    pytest.importorskip("ocrmac")
    pairs = roster.parse_grid(SHOTS / "IMG_3848.png")
    assert ("hydreigon", 3364) in pairs
    assert ("metagross", 2731) in pairs
    assert ("machamp", 2489) in pairs
    # bottom-row cut-off cells (no name) must not produce bogus pairs
    assert all(cp >= 100 for _sid, cp in pairs)
