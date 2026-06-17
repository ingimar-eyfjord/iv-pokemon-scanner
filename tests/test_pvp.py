"""PvP scoring: stat-product IV ranking and species meta."""

from pokedex.analytics import pvp


def test_great_league_rank1_is_low_attack_bulk():
    # The canonical Great League optimum is minimal attack, maxed bulk.
    ranked = pvp._ranked_ivs("azumarill", 1500)
    assert ranked[0][0] == (0, 15, 15)


def test_hundo_is_poor_in_capped_league():
    # Hundos waste the CP cap; they rank far from #1 in Great League.
    assert pvp.iv_rank("azumarill", (15, 15, 15), "great")["rank"] > 1000


def test_hundo_is_best_in_master():
    # No CP cap -> stat product is monotonic in IVs -> hundo is #1.
    assert pvp.iv_rank("metagross", (15, 15, 15), "master")["rank"] == 1


def test_build_stays_under_cap():
    r = pvp.iv_rank("azumarill", (0, 15, 15), "great")
    assert r["cp"] <= 1500
    assert r["pct_of_best"] == 100.0  # the #1 spread


def test_species_meta_matches_pvpoke():
    m = pvp.species_meta("azumarill", "great")
    assert m is not None and m["rank"] <= 30 and m["score"] > 85


def test_score_keeper_covers_three_leagues():
    scored = pvp.score_keeper("azumarill", (0, 15, 15))
    assert set(scored) == {"great", "ultra", "master"}
    assert scored["great"]["iv"]["rank"] == 1
