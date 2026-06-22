# Pokédex — Project Handover

A handover for continuing this project in a fresh session. It explains **why** the project
exists, **what** we built, **the decisions and their rationale**, **how the system functions**,
and **what's next**. Read this top-to-bottom before changing things.

> **Read this first — current state (2026-06-18):** there is a large body of **uncommitted work**.
> Last commit is `1ed9754` (two-batch *dump* pipeline). Uncommitted on top: the whole **video
> ingestion pipeline** (`video.py`, `coordinator.ingest_video`, `cli video`, `tests/test_video.py`)
> and **Dynamax / Max-moves capture** (`ocr.py`, `collection.py`, `db.py`, `cli.py`, `coordinator.py`,
> `tests/test_db.py`, `tests/test_matcher.py`). All tests pass (105 passed, 2 skipped). Decide whether
> to commit (suggested as two commits: "video pipeline", then "dynamax + max moves") before big new
> work. The DB holds ~124 keepers from the screenshot dumps; **no Dynamax keepers and none of the
> video's mons are in the DB yet** (the video runs were all `--dry-run`).

---

## 1. What this is (and the spirit of it)

A **for-fun, personal** Pokémon GO data project — explicitly *not* work/client code. The owner
plays GO daily and is a data-scientist / full-stack engineer who enjoys making sense of data.
Worked on in ~1-hour sessions, iteratively.

**Goal:** treat the GO collection as a data problem and produce opinionated "top charts" — what's
good, what to power up, best picks for **PvP / raids / gyms** — and let the system *decide what's
important* rather than dumping raw numbers.

**Guiding philosophy: keepers-only.** GO is a churn machine. We track the *keepers* (good/meta/
"potential") precisely, plus a lightweight **roster census** of everything owned.

---

## 2. The hard problems, and the decisions that solved them

1. **No official data export.** → Extract from **screenshots** (and now **video**).
2. **Manual screenshotting everything is infeasible.** → Keepers-only DB; the full box is a coarse
   roster census. Capture is moving toward **one screen-recording** (see §3b).
3. **Identity over time is the crux.** CP changes (power-up), species changes (evolution), you own
   many of the same species. → **Durable identity = the catch fingerprint = `caught_date + family +
   IVs`** (`collection.fingerprint`). All three are fixed at catch and OCR-readable. Gender/shiny
   excluded (not OCR-readable). Same-day/same-family/identical-IV catches collide → flagged.
4. **Appraisal IV bars are ambiguous.** → **Solve** it: enumerate every `(level, IVs)` matching exact
   **CP and HP**, snap the bar reading to the unique match. Self-validating. (`ivsolver.py`.)
5. **Level isn't shown.** → Derive via `cp.infer_level()`.
6. **OCR engine?** → **Apple Vision** (`ocrmac`, macOS-native). Can't run in Linux/Docker → the
   **hybrid boundary**: capture stays on Mac; analytics/dashboard is separable.
7. **Two-batch capture & ordering (the dump pipeline).** The owner captures **all appraisal screens
   first, then all detail screens**, not interleaved and not aligned. Both screens show **species
   name + caught date**, so we **match a detail to its appraisal on name + caught-date** (HP/CP
   confirm, capture-order tiebreak). The appraisal is authoritative (IVs + clean CP/HP); the detail
   only adds the **moveset** and can **cross-fill** a CP the appraisal's OCR garbled. (`matcher.py`.)
8. **Video over-segmentation (the video pipeline).** A screen recording fragments a *scrolled* detail
   page into many frames. → Sample frames cheaply (ffmpeg), diff them (numpy), segment into scenes,
   OCR only settled keyframes, then **content-merge consecutive detail scenes of the same mon**
   (same date/CP/family) into one read. The appraisal **star animation** means: never trust the first
   frame — take a settled frame and the **stabilized (max-total) IV-bar read**.

---

## 3a. Architecture — the screenshot path

