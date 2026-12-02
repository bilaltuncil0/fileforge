"""FastAPI Web UI entegrasyon testleri (TestClient, gerçek dönüşümler)."""

from __future__ import annotations

import io
import shutil
import tempfile
import zipfile
from pathlib import Path
from urllib.parse import quote

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from fileforge.core.exceptions import PathTraversalError
from fileforge.interfaces.web import create_app


def _png_bytes() -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (24, 18), (20, 140, 90)).save(buffer, "PNG")
    return buffer.getvalue()


def _docx_bytes() -> bytes:
    buffer = io.BytesIO()
    content_types = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" '
        'ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/word/document.xml" ContentType="application/'
        'vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
        "</Types>"
    )
    rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/'
        'relationships/officeDocument" Target="word/document.xml"/>'
        "</Relationships>"
    )
    document = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        "<w:body><w:p><w:r><w:t>Web zincir testi</w:t></w:r></w:p></w:body>"
        "</w:document>"
    )
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("[Content_Types].xml", content_types)
        archive.writestr("_rels/.rels", rels)
        archive.writestr("word/document.xml", document)
    return buffer.getvalue()


@pytest.fixture()
def client() -> TestClient:
    return TestClient(create_app())


def test_index_serves_turkish_ui(client: TestClient) -> None:
    response = client.get("/")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    assert "FileForge" in response.text
    assert "sürükleyin" in response.text
    assert "/static/app.js" in response.text


def test_doctor_endpoint(client: TestClient) -> None:
    response = client.get("/api/doctor")
    assert response.status_code == 200
    payload = response.json()
    assert payload["version"] == "0.3.1"
    assert payload["max_upload_mb"] == 100
    engines = {engine["adapter"]: engine for engine in payload["engines"]}
    assert set(engines) == {"pillow", "libreoffice", "poppler", "ffmpeg", "pandoc"}
    assert engines["pillow"]["available"] is True
    assert "install_hint" in engines["ffmpeg"]


