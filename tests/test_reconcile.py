"""Roster reconciliation: family-level diff + self-validating keeper auto-advance."""

import pytest

from pokedex import cp, db, reconcile
from pokedex.collection import Keeper


def test_new_species_detected():
    prev = [{"species_id": "pidgey", "cp": 300}]
    new = [{"species_id": "pidgey", "cp": 300}, {"species_id": "gible", "cp": 900}]
    rep = reconcile.reconcile(prev, new)
    assert ("gible", 1) in rep["new_species"]


def test_evolution_detected_when_family_conserved():
    prev = [{"species_id": "machoke", "cp": 1500}, {"species_id": "machamp", "cp": 2000}]
    new = [{"species_id": "machamp", "cp": 1600}, {"species_id": "machamp", "cp": 2000}]
    rep = reconcile.reconcile(prev, new)
    assert any(src == "machoke" and dst == "machamp" for src, dst, _ in rep["evolutions"])
    assert rep["new_species"] == []  # machamp already existed -> not "new species"


def test_family_delta_on_net_change():
    prev = [{"species_id": "machamp", "cp": 2000}]
    new = [{"species_id": "machamp", "cp": 2000}, {"species_id": "machamp", "cp": 1000}]
    rep = reconcile.reconcile(prev, new)
    assert any(pt != nt for _fam, pt, nt in rep["family_deltas"])


def _machamp_keeper(level: float) -> Keeper:
    return Keeper(
        species_id="machamp", name="Machamp", types=["fighting"], family_id="FAMILY_MACHOP",
        cp=cp.cp_for_species("machamp", 15, 15, 15, level=level),
        hp=cp.hp_for("machamp", 15, level=level), level=level,
        iv_atk=15, iv_def=15, iv_hp=15, iv_pct=100, caught_date="2026-01-01",
    )


def test_keeper_sync_advances_on_consistent_higher_cp(tmp_path):
    conn = db.connect(tmp_path / "t.db")
    db.record_keeper(_machamp_keeper(25.0), conn)
    higher = cp.cp_for_species("machamp", 15, 15, 15, level=30)
    updates = reconcile.keeper_sync([{"species_id": "machamp", "cp": higher}], conn)
    assert len(updates) == 1 and updates[0]["to_cp"] == higher
    cur = db.current_collection(conn)[0]
    assert cur["level"] == 30.0 and cur["cp"] == higher
    conn.close()


def test_keeper_sync_ignores_misread_cp(tmp_path):
    conn = db.connect(tmp_path / "t.db")
    base = cp.cp_for_species("machamp", 15, 15, 15, level=25)
    db.record_keeper(_machamp_keeper(25.0), conn)
    # base+1 isn't a valid CP for these IVs at any level -> treated as noise, no advance
    updates = reconcile.keeper_sync([{"species_id": "machamp", "cp": base + 1}], conn)
    assert updates == []
    conn.close()
