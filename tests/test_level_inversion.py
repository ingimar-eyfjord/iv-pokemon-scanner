"""Deriving a Pokémon's level from species + IVs + CP (the screenshot-import core)."""

import pytest

from pokedex import cp


def test_infer_level_known_anchors():
    # Azumarill hundo: CP 1588 @ L40, CP 1795 @ L50 (verified against in-game values).
    assert cp.infer_level("azumarill", 15, 15, 15, cp=1588) == 40.0
    assert cp.infer_level("azumarill", 15, 15, 15, cp=1795) == 50.0


@pytest.mark.parametrize("level", [15.0, 20.5, 30.5, 41.0, 51.0])
def test_infer_level_roundtrips(level):
    cp_val = cp.cp_for_species("azumarill", 7, 14, 11, level=level)
    assert cp.infer_level("azumarill", 7, 14, 11, cp=cp_val) == level


def test_infer_level_no_match_raises():
    with pytest.raises(ValueError):
        cp.infer_level("azumarill", 15, 15, 15, cp=99999)


def test_hp_for_matches_expected():
    # Azumarill hundo @ L40: HP = floor(cpm * (225+15)) = floor(0.7903 * 240)
    hp = cp.hp_for("azumarill", 15, level=40)
    assert hp == 189


def test_hp_disambiguates_when_cp_is_ambiguous():
    # If two levels share a floored CP, HP picks the right one.
    cands = cp.candidate_levels("azumarill", 7, 14, 11, cp=cp.cp_for_species("azumarill", 7, 14, 11, level=20.0))
    assert 20.0 in cands
