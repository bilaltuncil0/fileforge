"""Pillow adaptörü ile gerçek (sahte olmayan) dönüşüm testleri."""

from __future__ import annotations

from pathlib import Path

import filetype
import pytest
from PIL import Image

from fileforge.adapters.pillow_img import PillowImageAdapter
from fileforge.core.detection import detect_format
from fileforge.core.exceptions import ConversionError, FileForgeError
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


def test_corrupt_image_raises_fileforge_error(tmp_path: Path) -> None:
    broken = tmp_path / "bozuk.png"
    broken.write_bytes(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDRbozuk")
    with pytest.raises(ConversionError) as exc_info:
        PillowImageAdapter().convert(broken, tmp_path / "out.jpg", "png", "jpg")
    assert isinstance(exc_info.value, FileForgeError)


def test_cmyk_to_png_and_rgba_to_tiff_preserve_alpha(tmp_path: Path) -> None:
    adapter = PillowImageAdapter()

    cmyk_tif = tmp_path / "cmyk.tiff"
    Image.new("CMYK", (12, 12), (0, 200, 180, 10)).save(cmyk_tif, "TIFF")
    png_out = tmp_path / "from_cmyk.png"
    adapter.convert(cmyk_tif, png_out, "tiff", "png")
    assert detect_format(png_out).format == "png"
    with Image.open(png_out) as converted:
        assert converted.mode == "RGB"

    rgba_png = tmp_path / "alpha.png"
    Image.new("RGBA", (10, 10), (15, 45, 90, 128)).save(rgba_png, "PNG")
    tiff_out = tmp_path / "alpha.tiff"
    adapter.convert(rgba_png, tiff_out, "png", "tiff")
    assert detect_format(tiff_out).format == "tiff"
    with Image.open(tiff_out) as tiff_img:
        assert tiff_img.mode == "RGBA"
        assert tiff_img.getpixel((0, 0))[3] == 128


def test_transparent_rgba_to_jpg_and_bmp_composites_white_background(tmp_path: Path) -> None:
    adapter = PillowImageAdapter()
    src = tmp_path / "seffaf.png"
    img = Image.new("RGBA", (16, 16), (0, 0, 0, 0))
    img.putpixel((8, 8), (200, 20, 20, 255))
    img.save(src, "PNG")

    jpg_out = tmp_path / "seffaf.jpg"
    adapter.convert(src, jpg_out, "png", "jpg")
    with Image.open(jpg_out) as jpg_img:
        corner = jpg_img.getpixel((0, 0))
        assert all(channel >= 245 for channel in corner), f"Beklenen beyaz zemin, gelen: {corner}"

    bmp_out = tmp_path / "seffaf.bmp"
    adapter.convert(src, bmp_out, "png", "bmp")
    with Image.open(bmp_out) as bmp_img:
        assert bmp_img.getpixel((0, 0)) == (255, 255, 255)
