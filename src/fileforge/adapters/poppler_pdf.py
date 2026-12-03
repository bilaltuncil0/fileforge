"""Poppler adaptörü: PDF -> PNG (tek/çok sayfa) ve PDF -> TXT."""

from __future__ import annotations

import re
import shutil
from pathlib import Path

from fileforge.core.exceptions import ConversionError
from fileforge.core.models import ConversionOutcome, ConversionPair, Fidelity
from fileforge.runtime.runner import run

_TIMEOUT_SECONDS = 120.0
_RENDER_DPI = "150"


def _page_number(path: Path) -> int:
    match = re.search(r"(\d+)$", path.stem)
    return int(match.group(1)) if match else 0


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
        *,
        first_page_only: bool = False,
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
                    str(source.resolve()),
                    str(destination.resolve()),
                ],
                timeout=_TIMEOUT_SECONDS,
                cwd=destination.parent,
            )
            if not destination.is_file() or destination.stat().st_size == 0:
                raise ConversionError(
                    "PDF içinden metin çıkarılamadı (dosya boş veya yalnızca taranmış olabilir); "
                    "taranmış PDF için OCR motorunu deneyin: --engine tesseract"
                )
            return ConversionOutcome(produced=destination, message="pdftotext ile düz metin")

        if target_format == "png":
            return self._pdf_to_png(source, destination, first_page_only=first_page_only)

        raise ConversionError(f"Poppler hedef formatı desteklemiyor: {target_format}")

    def _pdf_to_png(
        self, source: Path, destination: Path, *, first_page_only: bool
    ) -> ConversionOutcome:
        render_dir = destination.parent / f"{destination.stem}_pages"
        render_dir.mkdir(parents=True, exist_ok=True)
        prefix = render_dir / "page"

        command = ["pdftoppm", "-png", "-r", _RENDER_DPI]
        if first_page_only:
            command.append("-singlefile")
        command.extend([str(source.resolve()), str(prefix.resolve())])
        run(command, timeout=_TIMEOUT_SECONDS, cwd=render_dir)

        generated = sorted(render_dir.glob("page*.png"), key=_page_number)
        if not generated:
            raise ConversionError("pdftoppm PNG çıktısı üretmedi")

        if first_page_only or len(generated) == 1:
            shutil.move(str(generated[0]), str(destination))
            return ConversionOutcome(
                produced=destination,
                message=f"pdftoppm @ {_RENDER_DPI} DPI; tek PNG",
            )

        normalized: list[Path] = []
        for index, page in enumerate(generated, start=1):
            target = render_dir / f"page-{index:03d}.png"
            page.rename(target)
            normalized.append(target)

        return ConversionOutcome(
            produced=normalized[0],
            extra_outputs=tuple(normalized[1:]),
            message=f"pdftoppm @ {_RENDER_DPI} DPI; {len(normalized)} sayfa",
        )
