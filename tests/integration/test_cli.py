"""CLI entegrasyon testleri.

Dış motor gerektiren testler, motor kurulu değilse atlanır (skip).
"""

from __future__ import annotations

import shutil
import zipfile
from pathlib import Path

import pytest
from PIL import Image
from typer.testing import CliRunner

from fileforge.core.detection import detect_format
from fileforge.core.registry import build_default_registry
from fileforge.interfaces.cli import _render_table, app

runner = CliRunner()


def _make_png(path: Path) -> Path:
    Image.new("RGB", (10, 10), (0, 120, 220)).save(path, "PNG")
    return path


def _make_pdf(path: Path) -> Path:
    Image.new("RGB", (40, 40), (255, 255, 255)).save(path, "PDF")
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
        "<w:body><w:p><w:r><w:t>FileForge test belgesi</w:t></w:r></w:p></w:body>"
        "</w:document>"
    )
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("[Content_Types].xml", content_types)
        archive.writestr("_rels/.rels", rels)
        archive.writestr("word/document.xml", document)
    return path


def test_doctor_lists_all_engines() -> None:
    result = runner.invoke(app, ["doctor"])
    assert result.exit_code == 0
    for engine in ("pillow", "libreoffice", "poppler"):
        assert engine in result.output
    assert "kurulu" in result.output


def test_formats_lists_fidelity() -> None:
    result = runner.invoke(app, ["formats"])
    assert result.exit_code == 0
    assert "FIDELITY" in result.output
    assert "loss" in result.output
    assert "png" in result.output and "pdf" in result.output
    assert "Toplam" in result.output


def test_doctor_lists_ocr_engine() -> None:
    result = runner.invoke(app, ["doctor"])
    assert result.exit_code == 0
    assert "tesseract" in result.output
    row = next(line for line in result.output.splitlines() if line.startswith("tesseract "))
    if "EKSIK" in row:
        assert "sudo apt install tesseract-ocr" in row
    else:
        assert "kurulu" in row
    hints = {
        status.adapter: status.install_hint for status in build_default_registry().engine_statuses()
    }
    assert hints["tesseract"] == "sudo apt install tesseract-ocr"


def test_formats_lists_ocr_pairs() -> None:
    result = runner.invoke(app, ["formats"])
    assert result.exit_code == 0
    rows = [line for line in result.output.splitlines() if "tesseract" in line]
    assert any(" png " in f" {row} " and " txt " in f" {row} " for row in rows)
    assert any(" pdf " in f" {row} " and " md " in f" {row} " for row in rows)


def test_convert_engine_option_restricts_route(tmp_path: Path) -> None:
    source = _make_png(tmp_path / "kaynak.png")
    destination = tmp_path / "cikti.jpg"
    result = runner.invoke(
        app,
        ["convert", str(source), "--to", "jpg", "-o", str(destination), "--engine", "pillow"],
    )
    assert result.exit_code == 0, result.output
    assert "motor=pillow" in result.output


def test_convert_unknown_engine_reports_missing_route(tmp_path: Path) -> None:
    source = _make_png(tmp_path / "kaynak.png")
    result = runner.invoke(
        app,
        ["convert", str(source), "--to", "jpg", "-o", str(tmp_path / "c.jpg"), "-e", "yokmotor"],
    )
    assert result.exit_code == 1
    assert "Desteklenen dönüşüm rotası yok" in result.output
    assert "yokmotor" in result.output


