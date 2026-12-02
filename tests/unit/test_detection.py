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
    note = tmp_path / "notes.log"
    note.write_text("merhaba dünya\nikinci satır\n", encoding="utf-8")
    detected = detect_format(note)
    assert detected.format == "txt"
    assert detected.method == "text-sniff"


def test_markdown_and_html_text_detection(tmp_path: Path) -> None:
    markdown = tmp_path / "readme.md"
    markdown.write_text("# Başlık\n\nmetin\n", encoding="utf-8")
    detected = detect_format(markdown)
    assert detected.format == "md"
    assert detected.method == "text-sniff"

    html = tmp_path / "sayfa.html"
    html.write_text("<!DOCTYPE html><html><body>merhaba</body></html>", encoding="utf-8")
    detected = detect_format(html)
    assert detected.format == "html"
    assert detected.method == "text-sniff"


def test_wav_magic_detection(tmp_path: Path) -> None:
    wav = tmp_path / "ses.dat"
    header = b"RIFF" + (36).to_bytes(4, "little") + b"WAVEfmt " + (16).to_bytes(4, "little")
    wav.write_bytes(header + b"\x01\x00\x01\x00\x40\x1f\x00\x00\x80\x3e\x00\x00\x02\x00\x10\x00")
    detected = detect_format(wav)
    assert detected.format == "wav"
    assert detected.method == "magic"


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


def test_text_sniffing_handles_split_utf8_at_8192_boundary(tmp_path: Path) -> None:
    # 8191 ASCII baytından hemen sonra 2 baytlık 'ğ' karakteri tam tampon sınırında bölünür.
    note = tmp_path / "sinir.txt"
    content = ("a" * 8191) + "ğşüçöı devam eden Türkçe metin\n"
    note.write_text(content, encoding="utf-8")
    detected = detect_format(note)
    assert detected.format == "txt"
    assert detected.method == "text-sniff"


def test_zip_oversized_mimetype_is_ignored_and_corrupt_zip_safe(tmp_path: Path) -> None:
    oversized = tmp_path / "sahte.bin"
    with zipfile.ZipFile(oversized, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("mimetype", "application/vnd.oasis.opendocument.text" + (" " * 512))
    with pytest.raises(UnsupportedFormatError):
        detect_format(oversized)

    corrupt = tmp_path / "bozuk.odt"
    corrupt.write_bytes(b"PK\x03\x04\x14\x00\x00\x00bozuk-zip-govdesi")
    with pytest.raises(UnsupportedFormatError):
        detect_format(corrupt)


def test_ole2_magic_detection_for_legacy_office(tmp_path: Path) -> None:
    ole_header = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\x00" * 64
    for ext, expected_mime in (
        ("doc", "application/msword"),
        ("xls", "application/vnd.ms-excel"),
        ("ppt", "application/vnd.ms-powerpoint"),
    ):
        sample = tmp_path / f"belge.{ext}"
        sample.write_bytes(ole_header)
        detected = detect_format(sample)
        assert detected.format == ext
        assert detected.mime == expected_mime

    unknown = tmp_path / "bilinmeyen.bin"
    unknown.write_bytes(ole_header)
    with pytest.raises(UnsupportedFormatError):
        detect_format(unknown)


def test_utf16_and_utf8_bom_text_detection(tmp_path: Path) -> None:
    utf16_le = tmp_path / "le.txt"
    utf16_le.write_bytes(b"\xff\xfe" + "Türkçe metin".encode("utf-16-le"))
    assert detect_format(utf16_le).format == "txt"

    utf16_be = tmp_path / "be.txt"
    utf16_be.write_bytes(b"\xfe\xff" + "Türkçe metin".encode("utf-16-be"))
    assert detect_format(utf16_be).format == "txt"

    utf8_bom = tmp_path / "sayfa.txt"
    utf8_bom.write_bytes(b"\xef\xbb\xbf<!DOCTYPE html><html></html>")
    assert detect_format(utf8_bom).format == "html"
