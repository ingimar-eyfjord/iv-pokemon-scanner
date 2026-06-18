"""The personal 'keepers' collection: turn screenshot-read fields into validated records.

A raw read (species name, CP, HP, appraisal-bar IVs, flags) becomes a Keeper with the
exact level + IVs solved and cross-checked against CP/HP. The Keeper is then persisted by
db.py (SQLite), keyed by its catch fingerprint.
"""

from __future__ import annotations

import functools
from dataclasses import asdict, dataclass, field

from . import ivsolver
from .refdata import get_species, load_species


@dataclass
class Keeper:
    species_id: str
    name: str
    types: list[str]
    family_id: str | None
    cp: int
    hp: int
    level: float
    iv_atk: int
    iv_def: int
    iv_hp: int
    iv_pct: int
    shadow: bool = False
    lucky: bool = False
    shiny: bool = False
    dynamax: bool = False
    gigantamax: bool = False
    gender: str | None = None
    fast_move: str | None = None
    charged_moves: list[str] = field(default_factory=list)
    max_moves: list[dict] = field(default_factory=list)
    caught_date: str | None = None
    caught_location: str | None = None
    tags: list[str] = field(default_factory=list)
    source_images: list[str] = field(default_factory=list)
    iv_alternatives: int = 0  # how many other (level, IV) combos also fit CP+HP

    def to_dict(self) -> dict:
        return asdict(self)


@functools.lru_cache(maxsize=1)
def _name_index() -> dict[str, str]:
    """Lowercased gamemaster speciesName -> speciesId (e.g. 'altaria (shadow)' -> 'altaria_shadow')."""
    return {s["name"].lower(): sid for sid, s in load_species().items()}


def normalize_species_id(name: str, *, shadow: bool = False) -> str:
    idx = _name_index()
    candidates = []
    if shadow:
        candidates.append(f"{name.lower()} (shadow)")
    candidates.append(name.lower())
    for key in candidates:
        if key in idx:
            return idx[key]
    raise KeyError(f"Could not map species name {name!r} (shadow={shadow}) to a gamemaster id")


def resolve_keeper(raw: dict) -> Keeper:
    """Build a validated Keeper from screenshot-read fields.

    Required: name, cp, hp. Recommended: approx_ivs=(atk, def, hp) from the appraisal bars.
    Optional: shadow, lucky, gender, fast_move, charged_moves, caught_date, caught_location,
    tags, source_images.
    """
    shadow = bool(raw.get("shadow", False))
    species_id = normalize_species_id(raw["name"], shadow=shadow)
    species = get_species(species_id)

    candidates = ivsolver.iv_candidates(species_id, int(raw["cp"]), int(raw["hp"]))
    sol = ivsolver.pick(candidates, raw.get("approx_ivs"))

    return Keeper(
        species_id=species_id,
        name=species["name"],
        types=species["types"],
        family_id=species.get("family_id"),
        cp=int(raw["cp"]),
        hp=int(raw["hp"]),
        level=sol.level,
        iv_atk=sol.iv_atk,
        iv_def=sol.iv_def,
        iv_hp=sol.iv_hp,
        iv_pct=sol.iv_pct,
        shadow=shadow,
        lucky=bool(raw.get("lucky", False)),
        shiny=bool(raw.get("shiny", False)),
        dynamax=bool(raw.get("dynamax", False)),
        gigantamax=bool(raw.get("gigantamax", False)),
        gender=raw.get("gender"),
        fast_move=raw.get("fast_move"),
        charged_moves=list(raw.get("charged_moves", [])),
        max_moves=list(raw.get("max_moves", [])),
        caught_date=raw.get("caught_date"),
        caught_location=raw.get("caught_location"),
        tags=list(raw.get("tags", [])),
        source_images=list(raw.get("source_images", [])),
        iv_alternatives=max(0, len(candidates) - 1),
    )


def fingerprint(keeper: "Keeper") -> str:
    """Stable identity that survives power-ups and evolutions.

    Caught date, evolution family, and IVs are all fixed at catch and all readable from the
    screenshots (caught sentence, species, appraisal bars), so this tuple tracks one Pokémon
    over time and is identical whether entered by hand or by the batch OCR. Gender/shiny are
    deliberately excluded — they aren't OCR-readable, so including them would split a batch
    record from its manual twin. CP/level/species change and are excluded too. (Same-day,
    same-family, identical-IV catches collide; those are rare and get flagged for review.)
    """
    parts = [
        keeper.caught_date or "?",
        keeper.family_id or keeper.species_id,
        f"{keeper.iv_atk}-{keeper.iv_def}-{keeper.iv_hp}",
    ]
    return "|".join(parts)
