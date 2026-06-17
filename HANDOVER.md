# Pokédex — Project Handover

A handover for continuing this project in a fresh session. It explains **why** the project
exists, **what** we built, **the decisions and their rationale**, **how the system functions**,
and **what's next**. Read this top-to-bottom before changing things.

---

## 1. What this is (and the spirit of it)

A **for-fun, personal** Pokémon GO data project — explicitly *not* work/client code. The owner
plays GO daily and is a data-scientist / full-stack engineer who enjoys making sense of data.
Worked on in ~1-hour sessions, iteratively.

**Goal:** treat the GO collection as a data problem and produce opinionated "top charts" — what's
good, what to power up, best picks for **PvP / raids / gyms** — and let the system *decide what's
important* rather than dumping raw numbers.

**Guiding philosophy: keepers-only.** GO is a churn machine (catch dozens daily, transfer most).
We do **not** try to mirror the whole box in detail. We track the *keepers* (the good/meta/
"potential" ones) precisely, plus a lightweight **roster census** of everything owned.

---

## 2. The hard problems, and the decisions that solved them

Every non-obvious design choice traces back to one of these:

1. **No official data export from Pokémon GO.** → We extract from **screenshots**.
2. **Manual screenshotting everything is infeasible.** → Keepers-only DB; the full box is only a
   coarse roster census.
3. **Identity over time is the crux.** A Pokémon's CP changes (power-up), species changes
   (evolution), and you can own many of the same species (events). Name+CP is *not* a stable id.
   → **Durable identity = the catch fingerprint = `caught_date + family + IVs`.** IVs, catch date,
   and evolution family are fixed at catch forever and are all readable from screenshots, so this
   tuple tracks one real Pokémon across power-ups and evolutions, and is identical whether entered
   by hand or by OCR. (Gender/shiny are deliberately **excluded** — not OCR-readable, would split a
   batch record from its manual twin. Same-day/same-family/identical-IV catches collide; rare, and
   flagged for review.)
4. **Appraisal IV bars are ambiguous to read.** A bar gives ~a value, not an exact 0–15. → We
   **solve** it: enumerate every `(level, IVs)` consistent with the exact **CP and HP**, then snap
   the bar reading to the unique match. This is **self-validating** — a misread can't survive
   because it won't match any CP+HP-consistent combo. (See `ivsolver.py`.)
5. **Level isn't shown on screen.** → Derive it: `cp.infer_level()` solves CP = f(base, IVs, level)
   for the unique level given known IVs. (Also lets the roster auto-advance a keeper's level after a
   power-up with no re-appraisal — the new CP must be exactly consistent with its fixed IVs.)
6. **Which OCR engine?** → **Apple Vision** (`ocrmac`, macOS-native) — far better on this UI text
   than Tesseract, zero infra. **Consequence:** Apple Vision can't run in Linux/Docker, which set
   the **hybrid boundary** (below).
7. **Docker vs not.** → **Hybrid.** The **capture stage** (OCR + screenshot reading) stays
   macOS-native; the **analytics + dashboard** layer is kept cleanly separable so it can be
   Dockerized later. `uv` already gives reproducible envs, so Docker isn't needed yet.
8. **Roster grid OCR is noisy (~8%).** Tiny CP text; the owner's screenshots barely overlap (clean
   page-scrolling), so stitching can't dedupe much. → The **roster is the coarse census +
   change-detector**, not precise truth; the fingerprint detail pipeline is the source of truth. The
   **reconciler is noise-tolerant** (works at species/family level; auto-applies only confident,
   self-validating changes). *Capture habit that helps: scroll with ~1 row of overlap.*

---

## 3. Architecture / the pipeline

