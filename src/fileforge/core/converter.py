"""Dönüşüm orkestrasyonu: algıla -> BFS rota -> sandbox zinciri -> teslim."""

from __future__ import annotations

import shutil
import time
import zipfile
from pathlib import Path

from fileforge.core.detection import detect_format, normalize_format
from fileforge.core.exceptions import ConversionError, UnsupportedFormatError
from fileforge.core.models import (
    ConversionOutcome,
    ConversionResult,
    DetectedFormat,
    Route,
)
from fileforge.core.router import Router
from fileforge.runtime.sandbox import JobSandbox


class ConversionService:
    """CLI ve Web UI tarafından paylaşılan dönüşüm servisi."""

    def __init__(self, router: Router) -> None:
        self._router = router

    @property
    def router(self) -> Router:
        return self._router

    def inspect(self, source: Path) -> tuple[DetectedFormat, list[Route]]:
        """Dosyanın gerçek formatını ve ulaşılabilir BFS rotalarını döndürür."""
        detected = detect_format(source)
        return detected, self._router.discover_routes(detected.format)

    def convert(
        self,
        source: Path,
        target: str,
        destination: Path,
        *,
        first_page_only: bool = False,
        package_multi: bool = False,
    ) -> ConversionResult:
        """Dosyayı (gerekirse zincirleme) dönüştürür ve çıktıyı teslim eder."""
        source = Path(source).expanduser()
        destination = Path(destination).expanduser()
        target = normalize_format(target)
        started = time.perf_counter()
        detected = detect_format(source)
        route = self._router.find_route(detected.format, target)

        sandbox = JobSandbox()
        with sandbox:
            current = source
            final_outcome: ConversionOutcome | None = None
            for index, step in enumerate(route.steps):
                is_last = index == len(route.steps) - 1
                scratch = sandbox.child(f"step-{index + 1:02d}.{step.pair.target}")
                outcome = step.adapter.convert(
                    current,
                    scratch,
                    step.pair.source,
                    step.pair.target,
                    first_page_only=first_page_only if is_last else True,
                )
                produced = outcome.produced
                if not produced.is_file():
                    raise UnsupportedFormatError(
                        f"{step.adapter.name} çıktı üretmedi: {source.name}"
                    )
                if not is_last and outcome.is_multi:
                    raise ConversionError(
                        "Zincirde ara adım çoklu çıktı üretti; bu kombinasyon desteklenmiyor"
                    )
                current = produced
                final_outcome = outcome

            if final_outcome is None:  # pragma: no cover - Route boş olamaz
                raise ConversionError("Dönüşüm adımı yürütülmedi")

            output, outputs, archive = self._deliver(
                source=source,
                target=target,
                destination=destination,
                outcome=final_outcome,
                package_multi=package_multi,
            )

        engines = "+".join(route.engines)
        message = f"girdi MIME={detected.mime} ({detected.method}); {final_outcome.message}"
        if archive:
            message += f"; {len(outputs)} sayfa ZIP arşivinde"

        return ConversionResult(
            success=True,
            source=source,
            output=output,
            source_format=detected.format,
            target_format=target,
            fidelity=route.fidelity,
            engine=engines,
            message=message,
            duration_seconds=round(time.perf_counter() - started, 3),
            route=route.chain,
            outputs=outputs,
            is_archive=archive,
        )

    def _deliver(
        self,
        *,
        source: Path,
        target: str,
        destination: Path,
        outcome: ConversionOutcome,
        package_multi: bool,
    ) -> tuple[Path, list[Path], bool]:
        """Sandbox çıktılarını hedef yola/dizine/zip'e taşır."""
        if outcome.is_multi:
            if package_multi or destination.suffix.lower() == ".zip":
                archive_path = (
                    destination
                    if destination.suffix.lower() == ".zip"
                    else destination.with_suffix(".zip")
                )
                archive_path.parent.mkdir(parents=True, exist_ok=True)
                self._write_archive(outcome.outputs, archive_path)
                return archive_path, [archive_path], True

            if destination.is_dir() or destination.suffix == "":
                out_dir = destination
            else:
                out_dir = destination.parent / destination.stem
            out_dir.mkdir(parents=True, exist_ok=True)
            delivered: list[Path] = []
            for produced in outcome.outputs:
                final_path = out_dir / Path(produced.name).name
                shutil.move(str(produced), str(final_path))
                delivered.append(final_path)
            return out_dir, delivered, False

        if destination.is_dir() or destination.suffix == "":
            final_path = destination / f"{source.stem}.{target}"
        else:
            final_path = destination
        final_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(outcome.produced), str(final_path))
        return final_path, [final_path], False

    @staticmethod
    def _write_archive(pages: tuple[Path, ...], archive_path: Path) -> None:
        with zipfile.ZipFile(archive_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            for page in pages:
                # Dosya adı enjeksiyonunu engelle: yalnızca taban adı arşivlenir.
                archive.write(page, arcname=Path(page.name).name)
