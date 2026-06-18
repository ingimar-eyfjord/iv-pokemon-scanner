# OCR Backend Abstraction (Plan 1 of the cross-platform OCR build) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make `ocr.recognize()` dispatch to a pluggable OCR backend so pokedex can OCR with Apple Vision (Mac) *or* RapidOCR (anywhere), without touching any parser, solver, or matcher.

**Architecture:** The only engine-specific code moves into a new `ocr_backends.py`. `ocr.recognize()` delegates to a selected backend; everything downstream still consumes plain `list[str]` fragments. Backend selection is auto (Apple Vision preferred on Mac, RapidOCR otherwise) with a `POKEDEX_OCR_BACKEND` env override.

**Tech Stack:** Python ≥3.11, uv, `ocrmac` (Apple Vision, macOS-only), `rapidocr-onnxruntime` (new optional dep), pytest.

**Spec:** `docs/superpowers/specs/2026-06-18-cross-platform-ocr-design.md`. This is plan 1 of 5 (roadmap at the end).

## Global Constraints

- Python ≥3.11, managed by uv: run tests with `uv run pytest`, add deps with `uv add`.
- `recognize()` MUST keep returning `list[tuple[str, float, tuple]]` (text, confidence, bbox). bbox stays engine-native for now — cross-engine bbox normalization is explicitly deferred (it is unused downstream until the custom-tags feature).
- Apple Vision (`ocrmac`) is macOS-only. Gate its tests with `@pytest.mark.skipif(sys.platform != "darwin", ...)` + `pytest.importorskip("ocrmac")`. Gate RapidOCR tests with `pytest.importorskip("rapidocr_onnxruntime")`.
- Do NOT change `ocr.texts()`, `ocr.classify()`, or any parser/solver/matcher. They are engine-agnostic and must stay green.
- Validated benchmark facts (2026-06-18, 50 screenshots, GTX 1050): RapidOCR solve-rate 88% vs Apple Vision 92% (near-parity), 100% species/CP; RapidOCR is 3–5× faster on GPU; half-res RapidOCR is correctness-identical to full-res and faster. EasyOCR is rejected (0% species through our parsers).

---

## File Structure

- **Create** `src/pokedex/ocr_backends.py` — `OcrBackend` protocol, `AppleVisionBackend`, `RapidOCRBackend`, registry + `select_backend()`. The sole home of engine-specific code.
- **Modify** `src/pokedex/ocr.py` — `recognize()` delegates to `ocr_backends.select_backend()`; the inline `ocrmac` import is removed from `recognize()`.
- **Modify** `pyproject.toml` — add a `rapidocr` optional-dependency extra.
- **Create** `tests/test_ocr_backends.py` — selection logic (pure) + gated real-engine tests.
- **Create** `tests/fixtures/make_appraisal_fixture.py` + `tests/fixtures/appraisal_sample.png` — a synthetic, non-personal appraisal image for cross-engine tests.

---

### Task 1: Backend module — protocol, backends, selection

**Files:**
- Create: `src/pokedex/ocr_backends.py`
- Create: `tests/test_ocr_backends.py`
- Modify: `pyproject.toml` (add optional extra)

**Interfaces:**
- Produces: `Fragment = tuple[str, float, tuple]`; `class OcrBackend(Protocol)` with `name: str`, `is_available() -> bool`, `recognize(image_path: str | Path) -> list[Fragment]`; `available_backends() -> list[str]`; `get_backend(name: str) -> OcrBackend`; `select_backend() -> OcrBackend`.

- [ ] **Step 1: Write the failing selection tests**

