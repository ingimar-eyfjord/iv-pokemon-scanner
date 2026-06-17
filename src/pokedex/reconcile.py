"""Reconcile roster scans over time, noise-tolerantly.

The roster read is ~8% noisy, so we trust robust signals — a wholly-new species, family
count changes, count-mirrored evolutions — over fragile per-(species, CP) precision. The one
mutation we auto-apply is advancing a tracked keeper's level when the roster shows its species
at a higher CP that is *exactly* consistent with that keeper's known IVs (a misread CP fails
infer_level, so noise can't trigger a false advance).
"""

from __future__ import annotations

from collections import Counter, defaultdict

from . import cp as cpmod
from . import db
from .collection import Keeper
from .refdata import get_species


def _family(species_id: str) -> str:
    return get_species(species_id).get("family_id") or species_id


def reconcile(prev: list[dict], new: list[dict]) -> dict:
    """Diff two roster scans into robust transitions (species/family level)."""
    prev_sp = Counter(c["species_id"] for c in prev)
    new_sp = Counter(c["species_id"] for c in new)

    new_species = sorted((s, n) for s, n in new_sp.items() if s not in prev_sp)
    gone_species = sorted((s, n) for s, n in prev_sp.items() if s not in new_sp)

    fams: dict[str, dict[str, Counter]] = defaultdict(lambda: {"prev": Counter(), "new": Counter()})
    for s in set(prev_sp) | set(new_sp):
        fam = _family(s)
        fams[fam]["prev"][s] = prev_sp.get(s, 0)
        fams[fam]["new"][s] = new_sp.get(s, 0)

    evolutions = []
    family_deltas = []
    for fam, d in fams.items():
        pt, nt = sum(d["prev"].values()), sum(d["new"].values())
        decs = [(s, d["prev"][s] - d["new"][s]) for s in d["prev"] if d["prev"][s] > d["new"][s]]
        incs = [[s, d["new"][s] - d["prev"][s]] for s in d["new"] if d["new"][s] > d["prev"][s]]
        if pt == nt and decs and incs:  # family conserved -> in-family evolution
            for src, drop in decs:
                for inc in incs:
                    if drop <= 0:
                        break
                    if inc[1] > 0:
                        moved = min(drop, inc[1])
                        evolutions.append((src, inc[0], moved))
                        drop -= moved
                        inc[1] -= moved
        elif pt != nt:
            family_deltas.append((fam, pt, nt))

    return {
        "new_species": new_species,
        "gone_species": gone_species,
        "evolutions": evolutions,
        "family_deltas": family_deltas,
    }


def keeper_sync(new_cells: list[dict], conn=None) -> list[dict]:
    """Auto-advance a tracked keeper's level when the roster shows it powered up.

    Only fires when exactly one keeper of the species exists, exactly one higher CP is seen,
    and that CP is consistent with the keeper's known IVs. Returns the applied updates.
    """
    own = conn is None
    conn = conn or db.connect()
    try:
        keepers = db.current_collection(conn)
        cps_by_species: dict[str, list[int]] = defaultdict(list)
        for c in new_cells:
            cps_by_species[c["species_id"]].append(c["cp"])
        keepers_by_species: dict[str, list[dict]] = defaultdict(list)
        for k in keepers:
            keepers_by_species[k["species_id"]].append(k)

        updates = []
        for species_id, ks in keepers_by_species.items():
            if len(ks) != 1:
                continue  # ambiguous which individual -> leave for review
            k = ks[0]
            higher = sorted({cp for cp in cps_by_species.get(species_id, []) if cp > k["cp"]})
            if len(higher) != 1:
                continue
            new_cp = higher[0]
            try:
                level = cpmod.infer_level(species_id, k["iv_atk"], k["iv_def"], k["iv_hp"], new_cp)
            except ValueError:
                continue  # CP not consistent with these IVs -> almost certainly an OCR misread
            new_hp = cpmod.hp_for(species_id, k["iv_hp"], level=level)
            advanced = Keeper(
                species_id=species_id, name=k["name"], types=k["types"], family_id=k["family_id"],
                cp=new_cp, hp=new_hp, level=level, iv_atk=k["iv_atk"], iv_def=k["iv_def"],
                iv_hp=k["iv_hp"], iv_pct=k["iv_pct"], shadow=k["shadow"], lucky=k["lucky"],
                shiny=k["shiny"], gender=k["gender"], fast_move=k["fast_move"],
                charged_moves=k["charged_moves"], caught_date=k["caught_date"],
                caught_location=k["caught_location"], tags=k["tags"], source_images=["roster-sync"],
            )
            result = db.record_keeper(advanced, conn)
            if result["status"] == "updated":
                updates.append({"name": k["name"], "from_cp": k["cp"], "to_cp": new_cp, "level": level})
        return updates
    finally:
        if own:
            conn.close()
