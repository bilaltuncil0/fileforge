"""Magic bytes + MIME tabanlı format algılama.

Kural: yalnızca uzantıya asla güvenilmez. Algılama sırası:
1. ``filetype`` ile magic bytes,
2. ZIP tabanlı OOXML/ODF için konteyner içi ``mimetype``/yol incelemesi,
3. metin ise içerik koklama (UTF-8, NUL yok),
4. yalnızca bilinen konteynerler için son çare uzantı eşlemesi.
"""

from __future__ import annotations

import zipfile
from pathlib import Path

import filetype

from fileforge.core.exceptions import InvalidInputError, UnsupportedFormatError
from fileforge.core.models import DetectedFormat

# MIME -> kanonik format
MIME_TO_FORMAT: dict[str, str] = {
    "image/png": "png",
    "image/jpeg": "jpg",
    "image/webp": "webp",
    "image/bmp": "bmp",
    "image/x-ms-bmp": "bmp",
    "image/tiff": "tiff",
    "application/pdf": "pdf",
    "text/plain": "txt",
    "application/rtf": "rtf",
    "application/msword": "doc",
    "application/vnd.ms-excel": "xls",
    "application/vnd.ms-powerpoint": "ppt",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": "docx",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": "xlsx",
    "application/vnd.openxmlformats-officedocument.presentationml.presentation": "pptx",
    "application/vnd.oasis.opendocument.text": "odt",
    "application/vnd.oasis.opendocument.spreadsheet": "ods",
    "application/vnd.oasis.opendocument.presentation": "odp",
    # Faz 2: medya
    "video/mp4": "mp4",
    "video/x-matroska": "mkv",
    "video/webm": "webm",
    "video/quicktime": "mov",
    "audio/mpeg": "mp3",
    "audio/mp3": "mp3",
    "audio/x-wav": "wav",
    "audio/wav": "wav",
    "audio/x-flac": "flac",
    "audio/flac": "flac",
    "audio/ogg": "ogg",
    "audio/x-m4a": "m4a",
    "audio/mp4": "m4a",
    "image/gif": "gif",
    # Faz 2: belgeler
    "application/epub+zip": "epub",
    "text/html": "html",
    "text/markdown": "md",
    "text/x-rst": "rst",
}

# Kanonik format -> birincil MIME
FORMAT_TO_MIME: dict[str, str] = {
    "png": "image/png",
    "jpg": "image/jpeg",
    "webp": "image/webp",
    "bmp": "image/bmp",
    "tiff": "image/tiff",
    "pdf": "application/pdf",
    "txt": "text/plain",
    "rtf": "application/rtf",
    "doc": "application/msword",
    "xls": "application/vnd.ms-excel",
    "ppt": "application/vnd.ms-powerpoint",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    "odt": "application/vnd.oasis.opendocument.text",
    "ods": "application/vnd.oasis.opendocument.spreadsheet",
    "odp": "application/vnd.oasis.opendocument.presentation",
    "mp4": "video/mp4",
    "mkv": "video/x-matroska",
    "webm": "video/webm",
    "mov": "video/quicktime",
    "mp3": "audio/mpeg",
    "wav": "audio/x-wav",
    "flac": "audio/flac",
    "ogg": "audio/ogg",
    "m4a": "audio/x-m4a",
    "gif": "image/gif",
    "epub": "application/epub+zip",
    "html": "text/html",
    "md": "text/markdown",
    "rst": "text/x-rst",
}

EXTENSION_TO_FORMAT: dict[str, str] = {
    "png": "png",
    "jpg": "jpg",
    "jpeg": "jpg",
    "webp": "webp",
    "bmp": "bmp",
    "tif": "tiff",
    "tiff": "tiff",
    "pdf": "pdf",
    "txt": "txt",
    "text": "txt",
    "rtf": "rtf",
    "doc": "doc",
    "docx": "docx",
    "xls": "xls",
    "xlsx": "xlsx",
    "ppt": "ppt",
    "pptx": "pptx",
    "odt": "odt",
    "ods": "ods",
    "odp": "odp",
    "mp4": "mp4",
    "mkv": "mkv",
    "webm": "webm",
    "mov": "mov",
    "mp3": "mp3",
    "wav": "wav",
    "flac": "flac",
    "ogg": "ogg",
    "m4a": "m4a",
    "gif": "gif",
    "epub": "epub",
    "md": "md",
    "markdown": "md",
    "html": "html",
    "htm": "html",
    "rst": "rst",
}

# Uzantıya yalnızca ikili/OLE konteyner MIME'ları için son çare izin verilir;
# ZIP tabanlı formatlar (OOXML/ODF/EPUB) _detect_container içinde doğrulanmalıdır.
_AMBIGUOUS_CONTAINER_MIMES = {
    "application/x-ole-storage",
    "application/octet-stream",
}

_ODF_MIMETYPE_BY_SUFFIX = {
    ".odt": "application/vnd.oasis.opendocument.text",
    ".ods": "application/vnd.oasis.opendocument.spreadsheet",
    ".odp": "application/vnd.oasis.opendocument.presentation",
}

