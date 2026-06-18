# Cross-platform "deploy anywhere" OCR — Design Spec

- **Date:** 2026-06-18
- **Status:** Design approved (shape). **Parked before the implementation plan** — resume by
  reading this doc, then invoking the `writing-plans` skill.
- **Type:** for-fun personal project (Pokédex). Keep scope light; built in ~1hr sessions.

## 1. Goal & motivation

Make the Pokédex an open-source GitHub project that runs on **both Windows and Mac** in a
"deploy anywhere" way. Today OCR is Apple Vision (`ocrmac`), which is macOS-only — that's the
single thing pinning capture to the Mac. We want:

1. A **pluggable OCR backend** so Apple Vision is used on Mac and an open-source engine is used
   in Docker / on Windows / Linux.
2. **Capability detection** so the code reports the current machine and auto-selects a backend.
3. A **benchmark / diff harness** to compare engines across machines — including a fun
   Mac-vs-Windows-GPU race (the Windows box has a dedicated GPU; a slow Mac ingest is the pain
   this ultimately relieves by offloading OCR to the GPU box).
4. **Open-source polish** (license, README, sample data, CI).

## 2. Key decisions (from brainstorming)

- **Scope:** "everything together" — backend abstraction + capability detection + two OSS
  engines + Docker (CPU & GPU) + benchmark/diff + OSS polish. Built incrementally (see §8).
- **Architecture:** **Approach C** — in-process pluggable backends + an *offline* cross-machine
  benchmark merge (each machine writes a results JSON; a merge step builds the comparison). No
  live OCR microservice. (A live "Mac captures, GPU box does OCR over the Ethernet link"
  service is a tempting **future** — Approach B — but not needed for any stated goal.)
- **Engines:** ship **two** OSS engines behind the interface — **RapidOCR (onnxruntime)** and
  **PaddleOCR** — plus the existing **Apple Vision**. The diff then compares OSS-vs-OSS and
  vs Apple Vision. (RapidOCR runs the same PP-OCR models as PaddleOCR via onnxruntime: leanest
  Docker image, easiest CPU/GPU toggle.)
