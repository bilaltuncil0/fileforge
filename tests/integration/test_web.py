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
from fileforge.core.models import ConversionOutcome, ConversionPair, Fidelity
from fileforge.core.registry import AdapterRegistry
from fileforge.interfaces.web import create_app


def _png_bytes() -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (24, 18), (20, 140, 90)).save(buffer, "PNG")
    return buffer.getvalue()


def _png_pair() -> list[tuple[str, bytes, str]]:
    first = io.BytesIO()
    Image.new("RGB", (24, 18), (20, 140, 90)).save(first, "PNG")
    second = io.BytesIO()
    Image.new("RGB", (24, 18), (200, 30, 30)).save(second, "PNG")
    return [
        ("bir.png", first.getvalue(), "image/png"),
        ("iki.png", second.getvalue(), "image/png"),
    ]


def _ocr_sample_png(text: str = "FILEFORGE") -> bytes | None:
    """OCR denemesi için yazı tipi bulunursa metinli PNG baytları üretir."""
    from PIL import ImageDraw, ImageFont

    font_file = next(
        (
            candidate
            for candidate in (
                Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
                Path("/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf"),
            )
            if candidate.is_file()
        ),
        None,
    )
    if font_file is None:
        return None
    image = Image.new("RGB", (900, 220), "white")
    draw = ImageDraw.Draw(image)
    draw.text((40, 70), text, font=ImageFont.truetype(str(font_file), 72), fill="black")
    buffer = io.BytesIO()
    image.save(buffer, "PNG")
    return buffer.getvalue()


def _multipage_pdf_bytes(pages: int) -> bytes:
    buffer = io.BytesIO()
    images = [Image.new("RGB", (60, 60), "white") for _ in range(pages)]
    images[0].save(
        buffer,
        "PDF",
        save_all=True,
        append_images=images[1:],
        resolution=72,
    )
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


