"""ConverterAdapter protokolü: tüm eklentilerin uyduğu sözleşme."""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Protocol, runtime_checkable

from fileforge.core.models import ConversionOutcome, ConversionPair


@runtime_checkable
class ConverterAdapter(Protocol):
    """Bir dönüşüm motorunun standart arayüzü."""

    name: str
    engine: str
    install_hint: str

    def is_available(self) -> bool:
        """Motor sistemde kullanılabilir mi?"""
        ...

    def supported_pairs(self) -> list[ConversionPair]:
        """Bu eklentinin sunduğu yönlü dönüşümler ve fidelity etiketleri."""
        ...

    def convert(
        self,
        source: Path,
        destination: Path,
        source_format: str,
        target_format: str,
        *,
        first_page_only: bool = False,
    ) -> ConversionOutcome:
        """``source`` dosyasını ``destination`` yoluna dönüştürür.

        ``destination`` çağıran tarafından sandbox içinde verilir.
        ``first_page_only`` yalnızca çok sayfalı çıktı üretebilen adaptörlerde
        (PDF -> PNG) anlamlıdır; diğerleri yok sayar.
        """
        ...


class BinaryEngineMixin:
    """PATH üzerindeki bir ikiliyi kontrol eden yardımcı karışım."""

    engine: str

    @property
    def engine_binary(self) -> str:
        return self.engine.split()[0]

    def is_available(self) -> bool:
        return shutil.which(self.engine_binary) is not None