@pytest.mark.skipif(shutil.which("tesseract") is None, reason="Tesseract kurulu değil")
def test_convert_ocr_engine_reports_missing_when_binary_gone(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = _make_png(tmp_path / "kaynak.png")
    monkeypatch.setattr("fileforge.adapters.tesseract_ocr.shutil.which", lambda _name: None)
    result = runner.invoke(
        app,
        ["convert", str(source), "--to", "txt", "-o", str(tmp_path / "m.txt"), "-e", "tesseract"],
    )
    assert result.exit_code == 1
    assert "kurulu değil" in result.output


def test_convert_single_png_to_jpg(tmp_path: Path) -> None:
    source = _make_png(tmp_path / "kaynak.png")
    destination = tmp_path / "cikti.jpg"
    result = runner.invoke(app, ["convert", str(source), "--to", "jpg", "-o", str(destination)])
    assert result.exit_code == 0, result.output
    assert destination.is_file()
    assert detect_format(destination).format == "jpg"
    assert "fidelity=lossy" in result.output


def test_convert_directory(tmp_path: Path) -> None:
    source_dir = tmp_path / "girdi"
    source_dir.mkdir()
    _make_png(source_dir / "bir.png")
    _make_png(source_dir / "iki.png")
    out_dir = tmp_path / "cikti"
    result = runner.invoke(app, ["convert", str(source_dir), "--to", "jpg", "-o", str(out_dir)])
    assert result.exit_code == 0, result.output
    assert sorted(p.name for p in out_dir.iterdir()) == ["bir.jpg", "iki.jpg"]


@pytest.mark.skipif(
    shutil.which("pdftoppm") is None or shutil.which("pdftotext") is None,
    reason="Poppler kurulu değil",
)
def test_convert_pdf_to_png_and_txt(tmp_path: Path) -> None:
    pdf = _make_pdf(tmp_path / "gomulu.pdf")

    png_out = tmp_path / "sayfa.png"
    result = runner.invoke(app, ["convert", str(pdf), "--to", "png", "-o", str(png_out)])
    assert result.exit_code == 0, result.output
    assert detect_format(png_out).format == "png"

    txt_out = tmp_path / "metin.txt"
    result = runner.invoke(app, ["convert", str(pdf), "--to", "txt", "-o", str(txt_out)])
    assert result.exit_code == 0, result.output
    assert txt_out.is_file()


@pytest.mark.skipif(shutil.which("soffice") is None, reason="LibreOffice kurulu değil")
def test_convert_docx_to_pdf(tmp_path: Path) -> None:
    docx = _make_docx(tmp_path / "rapor.docx")
    output = tmp_path / "rapor.pdf"
    result = runner.invoke(app, ["convert", str(docx), "--to", "pdf", "-o", str(output)])
    assert result.exit_code == 0, result.output
    assert detect_format(output).format == "pdf"
    assert output.read_bytes().startswith(b"%PDF")


def test_convert_directory_stem_collision_preserves_extensions(tmp_path: Path) -> None:
    source_dir = tmp_path / "karisik"
    source_dir.mkdir()
    _make_png(source_dir / "rapor.png")
    Image.new("RGB", (10, 10), (10, 200, 10)).save(source_dir / "rapor.webp", "WEBP")
    _make_png(source_dir / "tek.png")
    out_dir = tmp_path / "cikti"

    result = runner.invoke(app, ["convert", str(source_dir), "--to", "jpg", "-o", str(out_dir)])
    assert result.exit_code == 0, result.output
    assert sorted(p.name for p in out_dir.iterdir()) == [
        "rapor_png.jpg",
        "rapor_webp.jpg",
        "tek.jpg",
    ]


def test_convert_refuses_to_overwrite_source(tmp_path: Path) -> None:
    lying = _make_png(tmp_path / "foto.jpg")
    original = lying.read_bytes()
    result = runner.invoke(app, ["convert", str(lying), "--to", "jpg"])
    assert result.exit_code == 1
    assert "üzerine yazamaz" in result.output
    assert lying.read_bytes() == original


def test_render_table_handles_empty_rows() -> None:
    assert _render_table(("A", "B"), []) == []


@pytest.mark.skipif(shutil.which("pdftoppm") is None, reason="Poppler kurulu değil")
def test_convert_directory_multipage_pdfs_preserve_stems(tmp_path: Path) -> None:
    source_dir = tmp_path / "pdfler"
    source_dir.mkdir()
    for name in ("bir", "iki"):
        pages = [Image.new("RGB", (60, 60), (255, 255, 255)) for _ in range(2)]
        pages[0].save(
            source_dir / f"{name}.pdf",
            "PDF",
            save_all=True,
            append_images=pages[1:],
            resolution=72,
        )

    out_dir = tmp_path / "sayfalar"
    result = runner.invoke(app, ["convert", str(source_dir), "--to", "png", "-o", str(out_dir)])
    assert result.exit_code == 0, result.output
    assert sorted(p.name for p in out_dir.iterdir()) == [
        "bir-page-001.png",
        "bir-page-002.png",
        "iki-page-001.png",
        "iki-page-002.png",
    ]
