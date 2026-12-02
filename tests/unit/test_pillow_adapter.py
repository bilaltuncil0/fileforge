"""Pillow adaptörü ile gerçek (sahte olmayan) dönüşüm testleri."""

from __future__ import annotations

from pathlib import Path

import filetype
from PIL import Image

from fileforge.adapters.pillow_img import PillowImageAdapter
from fileforge.core.detection import detect_format
from fileforge.core.models import Fidelity


def _png(tmp_path: Path) -> Path:
    path = tmp_path / "source.png"
    Image.new("RGBA", (16, 12), (200, 30, 40, 255)).save(path, "PNG")
    return path


def test_png_to_jpg_real_conversion(tmp_path: Path) -> None:
    adapter = PillowImageAdapter()
    assert adapter.is_available()
    destination = tmp_path / "out.jpg"
    outcome = adapter.convert(_png(tmp_path), destination, "png", "jpg")

    assert outcome.produced == destination
    assert destination.is_file() and destination.stat().st_size > 0
    detected = detect_format(destination)
    assert detected.format == "jpg"
    assert filetype.guess(destination).mime == "image/jpeg"
    with Image.open(destination) as image:
        assert image.size == (16, 12)


def test_png_to_pdf_real_conversion(tmp_path: Path) -> None:
    adapter = PillowImageAdapter()
    destination = tmp_path / "out.pdf"
    adapter.convert(_png(tmp_path), destination, "png", "pdf")

    detected = detect_format(destination)
    assert detected.format == "pdf"
    assert destination.read_bytes().startswith(b"%PDF")


def test_fidelity_labels_are_honest() -> None:
    pairs = {(p.source, p.target): p.fidelity for p in PillowImageAdapter().supported_pairs()}
    assert pairs[("png", "jpg")] is Fidelity.LOSSY
    assert pairs[("png", "webp")] is Fidelity.LOSSY
    assert pairs[("png", "tiff")] is Fidelity.LOSSLESS
    assert pairs[("jpg", "png")] is Fidelity.LOSSLESS
    assert pairs[("png", "pdf")] is Fidelity.HIGH
    assert ("png", "png") not in pairs