```
   REFERENCE DATA (cached): PvPoke gamemaster.json (species/moves/types/CPM/evolutions),
   PvPoke rankings (Great/Ultra/Master), pogoapi (type chart + PvE moves not yet used)
                                      │
   CAPTURE (macOS-native, Apple Vision)
     data/raw/details/  appraisal+detail screenshots
        ── dump:  ocr.classify → build reads → matcher.match_batches (name+date) → resolve → record
        ── batch: (legacy interleaved) run-of-details-then-appraisal grouping
        screenshot.py (IV-bar CV) + ocr.py (text) + ivsolver (snap to CP+HP)
     data/raw/roster/   box-grid screenshots → roster.py (parse + CP-order stitch) → census
                                      │
   STORE  SQLite (db.py) — fingerprint identity + full snapshot timeline + roster scans
                                      │
   ANALYTICS  analytics/pvp.py (stat product, IV rank, meta) → analytics/evaluate.py (verdict/priority)
              reconcile.py (roster diff + auto-advance + worklist)
                                      │
   `pokedex export` → web/public/data/keepers.json → DASHBOARD web/ (Next.js 16 + shadcn)
```

## 3b. Architecture — the video path (`video.py` + `coordinator.ingest_video`)

```
   video (.mp4) ─ ffmpeg fps=2 → temp PNGs
     → numpy frame signatures + diff_series (cheap, no OCR)
     → segment_runs (cut at motion spikes)  → pick_settled_indices (settled frames per run)
     → OCR only those keyframes → classify → _scene_read (one read per scene)
         · appraisal: parse name/cp/hp/date; IV bars = stabilized max-total across settled frames;
           a frame with no caught-date is a swipe-transition artifact → dropped
         · detail: union the keyframes' fragments (top CP/HP + bottom moveset)
     → _merge_detail_runs (collapse consecutive same-mon detail scenes by date/CP/family)
     → matcher.match_batches → _record_dump  (SAME recorder/matcher as the dump path)
   Grid/box frames are classified but NOT recorded in v1 (census deferred).
```

Both paths produce the same "read" dicts and funnel through `matcher.match_batches` +
`coordinator._record_dump`, so identity/recording logic is shared. `--frames-out DIR` keeps the
extracted frames and writes `scenes.txt` (per-scene classification) for tuning. A live
`[video] OCR scene X/N` progress line prints to stderr.

**Validated on a real 10-min video:** appraisals extract cleanly; the detail-merge cut duplicate
conflicts 160→7 and removed all scroll-fragments. Remaining orphans (~91) were **real mons that
were detailed but never appraised** (the video had ~66 appraisals vs ~154 details) — a *coverage*
fact, not a bug. Takeaway: to get a full keeper from video, the mon's **appraisal must also appear**
in the recording.

---

## 4. Data model (SQLite, `data/processed/pokedex.db`)

- **`pokemon`** — one row per real Pokémon (identity): `fingerprint` (UNIQUE), caught date/location,
  IVs, gender, shiny, lucky, **tags**, `family_id`, `first_species_id`.
- **`snapshots`** — the timeline: species, cp, hp, level, fast_move, charged_moves, shadow,
  **`dynamax`, `gigantamax`, `max_moves`** (JSON), source_images. **Current = latest snapshot.**
  Max-move *levels* rise over time, so they live here, not on `pokemon`.
- **`roster_scans` / `roster_cells`** — timestamped censuses for diffing.

`db.connect()` runs a **non-destructive migration** (`_migrate`) that `ALTER TABLE`s in the
dynamax/gigantamax/max_moves columns if an older DB lacks them. `record_keeper()` upserts by
fingerprint → `new | updated | unchanged | flagged`.

---

## 5. The CLI (`uv run pokedex <cmd>`)