```python
# tests/test_ocr_backends.py
import pytest
from pokedex import ocr_backends as ob


class _Fake:
    def __init__(self, name, available):
        self.name = name
        self._available = available
    def is_available(self):
        return self._available
    def recognize(self, image_path):
        return [("CP1234", 0.99, ())]


def test_get_backend_unknown_raises():
    with pytest.raises(ValueError):
        ob.get_backend("does-not-exist")


def test_available_backends_filters_unavailable(monkeypatch):
    monkeypatch.setattr(ob, "_BACKENDS", {"a": _Fake("a", True), "b": _Fake("b", False)})
    assert ob.available_backends() == ["a"]


def test_select_backend_env_override(monkeypatch):
    fake = _Fake("rapidocr", True)
    monkeypatch.setattr(ob, "_BACKENDS", {"rapidocr": fake})
    monkeypatch.setenv("POKEDEX_OCR_BACKEND", "rapidocr")
    assert ob.select_backend() is fake


def test_select_backend_prefers_first_available(monkeypatch):
    av = _Fake("apple-vision", False)
    rapid = _Fake("rapidocr", True)
    monkeypatch.setattr(ob, "_BACKENDS", {"apple-vision": av, "rapidocr": rapid})
    monkeypatch.delenv("POKEDEX_OCR_BACKEND", raising=False)
    assert ob.select_backend() is rapid
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `uv run pytest tests/test_ocr_backends.py -q`
Expected: FAIL — `ModuleNotFoundError: No module named 'pokedex.ocr_backends'`

- [ ] **Step 3: Implement the backend module**

```python
# src/pokedex/ocr_backends.py
"""Pluggable OCR backends — the ONLY engine-specific code in the project.

`ocr.recognize()` delegates here; every parser/solver/matcher downstream consumes plain
text fragments, so swapping engines never touches them. A Fragment is (text, confidence,
bbox); bbox is engine-native for now (unused downstream until custom-tag extraction).
"""
from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Protocol, runtime_checkable

Fragment = tuple[str, float, tuple]
_PREFERENCE = ("apple-vision", "rapidocr")


@runtime_checkable
class OcrBackend(Protocol):
    name: str
    def is_available(self) -> bool: ...
    def recognize(self, image_path: str | Path) -> list[Fragment]: ...


class AppleVisionBackend:
    name = "apple-vision"

    def is_available(self) -> bool:
        if sys.platform != "darwin":
            return False
        try:
            import ocrmac  # noqa: F401
        except ImportError:
            return False
        return True

    def recognize(self, image_path: str | Path) -> list[Fragment]:
        from ocrmac import ocrmac
        return ocrmac.OCR(str(image_path)).recognize()


class RapidOCRBackend:
    name = "rapidocr"

    def __init__(self) -> None:
        self._engine = None

    def is_available(self) -> bool:
        try:
            import rapidocr_onnxruntime  # noqa: F401
        except ImportError:
            return False
        return True

    def _ensure(self):
        if self._engine is None:
            from rapidocr_onnxruntime import RapidOCR
            self._engine = RapidOCR()
        return self._engine

    def recognize(self, image_path: str | Path) -> list[Fragment]:
        out = self._ensure()(str(image_path))
        res = out[0] if isinstance(out, tuple) else out
        if not res:
            return []
        # RapidOCR item = [box(4 points), text, score]
        return [(item[1], float(item[2]), tuple(tuple(p) for p in item[0])) for item in res]


_BACKENDS: dict[str, OcrBackend] = {
    b.name: b for b in (AppleVisionBackend(), RapidOCRBackend())
}


def available_backends() -> list[str]:
    return [name for name, b in _BACKENDS.items() if b.is_available()]


def get_backend(name: str) -> OcrBackend:
    if name not in _BACKENDS:
        raise ValueError(f"unknown OCR backend {name!r}; known: {list(_BACKENDS)}")
    return _BACKENDS[name]


def select_backend() -> OcrBackend:
    """`POKEDEX_OCR_BACKEND` overrides; else first available in preference order."""
    forced = os.environ.get("POKEDEX_OCR_BACKEND")
    if forced:
        return get_backend(forced)
    for name in _PREFERENCE:
        b = _BACKENDS.get(name)
        if b is not None and b.is_available():
            return b
    raise RuntimeError("no OCR backend available — install ocrmac or rapidocr-onnxruntime")