```
                 ┌─────────────── REFERENCE DATA (read-only, cached) ───────────────┐
                 │ PvPoke gamemaster.json (species, moves, types, CPM, evolutions)   │
                 │ PvPoke rankings (Great/Ultra/Master)   pogoapi (type chart)       │
                 └──────────────────────────────────────────────────────────────────┘
                                          │
   CAPTURE STAGE  (macOS-native — Apple Vision; keep on Mac)
   ─ data/raw/details/  appraisal+detail screenshots ─► coordinator: OCR + classify + group
        screenshot.py (IV-bar CV) + ocr.py (text) ─► ivsolver (snap to CP+HP) ─► Keeper
   ─ data/raw/roster/   box-grid screenshots ─► roster.py (parse + CP-order stitch) ─► scan
                                          │
                                          ▼
   STORE  SQLite  (db.py)  — fingerprint identity + full history + roster scans
                                          │
   ANALYTICS STAGE  (Dockerizable — the hybrid boundary)
        analytics/pvp.py (stat product, IV rank, meta) ─► analytics/evaluate.py (verdict/priority)
        reconcile.py (roster diff: new/evolved/gone + auto-advance + worklist)
                                          │
        `pokedex export` ─► web/public/data/keepers.json
                                          ▼
   DASHBOARD  web/  Next.js 16 + shadcn  — tabs: Index · PvP · Raids · Gyms · Worklist
```

---

## 4. Data model (SQLite, `data/processed/pokedex.db`)

- **`pokemon`** — one row per real Pokémon (durable identity): `fingerprint` (UNIQUE), caught
  date/location, `iv_atk/def/hp`, gender, shiny, lucky, **tags** (current, never wiped by a flagless
  batch), `family_id`, `first_species_id`.
- **`snapshots`** — the timeline: one row per observation (species, cp, hp, level, moves, shadow,
  source_images). **Current state = latest snapshot.** Power-ups/evolutions append snapshots.
- **`roster_scans` / `roster_cells`** — timestamped roster censuses for diffing over time.

`record_keeper()` upserts by fingerprint → `new | updated (power-up/evolution) | unchanged |
flagged (CP dropped for same species ⇒ likely a different individual, needs review)`.

---

## 5. The CLI (`uv run pokedex <cmd>`) — how to operate it

| Command | What it does |
|---|---|
| `refdata` | Download/cache reference data; print a sample species. |
| `inspect <appraisal.png> [--species --cp --hp]` | Show exactly what the IV-bar reader extracts (debug). |
| `ingest <appraisal> [--detail D] [--shiny --shadow --lucky --tag T]` | One keeper → solve → DB. |
| `batch [folder] [--dry-run]` | Whole `data/raw/details/` folder → group → resolve → DB. |
| `roster [folder]` | Scan box-grid shots → census → reconcile vs last scan → auto-advance → worklist. |
| `collection` | List stored keepers (current state). |
| `score` | PvP verdict per keeper (IV rank per league + species meta). |
| `export [--out P]` | Evaluate + write `web/public/data/keepers.json` (keepers + roster + worklist). |

**Typical loops:**
- *Add keepers:* drop appraisal+detail screenshots in `data/raw/details/` → `pokedex batch` → `pokedex export`.
- *Update inventory:* drop box-grid shots in `data/raw/roster/` → `pokedex roster` → `pokedex export`.
- *View:* `pokedex export` then `cd web && npm run dev` → http://localhost:3000.

---

## 6. The dashboard (`web/`)

Next.js 16 (App Router/RSC) + shadcn/ui + Tailwind v4. The server `page.tsx` reads
`public/data/keepers.json`; a client `Dashboard` renders **per-concern tabs**:
- **Index** — the big inventory table (all owned, capture status ✓ Evaluated / needs-appraisal,
  sortable/filterable, captured rows click through to the eval).
