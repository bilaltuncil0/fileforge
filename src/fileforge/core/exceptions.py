"""FileForge tipli hata hiyerarşisi."""

from __future__ import annotations


class FileForgeError(Exception):
    """Tüm FileForge hatalarının ortak atası."""


class UnsupportedFormatError(FileForgeError):
    """Kaynak veya hedef format desteklenmiyor ya da dönüşüm rotası yok."""


class MissingEngineError(FileForgeError):
    """Gerekli dış motor (LibreOffice/Poppler vb.) sistemde kurulu değil."""


class ConversionTimeoutError(FileForgeError):
    """Dönüşüm izin verilen süre içinde tamamlanmadı."""


class ConversionError(FileForgeError):
    """Dönüşüm sırasında dış araç hata döndürdü."""


class InvalidInputError(FileForgeError):
    """Girdi yolu yok, bir dosya değil veya güvenlik doğrulamasından geçmedi."""


class PathTraversalError(InvalidInputError):
    """Bir yol, izin verilen çalışma dizininin dışına çıkmaya çalışıyor."""
