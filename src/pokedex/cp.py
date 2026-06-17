"""CP, level, and CP-multiplier math.

In-game CP for a Pokémon is:

    CP = floor( Atk * sqrt(Def) * sqrt(Sta) * CPM(level)^2 / 10 ),  min 10

where Atk = base_atk + iv_atk (and likewise Def, Sta). Shadow Pokémon use the same
CP formula as their non-shadow counterparts (the shadow multipliers are combat-only).
"""

from __future__ import annotations

import math

from .refdata import get_species, load_cpms


def cpm_for_level(level: float) -> float:
    cpms = load_cpms()
    key = float(level)
    if key not in cpms:
        raise KeyError(f"No CP multiplier for level {level!r}")
    return cpms[key]


def combat_power(
    base_atk: int,
    base_def: int,
    base_hp: int,
    iv_atk: int,
    iv_def: int,
    iv_hp: int,
    *,
    level: float | None = None,
    cpm: float | None = None,
) -> int:
    if cpm is None:
        if level is None:
            raise ValueError("Provide either level or cpm")
        cpm = cpm_for_level(level)
    atk = base_atk + iv_atk
    dfn = base_def + iv_def
    sta = base_hp + iv_hp
    raw = atk * math.sqrt(dfn) * math.sqrt(sta) * cpm * cpm / 10.0
    return max(10, math.floor(raw))


def cp_for_species(
    species_id: str,
    iv_atk: int,
    iv_def: int,
    iv_hp: int,
    *,
    level: float | None = None,
    cpm: float | None = None,
) -> int:
    s = get_species(species_id)
    return combat_power(
        s["base_atk"], s["base_def"], s["base_hp"], iv_atk, iv_def, iv_hp, level=level, cpm=cpm
    )
