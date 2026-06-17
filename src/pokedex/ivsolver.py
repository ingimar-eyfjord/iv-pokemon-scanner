"""Solve a Pokémon's exact level and IVs from species + CP + HP.

A screenshot gives exact CP and HP but not the level, and the appraisal bars give
only an approximate IV read. CP and HP together are a strong joint constraint, so we
enumerate every (level, atk_iv, def_iv, hp_iv) that reproduces both exactly, then pick
the candidate closest to the appraisal-bar reading.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from . import cp as cpmod
from .refdata import get_species, load_cpms


@dataclass(frozen=True)
class IVSolution:
    level: float
    iv_atk: int
    iv_def: int
    iv_hp: int

    @property
    def iv_sum(self) -> int:
        return self.iv_atk + self.iv_def + self.iv_hp

    @property
    def iv_pct(self) -> int:
        return round(self.iv_sum / 45 * 100)


def iv_candidates(species_id: str, cp: int, hp: int) -> list[IVSolution]:
    """Every (level, IVs) combo reproducing both `cp` and `hp` exactly."""
    s = get_species(species_id)
    base_atk, base_def, base_hp = s["base_atk"], s["base_def"], s["base_hp"]
    out: list[IVSolution] = []
    for level, cpm in sorted(load_cpms().items()):
        # HP depends only on (level, hp_iv): pin the matching hp_ivs first as a cheap filter.
        hp_ivs = [ih for ih in range(16) if max(10, math.floor(cpm * (base_hp + ih))) == hp]
        if not hp_ivs:
            continue
        for ia in range(16):
            for idf in range(16):
                for ih in hp_ivs:
                    if cpmod.combat_power(base_atk, base_def, base_hp, ia, idf, ih, cpm=cpm) == cp:
                        out.append(IVSolution(level, ia, idf, ih))
    return out


def pick(
    candidates: list[IVSolution],
    approx_ivs: tuple[int, int, int] | None = None,
) -> IVSolution:
    """Choose the candidate nearest the appraisal-bar reading (L1 distance, then IV sum)."""
    if not candidates:
        raise ValueError("No IV candidates to pick from (check the CP/HP reading).")
    if approx_ivs is None:
        return candidates[0]
    a, d, h = approx_ivs

    def score(c: IVSolution) -> tuple[int, int]:
        l1 = abs(c.iv_atk - a) + abs(c.iv_def - d) + abs(c.iv_hp - h)
        return (l1, abs(c.iv_sum - (a + d + h)))

    return min(candidates, key=score)


def solve(species_id: str, cp: int, hp: int, approx_ivs: tuple[int, int, int] | None = None) -> IVSolution:
    return pick(iv_candidates(species_id, cp, hp), approx_ivs)
