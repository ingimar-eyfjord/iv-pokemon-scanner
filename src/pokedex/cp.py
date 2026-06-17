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


def hp_for(species_id: str, iv_hp: int, *, level: float | None = None, cpm: float | None = None) -> int:
    """In-game HP (stamina) for a species at the given HP IV and level."""
    if cpm is None:
        if level is None:
            raise ValueError("Provide either level or cpm")
        cpm = cpm_for_level(level)
    base_hp = get_species(species_id)["base_hp"]
    return max(10, math.floor(cpm * (base_hp + iv_hp)))


def candidate_levels(
    species_id: str,
    iv_atk: int,
    iv_def: int,
    iv_hp: int,
    cp: int,
    hp: int | None = None,
) -> list[float]:
    """All levels whose computed CP equals `cp` (optionally also matching `hp`).

    With exact IVs known (from the appraisal screen) CP is strictly increasing in level,
    so this is normally a single level; `hp` disambiguates the rare low-level collisions.
    """
    s = get_species(species_id)
    matches: list[float] = []
    for level, cpm in sorted(load_cpms().items()):
        if combat_power(s["base_atk"], s["base_def"], s["base_hp"], iv_atk, iv_def, iv_hp, cpm=cpm) != cp:
            continue
        if hp is not None and max(10, math.floor(cpm * (s["base_hp"] + iv_hp))) != hp:
            continue
        matches.append(level)
    return matches


def infer_level(
    species_id: str,
    iv_atk: int,
    iv_def: int,
    iv_hp: int,
    cp: int,
    hp: int | None = None,
) -> float:
    """Solve for the unique level given species + IVs + CP (+ optional HP).

    Raises ValueError if no level matches (a likely IV/CP misread) or if it stays
    ambiguous even with HP.
    """
    matches = candidate_levels(species_id, iv_atk, iv_def, iv_hp, cp, hp)
    if len(matches) == 1:
        return matches[0]
    if not matches:
        raise ValueError(
            f"No level produces CP {cp} for {species_id} at IVs {iv_atk}/{iv_def}/{iv_hp}; "
            "check the CP/IV reading."
        )
    raise ValueError(f"Ambiguous level for {species_id} (candidates {matches}); provide HP to disambiguate.")
