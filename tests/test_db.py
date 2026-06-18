"""SQLite store: fingerprint identity, history, and the upsert rules."""

import pytest

from pokedex import db
from pokedex.collection import Keeper


def _keeper(**over) -> Keeper:
    base = dict(
        species_id="machop", name="Machop", types=["fighting"], family_id="FAMILY_MACHOP",
        cp=900, hp=80, level=20.0, iv_atk=15, iv_def=15, iv_hp=15, iv_pct=100,
        gender="male", caught_date="2026-06-01", caught_location="Lyngby",
    )
    base.update(over)
    return Keeper(**base)


@pytest.fixture
def conn(tmp_path):
    c = db.connect(tmp_path / "t.db")
    yield c
    c.close()


def test_new_then_unchanged(conn):
    assert db.record_keeper(_keeper(), conn)["status"] == "new"
    assert db.record_keeper(_keeper(), conn)["status"] == "unchanged"
    assert len(db.current_collection(conn)) == 1


def test_power_up_updates_and_keeps_history(conn):
    db.record_keeper(_keeper(cp=900), conn)
    res = db.record_keeper(_keeper(cp=1400), conn)  # powered up
    assert res["status"] == "updated"
    cur = db.current_collection(conn)
    assert len(cur) == 1 and cur[0]["cp"] == 1400  # current = latest
    assert len(db.history(res["pokemon_id"], conn)) == 2  # full timeline


def test_evolution_same_fingerprint(conn):
    db.record_keeper(_keeper(species_id="machop", cp=900), conn)
    res = db.record_keeper(_keeper(species_id="machamp", name="Machamp", cp=1800), conn)
    assert res["status"] == "updated"
    cur = db.current_collection(conn)
    assert len(cur) == 1 and cur[0]["species_id"] == "machamp"  # evolved, same record


def test_cp_drop_flags_likely_duplicate(conn):
    db.record_keeper(_keeper(cp=1400), conn)
    res = db.record_keeper(_keeper(cp=900), conn)  # lower CP, same species => can't be a power-up
    assert res["status"] == "flagged" and res["flags"]
    assert len(db.current_collection(conn)) == 1  # not merged


def test_distinct_individuals_are_separate(conn):
    db.record_keeper(_keeper(caught_date="2026-06-01"), conn)
    db.record_keeper(_keeper(caught_date="2026-06-02"), conn)  # different catch day
    assert len(db.current_collection(conn)) == 2


def test_dynamax_and_max_moves_roundtrip(conn):
    mm = [{"name": "Max Knuckle", "level": 2}, {"name": "Max Guard", "level": 1},
          {"name": "Max Spirit", "level": 0}]
    db.record_keeper(_keeper(dynamax=True, max_moves=mm), conn)
    cur = db.current_collection(conn)
    assert cur[0]["dynamax"] is True and cur[0]["gigantamax"] is False
    assert cur[0]["max_moves"] == mm
