"""Typer tabanlı FileForge CLI: convert, doctor, formats, web."""

from __future__ import annotations

from collections import Counter
from pathlib import Path
from typing import Annotated

import typer

from fileforge import __version__
from fileforge.core.converter import ConversionService
from fileforge.core.detection import FORMAT_TO_MIME, normalize_format
from fileforge.core.exceptions import FileForgeError
from fileforge.core.models import ConversionResult
from fileforge.core.registry import build_default_registry
from fileforge.core.router import Router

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


def _default_destination(source: Path, target: str) -> Path:
    return source.with_suffix(f".{target}")


def _directory_base_name(
    *,
    item: Path,
    out_dir: Path,
    target: str,
    package_multi: bool,
    collides: bool,
    used: set[str],
) -> str:
    ext = item.suffix.lstrip(".")
    base = f"{item.stem}_{ext}" if (collides and ext) else item.stem
    suffix = ".zip" if package_multi else f".{target}"
    candidate = base
    counter = 2
    while f"{candidate}{suffix}" in used or (out_dir / f"{candidate}{suffix}").exists():
        candidate = f"{base}_{counter}"
        counter += 1
    used.add(f"{candidate}{suffix}")
    return candidate


def _print_result(result: ConversionResult) -> None:
    fidelity = result.fidelity.value if result.fidelity else "-"
    chain = " -> ".join(result.route) if result.route else result.source_format
    typer.echo(
        f"[OK] {result.source.name} -> {result.output} "
        f"| fidelity={fidelity} | rota={chain} | motor={result.engine} "
        f"| {result.duration_seconds:.3f}s"
    )
    if len(result.outputs) > 1:
        typer.echo(f"     {len(result.outputs)} dosya üretildi: {result.output}")
    if result.message:
        typer.echo(f"     {result.message}")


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
    first_page_only: Annotated[
        bool,
        typer.Option(
            "--first-page-only",
            help="Çok sayfalı PDF -> PNG dönüşümünde yalnızca ilk sayfayı üret.",
        ),
    ] = False,
    package_multi: Annotated[
        bool,
        typer.Option("--zip", help="Çoklu çıktıyı ZIP arşivi olarak paketle."),
    ] = False,
    engines: Annotated[
        list[str] | None,
        typer.Option(
            "--engine",
            "-e",
            metavar="MOTOR",
            help=(
                "Rotayı yalnızca bu motorla sınırlandırır (tekrar edilebilir); "
                "taranmış PDF/görsel için: --engine tesseract"
            ),
        ),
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
    service = ConversionService(Router(registry))
    engine_filter = [item.strip() for item in engines or [] if item.strip()] or None

    def _run(
        item: Path,
        destination: Path,
        *,
        output_stem: str | None = None,
        multi_output_prefix: str | None = None,
    ) -> ConversionResult:
        return service.convert(
            item,
            target,
            destination,
            first_page_only=first_page_only,
            package_multi=package_multi,
            output_stem=output_stem,
            multi_output_prefix=multi_output_prefix,
            engines=engine_filter,
        )

    if source_path.is_dir():
        if output is not None and output.exists() and not output.is_dir():
            raise typer.BadParameter(f"Klasör girdisinde çıktı bir dizin olmalı: {output}")
        out_dir = output.expanduser() if output is not None else source_path / f"converted_{target}"
        out_dir.mkdir(parents=True, exist_ok=True)
        files = sorted(p for p in source_path.iterdir() if p.is_file())
        if not files:
            typer.echo(f"Klasörde dosya yok: {source_path}", err=True)
            raise typer.Exit(code=1)
        stem_counts = Counter(p.stem for p in files)
        used_names: set[str] = set()
        ok = 0
        failed = 0
        for item in files:
            base_name = _directory_base_name(
                item=item,
                out_dir=out_dir,
                target=target,
                package_multi=package_multi,
                collides=stem_counts[item.stem] > 1,
                used=used_names,
            )
            try:
                result = _run(
                    item,
                    out_dir,
                    output_stem=base_name,
                    multi_output_prefix=base_name,
                )
            except FileForgeError as exc:
                failed += 1
                typer.echo(f"[HATA] {item.name}: {exc}", err=True)
            else:
                ok += 1
                _print_result(result)
        typer.echo(f"\nTamamlandı: {ok} başarılı, {failed} başarısız -> {out_dir}")
        raise typer.Exit(code=0 if failed == 0 else 1)

    destination = (
        output.expanduser() if output is not None else _default_destination(source_path, target)
    )
    try:
        result = _run(source_path, destination)
    except FileForgeError as exc:
        typer.echo(f"Hata: {exc}", err=True)
        raise typer.Exit(code=1) from exc

    _print_result(result)


def _render_table(headers: tuple[str, ...], rows: list[tuple[str, ...]]) -> list[str]:
    if not rows:
        return []
    widths = [
        max(len(headers[index]), *(len(row[index]) for row in rows))
        for index in range(len(headers))
    ]
    lines = [
        "  ".join(cell.ljust(widths[index]) for index, cell in enumerate(headers)).rstrip(),
        "  ".join("-" * width for width in widths),
    ]
    for row in rows:
        lines.append(
            "  ".join(cell.ljust(widths[index]) for index, cell in enumerate(row)).rstrip()
        )
    return lines


@app.command()
def doctor() -> None:
    """Kurulu ve eksik motorları, kurulum önerileriyle listeler."""
    registry = build_default_registry()
    statuses = registry.engine_statuses()

    rows = [
        (
            status.adapter,
            status.engine,
            "kurulu" if status.available else "EKSIK",
            "-" if status.available else status.install_hint,
        )
        for status in statuses
    ]
    for line in _render_table(("EKLENTI", "MOTOR", "DURUM", "KURULUM"), rows):
        typer.echo(line)

    missing = [status.engine for status in statuses if not status.available]
    typer.echo("")
    if missing:
        typer.echo(f"Eksik motorlar: {', '.join(missing)}")
        typer.echo("Eksik motorlar uygulamayı çökertmez; ilgili dönüşümler devre dışıdır.")
    else:
        typer.echo("Tüm motorlar kurulu.")


@app.command()
def formats() -> None:
    """Doğrudan dönüşüm çiftlerini ve BFS zincirleme rotalarını listeler."""
    registry = build_default_registry()
    router = Router(registry)
    statuses = {status.adapter: status.available for status in registry.engine_statuses()}

    typer.echo("DOĞRUDAN DÖNÜŞÜMLER")
    direct_rows = [
        (
            pair.source,
            pair.target,
            pair.fidelity.value,
            pair.engine,
            "aktif" if statuses.get(pair.engine, False) else "motor yok",
        )
        for pair in registry.all_pairs()
    ]
    for line in _render_table(("KAYNAK", "HEDEF", "FIDELITY", "MOTOR", "DURUM"), direct_rows):
        typer.echo(line)
    typer.echo(f"\nToplam {len(direct_rows)} doğrudan dönüşüm.\n")

    chained = [route for route in router.all_routes() if not route.is_direct]
    typer.echo("ZINCIRLI ROTALAR (BFS)")
    chain_rows = [
        (
            route.chain[0],
            route.chain[-1],
            route.chain_label,
            route.fidelity.value,
            "aktif" if route.available else f"motor yok: {', '.join(route.missing_engines)}",
        )
        for route in chained
    ]
    if chain_rows:
        for line in _render_table(("KAYNAK", "HEDEF", "ZINCIR", "FIDELITY", "DURUM"), chain_rows):
            typer.echo(line)
    else:
        typer.echo("(zincirleme rota bulunamadı)")
    typer.echo(f"\nToplam {len(chain_rows)} zincirleme rota (Faz 2).")


@app.command()
def web(
    host: Annotated[
        str,
        typer.Option("--host", help="Dinlenecek adres (varsayılan yerel)."),
    ] = "127.0.0.1",
    port: Annotated[
        int,
        typer.Option("--port", help="Dinlenecek port."),
    ] = 8765,
) -> None:
    """Yerel sürükle-bırak Web arayüzünü başlatır."""
    import uvicorn

    from fileforge.interfaces.web import create_app

    typer.echo(f"FileForge Web UI: http://{host}:{port}  (durdurmak için Ctrl+C)")
    uvicorn.run(create_app(), host=host, port=port, log_level="info")


if __name__ == "__main__":
    app()
