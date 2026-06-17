# Pokedex — Personal Pokémon GO Analytics

A for-fun data project: take my Pokémon GO collection and produce "top charts" — best Pokémon,
best movesets, and the best picks for PvP, raids, and gyms — plus which ones to power up vs. transfer.

## How it works

```
Poke Genie CSV (my collection)  ─┐
                                 ├─►  Python pipeline  ─►  static HTML dashboard
PvPoke gamemaster.json (ref data)┘
```

- **Reference data** comes from [PvPoke](https://github.com/pvpoke/pvpoke)'s `gamemaster.json`
  (MIT licensed): base stats, moves, type chart, CP multipliers, evolutions — plus its precomputed
  PvP rankings. Downloaded and cached under `data/reference/`.
- **My collection** is imported from a [Poke Genie](https://pokegenie.net/) CSV export
  (`data/raw/`, git-ignored — personal).
- The pipeline joins the two, computes PvP / raid / gym metrics, and renders a static site to `output/`.

## Setup

```bash
uv sync                       # create venv + install deps
uv run pokedex refdata        # download + cache reference data, print a sample species
uv run pytest                 # run tests
```

## Status

Phase 0 — scaffold + reference-data loader. See the build plan for later phases (collection import,
PvP/raid/gym analytics, dashboard).

## Attribution

Game data derived from PvPoke (https://github.com/pvpoke/pvpoke), MIT License.
This is an unofficial fan project; Pokémon and Pokémon GO are trademarks of their respective owners.
