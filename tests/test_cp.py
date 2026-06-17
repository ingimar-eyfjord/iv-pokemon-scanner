"""CP formula validated against well-known in-game max-CP values (level 40, IV 15/15/15)."""

import math

import pytest

from pokedex import cp
from pokedex.refdata import get_species

# Externally well-known level-40 perfect-IV max CPs.
KNOWN_L40_HUNDO = {
    "mewtwo": 4178,
    "slaking": 4431,
    "tyranitar": 3834,
    "dragonite": 3792,
}


@pytest.mark.parametrize("species_id,expected", KNOWN_L40_HUNDO.items())
def test_cp_matches_known_max(species_id, expected):
    assert cp.cp_for_species(species_id, 15, 15, 15, level=40) == expected


def test_cpm_for_level_known_anchors():
    assert cp.cpm_for_level(40) == pytest.approx(0.7903000116)
    assert cp.cpm_for_level(50) == pytest.approx(0.8403000236)


def test_combat_power_floors_and_min10():
    s = get_species("azumarill")
    # CP is floored, never below 10
    assert cp.combat_power(s["base_atk"], s["base_def"], s["base_hp"], 15, 15, 15, level=40) == 1588
    assert cp.combat_power(1, 1, 1, 0, 0, 0, level=1) == 10


def test_cpm_can_be_passed_directly():
    s = get_species("mewtwo")
    cpm40 = cp.cpm_for_level(40)
    assert cp.combat_power(s["base_atk"], s["base_def"], s["base_hp"], 15, 15, 15, cpm=cpm40) == 4178


def test_unknown_level_raises():
    with pytest.raises(KeyError):
        cp.cpm_for_level(40.25)
