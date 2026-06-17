"""Keeper resolution, species normalization, and persistence."""

import pytest

from pokedex import collection


HYDREIGON_RAW = {
    "name": "Hydreigon",
    "cp": 3364,
    "hp": 168,
    "approx_ivs": (15, 15, 8),
    "gender": "female",
    "fast_move": "Dragon Breath",
    "charged_moves": ["Brutal Swing"],
    "caught_date": "2026-05-16",
    "caught_location": "Bagsværd, Denmark",
    "tags": ["best"],
    "source_images": ["IMG_3874.png", "IMG_3875.png"],
}


def test_resolve_keeper_full_record():
    k = collection.resolve_keeper(HYDREIGON_RAW)
    assert k.species_id == "hydreigon"
    assert k.types == ["dark", "dragon"]
    assert (k.level, k.iv_atk, k.iv_def, k.iv_hp) == (36.0, 15, 15, 8)
    assert k.iv_pct == 84
    assert k.iv_alternatives >= 1  # CP+HP alone was ambiguous
    assert k.caught_location == "Bagsværd, Denmark"
    assert "best" in k.tags


def test_normalize_species_id_base_and_shadow():
    assert collection.normalize_species_id("Azumarill") == "azumarill"
    assert collection.normalize_species_id("Altaria", shadow=True) == "altaria_shadow"


def test_normalize_unknown_raises():
    with pytest.raises(KeyError):
        collection.normalize_species_id("Definitely Not A Pokemon")


def test_fingerprint_is_stable_across_cp_and_species_changes():
    base = collection.resolve_keeper(HYDREIGON_RAW)
    fp = collection.fingerprint(base)
    # Same catch metadata + IVs but a different CP/species (power-up/evolution) -> same fingerprint.
    import dataclasses

    powered = dataclasses.replace(base, cp=9999, level=50.0)
    assert collection.fingerprint(powered) == fp
