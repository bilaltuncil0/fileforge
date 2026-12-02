"""MIME/magic algılama birim testleri."""

from __future__ import annotations

import zipfile
from pathlib import Path

import pytest
from PIL import Image

from fileforge.core.detection import detect_format
from fileforge.core.exceptions import InvalidInputError, UnsupportedFormatError


def _make_png(path: Path) -> Path:
    Image.new("RGB", (8, 8), (12, 34, 56)).save(path, "PNG")
    return path


def test_detects_png_from_magic_bytes(tmp_path: Path) -> None:
    detected = detect_format(_make_png(tmp_path / "image.png"))
    assert detected.format == "png"
    assert detected.mime == "image/png"
    assert detected.method == "magic"


def test_magic_bytes_win_over_lying_extension(tmp_path: Path) -> None:
    lying = _make_png(tmp_path / "actually_png.jpg")
    detected = detect_format(lying)
    assert detected.format == "png"
    assert detected.method == "magic"


def test_text_sniffing_for_plain_file(tmp_path: Path) -> None:
    note = tmp_path / "notes.md"
    note.write_text("merhaba dünya\nikinci satır\n", encoding="utf-8")
    detected = detect_format(note)
    assert detected.format == "txt"
    assert detected.method == "text-sniff"


def test_odf_container_detection(tmp_path: Path) -> None:
    odt = tmp_path / "belge.odt"
    with zipfile.ZipFile(odt, "w") as archive:
        archive.writestr("mimetype", "application/vnd.oasis.opendocument.text", zipfile.ZIP_STORED)
        archive.writestr("META-INF/manifest.xml", "<manifest/>")
        archive.writestr("content.xml", "<office/>")
    detected = detect_format(odt)
    assert detected.format == "odt"
    # filetype bunu doğrudan tanıyorsa magic, aksi halde konteyner yolu kullanılır.
    assert detected.method in {"magic", "container"}


def test_unreadable_format_raises(tmp_path: Path) -> None:
    binary = tmp_path / "blob.bin"
    binary.write_bytes(b"\x00\x01\x02\x03\xff\xfe")
    with pytest.raises(UnsupportedFormatError):
        detect_format(binary)


def test_missing_file_raises(tmp_path: Path) -> None:
    with pytest.raises(InvalidInputError):
        detect_format(tmp_path / "yok.png")