- **PvP** — evaluated keeper cards, default-sorted by **priority** (the system's importance call),
  with a top-priority spotlight, verdicts, league grade chips, action flags, and a detail dialog.
- **Raids / Gyms** — placeholders, wired for when that scoring lands.
- **Worklist** — needs-appraisal (highest CP first) + keepers missing movesets.

**Eval semantics** (`analytics/evaluate.py`): per-league grade = species meta (PvPoke) × IV-spread
quality; `priority` 0–100 weights species meta ~0.7 + IV ~0.3 (+hundo bonus) so meta species float
up; `verdict` is the headline; `flags` = power-up / duplicate-transfer suggestions.

**Aesthetic:** dark "trainer's dossier", gold accent, Pokémon type colors, Bricolage Grotesque
display font. Desktop-first but responsive (a future use case is **mobile screenshot upload**).

⚠️ **`web/` is Next.js 16** — there are breaking changes vs older training data; see
`web/AGENTS.md`, and read `web/node_modules/next/dist/docs/` before non-trivial changes. Keep `fs`
out of client components (read data in the server page). **Do not run `next build` / `tsc` /
`next lint`** — the global remote-build hook offloads those to the Windows box where `web/` isn't
synced and they'll fail; use `next dev` for verification.

---

## 7. Key files

- `src/pokedex/refdata.py` — reference data (gamemaster, CPM, type chart, rankings).
- `src/pokedex/cp.py` — CP/CPM math, `infer_level`, `hp_for`.
- `src/pokedex/ivsolver.py` — CP+HP → exact (level, IVs); snap to bar reading.
- `src/pokedex/screenshot.py` — appraisal IV-bar CV (locate bars, red=15/orange=value).
- `src/pokedex/ocr.py` — Apple Vision OCR + parsers (appraisal, detail, classify).
- `src/pokedex/collection.py` — `Keeper` dataclass, species-name normalization, **fingerprint**.
- `src/pokedex/db.py` — SQLite store, `record_keeper`, `current_collection`, roster scans.
- `src/pokedex/coordinator.py` — batch folder → group → resolve → record.
- `src/pokedex/roster.py` — box-grid parse + stitch + signals.
- `src/pokedex/reconcile.py` — roster diff + `keeper_sync` auto-advance.
- `src/pokedex/analytics/pvp.py`, `analytics/evaluate.py` — scoring + opinionated eval.
- `src/pokedex/cli.py` — all commands.
- `web/` — the dashboard (components in `web/components/`, types in `web/lib/`).

---

## 8. Known limitations / gotchas

- **Roster count is approximate** (~8% OCR noise; ~292 read vs 271 owned). Fine as a census; not
  per-individual truth. Re-scanning the *same* images is deterministic (zero false churn).
- **Gender / shiny / lucky aren't OCR'd** — set via `--flags` on `ingest`; excluded from identity.
- **Shadow is a hint** (the `•` OCR prefix on grid names) — not verified.
- **Same-species CP-shuffle reconciliation is ambiguous** by design — flagged, not guessed.
- **Priority weighting favors species meta** — e.g. an 18% IV Metagross still ranks high (it's an
  elite *species*). Defensible, but the PvP verdict can read optimistically for low-IV meta mons;
  raids scoring will clarify these. Tunable in `evaluate.py`.
- **Personal data is git-ignored**: `data/raw/`, `data/processed/` (incl. `pokedex.db`),
  `web/public/data/`. The DB is rebuildable from screenshots via `batch` + `roster`.

---

## 9. Next steps / roadmap

1. **Raids + gyms scoring** (the obvious next) — DPS/TDO for raids, defensive bulk for gyms; lights
   up the Raids/Gyms tabs and completes the verdicts ("good for raids").
2. **Bulk-capture** down the Index worklist to grow the evaluated set.
3. **Mobile / screenshot-upload** flow (owner's stated future use case) — keep the dashboard
   responsive; consider an upload → run-capture path.
4. **Tune the eval** (priority weighting; role-specific verdicts) once raids/gyms exist.
5. Optional: improve roster accuracy (capture-overlap habit, or grid-crop upscaling before OCR).

---

## 10. Dev environment

- **Python:** `uv` (`uv sync`, `uv run pokedex …`, `uv run pytest`). Apple Vision OCR via `ocrmac`
  (macOS-only; some tests `skipif` non-darwin / when personal screenshots are absent).
- **Screenshots/visual review:** Playwright venv at `~/.venvs/pw` (used to render & screenshot the
  dashboard at http://localhost:3000).
- **Web:** `cd web && npm run dev` (Turbopack, local). Avoid `next build`/`tsc` (remote-build hook).
- Reference data + the SQLite DB are regenerable; don't fear deleting `data/processed/pokedex.db`
  (rebuild via `batch` + `roster`).
