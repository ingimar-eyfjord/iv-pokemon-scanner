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


def test_read_cells_returns_located_cells(monkeypatch):
    import numpy as np
    from PIL import Image as PILImage
    # one full row: name fragments sit just below their CP fragments (higher y = nearer top)
    frags = [
        ("CP533", 0.9, (0.05, 0.80, 0.1, 0.03)),
        ("Pikachu", 0.9, (0.05, 0.74, 0.1, 0.03)),
        ("CP960", 0.9, (0.40, 0.80, 0.1, 0.03)),
        ("Eevee", 0.9, (0.40, 0.74, 0.1, 0.03)),
    ]
    monkeypatch.setattr(roster.ocr, "recognize", lambda p: frags)
    monkeypatch.setattr(roster, "_yellow_mask", lambda a: np.zeros((10, 10), bool))
    monkeypatch.setattr(roster.Image, "open", lambda p: PILImage.new("RGB", (4, 4)))
    monkeypatch.setattr(roster, "_name_index", lambda: {"pikachu": "pikachu", "eevee": "eevee"})
    cells = roster.read_cells("x.png")
    by_name = {c.species_id: c for c in cells}
    assert by_name["pikachu"].cp == 533 and by_name["pikachu"].col == 0
    assert by_name["eevee"].cp == 960 and by_name["eevee"].col == 1
    assert all(0.0 <= c.y <= 1.0 for c in cells)


def test_parse_grid_still_cp_sorted(monkeypatch):
    located = [
        roster.LocatedCell("pikachu", 533, False, False, 0.74, 0),
        roster.LocatedCell("eevee", 960, True, False, 0.74, 1),
        roster.LocatedCell("aron", 280, False, False, 0.50, 2),
    ]
    monkeypatch.setattr(roster, "read_cells", lambda p: located)
    cells = roster.parse_grid("x.png")
    assert [(c.species_id, c.cp) for c in cells] == [("eevee", 960), ("pikachu", 533), ("aron", 280)]
    assert cells[0].favorite is True  # flags preserved through the delegation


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