| Command | What it does |
|---|---|
| `refdata` | Download/cache reference data; print a sample species. |
| `inspect <appraisal.png> [--species --cp --hp]` | Debug the IV-bar reader. |
| `ingest <appraisal> [--detail D] [--shiny --shadow --lucky --tag T]` | One keeper → DB. |
| `dump [folder] [--dry-run]` | **Two-batch** dump (all appraisals, then all details) → match → DB. |
| `batch [folder] [--dry-run]` | Legacy interleaved (details-then-appraisal per mon) → DB. |
| `video <file> [--dry-run --fps F --frames-out DIR]` | Screen recording → scenes → match → DB. |
| `roster [folder]` | Box-grid census → reconcile vs last scan → auto-advance → worklist. |
| `collection` / `score` | List keepers / PvP verdict per keeper. |
| `export [--out P]` | Evaluate + write `web/public/data/keepers.json`. |

**Loops:** *screenshots* → drop in `data/raw/details/` → `pokedex dump` → `pokedex export`.
*video* → `pokedex video clip.mp4 --dry-run --frames-out /tmp/vf` (inspect `scenes.txt`, tune `--fps`)
→ `pokedex video clip.mp4` → `pokedex export`. *view* → `cd web && npm run dev` → localhost:3000.

---

## 6. The dashboard (`web/`)

Next.js 16 (App Router/RSC) + shadcn + Tailwind v4. Server `page.tsx` reads `keepers.json`; client
`Dashboard` renders tabs: **Index** (big inventory table), **PvP** (ranked keeper cards + detail
dialog), **Raids / Gyms** (placeholders), **Worklist** (needs-appraisal + missing movesets).

- **Dynamax / Max-moves are captured and exported but NOT displayed yet** — `lib/types.ts` and the
  components ignore the new fields. Adding a ⚡ badge + a max-moves row to the detail dialog is a
  small frontend task (and nothing shows until a Dynamax keeper is actually in the DB).

⚠️ **`web/` is Next.js 16** — breaking changes vs older training data; see `web/AGENTS.md`, read
`web/node_modules/next/dist/docs/` before non-trivial changes, keep `fs` out of client components.
**Do not run `next build` / `tsc` / `next lint`** — the global remote-build hook offloads them to a
Windows box where `web/` isn't synced and they fail. Use `next dev` only.

---

## 7. Key files

- `src/pokedex/refdata.py` — reference data. `cp.py` — CP/CPM math, `infer_level`.
- `src/pokedex/ivsolver.py` — CP+HP → exact (level, IVs). `screenshot.py` — IV-bar CV.
- `src/pokedex/ocr.py` — Apple Vision OCR + parsers: `parse_appraisal`, `parse_detail` (CP/HP/date/
  species/**dynamax**/**max_moves**), `classify`, `parse_max_moves`, tolerant `_read_cp`, `_detail_date`.
- `src/pokedex/collection.py` — `Keeper` dataclass (+ `dynamax/gigantamax/max_moves`), normalization,
  `fingerprint`, `_name_index`.
- `src/pokedex/matcher.py` — **pure** two-batch matcher: `score_pair`, `match_batches`.
- `src/pokedex/coordinator.py` — `ingest_dump`, `_read_dump`, `_record_dump`, `_match_and_record`,
  and the video path: `ingest_video`, `_scene_read`, `_merge_detail_runs`, `_best_bar_read`.
- `src/pokedex/video.py` — ffmpeg extract + numpy diff + `segment_runs` + `pick_settled_indices`.
- `src/pokedex/db.py` — SQLite store + `_migrate`. `roster.py` / `reconcile.py` — census + diff.
- `src/pokedex/analytics/pvp.py`, `analytics/evaluate.py` — scoring + opinionated eval.
- `src/pokedex/cli.py` — all commands (`_dump`, `_video`, shared `_print_dump_results`).
- `web/` — dashboard. Tests in `tests/` (repo root).

---

## 8. Known limitations / gotchas

