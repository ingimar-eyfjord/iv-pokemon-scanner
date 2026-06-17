"""PvP scoring: stat product, per-IV rank within a league, and species meta score.

In PvP a Pokémon is leveled up to the highest level that keeps it under the league's CP
cap. Its "stat product" (Atk × Def × floor(HP)) at that level measures bulk×damage, and
ranking every IV combo by stat product gives the familiar PvP IV rank (#1 = best spread
for that league). We pair that with the species' overall meta score from PvPoke.
"""

from __future__ import annotations

import functools
import math

from .. import cp as cpmod
from ..refdata import LEAGUES, get_species, load_cpms, load_pvp_rankings

LEVEL_CAP = 50.0  # standard PvP build cap (level 50)


@functools.lru_cache(maxsize=1)
def _levels() -> list[float]:
    return sorted(lvl for lvl in load_cpms() if lvl <= LEVEL_CAP)


def _stat_product(base: tuple[int, int, int], ivs: tuple[int, int, int], cpm: float) -> float:
    atk = (base[0] + ivs[0]) * cpm
    dfn = (base[1] + ivs[1]) * cpm
    sta = math.floor((base[2] + ivs[2]) * cpm)
    return atk * dfn * sta


def best_under_cap(species_id: str, ivs: tuple[int, int, int], cap: int) -> dict:
    """Highest level keeping CP <= cap, with its CP and stat product."""
    s = get_species(species_id)
    base = (s["base_atk"], s["base_def"], s["base_hp"])
    cpms = load_cpms()
    for lvl in reversed(_levels()):
        cpm = cpms[lvl]
        c = cpmod.combat_power(*base, *ivs, cpm=cpm)
        if c <= cap:
            return {"level": lvl, "cp": c, "stat_product": _stat_product(base, ivs, cpm)}
    # Even level 1 exceeds the cap (only possible for tiny caps); fall back to lowest level.
    lvl = _levels()[0]
    cpm = cpms[lvl]
    return {"level": lvl, "cp": cpmod.combat_power(*base, *ivs, cpm=cpm),
            "stat_product": _stat_product(base, ivs, cpm)}


@functools.lru_cache(maxsize=64)
def _ranked_ivs(species_id: str, cap: int) -> list[tuple[tuple[int, int, int], float]]:
    """All 4096 IV combos for the species, sorted by stat product (desc) under the cap."""
    combos = [
        ((a, d, h), best_under_cap(species_id, (a, d, h), cap)["stat_product"])
        for a in range(16)
        for d in range(16)
        for h in range(16)
    ]
    combos.sort(key=lambda x: -x[1])
    return combos


def iv_rank(species_id: str, ivs: tuple[int, int, int], league: str) -> dict:
    """Where this IV combo ranks among all 4096 for the league (1 = best spread)."""
    cap = LEAGUES[league.lower()]
    ranked = _ranked_ivs(species_id, cap)
    best_sp = ranked[0][1]
    for i, (combo, sp) in enumerate(ranked, start=1):
        if combo == ivs:
            build = best_under_cap(species_id, ivs, cap)
            return {
                "rank": i,
                "of": len(ranked),
                "pct_of_best": round(sp / best_sp * 100, 1),
                "level": build["level"],
                "cp": build["cp"],
            }
    raise ValueError(f"IVs {ivs} out of range")


@functools.lru_cache(maxsize=8)
def _ranking_index(league: str) -> dict[str, tuple[int, float, int]]:
    """speciesId -> (rank, score, total) from PvPoke's overall rankings for the league."""
    rankings = load_pvp_rankings(league)
    return {e["speciesId"]: (i, e.get("score", 0.0), len(rankings)) for i, e in enumerate(rankings, 1)}


def species_meta(species_id: str, league: str) -> dict | None:
    entry = _ranking_index(league).get(species_id)
    if entry is None:
        return None
    rank, score, total = entry
    return {"rank": rank, "score": score, "of": total}


def score_keeper(species_id: str, ivs: tuple[int, int, int]) -> dict:
    """Per-league PvP verdict: the keeper's IV rank plus the species meta score."""
    out = {}
    for league in LEAGUES:
        out[league] = {"iv": iv_rank(species_id, ivs, league), "meta": species_meta(species_id, league)}
    return out
