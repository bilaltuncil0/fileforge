"""CLI çok sayfalı PDF ve zincirleme rota entegrasyon testleri."""

from __future__ import annotations

import shutil
import zipfile
from pathlib import Path

import pytest
from PIL import Image, ImageDraw
from typer.testing import CliRunner

from fileforge.core.detection import detect_format
from fileforge.interfaces.cli import app

runner = CliRunner()

pytestmark = pytest.mark.skipif(
    shutil.which("pdftoppm") is None, reason="poppler-utils (pdftoppm) kurulu değil"
)


def _make_pdf(path: Path, page_count: int) -> Path:
    pages: list[Image.Image] = []
    for index in range(page_count):
        page = Image.new("RGB", (160, 110), (255, 255, 255))
        ImageDraw.Draw(page).rectangle((10, 15 + index * 10, 90, 70), fill=(40, 110, 210))
        pages.append(page)
    pages[0].save(path, "PDF", save_all=True, append_images=pages[1:], resolution=72)
    return path


def _make_docx(path: Path) -> Path:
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
        "<w:body><w:p><w:r><w:t>FileForge zincir testi</w:t></w:r></w:p></w:body>"
        "</w:document>"
    )
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("[Content_Types].xml", content_types)
        archive.writestr("_rels/.rels", rels)
        archive.writestr("word/document.xml", document)
    return path


def test_cli_multipage_to_zip(tmp_path: Path) -> None:
    pdf = _make_pdf(tmp_path / "cok.pdf", 3)
    archive_path = tmp_path / "sayfalar.zip"
    result = runner.invoke(app, ["convert", str(pdf), "--to", "png", "-o", str(archive_path)])
    assert result.exit_code == 0, result.output
    with zipfile.ZipFile(archive_path) as archive:
        assert sorted(archive.namelist()) == [
            "page-001.png",
            "page-002.png",
            "page-003.png",
        ]
        assert all(archive.read(name).startswith(b"\x89PNG") for name in archive.namelist())
    assert "rota=pdf -> png" in result.output


def test_cli_multipage_to_directory(tmp_path: Path) -> None:
    pdf = _make_pdf(tmp_path / "cok.pdf", 2)
    out_dir = tmp_path / "sayfalar"
    result = runner.invoke(app, ["convert", str(pdf), "--to", "png", "-o", str(out_dir)])
    assert result.exit_code == 0, result.output
    assert sorted(path.name for path in out_dir.iterdir()) == ["page-001.png", "page-002.png"]


def test_cli_first_page_only_single_output(tmp_path: Path) -> None:
    pdf = _make_pdf(tmp_path / "cok.pdf", 3)
    destination = tmp_path / "ilk.png"
    result = runner.invoke(
        app,
        ["convert", str(pdf), "--to", "png", "-o", str(destination), "--first-page-only"],
    )
    assert result.exit_code == 0, result.output
    assert destination.is_file()
    assert detect_format(destination).format == "png"


@pytest.mark.skipif(shutil.which("soffice") is None, reason="LibreOffice kurulu değil")
def test_cli_docx_to_png_chain(tmp_path: Path) -> None:
    docx = _make_docx(tmp_path / "zincir.docx")
    destination = tmp_path / "zincir.png"
    result = runner.invoke(app, ["convert", str(docx), "--to", "png", "-o", str(destination)])
    assert result.exit_code == 0, result.output
    assert "rota=docx -> pdf -> png" in result.output
    assert destination.is_file()
    assert detect_format(destination).format == "png"


def test_cli_multipage_pdf_to_jpg_chain_all_pages(tmp_path: Path) -> None:
    pdf = _make_pdf(tmp_path / "cok.pdf", 3)
    archive_path = tmp_path / "jpg_sayfalar.zip"
    result = runner.invoke(app, ["convert", str(pdf), "--to", "jpg", "-o", str(archive_path)])
    assert result.exit_code == 0, result.output
    assert "rota=pdf -> png -> jpg" in result.output
    with zipfile.ZipFile(archive_path) as archive:
        assert sorted(archive.namelist()) == [
            "page-001.jpg",
            "page-002.jpg",
            "page-003.jpg",
        ]
        assert all(archive.read(name).startswith(b"\xff\xd8\xff") for name in archive.namelist())


def test_cli_multipage_pdf_to_jpg_first_page_only(tmp_path: Path) -> None:
    pdf = _make_pdf(tmp_path / "cok.pdf", 3)
    destination = tmp_path / "ilk.jpg"
    result = runner.invoke(
        app,
        ["convert", str(pdf), "--to", "jpg", "-o", str(destination), "--first-page-only"],
    )
    assert result.exit_code == 0, result.output
    assert destination.is_file()
    assert detect_format(destination).format == "jpg"
