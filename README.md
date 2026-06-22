# IV Pokémon Scanner

> **Status: work in progress.** A for-fun side project, built together with [Claude](https://claude.ai/code).
> Public so other trainers can poke around, but expect rough edges while it grows.

## The story

I play a lot of Pokémon GO, and like every trainer I eventually woke up with hundreds of
monsters and absolutely no idea which ones were any good. The game shows you a stat bar here, a
combat power number there, but never the big picture. Which of my Pokémon are secretly amazing
for PvP? Which ones deserve precious Stardust? And which ones can I happily send to the Professor
without a tinge of regret?

I wanted a real overview of my collection, so I decided to build one. That itch turned into this
project: point it at an export of my collection, let it work out the hidden stats behind every
Pokémon, rank them for PvP, raids, and gyms, and then tell me plainly what to keep, power up, or
transfer. The result gets rendered as a tidy dashboard I can actually browse on a rainy evening.

It is also an experiment in pair programming with an AI. Almost all of this repo was written
hand in hand with Claude Code, and it has been a genuinely fun way to learn computer vision,
constraint solving, and data wrangling while doing something I actually care about.

## What it does

- **Reads your collection**, either from a [Poke Genie](https://pokegenie.net/) CSV export or by
  scanning screenshots and screen recordings straight from the game (OCR plus a scroll-tracking
  video census that walks your grid frame by frame).
- **Solves the hidden IVs.** Pokémon GO hides each monster's individual values, so the scanner
  back-solves them from combat power, HP, and level using the real game formulas.
- **Ranks everything per league.** Great, Ultra, and Master league, plus raid and gym potential,
  using reference data from PvPoke.
- **Tells you what to do**, sorting your roster into keep, power up, and transfer piles so the
  decisions stop being guesswork.
- **Renders a dashboard**, a static site you can open in any browser.

## How it works

```
Your collection (Poke Genie CSV, screenshots, or video)  ─┐
                                                          ├─►  Python pipeline  ─►  static HTML dashboard
PvPoke gamemaster.json (reference data)                   ┘
```

- **Reference data** comes from [PvPoke](https://github.com/pvpoke/pvpoke)'s `gamemaster.json`
  (MIT licensed): base stats, moves, type chart, CP multipliers, evolutions, plus its precomputed
  PvP rankings. Downloaded and cached under `data/reference/`.
- **Your collection** stays local and git-ignored (`data/raw/`, extracted video frames, and the
  generated site never leave your machine).
- The pipeline joins the two, computes PvP, raid, and gym metrics, and renders a static site to
  `output/`.

## Setup

```bash
uv sync                       # create venv + install deps
uv run pokedex refdata        # download + cache reference data, print a sample species
uv run pytest                 # run tests
```

## Roadmap

This is early and evolving. The reference-data loader, IV solver, collection import, and the
OCR / video scanning are in place; the analytics and dashboard are still being shaped. Things
will move around. Feedback and curiosity are welcome.

## Attribution

Game data derived from PvPoke (https://github.com/pvpoke/pvpoke), MIT License.
This is an unofficial fan project. Pokémon and Pokémon GO are trademarks of their respective owners.
