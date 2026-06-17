"""Appraisal-bar reading, validated end-to-end against real screenshots.

These screenshots are personal (git-ignored), so the tests skip when absent — they
run locally to guard the vision->solve path against regressions.
"""

from pathlib import Path

import pytest

from pokedex import ivsolver, screenshot

SHOTS = Path(__file__).resolve().parents[1] / "data" / "raw" / "screenshots"

# image, (cp, hp), species_id, expected (level, atk, def, hp)
CASES = [
    ("IMG_3875.png", (3364, 168), "hydreigon", (36.0, 15, 15, 8)),
    ("IMG_3878.png", (2487, 147), "charizard", (30.5, 14, 15, 15)),
    ("IMG_3880.png", (2496, 130), "jolteon", (30.5, 15, 15, 15)),
    ("IMG_3882.png", (2731, 138), "metagross", (28.0, 1, 1, 6)),
    ("IMG_3885.png", (2489, 158), "machamp", (28.5, 15, 15, 15)),
    ("IMG_3887.png", (2475, 176), "annihilape", (26.5, 15, 15, 15)),  # 3 tag pills
    ("IMG_3889.png", (2085, 148), "lugia", (20.0, 14, 10, 14)),  # legendary, purple bg
]


@pytest.mark.parametrize("img,cp_hp,species,expected", CASES)
def test_screenshot_resolves_expected(img, cp_hp, species, expected):
    path = SHOTS / img
    if not path.exists():
        pytest.skip(f"{img} not present (personal screenshot)")
    cp_val, hp_val = cp_hp
    ivs = screenshot.read_iv_bars(path)
    sol = ivsolver.solve(species, cp_val, hp_val, approx_ivs=ivs)
    assert (sol.level, sol.iv_atk, sol.iv_def, sol.iv_hp) == expected


def test_locate_finds_three_bars():
    path = SHOTS / "IMG_3880.png"
    if not path.exists():
        pytest.skip("screenshot not present")
    import numpy as np
    from PIL import Image

    a = np.asarray(Image.open(path).convert("RGB")).astype(int)
    red, orange, gray = screenshot._masks(a)
    centers = screenshot.locate_iv_bars(red | orange | gray)
    assert len(centers) == 3
    assert centers == sorted(centers)
