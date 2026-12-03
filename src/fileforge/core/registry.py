"""Eklenti kaydı ve sistem bağımlılığı kontrolü."""

from __future__ import annotations

import shutil
from collections.abc import Iterable

from fileforge.adapters.base import ConverterAdapter
from fileforge.core.models import ConversionPair, EngineStatus


class AdapterRegistry:
    """Dönüştürücü eklentilerini kaydeder ve sorgular."""

    def __init__(self, adapters: Iterable[ConverterAdapter] | None = None) -> None:
        self._adapters: list[ConverterAdapter] = []
        for adapter in adapters or ():
            self.register(adapter)

    def register(self, adapter: ConverterAdapter) -> None:
        if any(existing.name == adapter.name for existing in self._adapters):
            raise ValueError(f"Eklenti zaten kayıtlı: {adapter.name}")
        self._adapters.append(adapter)

    @property
    def adapters(self) -> tuple[ConverterAdapter, ...]:
        return tuple(self._adapters)

    def all_pairs(self) -> list[ConversionPair]:
        pairs: list[ConversionPair] = []
        for adapter in self._adapters:
            pairs.extend(adapter.supported_pairs())
        return sorted(pairs, key=lambda p: (p.engine, p.source, p.target))

    def find_pairs(self, source: str, target: str) -> list[tuple[ConverterAdapter, ConversionPair]]:
        """Belirli bir kaynak->hedef için tüm eşleşen eklentileri döndürür."""
        matches: list[tuple[ConverterAdapter, ConversionPair]] = []
        for adapter in self._adapters:
            for pair in adapter.supported_pairs():
                if pair.source == source and pair.target == target:
                    matches.append((adapter, pair))
        return matches

    def engine_statuses(self) -> list[EngineStatus]:
        return [
            EngineStatus(
                adapter=adapter.name,
                engine=adapter.engine,
                available=adapter.is_available(),
                install_hint=adapter.install_hint,
            )
            for adapter in self._adapters
        ]

    def is_engine_available(self, name: str) -> bool:
        return shutil.which(name) is not None


def build_default_registry() -> AdapterRegistry:
    """Varsayılan eklentiler: Pillow, LibreOffice, Poppler, FFmpeg, Pandoc, Tesseract."""
    from fileforge.adapters.ffmpeg_media import FFmpegMediaAdapter
    from fileforge.adapters.libreoffice import LibreOfficeAdapter
    from fileforge.adapters.pandoc_doc import PandocDocAdapter
    from fileforge.adapters.pillow_img import PillowImageAdapter
    from fileforge.adapters.poppler_pdf import PopplerPdfAdapter
    from fileforge.adapters.tesseract_ocr import TesseractOcrAdapter

    return AdapterRegistry(
        [
            PillowImageAdapter(),
            LibreOfficeAdapter(),
            PopplerPdfAdapter(),
            FFmpegMediaAdapter(),
            PandocDocAdapter(),
            TesseractOcrAdapter(),
        ]
    )
