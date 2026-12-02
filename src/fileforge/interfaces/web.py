"""Yerel FastAPI Web arayüzü.

Güvenlik varsayılanları:
- yalnızca aynı kaynak (CORS eklenmez), varsayılan host ``127.0.0.1``,
- yükleme boyutu ``FILEFORGE_MAX_UPLOAD_MB`` (varsayılan 100 MB) ile sınırlı,
- dosya adları ``Path(name).name`` ile temizlenir,
- geçici iş dizinleri yanıt gönderildikten sonra ``BackgroundTask`` ile silinir.
"""

from __future__ import annotations

import os
import re
import shutil
import tempfile
from pathlib import Path
from typing import Annotated
from urllib.parse import urlparse

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.background import BackgroundTask
from starlette.concurrency import run_in_threadpool

from fileforge import __version__
from fileforge.core.converter import ConversionService
from fileforge.core.detection import FORMAT_TO_MIME, normalize_format
from fileforge.core.exceptions import (
    ConversionError,
    ConversionTimeoutError,
    FileForgeError,
    InvalidInputError,
    MissingEngineError,
    PathTraversalError,
    UnsupportedFormatError,
)
from fileforge.core.registry import AdapterRegistry, build_default_registry
from fileforge.core.router import Router

STATIC_DIR = Path(__file__).resolve().parent / "static"
DEFAULT_MAX_UPLOAD_MB = 100
_CHUNK_SIZE = 1024 * 1024
_CONTROL_CHARS = re.compile(r"[\x00-\x1f\x7f]")
_LOCAL_HOSTS = {"127.0.0.1", "localhost", "[::1]", "::1"}


def _extract_hostname(host_header: str) -> str:
    value = host_header.strip().lower()
    if value.startswith("["):
        end = value.find("]")
        return value[: end + 1] if end != -1 else value
    return value.split(":", 1)[0]


def _resolve_limit_mb(max_upload_mb: int | None) -> int:
    if max_upload_mb is not None:
        return max_upload_mb
    raw = os.environ.get("FILEFORGE_MAX_UPLOAD_MB", str(DEFAULT_MAX_UPLOAD_MB))
    try:
        return max(1, int(raw))
    except ValueError:
        return DEFAULT_MAX_UPLOAD_MB


def _sanitize_filename(name: str | None) -> str:
    cleaned = _CONTROL_CHARS.sub("_", name or "")
    cleaned = Path(cleaned.replace("\\", "/")).name.strip()
    if cleaned in {"", ".", ".."}:
        raise HTTPException(status_code=400, detail="Geçersiz dosya adı")
    if cleaned.startswith("."):
        stripped = cleaned.lstrip(".")
        if not stripped:
            raise HTTPException(status_code=400, detail="Geçersiz dosya adı")
        return f"dosya.{stripped}"
    return cleaned


def _error_status(exc: FileForgeError) -> int:
    if isinstance(exc, MissingEngineError):
        return 409
    if isinstance(exc, ConversionTimeoutError):
        return 504
    if isinstance(exc, PathTraversalError):
        return 400
    if isinstance(exc, (UnsupportedFormatError, InvalidInputError)):
        return 415
    if isinstance(exc, ConversionError):
        return 422
    return 400


async def _save_upload(upload: UploadFile, directory: Path, limit_bytes: int) -> Path:
    filename = _sanitize_filename(upload.filename)
    destination = directory / filename
    total = 0
    try:
        with destination.open("wb") as handle:
            while chunk := await upload.read(_CHUNK_SIZE):
                total += len(chunk)
                if total > limit_bytes:
                    raise HTTPException(
                        status_code=413,
                        detail=f"Dosya boyutu {limit_bytes // (1024 * 1024)} MB sınırını aşıyor",
                    )
                handle.write(chunk)
    finally:
        await upload.close()
    if total == 0:
        raise HTTPException(status_code=400, detail="Boş dosya yüklenemez")
    return destination