class TxtEngineAdapter:
    """TXT teslimini harici motora bağımlı olmadan test eden sahte adaptör."""

    name = "faketxt"
    engine = "faketxt"
    install_hint = "pip install faketxt"

    def __init__(self, pages: int = 1) -> None:
        self.pages = pages

    def is_available(self) -> bool:
        return True

    def supported_pairs(self) -> list[ConversionPair]:
        return [
            ConversionPair(source="png", target="txt", fidelity=Fidelity.LOSSY, engine=self.name)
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
        destination.parent.mkdir(parents=True, exist_ok=True)
        if self.pages == 1:
            destination.write_text("çıkarılan metin\n", encoding="utf-8")
            return ConversionOutcome(produced=destination)

        produced: list[Path] = []
        for page in range(1, self.pages + 1):
            path = destination.parent / f"sayfa-{page:03d}{destination.suffix}"
            path.write_text(f"sayfa {page}\n", encoding="utf-8")
            produced.append(path)
        return ConversionOutcome(produced=produced[0], extra_outputs=tuple(produced[1:]))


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
    assert payload["version"] == "0.4.0"
    assert payload["max_upload_mb"] == 100
    assert payload["max_upload_files"] == 25
    engines = {engine["adapter"]: engine for engine in payload["engines"]}
    assert set(engines) == {"pillow", "libreoffice", "poppler", "ffmpeg", "pandoc", "tesseract"}
    assert engines["pillow"]["available"] is True
    assert "install_hint" in engines["ffmpeg"]
    assert engines["tesseract"]["install_hint"] == "sudo apt install tesseract-ocr"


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


def test_inspect_lists_ocr_targets_for_image(client: TestClient) -> None:
    response = client.post(
        "/api/inspect",
        files={"file": ("taranmis.png", _png_bytes(), "image/png")},
    )
    assert response.status_code == 200
    targets = {target["format"]: target for target in response.json()["targets"]}
    assert targets["txt"]["chain"] == ["png", "txt"]
    assert targets["txt"]["engines"] == ["tesseract"]
    assert targets["txt"]["fidelity"] == "best-effort"
    assert targets["md"]["chain"] == ["png", "md"]
    assert targets["md"]["engines"] == ["tesseract"]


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


def test_convert_multiple_files_returns_single_zip(client: TestClient) -> None:
    response = client.post(
        "/api/convert",
        files=[("files", item) for item in _png_pair()],
        data={"to": "jpg"},
    )
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/zip"
    disposition = response.headers.get("content-disposition", "")
    assert "fileforge-jpg-2dosya.zip" in disposition

    with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
        assert sorted(archive.namelist()) == ["bir/bir.jpg", "iki/iki.jpg"]
        assert archive.read("bir/bir.jpg").startswith(b"\xff\xd8\xff")
        assert archive.read("iki/iki.jpg").startswith(b"\xff\xd8\xff")


def test_convert_single_file_still_returns_plain_file(client: TestClient) -> None:
    response = client.post(
        "/api/convert",
        files=[("files", ("gorunum.png", _png_bytes(), "image/png"))],
        data={"to": "jpg"},
    )
    assert response.status_code == 200
    assert response.headers["content-type"] == "image/jpeg"
    assert "zip" not in response.headers.get("content-disposition", "").lower()


def test_convert_duplicate_filenames_do_not_collide_in_zip(client: TestClient) -> None:
    payload = _png_pair()
    response = client.post(
        "/api/convert",
        files=[
            ("files", ("foto.png", payload[0][1], payload[0][2])),
            ("files", ("foto.png", payload[1][1], payload[1][2])),
        ],
        data={"to": "jpg"},
    )
    assert response.status_code == 200
    with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
        names = sorted(archive.namelist())
        assert len(names) == 2
        assert len(set(names)) == 2
        assert all(name.startswith("foto/") for name in names)


def test_convert_batch_failure_names_offending_file(client: TestClient) -> None:
    response = client.post(
        "/api/convert",
        files=[
            ("files", ("bir.png", _png_bytes(), "image/png")),
            ("files", ("bozuk.bin", b"\x00\x01\x02\xff\xfe\x00\x13", "application/octet-stream")),
        ],
        data={"to": "jpg"},
    )
    assert response.status_code == 415
    assert "bozuk.bin" in response.json()["detail"]


def test_convert_without_files_rejected(client: TestClient) -> None:
    response = client.post("/api/convert", data={"to": "jpg"})
    assert response.status_code == 400
    assert "dosya" in response.json()["detail"]


def test_convert_file_count_limit_enforced() -> None:
    limited = TestClient(create_app(max_upload_files=2))
    payload = _png_pair()
    response = limited.post(
        "/api/convert",
        files=[
            ("files", payload[0]),
            ("files", payload[1]),
            ("files", ("ucuncu.png", payload[0][1], "image/png")),
        ],
        data={"to": "jpg"},
    )
    assert response.status_code == 400
    assert "2" in response.json()["detail"]


def test_convert_size_limit_applies_per_file_in_batch() -> None:
    limited = TestClient(create_app(max_upload_mb=1))
    oversized = b"0" * (2 * 1024 * 1024)
    response = limited.post(
        "/api/convert",
        files=[
            ("files", ("kucuk.png", _png_bytes(), "image/png")),
            ("files", ("buyuk.png", oversized, "image/png")),
        ],
        data={"to": "jpg"},
    )
    assert response.status_code == 413


def test_convert_cross_site_batch_blocked(client: TestClient) -> None:
    response = client.post(
        "/api/convert",
        headers={"Sec-Fetch-Site": "cross-site"},
        files=[("files", item) for item in _png_pair()],
        data={"to": "jpg"},
    )
    assert response.status_code == 403


def test_convert_engine_filter_rejects_unreachable_route(client: TestClient) -> None:
    response = client.post(
        "/api/convert",
        files={"file": ("gorunum.png", _png_bytes(), "image/png")},
        data={"to": "jpg", "engines": "yokboylemotor"},
    )
    assert response.status_code == 415
    assert "yokboylemotor" in response.json()["detail"]


def test_convert_txt_target_uses_target_media_type() -> None:
    app_client = TestClient(create_app(registry=AdapterRegistry([TxtEngineAdapter()])))
    response = app_client.post(
        "/api/convert",
        files={"file": ("taranmis.png", _png_bytes(), "image/png")},
        data={"to": "txt"},
    )
    assert response.status_code == 200, response.text
    assert response.headers["content-type"].startswith("text/plain")
    assert "taranmis.txt" in response.headers.get("content-disposition", "")


def test_convert_single_source_multipage_output_is_zipped() -> None:
    app_client = TestClient(create_app(registry=AdapterRegistry([TxtEngineAdapter(pages=3)])))
    response = app_client.post(
        "/api/convert",
        files={"file": ("taranmis.png", _png_bytes(), "image/png")},
        data={"to": "txt"},
    )
    assert response.status_code == 200, response.text
    assert response.headers["content-type"] == "application/zip"
    assert "taranmis.zip" in response.headers.get("content-disposition", "")
    with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
        assert sorted(archive.namelist()) == ["sayfa-001.txt", "sayfa-002.txt", "sayfa-003.txt"]


@pytest.mark.skipif(shutil.which("pdftoppm") is None, reason="Poppler kurulu değil")
def test_convert_multipage_pdf_returns_zip(client: TestClient) -> None:
    response = client.post(
        "/api/convert",
        files={"file": ("sunum.pdf", _multipage_pdf_bytes(2), "application/pdf")},
        data={"to": "png"},
    )
    assert response.status_code == 200, response.text
    assert response.headers["content-type"] == "application/zip"
    assert "sunum.zip" in response.headers.get("content-disposition", "")
    with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
        assert sorted(archive.namelist()) == ["page-001.png", "page-002.png"]


@pytest.mark.skipif(shutil.which("pdftoppm") is None, reason="Poppler kurulu değil")
def test_convert_multipage_zip_encodes_turkish_filename(client: TestClient) -> None:
    source_name = "taranmış-çıktı.pdf"
    expected = quote("taranmış-çıktı.zip", safe="").lower()
    response = client.post(
        "/api/convert",
        files={"file": (source_name, _multipage_pdf_bytes(2), "application/pdf")},
        data={"to": "png"},
    )
    assert response.status_code == 200, response.text
    disposition = response.headers.get("content-disposition", "")
    assert f"filename*=utf-8''{expected}" in disposition.lower()


@pytest.mark.skipif(shutil.which("tesseract") is None, reason="Tesseract kurulu değil")
def test_convert_image_to_txt_with_real_ocr(client: TestClient) -> None:
    sample = _ocr_sample_png()
    if sample is None:
        pytest.skip("Deneme yazı tipi bulunamadı")
    response = client.post(
        "/api/convert",
        files={"file": ("taranmis.png", sample, "image/png")},
        data={"to": "txt", "engines": "tesseract", "first_page_only": "false"},
    )
    assert response.status_code == 200, response.text
    assert response.headers["content-type"].startswith("text/plain")
    assert "FILEFORGE" in response.content.decode("utf-8").upper()