```

- [ ] **Step 4: Add the rapidocr optional extra to pyproject.toml**

Add under `[project]` (after the `[project.scripts]` block):

```toml
[project.optional-dependencies]
rapidocr = ["rapidocr-onnxruntime>=1.3"]
```

Then install it into the dev env for the gated tests in Task 3:

Run: `uv add --optional rapidocr rapidocr-onnxruntime`
Expected: resolves and installs `rapidocr-onnxruntime` (+ onnxruntime CPU) on macOS.

- [ ] **Step 5: Run the selection tests to verify they pass**

Run: `uv run pytest tests/test_ocr_backends.py -q`
Expected: PASS (4 passed)

- [ ] **Step 6: Commit**

```bash
git add src/pokedex/ocr_backends.py tests/test_ocr_backends.py pyproject.toml uv.lock
git commit -m "Add pluggable OCR backend module (Apple Vision + RapidOCR) with selection"
```

---

### Task 2: Delegate `ocr.recognize()` to the selected backend

**Files:**
- Modify: `src/pokedex/ocr.py:92-96` (the `recognize` function)
- Test: `tests/test_ocr_backends.py` (add a delegation test)

**Interfaces:**
- Consumes: `ocr_backends.select_backend()` from Task 1.
- Produces: unchanged public `ocr.recognize(image_path) -> list[tuple[str, float, tuple]]` and `ocr.texts(image_path) -> list[str]`.

- [ ] **Step 1: Write the failing delegation test**

```python
# append to tests/test_ocr_backends.py
def test_ocr_recognize_delegates_to_selected_backend(monkeypatch):
    from pokedex import ocr, ocr_backends as ob
    fake = _Fake("rapidocr", True)
    monkeypatch.setattr(ob, "_BACKENDS", {"rapidocr": fake})
    monkeypatch.setenv("POKEDEX_OCR_BACKEND", "rapidocr")
    assert ocr.recognize("anything.png") == [("CP1234", 0.99, ())]
    assert ocr.texts("anything.png") == ["CP1234"]
```

- [ ] **Step 2: Run to verify it fails**

Run: `uv run pytest tests/test_ocr_backends.py::test_ocr_recognize_delegates_to_selected_backend -q`
Expected: FAIL — current `recognize()` calls `ocrmac` directly (and on a fake path returns nothing / errors), not the fake backend.

- [ ] **Step 3: Rewrite `recognize()` to delegate**

Replace `src/pokedex/ocr.py` lines 92-96:

```python
def recognize(image_path: str | Path) -> list[tuple[str, float, tuple]]:
    """Return (text, confidence, bbox) fragments from the selected OCR backend."""
    from .ocr_backends import select_backend
    return select_backend().recognize(image_path)
```

- [ ] **Step 4: Run the delegation test + the full suite (regression)**

Run: `uv run pytest tests/test_ocr_backends.py::test_ocr_recognize_delegates_to_selected_backend -q`
Expected: PASS

Run: `uv run pytest -q`
Expected: PASS — same pass/skip counts as before plus the new backend tests (Apple Vision path on macOS is byte-for-byte unchanged: with no `POKEDEX_OCR_BACKEND` set and ocrmac available, `select_backend()` returns `AppleVisionBackend`).

- [ ] **Step 5: Commit**

```bash
git add src/pokedex/ocr.py tests/test_ocr_backends.py
git commit -m "Route ocr.recognize() through the pluggable backend"
```

---

### Task 3: Synthetic fixture + cross-engine recognition test

**Files:**
- Create: `tests/fixtures/make_appraisal_fixture.py`
- Create: `tests/fixtures/appraisal_sample.png` (generated, committed — non-personal)
- Test: `tests/test_ocr_backends.py` (add gated real-engine tests)

**Interfaces:**
- Consumes: `AppleVisionBackend`, `RapidOCRBackend` from Task 1; `ocr.parse_appraisal` (existing).

- [ ] **Step 1: Write the fixture generator**

```python
# tests/fixtures/make_appraisal_fixture.py
"""Generate a synthetic, non-personal appraisal-style screenshot for OCR backend tests."""
from pathlib import Path
from PIL import Image, ImageDraw

