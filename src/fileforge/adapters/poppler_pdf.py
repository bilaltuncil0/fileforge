"""Poppler adaptörü: PDF -> PNG (pdftoppm) ve PDF -> TXT (pdftotext)."""

from __future__ import annotations

import shutil
from pathlib import Path

from fileforge.core.exceptions import ConversionError
from fileforge.core.models import ConversionOutcome, ConversionPair, Fidelity
from fileforge.runtime.runner import run

_TIMEOUT_SECONDS = 120.0
_RENDER_DPI = "150"


class PopplerPdfAdapter:
    """PDF belgelerini raster veya düz metne çevirir."""

    name = "poppler"
    engine = "poppler-utils"
    install_hint = "sudo apt install poppler-utils"

    def is_available(self) -> bool:
        return shutil.which("pdftoppm") is not None and shutil.which("pdftotext") is not None

    def supported_pairs(self) -> list[ConversionPair]:
        return [
            ConversionPair(source="pdf", target="png", fidelity=Fidelity.HIGH, engine=self.name),
            ConversionPair(source="pdf", target="txt", fidelity=Fidelity.LOSSY, engine=self.name),
        ]

    def convert(
        self,
        source: Path,
        destination: Path,
        source_format: str,
        target_format: str,
    ) -> ConversionOutcome:
        if source_format != "pdf":
            raise ConversionError(f"Poppler adaptörü yalnızca PDF girdi alır: {source_format}")
        destination.parent.mkdir(parents=True, exist_ok=True)

        if target_format == "txt":
            run(
                [
                    "pdftotext",
                    "-layout",
                    "-enc",
                    "UTF-8",
                    str(source),
                    str(destination),
                ],
                timeout=_TIMEOUT_SECONDS,
            )
            return ConversionOutcome(produced=destination, message="pdftotext ile düz metin")

        if target_format == "png":
            prefix = destination.parent / "pdfpage"
            run(
                [
                    "pdftoppm",
                    "-png",
                    "-r",
                    _RENDER_DPI,
                    "-singlefile",
                    str(source),
                    str(prefix),
                ],
                timeout=_TIMEOUT_SECONDS,
            )
            produced = prefix.with_suffix(".png")
            if not produced.is_file():
                raise ConversionError("pdftoppm PNG çıktısı üretmedi")
            shutil.move(str(produced), str(destination))
            return ConversionOutcome(
                produced=destination,
                message=f"pdftoppm @ {_RENDER_DPI} DPI; çok sayfalı PDF'te ilk sayfa",
            )

        raise ConversionError(f"Poppler hedef formatı desteklemiyor: {target_format}")