- **Form-Pokémon name normalization gap.** The gamemaster keys forms as `zygarde (50% forme)` etc.,
  so a bare in-game name like "Zygarde" fails `normalize_species_id` → that keeper goes to review.
  Affects screenshots *and* video. Fix: add display-name → default-form aliases in `_name_index`.
- **Video: details-only mons can't be full keepers.** A detail gives species/CP/moveset/date but **no
  IVs** (those come from the appraisal). Un-appraised mons land in the orphan bucket. They are ideal
  **"needs appraisal" worklist** fodder (not yet recorded — see §9).
- **Video scroll-merge edge case.** Two *different* same-family mons detailed back-to-back on the
  *same caught date* could merge (one goes missing). Rare; tune `transition_thr` / verify via
  `--frames-out`.
- **Deployed-at-a-power-spot screen** (a Dynamax mon "out" at a spot, e.g. the Venusaur sample) shows
  `RECALL`/location, no CP/HP/moves → unreadable → review. Expected.
- **Roster count is approximate** (~8% OCR noise). Census, not per-individual truth.
- **Gender/shiny/lucky aren't OCR'd**; shadow is a hint. **Custom tags not yet OCR'd** (free-text;
  needs bbox-region extraction — see §9).
- **Priority weighting favors species meta** (a low-IV elite species still ranks high) — tunable in
  `evaluate.py`; raids/gyms will clarify.
- **Personal data is git-ignored**: `data/raw/`, `data/processed/` (incl. `pokedex.db`),
  `web/public/data/`. The DB is rebuildable from screenshots/video.

---

## 9. Next steps / roadmap

1. **Commit the uncommitted work** (video pipeline; dynamax+max-moves) — see the banner at top.
2. **Custom tags** — *pending a tagged-mon screenshot.* Tags are free-text (no dictionary), so
   extract by **screen region** using `ocr.recognize()` bounding boxes; thread into `Keeper.tags`.
3. **Dynamax dashboard display** — ⚡ badge + max-moves (name + level, 0 = locked) in the detail dialog.
4. **Same-day reconciliation / needs-appraisal table** — unify: fingerprint collisions (DB `flagged`),
   same-day-same-species clusters the matcher disambiguated by order, ingestion conflicts/orphans, and
   the video's "detailed but not appraised" mons. Surface as a dashboard tab or `pokedex reconcile`.
5. **Raids + gyms scoring** — *designed and approved, parked.* Generic attacker DPS·√TDO (needs pogoapi
   **PvE** move stats — PvPoke move data is PvP-tuned), gym = bulk × typing; best-role-wins integration.
   The design is captured in the conversation history / plan; rebuild it as a spec when picked up.
6. **Grid-census from video** — record the box census from grid frames (currently deferred) to drive
   the needs-appraisal worklist ("this changed, go appraise it").
7. **Tune the eval** once raids/gyms exist.

---

## 10. Dev environment

- **Python:** `uv` (`uv sync`, `uv run pokedex …`, `uv run pytest`). Apple Vision OCR via `ocrmac`
  (macOS-only; OCR/image tests `skipif` non-darwin or when personal screenshots/videos are absent).
- **ffmpeg** 7.x on PATH (used by the video pipeline). No OpenCV — frame diffing is PIL + numpy.
- **Web:** `cd web && npm run dev` (Turbopack, local). Never `next build`/`tsc`/`lint` (remote hook).
- The SQLite DB + reference data are regenerable. Re-ingesting the same screenshots/frames is
  idempotent (fingerprint upsert); re-running won't refresh a moveset on an *unchanged* keeper
  (the `_merge_attributes` gap) — a clean rebuild does.
- Tests: 105 passed, 2 skipped (the 2 are macOS+image/video e2e that skip when fixtures are absent —
  note `tests/test_matcher.py::test_ingest_dump_real_data` is pinned to `IMG_3893.PNG`, which has
  since been rotated out of `data/raw/details/`, so it skips).
