"""Çok sayfalı PDF -> PNG birim/integration testleri (Poppler kuruluysa)."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest
from PIL import Image, ImageDraw

from fileforge.adapters.poppler_pdf import PopplerPdfAdapter
from fileforge.core.detection import detect_format
from fileforge.core.exceptions import ConversionError, FileForgeError

pytestmark = pytest.mark.skipif(
    shutil.which("pdftoppm") is None, reason="poppler-utils (pdftoppm) kurulu değil"
)


def _make_pdf(path: Path, page_count: int) -> Path:
    pages: list[Image.Image] = []
    for index in range(page_count):
        page = Image.new("RGB", (180, 120), (255, 255, 255))
        draw = ImageDraw.Draw(page)
        draw.rectangle((10 + index * 25, 20, 80 + index * 25, 100), fill=(30, 90, 200))
        pages.append(page)
    pages[0].save(
        path,
        "PDF",
        save_all=True,
        append_images=pages[1:],
        resolution=72,
    )
    return path


def test_multipage_pdf_produces_numbered_pngs(tmp_path: Path) -> None:
    pdf = _make_pdf(tmp_path / "cok.pdf", 3)
    destination = tmp_path / "out.png"
    outcome = PopplerPdfAdapter().convert(pdf, destination, "pdf", "png")

    assert outcome.is_multi
    assert len(outcome.outputs) == 3
    assert [page.name for page in outcome.outputs] == [
        "page-001.png",
        "page-002.png",
        "page-003.png",
    ]
    assert not destination.exists()  # çoklu çıktıda tek dosya hedefi kullanılmaz

    for page_path in outcome.outputs:
        assert page_path.is_file()
        assert detect_format(page_path).format == "png"
        with Image.open(page_path) as image:
            assert image.width > 0 and image.height > 0
            assert image.convert("RGB").getbbox() is not None
            colors = image.convert("RGB").getcolors(maxcolors=100_000) or []
            assert len(colors) > 1  # boş/tek renk render değil


def test_multipage_first_page_only(tmp_path: Path) -> None:
    pdf = _make_pdf(tmp_path / "cok.pdf", 4)
    destination = tmp_path / "ilk.png"
    outcome = PopplerPdfAdapter().convert(pdf, destination, "pdf", "png", first_page_only=True)
    assert not outcome.is_multi
    assert outcome.produced == destination
    assert destination.is_file()
    assert detect_format(destination).format == "png"


def test_single_page_pdf_backward_compatible(tmp_path: Path) -> None:
    pdf = _make_pdf(tmp_path / "tek.pdf", 1)
    destination = tmp_path / "tek.png"
    outcome = PopplerPdfAdapter().convert(pdf, destination, "pdf", "png")
    assert not outcome.is_multi
    assert outcome.produced == destination
    assert destination.is_file()


def test_corrupt_pdf_raises_fileforge_error(tmp_path: Path) -> None:
    broken = tmp_path / "bozuk.pdf"
    broken.write_bytes(b"%PDF-1.4\n1 0 obj\n<< /Broken >>\n%%EOF\n")
    with pytest.raises(ConversionError) as exc_info:
        PopplerPdfAdapter().convert(broken, tmp_path / "out.png", "pdf", "png")
    assert isinstance(exc_info.value, FileForgeError)
