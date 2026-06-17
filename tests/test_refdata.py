"""Reference-data parsing: relies on the cached files under data/reference/."""

from pokedex import refdata


def test_species_parsed_with_clean_fields():
    species = refdata.load_species()
    assert len(species) > 1000
    az = species["azumarill"]
    assert (az["base_atk"], az["base_def"], az["base_hp"]) == (112, 152, 225)
    assert az["types"] == ["water", "fairy"]
    assert "BUBBLE" in az["fast_moves"]
    assert az["released"] is True


def test_moves_lookup_has_combat_fields():
    moves = refdata.load_moves()
    hydro = moves["HYDRO_PUMP"]
    assert hydro["type"] == "water"
    assert hydro["power"] > 0
    assert "energy" in hydro


def test_cpms_cover_xl_levels():
    cpms = refdata.load_cpms()
    assert cpms[40.0] > 0
    assert 50.0 in cpms  # XL-candy level must exist or CP validation breaks on maxed mons


def test_type_chart_is_complete():
    chart = refdata.load_type_chart()
    assert len(chart) == 18
    assert chart["water"]["fire"] > 1.0   # water strong vs fire
    assert chart["fire"]["water"] < 1.0   # fire weak vs water


def test_species_frame_builds():
    df = refdata.species_frame()
    assert df.height > 1000
    assert {"species_id", "base_atk", "types"}.issubset(df.columns)


def test_pvp_rankings_sorted_and_shaped():
    great = refdata.load_pvp_rankings("great")
    assert len(great) > 500
    scores = [e.get("score", 0) for e in great]
    assert scores == sorted(scores, reverse=True)
    top = great[0]
    assert {"speciesId", "speciesName", "score", "moveset"}.issubset(top)


def test_top_pvp_respects_n_and_leagues():
    for league in ("great", "ultra", "master"):
        assert len(refdata.top_pvp(league, 10)) == 10


def test_unknown_league_raises():
    import pytest

    with pytest.raises(KeyError):
        refdata.load_pvp_rankings("safari")
