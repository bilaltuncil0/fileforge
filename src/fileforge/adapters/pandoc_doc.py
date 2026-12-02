"""Pandoc adaptörü: md/html/rst/epub/docx/odt arası belge dönüşümleri.

Bilerek TeX Live gerektiren hedefler (doğrudan PDF) sunulmaz; ``md -> pdf``
gibi hedefler Pandoc ``md -> html`` + LibreOffice ``html -> pdf`` BFS zinciriyle
çözülür.
"""

from __future__ import annotations

from pathlib import Path

from fileforge.adapters.base import BinaryEngineMixin
from fileforge.core.exceptions import ConversionError
from fileforge.core.models import ConversionOutcome, ConversionPair, Fidelity
from fileforge.runtime.runner import run

DOC_FORMATS = ("md", "html", "rst", "epub", "docx", "odt")

_READERS = {
    "md": "markdown",
    "html": "html",
    "rst": "rst",
    "epub": "epub",
    "docx": "docx",
    "odt": "odt",
}

_WRITERS = {
    "md": "markdown",
    "html": "html5",
    "rst": "rst",
    "epub": "epub3",
    "docx": "docx",
    "odt": "odt",
}

# Debian/Ubuntu pandoc paketleri veri dosyalarını gömmeden derlediği için
# docx/odt/epub yazıcıları --sandbox altında şablon okuyamıyor (kod 97).
_SANDBOX_SAFE_TARGETS = {"md", "html", "rst"}

_TIMEOUT_SECONDS = 180.0


class PandocDocAdapter(BinaryEngineMixin):
    """Pandoc ile hafif belge formatları arasında dönüşüm yapar."""

    name = "pandoc"
    engine = "pandoc"
    install_hint = "sudo apt install pandoc"

    def supported_pairs(self) -> list[ConversionPair]:
        return [
            ConversionPair(
                source=source,
                target=target,
                fidelity=Fidelity.HIGH,
                engine=self.name,
            )
            for source in DOC_FORMATS
            for target in DOC_FORMATS
            if source != target
        ]

    def build_command(
        self,
        source: Path,
        destination: Path,
        source_format: str,
        target_format: str,
    ) -> list[str]:
        """Test edilebilir, güvenli pandoc argüman listesi üretir."""
        reader = _READERS.get(source_format)
        writer = _WRITERS.get(target_format)
        if reader is None or writer is None:
            raise ConversionError(
                f"Pandoc formatı desteklemiyor: {source_format} -> {target_format}"
            )
        command = [
            "pandoc",
            str(source),
            "-f",
            reader,
            "-t",
            writer,
            "-o",
            str(destination),
        ]
        if target_format in _SANDBOX_SAFE_TARGETS:
            command.insert(1, "--sandbox")
        if target_format == "html":
            command.append("--standalone")
        return command

    def convert(
        self,
        source: Path,
        destination: Path,
        source_format: str,
        target_format: str,
        *,
        first_page_only: bool = False,
    ) -> ConversionOutcome:
        destination.parent.mkdir(parents=True, exist_ok=True)
        run(
            self.build_command(
                source.resolve(), destination.resolve(), source_format, target_format
            ),
            timeout=_TIMEOUT_SECONDS,
            cwd=destination.parent,
        )
        if not destination.is_file():
            raise ConversionError("Pandoc çıktı üretmedi")
        return ConversionOutcome(
            produced=destination,
            message=f"pandoc {source_format} -> {target_format}",
        )