_OOXML_MARKERS = {
    "word/": "docx",
    "xl/": "xlsx",
    "ppt/": "pptx",
}

_SNIFF_BYTES = 8192
_TEXT_HINT_BYTES = 1024
_MAX_ZIP_MIMETYPE_BYTES = 256


def normalize_format(name: str) -> str:
    """Format adı eşanlamlılarını kanonik ada çevirir."""
    lowered = name.strip().lower().lstrip(".")
    aliases = {"jpeg": "jpg", "tif": "tiff"}
    return aliases.get(lowered, lowered)


def detect_format(path: Path) -> DetectedFormat:
    """Bir dosyanın gerçek formatını magic bytes ile algılar."""
    path = Path(path)
    if not path.is_file():
        raise InvalidInputError(f"Girdi bir dosya değil: {path}")

    guess = filetype.guess(path)
    mime = guess.mime if guess is not None else None

    if mime is not None and mime in MIME_TO_FORMAT:
        return DetectedFormat(format=MIME_TO_FORMAT[mime], mime=mime, method="magic", path=path)

    container = _detect_container(path)
    if container is not None:
        fmt, container_mime = container
        return DetectedFormat(format=fmt, mime=container_mime, method="container", path=path)

    if _looks_like_text(path):
        text_format = _detect_text_format(path)
        return DetectedFormat(
            format=text_format,
            mime=FORMAT_TO_MIME[text_format],
            method="text-sniff",
            path=path,
        )

    if mime in _AMBIGUOUS_CONTAINER_MIMES:
        fallback = EXTENSION_TO_FORMAT.get(path.suffix.lower().lstrip("."))
        if fallback is not None:
            return DetectedFormat(
                format=fallback,
                mime=FORMAT_TO_MIME[fallback],
                method="extension",
                path=path,
            )

    raise UnsupportedFormatError(
        f"Format algılanamadı: {path.name} (magic MIME={mime or 'bilinmiyor'})"
    )


def _detect_container(path: Path) -> tuple[str, str] | None:
    """ZIP tabanlı ODF/OOXML dosyalarını içerikten tanır."""
    if not zipfile.is_zipfile(path):
        return None
    try:
        with zipfile.ZipFile(path) as archive:
            names = archive.namelist()
            if "mimetype" in names:
                info = archive.getinfo("mimetype")
                if info.file_size <= _MAX_ZIP_MIMETYPE_BYTES:
                    with archive.open(info) as member:
                        raw_bytes = member.read(_MAX_ZIP_MIMETYPE_BYTES + 1)
                    if len(raw_bytes) <= _MAX_ZIP_MIMETYPE_BYTES:
                        raw = raw_bytes.decode("ascii", errors="ignore").strip()
                        if raw in MIME_TO_FORMAT:
                            return MIME_TO_FORMAT[raw], raw
            suffix_mime = _ODF_MIMETYPE_BY_SUFFIX.get(path.suffix.lower())
            for marker, fmt in _OOXML_MARKERS.items():
                if any(name.startswith(marker) for name in names):
                    return fmt, FORMAT_TO_MIME[fmt]
            if suffix_mime and "META-INF/manifest.xml" in names:
                return MIME_TO_FORMAT[suffix_mime], suffix_mime
    except (zipfile.BadZipFile, OSError):
        return None
    return None


def _detect_text_format(path: Path) -> str:
    """Metin olduğu doğrulanmış dosyada güvenli biçimde alt tür seçer.

    Uzantı yalnızca *içerik metin çıktıktan sonra* kullanılır; böylece
    uzantıya tek başına güvenilmez.
    """
    suffix = path.suffix.lower().lstrip(".")
    if suffix in {"md", "markdown"}:
        return "md"
    if suffix in {"rst"}:
        return "rst"
    if suffix in {"html", "htm"}:
        return "html"
    try:
        with path.open("rb") as handle:
            sample = handle.read(_TEXT_HINT_BYTES).lstrip().lower()
    except OSError:
        sample = b""
    if sample.startswith(b"<!doctype html") or sample.startswith(b"<html"):
        return "html"
    return "txt"


def _looks_like_text(path: Path) -> bool:
    """İçeriği UTF-8 metin gibi görünüyor mu?"""
    try:
        with path.open("rb") as handle:
            sample = handle.read(_SNIFF_BYTES)
    except OSError:
        return False
    if not sample:
        return False
    if b"\x00" in sample:
        return False
    try:
        sample.decode("utf-8")
    except UnicodeDecodeError as exc:
        # Tampon sınırında (8192 byte) bölünmüş çok-baytlı UTF-8 karakterini kırp.
        if len(sample) == _SNIFF_BYTES and exc.reason == "unexpected end of data" and exc.start > 0:
            try:
                sample[: exc.start].decode("utf-8")
            except UnicodeDecodeError:
                return False
            return True
        return False
    return True
