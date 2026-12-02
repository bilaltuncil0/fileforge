"""LibreOffice headless adaptörü: Ofis belgeleri -> PDF.

Kural: eşzamanlı çalışmalarda profil kilidini önlemek için her iş kendi
``-env:UserInstallation=file://<benzersiz_dizin>`` profilini kullanır.
"""

from __future__ import annotations

import shutil
from pathlib import Path

from fileforge.adapters.base import BinaryEngineMixin
from fileforge.core.exceptions import ConversionError
from fileforge.core.models import ConversionOutcome, ConversionPair, Fidelity
from fileforge.runtime.runner import run

OFFICE_FORMATS = (
    "doc",
    "docx",
    "odt",
    "rtf",
    "xls",
    "xlsx",
    "ods",
    "ppt",
    "pptx",
    "odp",
    "txt",
    "html",
)

_TIMEOUT_SECONDS = 180.0


class LibreOfficeAdapter(BinaryEngineMixin):
    """Ofis formatlarını PDF'e çevirir."""

    name = "libreoffice"
    engine = "soffice"
    install_hint = "sudo apt install libreoffice"

    def supported_pairs(self) -> list[ConversionPair]:
        return [
            ConversionPair(
                source=source,
                target="pdf",
                fidelity=Fidelity.BEST_EFFORT if source == "txt" else Fidelity.HIGH,
                engine=self.name,
            )
            for source in OFFICE_FORMATS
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
        if target_format != "pdf":
            raise ConversionError(f"LibreOffice adaptörü yalnızca PDF üretir: {target_format}")

        job_dir = destination.parent
        job_dir.mkdir(parents=True, exist_ok=True)
        profile_dir = job_dir / "lo_profile"
        out_dir = job_dir / "lo_out"
        profile_dir.mkdir()
        out_dir.mkdir()

        run(
            [
                self.engine_binary,
                "--headless",
                "--norestore",
                "--nologo",
                "--nodefault",
                "--nolockcheck",
                f"-env:UserInstallation={profile_dir.resolve().as_uri()}",
                "--convert-to",
                "pdf",
                "--outdir",
                str(out_dir.resolve()),
                str(source.resolve()),
            ],
            timeout=_TIMEOUT_SECONDS,
            cwd=job_dir,
        )

        produced = out_dir / f"{source.stem}.pdf"
        if not produced.is_file():
            candidates = sorted(out_dir.glob("*.pdf"))
            if not candidates:
                raise ConversionError("LibreOffice PDF çıktısı üretmedi")
            produced = candidates[0]

        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(produced), str(destination))
        return ConversionOutcome(
            produced=destination,
            message="LibreOffice headless (izole kullanıcı profili)",
        )
