"""Kayıt ve yönlendirme birim testleri."""

from __future__ import annotations

from pathlib import Path

import pytest

from fileforge.core.exceptions import MissingEngineError, UnsupportedFormatError
from fileforge.core.models import ConversionOutcome, ConversionPair, Fidelity
from fileforge.core.registry import AdapterRegistry, build_default_registry
from fileforge.core.router import Router


class FakeAdapter:
    def __init__(self, name: str = "fake", available: bool = True) -> None:
        self.name = name
        self.engine = name
        self.install_hint = "pip install fake"
        self._available = available

    def is_available(self) -> bool:
        return self._available

    def supported_pairs(self) -> list[ConversionPair]:
        return [
            ConversionPair(source="a", target="b", fidelity=Fidelity.LOSSLESS, engine=self.name)
        ]

    def convert(
        self,
        source: Path,
        destination: Path,
        source_format: str,
        target_format: str,
        *,
        first_page_only: bool = False,
    ) -> ConversionOutcome:
        destination.write_bytes(b"x")
        return ConversionOutcome(produced=destination)


def test_register_and_find_pairs() -> None:
    registry = AdapterRegistry([FakeAdapter()])
    matches = registry.find_pairs("a", "b")
    assert len(matches) == 1
    assert matches[0][0].name == "fake"
    assert matches[0][1].fidelity is Fidelity.LOSSLESS
    assert registry.find_pairs("a", "z") == []


def test_duplicate_registration_rejected() -> None:
    registry = AdapterRegistry([FakeAdapter("dup")])
    with pytest.raises(ValueError):
        registry.register(FakeAdapter("dup"))


def test_router_resolves_direct_route() -> None:
    route = Router(AdapterRegistry([FakeAdapter()])).find_route("a", "b")
    assert route.pair.target == "b"
    assert route.pair.engine == "fake"


def test_router_unsupported_raises() -> None:
    router = Router(AdapterRegistry([FakeAdapter()]))
    with pytest.raises(UnsupportedFormatError):
        router.find_route("a", "zzz")


def test_router_missing_engine_raises() -> None:
    router = Router(AdapterRegistry([FakeAdapter(available=False)]))
    with pytest.raises(MissingEngineError):
        router.find_route("a", "b")


def test_default_registry_contains_phase2_engines() -> None:
    registry = build_default_registry()
    names = {adapter.name for adapter in registry.adapters}
    assert names == {"pillow", "libreoffice", "poppler", "ffmpeg", "pandoc", "tesseract"}
    pairs = registry.all_pairs()
    assert any(p.source == "png" and p.target == "jpg" for p in pairs)
    assert any(p.source == "docx" and p.target == "pdf" for p in pairs)
    assert any(p.source == "pdf" and p.target == "txt" for p in pairs)
    assert any(p.source == "mp4" and p.target == "mp3" for p in pairs)
    assert any(p.source == "md" and p.target == "docx" for p in pairs)
    assert any(p.source == "png" and p.target == "txt" for p in pairs)
    assert any(p.source == "pdf" and p.target == "md" for p in pairs)
    statuses = registry.engine_statuses()
    assert {s.adapter for s in statuses} == names


def test_ocr_pair_can_be_forced_and_default_pdf_txt_stays_poppler() -> None:
    router = Router(build_default_registry())
    default = router.find_route("pdf", "txt", require_available=False)
    assert default.pair.engine == "poppler"

    ocr = router.find_route("pdf", "txt", require_available=False, only_engines=["tesseract"])
    assert ocr.pair.engine == "tesseract"
    assert ocr.fidelity is Fidelity.BEST_EFFORT


def test_engine_filter_without_matching_route_raises() -> None:
    router = Router(build_default_registry())
    with pytest.raises(UnsupportedFormatError):
        router.find_route("png", "jpg", require_available=False, only_engines=["pandoc"])
