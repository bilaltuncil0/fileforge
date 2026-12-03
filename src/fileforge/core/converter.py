"""Dönüşüm orkestrasyonu: algıla -> BFS rota -> sandbox zinciri -> teslim."""

from __future__ import annotations

import os
import shutil
import tempfile
import time
import zipfile
from collections.abc import Iterable, Sequence
from pathlib import Path

from fileforge.core.detection import detect_format, normalize_format
from fileforge.core.exceptions import ConversionError
from fileforge.core.models import (
    ConversionOutcome,
    ConversionResult,
    DetectedFormat,
    Route,
)
from fileforge.core.router import Router
from fileforge.runtime.sandbox import JobSandbox


def _ensure_no_overwrite(source: Path, destination: Path) -> None:
    """Kaynak dosya ile hedef yol aynı gerçek dosyayı gösteriyorsa işlemi engeller."""
    if source.resolve() == destination.resolve():
        raise ConversionError(f"Hedef yol kaynak dosyanın üzerine yazamaz: {destination}")


def _is_dir_target(destination: Path) -> bool:
    """Hedef yolun bir dizin olup olmadığını güvenle belirler."""
    if destination.exists():
        return destination.is_dir()
    return destination.suffix == ""


def _validate_outputs(adapter_name: str, source: Path, outputs: tuple[Path, ...]) -> None:
    for produced in outputs:
        if not produced.is_file():
            raise ConversionError(f"{adapter_name} çıktı üretmedi: {source.name}")


def _safe_arcname(arcname: str) -> str:
    """Arşiv içi adı temizler; mutlak yol ve ``..`` kaçışlarını engeller."""
    parts = [
        part for part in Path(arcname.replace("\\", "/")).parts if part not in {"/", ".", ".."}
    ]
    if not parts:
        raise ConversionError(f"Geçersiz arşiv üyesi: {arcname!r}")
    return "/".join(parts)


