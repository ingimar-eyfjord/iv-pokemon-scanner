import sys
from pathlib import Path

import pytest
from pokedex import ocr, ocr_backends as ob

FIXTURE = Path(__file__).parent / "fixtures" / "appraisal_sample.png"


class _Fake:
    def __init__(self, name, available):
        self.name = name
        self._available = available
    def is_available(self):
        return self._available
    def recognize(self, image_path):
        return [("CP1234", 0.99, ())]


def test_get_backend_unknown_raises(monkeypatch):
    monkeypatch.setattr(ob, "_BACKENDS", {})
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


def test_ocr_recognize_delegates_to_selected_backend(monkeypatch):
    from pokedex import ocr, ocr_backends as ob
    fake = _Fake("rapidocr", True)
    monkeypatch.setattr(ob, "_BACKENDS", {"rapidocr": fake})
    monkeypatch.setenv("POKEDEX_OCR_BACKEND", "rapidocr")
    assert ocr.recognize("anything.png") == [("CP1234", 0.99, ())]
    assert ocr.texts("anything.png") == ["CP1234"]


# ---------------------------------------------------------------------------
# Real-engine integration tests — gated by platform + installed engine
# ---------------------------------------------------------------------------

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
