# Project Naming — Working Doc

**Status:** brainstorming (no decision yet). Feeds the open-source/GitHub prep (OSS-polish plan).

**Purpose:** pick the GitHub repo / project name for this Pokémon-GO collection-analytics tool
before open-sourcing it.

## Criteria

- **Fun + technically clever** — ideally a pun where a Pokémon term *is also* a CS/dev term.
- **Accurate to the codebase** is a bonus — the name nodding to what the code actually does
  (OCR ingest, IV constraint-solving, per-league ranking, scroll-tracking video census,
  keep/power-up/transfer triage) beats a generic vibe.
- **Avoid "Pokémon"/"Pokédex" in a public repo name** — generic (thousands of repos) and a mild
  trademark-proximity thing. Fan slang like "pogo"/"dex" is widely used and low-risk but less unique.
- **Checkable** — should be free (or close) on GitHub; nice if the matching org/handle is too.

## Shortlist (fun + technical)

| Name | The double meaning | Why it fits the code | Notes |
|---|---|---|---|
| **`iv-league`** ⭐ | IV (individual values) + PvP **league** + "Ivy League" | Literally the core: solves hidden IVs from CP+HP, then ranks each mon per great/ultra/master league | Most on-domain; triple meaning; short |
| **`caught-exception`** ⭐ | *catch* a Pokémon + *catch* an exception | The OCR pipeline genuinely has a catch/review path for misreads | Big dev laugh; less self-explanatory as "a GO tool" |
| **`gotta-cache-em-all`** | "gotta catch 'em all" → **cache** | Caches the PvPoke gamemaster + runs a local SQLite store | Instantly readable; longer |
| **`transfer-learning`** | GO **transfer** (to the Professor) + ML "transfer learning" | Headline output is *what to transfer* | Razor-sharp pun; collides with ML repos in search |
| **`cp-overflow`** | CP (combat power) + "stack overflow" | CP is read/solved everywhere in the pipeline | Cheeky; less descriptive |
| **`grepachu`** / **`mongrep`** | `grep` + Pikachu / + mon | Nods to the OCR text-extraction core | Pure CLI-nerd energy; oblique |

**Leaning:** `iv-league` (fun + technical + accurate). `caught-exception` if we want the dev pun
over domain-accuracy.

## Considered & set aside (too vague / too product-y)

`pogo-keepers`, `monsort`, `dexamine`, `trainer-dossier` — clear but not clever/technical enough.
Keep `pogo-keepers` only as a possible fallback if discoverability ("a Pokémon GO keeper tool")
matters more than wit.

## Directions still to explore

- **Computer-vision angle:** the IV-bar reader + yellow-star detection + cross-correlation
  scroll-tracking (e.g. something on `convolve`, `cross-correlation`, `template-match`, `argmax`).
- **"Deploy anywhere" / Mac-vs-GPU race angle:** Apple-Vision ANE vs GTX-1050 CUDA
  (e.g. something on `inference`, `ane`, `cuda`, `throughput`).
- **Data-pipeline / reconcile angle:** roster diffing, fingerprinting, majority-vote consensus
  (e.g. `consensus`, `quorum`, `reduce`, `dedupe`).

## Decision

- [x] Pick a name: **`iv-pokemon-scanner`** (chose the descriptive/discoverable route over the
  pure pun: keeps the `iv-` IV-solving nod, but "scanner" says what it does and is easy to find)
- [x] Confirm free on GitHub: created at `github.com/ingimar-eyfjord/iv-pokemon-scanner` (public)
- [x] Confirm not an obvious trademark collision (fan slang, no "Pokémon GO" in the repo name)
- [ ] Update README title (done) + `pyproject.toml` name (still `pokedex`) + the dir if desired