OUT = Path(__file__).parent / "appraisal_sample.png"


def build() -> Image.Image:
    img = Image.new("RGB", (760, 1200), "white")
    d = ImageDraw.Draw(img)
    lines = ["CP 1500", "Metagross", "100 / 120 HP",
             "This Metagross was caught on 6/1/2026 around Sonderborg."]
    y = 80
    for line in lines:
        d.text((60, y), line, fill="black")
        y += 120
    return img


if __name__ == "__main__":
    build().save(OUT)
    print(f"wrote {OUT}")
```

- [ ] **Step 2: Generate and commit the fixture image**

Run: `uv run python tests/fixtures/make_appraisal_fixture.py`
Expected: `wrote .../tests/fixtures/appraisal_sample.png`

- [ ] **Step 3: Write the gated cross-engine tests**

```python
# append to tests/test_ocr_backends.py
import sys
from pathlib import Path
from pokedex import ocr

FIXTURE = Path(__file__).parent / "fixtures" / "appraisal_sample.png"


@pytest.mark.skipif(not FIXTURE.exists(), reason="fixture image not generated")
@pytest.mark.skipif(sys.platform != "darwin", reason="Apple Vision is macOS-only")
def test_apple_vision_reads_cp():
    pytest.importorskip("ocrmac")
    frags = [t for t, _c, _b in ob.AppleVisionBackend().recognize(FIXTURE)]
    assert ocr.parse_appraisal(frags).get("cp") == 1500


@pytest.mark.skipif(not FIXTURE.exists(), reason="fixture image not generated")
def test_rapidocr_reads_cp():
    pytest.importorskip("rapidocr_onnxruntime")
    frags = [t for t, _c, _b in ob.RapidOCRBackend().recognize(FIXTURE)]
    assert ocr.parse_appraisal(frags).get("cp") == 1500
```

- [ ] **Step 4: Run the gated tests**

Run: `uv run pytest tests/test_ocr_backends.py -q`
Expected: PASS on macOS with both engines installed (both extract `CP 1500` → parser returns 1500). On a box without an engine the relevant test skips.

- [ ] **Step 5: Commit**

```bash
git add tests/fixtures/make_appraisal_fixture.py tests/fixtures/appraisal_sample.png tests/test_ocr_backends.py
git commit -m "Add synthetic fixture + cross-engine recognize tests"
```

---

## Self-Review

- **Spec coverage:** This plan covers spec §4.1 (backend abstraction) and the Apple Vision + RapidOCR backends from §4.4's engine set. Capability detection (§4.2), bench (§4.3), Docker (§4.4), and OSS polish (§4.5) are explicitly out of scope → later plans.
- **Placeholders:** none — every step has real code/commands.
- **Type consistency:** `Fragment`, `recognize() -> list[Fragment]`, and `ocr.recognize() -> list[tuple[str, float, tuple]]` line up across tasks; `select_backend()` used identically in Task 1 and Task 2.

## Roadmap (subsequent plans — one per spec subsystem)

- **Plan 2 — Capability detection (`pokedex doctor`):** `MachineProfile`, GPU/ffmpeg/backend detection, default-backend wiring, `--json`.
- **Plan 3 — Docker CPU + GPU images:** package pokedex + RapidOCR (onnxruntime-gpu) + ffmpeg; `docker compose` cpu/gpu profiles. **The RapidOCR-on-GPU video-ingestion run lands here** (the milestone you wanted).
- **Plan 4 — `bench` + `bench-report`:** productionize the spike harness — parsed-field agreement + speed + the IV-solver oracle, machine-stamped result JSON + merge report.
- **Plan 5 — OSS polish:** LICENSE (MIT), README with the benchmark showcase, sample fixtures, GitHub Actions CI matrix (macos + ubuntu).
