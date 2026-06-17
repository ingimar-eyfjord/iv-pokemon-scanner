"""Reference (game) data: download from PvPoke + pogoapi, cache locally, expose clean tables.

Sources (all open/MIT or public):
  - PvPoke gamemaster.json  -> species base stats, types, movesets, evolutions; move stats
  - PvPoke Pokemon.js       -> the authoritative CP-multiplier array (levels 1..55, incl. XL)
  - pogoapi type_effectiveness.json -> full 18x18 type chart

Cached files live in data/reference/ (git-ignored, re-downloadable).
"""

from __future__ import annotations

import functools
import json
import re
from pathlib import Path

import httpx
import polars as pl

REF_DIR = Path(__file__).resolve().parents[2] / "data" / "reference"

GAMEMASTER_URL = "https://raw.githubusercontent.com/pvpoke/pvpoke/master/src/data/gamemaster.json"
POKEMON_JS_URL = "https://raw.githubusercontent.com/pvpoke/pvpoke/master/src/js/pokemon/Pokemon.js"
TYPE_CHART_URL = "https://pogoapi.net/api/v1/type_effectiveness.json"
RANKINGS_URL = "https://raw.githubusercontent.com/pvpoke/pvpoke/master/src/data/rankings/all/overall/rankings-{cap}.json"

GAMEMASTER_PATH = REF_DIR / "gamemaster.json"
CPM_PATH = REF_DIR / "cpm.json"
TYPE_CHART_PATH = REF_DIR / "type_effectiveness.json"
RANKINGS_DIR = REF_DIR / "rankings"

# PvP leagues -> CP cap used in PvPoke's ranking filenames.
LEAGUES = {"great": 1500, "ultra": 2500, "master": 10000}


def _rankings_path(cap: int) -> Path:
    return RANKINGS_DIR / f"rankings-{cap}.json"

_CPM_RE = re.compile(r"var\s+cpms\s*=\s*\[([^\]]+)\]\s*;")


def _get(url: str) -> httpx.Response:
    resp = httpx.get(url, timeout=30.0, follow_redirects=True)
    resp.raise_for_status()
    return resp


def _extract_cpms(js_text: str) -> list[dict]:
    """Pull the `var cpms = [...]` float array out of PvPoke's Pokemon.js.

    PvPoke indexes it as level = 1 + index*0.5, so we attach the level here.
    """
    match = _CPM_RE.search(js_text)
    if not match:
        raise ValueError("Could not find the `var cpms = [...]` array in Pokemon.js")
    values = [float(x) for x in match.group(1).split(",") if x.strip()]
    return [{"level": 1.0 + i * 0.5, "cpm": v} for i, v in enumerate(values)]


def download_reference(force: bool = False) -> None:
    """Download and cache all reference files. Skips files already present unless force."""
    REF_DIR.mkdir(parents=True, exist_ok=True)

    if force or not GAMEMASTER_PATH.exists():
        GAMEMASTER_PATH.write_bytes(_get(GAMEMASTER_URL).content)

    if force or not TYPE_CHART_PATH.exists():
        TYPE_CHART_PATH.write_bytes(_get(TYPE_CHART_URL).content)

    if force or not CPM_PATH.exists():
        cpms = _extract_cpms(_get(POKEMON_JS_URL).text)
        CPM_PATH.write_text(json.dumps(cpms, indent=1))

    RANKINGS_DIR.mkdir(parents=True, exist_ok=True)
    for cap in LEAGUES.values():
        path = _rankings_path(cap)
        if force or not path.exists():
            path.write_bytes(_get(RANKINGS_URL.format(cap=cap)).content)


def _reference_complete() -> bool:
    return (
        GAMEMASTER_PATH.exists()
        and TYPE_CHART_PATH.exists()
        and CPM_PATH.exists()
        and all(_rankings_path(cap).exists() for cap in LEAGUES.values())
    )


