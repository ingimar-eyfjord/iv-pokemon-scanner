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


def test_add_and_load_roundtrip(tmp_path, monkeypatch):
    monkeypatch.setattr(collection, "COLLECTION_PATH", tmp_path / "collection.json")
    k = collection.resolve_keeper(HYDREIGON_RAW)
    collection.add_keeper(k)
    loaded = collection.load_keepers()
    assert len(loaded) == 1
    assert loaded[0]["species_id"] == "hydreigon"
    # re-adding the same identity replaces rather than duplicates
    collection.add_keeper(k)
    assert len(collection.load_keepers()) == 1
