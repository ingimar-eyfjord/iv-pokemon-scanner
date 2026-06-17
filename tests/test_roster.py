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


def test_stitch_removes_overlap_keeps_duplicates():
    a = [roster.Cell("hydreigon", 3364), roster.Cell("metagross", 2731), roster.Cell("gible", 900)]
    b = [roster.Cell("metagross", 2731), roster.Cell("gible", 900), roster.Cell("gible", 900)]
    merged = roster.stitch([a, b])
    cps = [(c.species_id, c.cp) for c in merged]
    # the overlapping [metagross, gible] is merged once; the genuine extra gible is kept
    assert cps == [("hydreigon", 3364), ("metagross", 2731), ("gible", 900), ("gible", 900)]


@pytest.mark.skipif(sys.platform != "darwin", reason="Apple Vision OCR is macOS-only")
def test_parse_grid_real_screenshot():
    if not (SHOTS / "IMG_3848.png").exists():
        pytest.skip("personal roster screenshots not present")
    pytest.importorskip("ocrmac")
    cells = roster.parse_grid(SHOTS / "IMG_3848.png")
    keys = {(c.species_id, c.cp) for c in cells}
    assert ("hydreigon", 3364) in keys
    assert ("metagross", 2731) in keys
    assert ("machamp", 2489) in keys
    assert all(c.cp >= 100 for c in cells)  # no bogus tiny CPs from cut-off cells
