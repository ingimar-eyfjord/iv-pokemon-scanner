"""Opinionated evaluation: grades, priority triage, and cross-keeper flags."""

from pokedex.analytics import evaluate


def test_evaluate_one_shape_and_priority():
    ev = evaluate.evaluate_one("azumarill", (0, 15, 15))  # rank-1 Great spread, meta species
    assert set(ev["leagues"]) == {"great", "ultra", "master"}
    assert ev["best_league"] in ev["leagues"]
    assert 0 <= ev["priority"] <= 100
    assert ev["leagues"]["great"]["grade"] in ("A", "B", "C", "D", "F", "—")
    assert ev["raids"] is None  # pending


def test_meta_hundo_scores_high_priority():
    strong = evaluate.evaluate_one("dialga", (15, 15, 15))["priority"]
    weak = evaluate.evaluate_one("rattata", (0, 0, 0))["priority"]
    assert strong > weak


def test_collection_adds_duplicate_transfer_flag():
    keepers = [
        {"species_id": "machamp", "name": "Machamp", "level": 30.0,
         "iv_atk": 15, "iv_def": 15, "iv_hp": 15},
        {"species_id": "machamp", "name": "Machamp", "level": 20.0,
         "iv_atk": 2, "iv_def": 3, "iv_hp": 4},
    ]
    out = evaluate.evaluate_collection(keepers)
    flags = [f for rec in out for f in rec["eval"]["flags"]]
    assert any("transfer" in f.lower() for f in flags)