def test_inspect_reports_real_format_and_routes(client: TestClient) -> None:
    response = client.post(
        "/api/inspect",
        files={"file": ("gorunum.png", _png_bytes(), "image/png")},
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["format"] == "png"
    assert payload["mime"] == "image/png"
    assert payload["method"] == "magic"
    targets = {target["format"]: target for target in payload["targets"]}
    assert targets["jpg"]["chain"] == ["png", "jpg"]
    assert targets["jpg"]["fidelity"] == "lossy"
    assert targets["jpg"]["available"] is True
    assert "pdf" in targets


def test_convert_png_to_jpg(client: TestClient) -> None:
    response = client.post(
        "/api/convert",
        files={"file": ("gorunum.png", _png_bytes(), "image/png")},
        data={"to": "jpg"},
    )
    assert response.status_code == 200
    assert response.headers["content-type"] == "image/jpeg"
    assert response.content.startswith(b"\xff\xd8\xff")
    assert ".jpg" in response.headers.get("content-disposition", "")


@pytest.mark.skipif(
    shutil.which("soffice") is None or shutil.which("pdftoppm") is None,
    reason="LibreOffice veya Poppler kurulu değil",
)
def test_convert_docx_to_png_chain(client: TestClient) -> None:
    response = client.post(
        "/api/convert",
        files={"file": ("rapor.docx", _docx_bytes(), "application/octet-stream")},
        data={"to": "png"},
    )
    assert response.status_code == 200, response.text
    assert response.headers["content-type"] == "image/png"
    assert response.content.startswith(b"\x89PNG")


def test_unknown_target_rejected(client: TestClient) -> None:
    response = client.post(
        "/api/convert",
        files={"file": ("gorunum.png", _png_bytes(), "image/png")},
        data={"to": "exe"},
    )
    assert response.status_code == 400


def test_unreadable_upload_rejected(client: TestClient) -> None:
    response = client.post(
        "/api/inspect",
        files={"file": ("blob.bin", b"\x00\x01\x02\xff\xfe\x00\x13", "application/octet-stream")},
    )
    assert response.status_code == 415


def test_upload_size_limit_enforced() -> None:
    limited = TestClient(create_app(max_upload_mb=1))
    oversized = b"0" * (2 * 1024 * 1024)
    response = limited.post(
        "/api/convert",
        files={"file": ("buyuk.png", oversized, "image/png")},
        data={"to": "jpg"},
    )
    assert response.status_code == 413


def test_convert_unexpected_error_cleans_up_job_dir(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    real_mkdtemp = tempfile.mkdtemp

    def _mkdtemp_in_tmp(prefix: str = "tmp") -> str:
        return real_mkdtemp(prefix=prefix, dir=tmp_path)

    def _boom(*_args, **_kwargs):  # type: ignore[no-untyped-def]
        raise RuntimeError("beklenmedik hata")

    monkeypatch.setattr("fileforge.interfaces.web.tempfile.mkdtemp", _mkdtemp_in_tmp)
    monkeypatch.setattr("fileforge.core.converter.ConversionService.convert", _boom)

    failing_client = TestClient(create_app(), raise_server_exceptions=False)
    response = failing_client.post(
        "/api/convert",
        files={"file": ("gorunum.png", _png_bytes(), "image/png")},
        data={"to": "jpg"},
    )
    assert response.status_code == 500
    assert list(tmp_path.glob("fileforge-convert-*")) == []


def test_convert_turkish_filename_content_disposition(client: TestClient) -> None:
    response = client.post(
        "/api/convert",
        files={"file": ("türkçe_görsel.png", _png_bytes(), "image/png")},
        data={"to": "jpg"},
    )
    assert response.status_code == 200
    assert response.headers["content-type"] == "image/jpeg"
    assert response.content.startswith(b"\xff\xd8\xff")
    disposition = response.headers.get("content-disposition", "")
    expected_encoded = quote("türkçe_görsel.jpg", safe="").lower()
    assert f"filename*=utf-8''{expected_encoded}" in disposition.lower()


def test_convert_misnamed_extension_succeeds_in_web(client: TestClient) -> None:
    response = client.post(
        "/api/convert",
        files={"file": ("foto.jpg", _png_bytes(), "image/png")},
        data={"to": "jpg"},
    )
    assert response.status_code == 200
    assert response.content.startswith(b"\xff\xd8\xff")


def test_csrf_and_host_headers_enforced(client: TestClient) -> None:
    foreign_origin = client.post(
        "/api/inspect",
        headers={"Origin": "https://evil.example"},
        files={"file": ("gorunum.png", _png_bytes(), "image/png")},
    )
    assert foreign_origin.status_code == 403

    cross_site = client.post(
        "/api/convert",
        headers={"Sec-Fetch-Site": "cross-site"},
        files={"file": ("gorunum.png", _png_bytes(), "image/png")},
        data={"to": "jpg"},
    )
    assert cross_site.status_code == 403

    bad_host = client.get("/api/doctor", headers={"Host": "evil.example:8765"})
    assert bad_host.status_code == 403


def test_path_traversal_error_returns_400(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    def _raise_traversal(*_args, **_kwargs):  # type: ignore[no-untyped-def]
        raise PathTraversalError("kaçış engellendi")

    monkeypatch.setattr("fileforge.core.converter.ConversionService.convert", _raise_traversal)
    response = client.post(
        "/api/convert",
        files={"file": ("gorunum.png", _png_bytes(), "image/png")},
        data={"to": "jpg"},
    )
    assert response.status_code == 400


def test_dot_only_filename_sanitized_to_dosya(client: TestClient) -> None:
    response = client.post(
        "/api/inspect",
        files={"file": (".png", _png_bytes(), "image/png")},
    )
    assert response.status_code == 200
    assert response.json()["filename"] == "dosya.png"