- **Diff semantics:** compare the **final parsed fields** (CP/HP/date/species/moves) + per-backend
  **wall-clock & frames/sec**, using the **IV-solver as a free correctness oracle** (a garbled
  CP/HP can't solve). Apple Vision is the reference baseline. No manual ground-truth labeling
  required for v1.

## 3. The seam (why this is cleanly bounded)

- `src/pokedex/ocr.py::recognize(image_path) -> list[(text, confidence, bbox)]` is the **only**
  function that imports/calls `ocrmac`. Everything downstream — `texts()`, `classify()`, and all
  parsers — operates on plain `list[str]` fragments and is already engine-agnostic.
- `src/pokedex/screenshot.py::read_iv_bars` is pure numpy/PIL — **already cross-platform**. The
  IV-bar CV needs no change.
- Therefore "deploy anywhere" reduces to: abstract `recognize()` behind a backend interface +
  capability detection + packaging. Low blast radius.

## 4. Components & interfaces

### 4.1 OCR backend abstraction (`src/pokedex/ocr/backends*`)
- `OcrFragment` dataclass: `text: str`, `confidence: float`, `bbox: BBox` (normalized top-left
  `x,y,w,h` in `[0,1]`). Normalize Apple Vision (origin bottom-left, normalized) and
  Paddle/Rapid (pixel polygons) to this one convention. *(bbox is currently unused downstream;
  defining it now unblocks the future custom-tags-by-region feature.)*
- `OcrBackend` protocol: `name`, `device` (`"ane"|"cuda"|"cpu"`), `is_available() -> bool`,
  `warmup()`, `recognize(image_path) -> list[OcrFragment]`.
- Implementations: `AppleVisionBackend` (wraps current `ocrmac` call; available iff darwin +
  importable), `RapidOCRBackend` (rapidocr_onnxruntime; CPU or GPU provider), `PaddleOCRBackend`.
- Registry: `get_backend(name)`, `available_backends()`.
- `ocr.recognize()` keeps a compatible return shape (delegates to the selected backend); `texts()`
  uses `.text`. Targeted refactor: split the engine call out of `ocr.py`, leave parsers in place.

### 4.2 Capability detection — `pokedex doctor` (`src/pokedex/capabilities.py`)
- `MachineProfile`: os/arch, cpu, logical cores, RAM, python, GPU (vendor/model/VRAM/driver if
  detectable), CUDA available, ffmpeg version, available OCR backends (+ device each would use).
- Detection: stdlib `platform`/`os`/`shutil.which`; GPU via optional `nvidia-smi` parse +
  `onnxruntime.get_available_providers()` (+ `torch.cuda` if present); Apple Silicon via
  `platform.machine()`. All best-effort / graceful when a lib is absent.
- `pokedex doctor` prints a human report; `--json` emits the profile (used to stamp bench runs).
- Drives default-backend auto-selection (Apple Vision on Mac, else best available OSS engine;
  prefer GPU provider when CUDA present).

### 4.3 Benchmark / diff harness (`src/pokedex/bench.py`)
- `pokedex bench <image-dir> [--backends a,b] [--device cpu|gpu|auto] [--out results.json]`:
  for each available backend → warmup, then per image time `recognize()`, run `classify` + the
  right parser, record parsed fields + per-image ms + IV-solver success. Emit `BenchResult`
  (machine profile + per-backend totals + per-image rows).
- `pokedex bench-report results_*.json [--out report.md]`: merge N result files into a
  comparison — speed table (backend × device × machine: total, fps, mean ms/img), per-field
  agreement (Apple Vision as reference; list disagreements), IV-solver success rate per backend.
  Markdown output doubles as the README showcase.

### 4.4 Docker packaging (`docker/`)
- `Dockerfile.cpu`: slim python + pokedex + rapidocr + paddleocr (CPU) + ffmpeg. Works anywhere.
- `Dockerfile.gpu`: `FROM nvidia/cuda` runtime (CUDA 12.x is fine for the GTX 1050 / Pascal /
  driver 582.28) + onnxruntime-gpu + paddlepaddle-gpu + ffmpeg; run with `--gpus all` under
  Docker Desktop + WSL2 + nvidia-container-toolkit. 4 GB VRAM is ample for PP-OCR models.
- `docker-compose.yml` with `cpu` and `gpu` services (profiles); volume-mount `data/` + reference
  cache. Entrypoint defaults to `pokedex` so `doctor|bench|video|dump` all work in-container.
- **GPU is optional**; the CPU image is the always-works baseline. The plan must include a
  checkpoint that `docker run --gpus all ... pokedex doctor` actually sees the GPU before relying
  on it (GPU-in-Docker is genuinely fiddly).

### 4.5 Open-source polish
- **LICENSE: MIT** (default; revisit if a patent grant is wanted → Apache-2.0).
- **README:** what it is, the Mac/Docker split, quickstart (uv on Mac; docker on Win/Linux), and
  the benchmark showcase (Mac vs GTX 1050).
- **Sample data:** commit a small **non-personal** fixture set under `tests/fixtures/` so OCR tests
  run for contributors and others can try it. Personal collection stays git-ignored.
- **CI (GitHub Actions) matrix:** `macos-latest` runs the Apple Vision path + suite;
  `ubuntu-latest` runs the OSS CPU backends + suite. GPU isn't on free runners → the GPU
  benchmark stays a documented manual/local run.
- **Pre-open-source privacy audit:** no personal screenshots/tokens/`.vscode` cruft committed;
  verify `.gitignore` coverage (we already fixed the `data/dynamax/` gap).

### 4.6 Testing
- Backend-interface tests with a fake backend (pure, cross-platform).
- Each real backend gated by `is_available()` (skip when the lib is absent) — mirrors the existing
  darwin/fixture skip pattern.
- `capabilities` returns a well-formed profile on any OS (fields may be None).
- `bench`/`bench-report` run over a tiny fixture set with a fake backend; assert report schema +
  merge logic (pure, no GPU needed).

## 5. Hardware facts (for the GPU path)
- Windows box GPU: **NVIDIA GeForce GTX 1050**, 4 GB VRAM, driver **582.28**, compute capability
  **6.1 (Pascal)**. CUDA-capable; GPU-in-Docker via WSL2 + nvidia-container-toolkit is feasible.
- Reachable from the Mac as `ssh windows-dev` (direct Ethernet, ~1 ms).

## 6. Non-goals (v1)
- Live OCR microservice / network offload (Approach B) — future.
- Hand-labeled ground-truth accuracy scoring — future (IV-solver oracle is the v1 proxy).
- Containerizing the Next.js dashboard — out of scope here.

## 7. Risks / open items
- bbox normalization across engines (low risk — currently unused downstream).
- GPU-in-Docker setup on the 10-year-old Windows box (verify early with `pokedex doctor`).
- PaddleOCR install weight in the GPU image; RapidOCR is the lean fallback.
- License confirmation (assumed MIT) and whether to commit any sample screenshots at all.

## 8. Build order (incremental, ~1hr chunks)
1. Backend abstraction + Apple Vision backend (refactor `recognize`, no behavior change, tests green).
2. `capabilities` + `pokedex doctor`.
3. RapidOCR + PaddleOCR backends (CPU), wired + tested on Mac CPU.
4. `bench` + `bench-report` (parsed-field + speed + IV-solver oracle).
5. Docker CPU image; run bench in-container.
6. Docker GPU image; verify GPU visible on the GTX 1050; run the showcase benchmark.
7. OSS polish: LICENSE, README w/ benchmark, sample fixtures, CI.

## 9. Resume instructions
Read this spec, then invoke the `writing-plans` skill to turn §4–§8 into a step-by-step
implementation plan (likely sequenced as the build order in §8, possibly split across a couple of
plans). The brainstorming for this design is complete and approved; do not re-brainstorm.

Plan 1 is written: `docs/superpowers/plans/2026-06-18-ocr-backend-abstraction.md`.

## 10. Spike findings (2026-06-18) — validated on real hardware

A spike on the Windows GTX 1050 (Docker → WSL2 → GPU, confirmed working) benchmarked engines on
20 then 50 real screenshots, scored for correctness via the IV-solver oracle:

| Engine / res | speed (s/img) | solve % (appraisals) | species % | notes |
|---|---|---|---|---|
| Apple Vision (Mac ANE) | 3.11 | 92 | 100 | reference; **no gain from downscaling** (got slower) |
| **RapidOCR GPU full** | 0.83 | 88 | 100 | near-parity correctness, 3–4× faster |
| **RapidOCR GPU half** | **0.59** | 88 | 100 | **sweet spot** — same accuracy, ~5× faster than Mac |
| RapidOCR CPU full | 2.41 | — | — | GPU gives ~2.9× over CPU |
| EasyOCR GPU full | 2.97 | 0 | 0 | **rejected** — its text doesn't feed our parsers |
| EasyOCR GPU half | 1.02 | 4 | 4 | rejected |

**Decisions locked by the spike:**
- **Engine = RapidOCR** (PP-OCR via onnxruntime). Drop EasyOCR entirely (kept only as the spike's
  reliable speed stand-in; 0% species through our parsers). PaddleOCR remains optional/future, but
  RapidOCR already meets the bar, so plan 1 ships RapidOCR only.
- **Downscaling is engine-specific:** worth it for RapidOCR (free speed, no accuracy loss), useless
  for Apple Vision. The `bench`/preprocessing should make it a per-backend option, default off.
- **The GTX 1050 + RapidOCR beats the Mac ~5×** at equal accuracy → Windows is the OCR workhorse for
  bulk jobs (video ingestion); Apple Vision stays the Mac-native path.
- A tiny parser tweak could close RapidOCR's HP 96→100% / solve 88→92% gap (1–2 misses).