def write_named_archive(entries: Iterable[tuple[Path, str]], archive_path: Path) -> Path:
    """``(dosya, arşiv içi ad)`` çiftlerini atomik olarak ZIP'e yazar.

    Arşiv önce aynı dizinde geçici bir dosyaya yazılır ve ``os.replace`` ile
    yerine alır; bu sayede yarıda kesilen yazım hedef dosyayı bozmaz.
    """
    archive_path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(
        prefix=f".{archive_path.stem}-",
        suffix=".zip.tmp",
        dir=archive_path.parent,
    )
    os.close(fd)
    tmp_path = Path(tmp_name)
    try:
        with zipfile.ZipFile(tmp_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            for path, arcname in entries:
                archive.write(path, arcname=_safe_arcname(arcname))
        os.replace(tmp_path, archive_path)
    except BaseException:
        tmp_path.unlink(missing_ok=True)
        raise
    return archive_path


def write_archive(paths: Iterable[Path], archive_path: Path) -> Path:
    """Dosyaları taban adlarıyla atomik olarak ZIP'e yazar."""
    return write_named_archive(((path, Path(path).name) for path in paths), archive_path)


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
        output_stem: str | None = None,
        multi_output_prefix: str | None = None,
        engines: Sequence[str] | None = None,
    ) -> ConversionResult:
        """Dosyayı (gerekirse çok adımlı fan-out zinciriyle) dönüştürür ve teslim eder."""
        source = Path(source).expanduser()
        destination = Path(destination).expanduser()
        target = normalize_format(target)
        started = time.perf_counter()
        detected = detect_format(source)
        route = self._router.find_route(detected.format, target, only_engines=engines)

        if not (package_multi or destination.suffix.lower() == ".zip"):
            effective_stem = output_stem or source.stem
            planned = (
                destination / f"{effective_stem}.{target}"
                if _is_dir_target(destination)
                else destination
            )
            _ensure_no_overwrite(source, planned)

        sandbox = JobSandbox()
        with sandbox:
            current_files: tuple[Path, ...] = (source,)
            last_message = ""
            for index, step in enumerate(route.steps):
                if len(current_files) == 1:
                    scratch = sandbox.child(f"step-{index + 1:02d}.{step.pair.target}")
                    outcome = step.adapter.convert(
                        current_files[0],
                        scratch,
                        step.pair.source,
                        step.pair.target,
                        first_page_only=first_page_only,
                    )
                    _validate_outputs(step.adapter.name, source, outcome.outputs)
                    current_files = outcome.outputs
                    last_message = outcome.message
                    continue

                next_files: list[Path] = []
                seen_names: set[str] = set()
                for item_index, item in enumerate(current_files, start=1):
                    item_dir = sandbox.child(f"step-{index + 1:02d}-{item_index:04d}")
                    item_dir.mkdir()
                    base_stem = Path(item.stem).name
                    if base_stem in seen_names or base_stem in {"", ".", ".."}:
                        base_stem = f"page-{item_index:03d}"
                    seen_names.add(base_stem)
                    scratch = item_dir / f"{base_stem}.{step.pair.target}"
                    outcome = step.adapter.convert(
                        item,
                        scratch,
                        step.pair.source,
                        step.pair.target,
                        first_page_only=first_page_only,
                    )
                    _validate_outputs(step.adapter.name, source, outcome.outputs)
                    next_files.extend(outcome.outputs)
                    last_message = outcome.message
                current_files = tuple(next_files)

            if not current_files:  # pragma: no cover - Route boş olamaz
                raise ConversionError("Dönüşüm adımı yürütülmedi")

            if len(current_files) == 1:
                final_outcome = ConversionOutcome(produced=current_files[0], message=last_message)
            else:
                final_outcome = ConversionOutcome(
                    produced=current_files[0],
                    extra_outputs=current_files[1:],
                    message=f"{last_message}; {len(current_files)} çıktı",
                )

            output, outputs, archive = self._deliver(
                source=source,
                target=target,
                destination=destination,
                outcome=final_outcome,
                package_multi=package_multi,
                output_stem=output_stem,
                multi_output_prefix=multi_output_prefix,
            )

        engines = "+".join(route.engines)
        message = f"girdi MIME={detected.mime} ({detected.method}); {final_outcome.message}"
        if archive:
            message += f"; {len(final_outcome.outputs)} sayfa ZIP arşivinde"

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
        output_stem: str | None = None,
        multi_output_prefix: str | None = None,
    ) -> tuple[Path, list[Path], bool]:
        """Sandbox çıktılarını hedef yola/dizine/zip'e taşır."""
        effective_stem = output_stem or source.stem

        if outcome.is_multi:
            if package_multi or destination.suffix.lower() == ".zip":
                if _is_dir_target(destination):
                    archive_path = destination / f"{effective_stem}.zip"
                elif destination.suffix.lower() == ".zip":
                    archive_path = destination
                else:
                    archive_path = destination.with_suffix(".zip")
                _ensure_no_overwrite(source, archive_path)
                archive_path.parent.mkdir(parents=True, exist_ok=True)
                self._write_archive(outcome.outputs, archive_path)
                return archive_path, [archive_path], True

            if _is_dir_target(destination):
                out_dir = destination
            else:
                out_dir = destination.parent / destination.stem
            out_dir.mkdir(parents=True, exist_ok=True)

            prefix = multi_output_prefix
            if prefix is None and any(
                (out_dir / Path(item.name).name).exists() for item in outcome.outputs
            ):
                prefix = effective_stem

            delivered: list[Path] = []
            for produced in outcome.outputs:
                base_name = Path(produced.name).name
                filename = f"{prefix}-{base_name}" if prefix else base_name
                final_path = out_dir / filename
                _ensure_no_overwrite(source, final_path)
                shutil.move(str(produced), str(final_path))
                delivered.append(final_path)
            return out_dir, delivered, False

        if _is_dir_target(destination):
            final_path = destination / f"{effective_stem}.{target}"
        else:
            final_path = destination
        _ensure_no_overwrite(source, final_path)
        final_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(outcome.produced), str(final_path))
        return final_path, [final_path], False

    @staticmethod
    def _write_archive(pages: tuple[Path, ...], archive_path: Path) -> None:
        write_archive(pages, archive_path)