def ensure_reference() -> None:
    """Download anything missing so the loaders below have data to read."""
    if not _reference_complete():
        download_reference()


# --- raw loaders (cached) -------------------------------------------------

@functools.lru_cache(maxsize=1)
def _raw_gamemaster() -> dict:
    ensure_reference()
    return json.loads(GAMEMASTER_PATH.read_text())


@functools.lru_cache(maxsize=1)
def load_moves() -> dict[str, dict]:
    """All moves keyed by moveId (e.g. 'HYDRO_PUMP')."""
    return {m["moveId"]: m for m in _raw_gamemaster()["moves"]}


@functools.lru_cache(maxsize=1)
def load_cpms() -> dict[float, float]:
    """Map of level (1.0, 1.5, ... 55.x) -> CP multiplier."""
    ensure_reference()
    return {row["level"]: row["cpm"] for row in json.loads(CPM_PATH.read_text())}


@functools.lru_cache(maxsize=1)
def load_type_chart() -> dict[str, dict[str, float]]:
    """Attacker-type -> defender-type -> multiplier (lowercased type names)."""
    ensure_reference()
    raw = json.loads(TYPE_CHART_PATH.read_text())
    return {atk.lower(): {d.lower(): mult for d, mult in row.items()} for atk, row in raw.items()}


def _league_cap(league: str) -> int:
    key = league.lower()
    if key not in LEAGUES:
        raise KeyError(f"Unknown league {league!r}; expected one of {sorted(LEAGUES)}")
    return LEAGUES[key]


@functools.lru_cache(maxsize=len(LEAGUES))
def load_pvp_rankings(league: str) -> list[dict]:
    """PvPoke 'overall' rankings for a league ('great' | 'ultra' | 'master').

    Entries are sorted by descending score; each has speciesId/speciesName, score,
    the recommended `moveset`, ideal `stats`, and matchups/counters.
    """
    ensure_reference()
    cap = _league_cap(league)
    ranked = json.loads(_rankings_path(cap).read_text())
    return sorted(ranked, key=lambda e: e.get("score", 0), reverse=True)


def top_pvp(league: str, n: int = 15) -> list[dict]:
    return load_pvp_rankings(league)[:n]


# --- normalized species table --------------------------------------------

def _normalize_species(p: dict) -> dict:
    stats = p.get("baseStats", {})
    types = [t for t in p.get("types", []) if t and t != "none"]
    return {
        "species_id": p["speciesId"],
        "name": p["speciesName"],
        "dex": p.get("dex"),
        "base_atk": stats.get("atk"),
        "base_def": stats.get("def"),
        "base_hp": stats.get("hp"),
        "types": types,
        "fast_moves": p.get("fastMoves", []),
        "charged_moves": p.get("chargedMoves", []),
        "tags": p.get("tags", []),
        "released": bool(p.get("released", False)),
        "family_id": (p.get("family") or {}).get("id"),
    }


@functools.lru_cache(maxsize=1)
def load_species() -> dict[str, dict]:
    """All species keyed by speciesId (e.g. 'azumarill', 'charizard_mega_y')."""
    return {p["speciesId"]: _normalize_species(p) for p in _raw_gamemaster()["pokemon"]}


def get_species(species_id: str) -> dict:
    species = load_species()
    if species_id not in species:
        raise KeyError(f"Unknown species_id: {species_id!r}")
    return species[species_id]


# --- polars "tables" for analysis/exploration ----------------------------

def species_frame() -> pl.DataFrame:
    return pl.DataFrame(list(load_species().values()), infer_schema_length=None)


def moves_frame() -> pl.DataFrame:
    return pl.DataFrame(list(load_moves().values()), infer_schema_length=None)


def cpm_frame() -> pl.DataFrame:
    return pl.DataFrame(
        [{"level": lvl, "cpm": cpm} for lvl, cpm in load_cpms().items()]
    )
