"""Typer tabanlı FileForge CLI: convert, doctor, formats."""

from __future__ import annotations

import shutil
import time
from pathlib import Path
from typing import Annotated

import typer

from fileforge import __version__
from fileforge.core.detection import FORMAT_TO_MIME, detect_format, normalize_format
from fileforge.core.exceptions import FileForgeError, UnsupportedFormatError
from fileforge.core.models import ConversionResult
from fileforge.core.registry import build_default_registry
from fileforge.core.router import Router
from fileforge.runtime.sandbox import JobSandbox

app = typer.Typer(
    name="fileforge",
    help="Yerel, güvenli, eklenti tabanlı dosya dönüştürücü.",
    no_args_is_help=True,
    add_completion=False,
)


def _version_callback(value: bool) -> None:
    if value:
        typer.echo(f"fileforge {__version__}")
        raise typer.Exit()


@app.callback()
def main(
    version: Annotated[
        bool,
        typer.Option(
            "--version",
            "-V",
            help="Sürümü göster.",
            callback=_version_callback,
            is_eager=True,
        ),
    ] = False,
) -> None:
    """FileForge komut satırı arayüzü."""


def _convert_one(
    router: Router,
    source: Path,
    target: str,
    destination: Path,
) -> ConversionResult:
    """Tek dosyayı algıla, rotayı çöz ve sandbox içinde dönüştür."""
    started = time.perf_counter()
    detected = detect_format(source)
    route = router.find_route(detected.format, target)

    destination.parent.mkdir(parents=True, exist_ok=True)
    sandbox = JobSandbox()
    with sandbox:
        scratch = sandbox.child(f"output.{target}")
        outcome = route.adapter.convert(
            source=source,
            destination=scratch,
            source_format=detected.format,
            target_format=target,
        )
        produced = outcome.produced
        if not produced.is_file():
            raise UnsupportedFormatError(f"{route.adapter.name} çıktı üretmedi: {source.name}")
        shutil.move(str(produced), str(destination))

    return ConversionResult(
        success=True,
        source=source,
        output=destination,
        source_format=detected.format,
        target_format=target,
        fidelity=route.pair.fidelity,
        engine=route.adapter.name,
        message=f"girdi MIME={detected.mime} ({detected.method}); {outcome.message}",
        duration_seconds=round(time.perf_counter() - started, 3),
    )


def _resolve_destination(source: Path, target: str, output: Path | None) -> Path:
    if output is None:
        return source.with_suffix(f".{target}")
    if output.is_dir() or output.suffix == "":
        return output / f"{source.stem}.{target}"
    return output


@app.command()
def convert(
    input_path: Annotated[
        Path,
        typer.Argument(metavar="GIRDI", help="Dönüştürülecek dosya veya klasör."),
    ],
    target: Annotated[
        str,
        typer.Option("--to", "-t", metavar="FORMAT", help="Hedef format, örn. pdf, png, txt."),
    ],
    output: Annotated[
        Path | None,
        typer.Option("--output", "-o", metavar="CIKTI", help="Çıktı dosyası veya klasörü."),
    ] = None,
) -> None:
    """Tek dosyayı veya bir klasördeki tüm desteklenen dosyaları dönüştürür."""
    target = normalize_format(target)
    if target not in FORMAT_TO_MIME:
        raise typer.BadParameter(f"Bilinmeyen hedef format: {target}")

    source_path = input_path.expanduser()
    if not source_path.exists():
        raise typer.BadParameter(f"Girdi bulunamadı: {source_path}")

    registry = build_default_registry()
    router = Router(registry)

    if source_path.is_dir():
        if output is not None and output.exists() and not output.is_dir():
            raise typer.BadParameter(f"Klasör girdisinde çıktı bir dizin olmalı: {output}")
        out_dir = output.expanduser() if output is not None else source_path / f"converted_{target}"
        out_dir.mkdir(parents=True, exist_ok=True)
        files = sorted(p for p in source_path.iterdir() if p.is_file())
        if not files:
            typer.echo(f"Klasörde dosya yok: {source_path}", err=True)
            raise typer.Exit(code=1)
        ok = 0
        failed = 0
        for item in files:
            try:
                result = _convert_one(
                    router, item, target, _resolve_destination(item, target, out_dir)
                )
            except FileForgeError as exc:
                failed += 1
                typer.echo(f"[HATA] {item.name}: {exc}", err=True)
            else:
                ok += 1
                _print_result(result)
        typer.echo(f"\nTamamlandı: {ok} başarılı, {failed} başarısız -> {out_dir}")
        raise typer.Exit(code=0 if failed == 0 else 1)

    destination = _resolve_destination(source_path, target, output)
    try:
        result = _convert_one(router, source_path, target, destination)
    except FileForgeError as exc:
        typer.echo(f"Hata: {exc}", err=True)
        raise typer.Exit(code=1) from exc

    _print_result(result)


def _print_result(result: ConversionResult) -> None:
    fidelity = result.fidelity.value if result.fidelity else "-"
    typer.echo(
        f"[OK] {result.source.name} -> {result.output} "
        f"| fidelity={fidelity} | engine={result.engine} "
        f"| {result.duration_seconds:.3f}s"
    )
    if result.message:
        typer.echo(f"     {result.message}")


@app.command()
def doctor() -> None:
    """Kurulu ve eksik motorları, kurulum önerileriyle listeler."""
    registry = build_default_registry()
    statuses = registry.engine_statuses()

    headers = ("EKLENTI", "MOTOR", "DURUM", "KURULUM")
    rows = [
        (
            status.adapter,
            status.engine,
            "kurulu" if status.available else "EKSIK",
            "-" if status.available else status.install_hint,
        )
        for status in statuses
    ]
    widths = [max(len(headers[i]), *(len(row[i]) for row in rows)) for i in range(4)]

    def _format(row: tuple[str, str, str, str]) -> str:
        return "  ".join(cell.ljust(widths[i]) for i, cell in enumerate(row)).rstrip()

    typer.echo(_format(headers))
    typer.echo("  ".join("-" * width for width in widths))
    for row in rows:
        typer.echo(_format(row))

    missing = [s.engine for s in statuses if not s.available]
    typer.echo("")
    if missing:
        typer.echo(f"Eksik motorlar: {', '.join(missing)}")
        typer.echo("Eksik motorlar uygulamayı çökertmez; ilgili dönüşümler devre dışıdır.")
    else:
        typer.echo("Tüm motorlar kurulu.")


@app.command()
def formats() -> None:
    """Desteklenen dönüşüm çiftlerini ve fidelity etiketlerini listeler."""
    registry = build_default_registry()
    pairs = registry.all_pairs()
    available = {s.adapter: s.available for s in registry.engine_statuses()}

    headers = ("KAYNAK", "HEDEF", "FIDELITY", "MOTOR", "DURUM")
    rows = [
        (
            pair.source,
            pair.target,
            pair.fidelity.value,
            pair.engine,
            "aktif" if available.get(pair.engine, False) else "motor yok",
        )
        for pair in pairs
    ]
    widths = [max(len(headers[i]), *(len(row[i]) for row in rows)) for i in range(len(headers))]

    def _format(row: tuple[str, ...]) -> str:
        return "  ".join(cell.ljust(widths[i]) for i, cell in enumerate(row)).rstrip()

    typer.echo(_format(headers))
    typer.echo("  ".join("-" * width for width in widths))
    for row in rows:
        typer.echo(_format(row))
    typer.echo(f"\nToplam {len(rows)} doğrudan dönüşüm rotası (Faz 1).")


if __name__ == "__main__":
    app()