def create_app(
    registry: AdapterRegistry | None = None,
    max_upload_mb: int | None = None,
) -> FastAPI:
    """FastAPI uygulamasını (test edilebilir biçimde) oluşturur."""
    registry = registry or build_default_registry()
    router = Router(registry)
    service = ConversionService(router)
    limit_mb = _resolve_limit_mb(max_upload_mb)
    limit_bytes = limit_mb * 1024 * 1024

    app = FastAPI(
        title="FileForge",
        version=__version__,
        docs_url=None,
        redoc_url=None,
    )
    if STATIC_DIR.is_dir():
        app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

    @app.middleware("http")
    async def _security_middleware(request, call_next):  # type: ignore[no-untyped-def]
        host_header = request.headers.get("host", "").strip()
        is_testclient = request.client is not None and request.client.host == "testclient"
        allowed_hosts = _LOCAL_HOSTS | ({"testserver"} if is_testclient else set())
        req_hostname = _extract_hostname(host_header) if host_header else ""
        if req_hostname not in allowed_hosts:
            return JSONResponse(status_code=403, content={"detail": "Geçersiz Host başlığı"})

        if request.method == "POST":
            sec_fetch_site = request.headers.get("sec-fetch-site")
            if sec_fetch_site is not None and sec_fetch_site.strip().lower() not in {
                "same-origin",
                "none",
            }:
                return JSONResponse(
                    status_code=403,
                    content={"detail": "Farklı kaynaklı POST isteği engellendi"},
                )
            origin = request.headers.get("origin")
            if origin is not None:
                parsed = urlparse(origin.strip())
                origin_host = (parsed.hostname or "").lower()
                if parsed.scheme not in {"http", "https"} or origin_host not in {
                    "127.0.0.1",
                    "localhost",
                    "::1",
                }:
                    return JSONResponse(
                        status_code=403,
                        content={"detail": "Dış kaynaklı Origin engellendi"},
                    )
                if req_hostname != "testserver" and parsed.netloc.lower() != host_header.lower():
                    return JSONResponse(
                        status_code=403,
                        content={"detail": "Uyumsuz Origin başlığı"},
                    )

        if request.url.path in {"/api/convert", "/api/inspect"}:
            declared = request.headers.get("content-length")
            if declared is not None:
                try:
                    too_large = int(declared) > limit_bytes + _CHUNK_SIZE + 65536
                except ValueError:
                    too_large = False
                if too_large:
                    return JSONResponse(
                        status_code=413,
                        content={"detail": f"Dosya boyutu {limit_mb} MB sınırını aşıyor"},
                    )
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        return response

    @app.get("/")
    def index() -> FileResponse:
        return FileResponse(STATIC_DIR / "index.html", media_type="text/html")

    @app.get("/api/doctor")
    def doctor() -> dict[str, object]:
        return {
            "version": __version__,
            "max_upload_mb": limit_mb,
            "engines": [status.model_dump() for status in registry.engine_statuses()],
        }

    @app.post("/api/inspect")
    async def inspect(
        file: Annotated[UploadFile, File(description="İncelenecek dosya")],
    ) -> dict[str, object]:
        job_dir = Path(tempfile.mkdtemp(prefix="fileforge-inspect-"))
        try:
            saved = await _save_upload(file, job_dir, limit_bytes)
            detected, routes = await run_in_threadpool(service.inspect, saved)
        except HTTPException:
            raise
        except FileForgeError as exc:
            raise HTTPException(status_code=_error_status(exc), detail=str(exc)) from exc
        finally:
            shutil.rmtree(job_dir, ignore_errors=True)

        targets = [
            {
                "format": route.chain[-1],
                "fidelity": route.fidelity.value,
                "chain": route.chain,
                "chain_label": route.chain_label,
                "engines": route.engines,
                "steps": len(route.steps),
                "available": route.available,
                "missing_engines": route.missing_engines,
            }
            for route in routes
        ]
        return {
            "filename": saved.name,
            "format": detected.format,
            "mime": detected.mime,
            "method": detected.method,
            "max_upload_mb": limit_mb,
            "targets": targets,
        }

    @app.post("/api/convert")
    async def convert(
        file: Annotated[UploadFile, File(description="Dönüştürülecek dosya")],
        to: Annotated[str, Form(description="Hedef format")],
        first_page_only: Annotated[bool, Form()] = False,
    ) -> FileResponse:
        target = normalize_format(to)
        if target not in FORMAT_TO_MIME:
            raise HTTPException(status_code=400, detail=f"Bilinmeyen hedef format: {target}")

        job_dir = Path(tempfile.mkdtemp(prefix="fileforge-convert-"))
        try:
            in_dir = job_dir / "in"
            in_dir.mkdir()
            saved = await _save_upload(file, in_dir, limit_bytes)
            destination = job_dir / "out" / f"{saved.stem}.{target}"
            result = await run_in_threadpool(
                service.convert,
                saved,
                target,
                destination,
                first_page_only=first_page_only,
                package_multi=True,
            )
        except HTTPException:
            shutil.rmtree(job_dir, ignore_errors=True)
            raise
        except FileForgeError as exc:
            shutil.rmtree(job_dir, ignore_errors=True)
            raise HTTPException(status_code=_error_status(exc), detail=str(exc)) from exc
        except Exception:
            shutil.rmtree(job_dir, ignore_errors=True)
            raise

        output = result.output
        if output is None or not output.is_file():
            shutil.rmtree(job_dir, ignore_errors=True)
            raise HTTPException(status_code=500, detail="Dönüşüm çıktısı üretilemedi")

        media_type = "application/zip" if result.is_archive else FORMAT_TO_MIME[target]
        return FileResponse(
            output,
            media_type=media_type,
            filename=output.name,
            background=BackgroundTask(shutil.rmtree, job_dir, ignore_errors=True),
        )

    return app
