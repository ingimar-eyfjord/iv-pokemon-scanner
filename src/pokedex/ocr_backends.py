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
        return [(text, conf, tuple(bbox))
                for text, conf, bbox in ocrmac.OCR(str(image_path)).recognize()]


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
    """`POKEDEX_OCR_BACKEND` overrides; else first available in preference order.

    Note: a forced backend (via the env var) is returned WITHOUT an `is_available()` check —
    an unavailable forced backend will fail later at `recognize()`.
    """
    forced = os.environ.get("POKEDEX_OCR_BACKEND")
    if forced:
        return get_backend(forced)
    for name in _PREFERENCE:
        b = _BACKENDS.get(name)
        if b is not None and b.is_available():
            return b
    raise RuntimeError("no OCR backend available — install ocrmac or rapidocr-onnxruntime")
