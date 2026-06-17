"""The personal 'keepers' collection: turn screenshot-read fields into validated records.

A raw read (species name, CP, HP, appraisal-bar IVs, flags) becomes a Keeper with the
exact level + IVs solved and cross-checked against CP/HP. Records persist to
data/processed/collection.json.
"""

from __future__ import annotations

import functools
import json
from dataclasses import asdict, dataclass, field
from pathlib import Path

from . import ivsolver
from .refdata import get_species, load_species

COLLECTION_PATH = Path(__file__).resolve().parents[2] / "data" / "processed" / "collection.json"


@dataclass
class Keeper:
    species_id: str
    name: str
    types: list[str]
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
    gender: str | None = None
    fast_move: str | None = None
    charged_moves: list[str] = field(default_factory=list)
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
        gender=raw.get("gender"),
        fast_move=raw.get("fast_move"),
        charged_moves=list(raw.get("charged_moves", [])),
        caught_date=raw.get("caught_date"),
        caught_location=raw.get("caught_location"),
        tags=list(raw.get("tags", [])),
        source_images=list(raw.get("source_images", [])),
        iv_alternatives=max(0, len(candidates) - 1),
    )


def load_keepers() -> list[dict]:
    if not COLLECTION_PATH.exists():
        return []
    return json.loads(COLLECTION_PATH.read_text())


def save_keepers(keepers: list[dict]) -> None:
    COLLECTION_PATH.parent.mkdir(parents=True, exist_ok=True)
    COLLECTION_PATH.write_text(json.dumps(keepers, indent=2))


def _dedupe_key(k: dict) -> tuple:
    return (k["species_id"], k["cp"], k["hp"], k.get("caught_date"))


def add_keeper(keeper: Keeper) -> list[dict]:
    """Append a keeper (replacing any existing record with the same identity) and persist."""
    keepers = [k for k in load_keepers() if _dedupe_key(k) != _dedupe_key(keeper.to_dict())]
    keepers.append(keeper.to_dict())
    save_keepers(keepers)
    return keepers
