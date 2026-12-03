"""Tesseract OCR adaptörü: görsellerden ve taranmış PDF'lerden metin (TXT/MD) çıkarır.

Görseller doğrudan Tesseract'a verilir. PDF'ler için mevcut Poppler hattı
kullanılır (`pdftoppm` ile sayfa görselleri), her sayfa sırayla OCR'lanıp
tek bir TXT/MD çıktısında birleştirilir. Metin daima geçici sandbox dosyası
üzerinden okunur; `stdout` sınırı nedeniyle boru hattına güvenilmez.
"""

from __future__ import annotations

import os
import re
import shutil
from collections.abc import Sequence
from pathlib import Path

from fileforge.adapters.base import BinaryEngineMixin
from fileforge.core.exceptions import ConversionError, FileForgeError, MissingEngineError
from fileforge.core.models import ConversionOutcome, ConversionPair, Fidelity
from fileforge.runtime.runner import run

IMAGE_FORMATS = ("png", "jpg", "webp", "tiff", "bmp")
OCR_TARGETS = ("txt", "md")
SOURCE_FORMATS = (*IMAGE_FORMATS, "pdf")

LANG_ENV_VAR = "TESSERACT_LANG"
DEFAULT_LANGS = ("eng", "tur")

_LANG_PATTERN = re.compile(r"^[a-z]{3}(?:_[a-z0-9]+)?$")
_NON_TEXT_LANGS = frozenset({"osd"})
_LANG_SPLIT = re.compile(r"[+,;\s]+")

_OCR_TIMEOUT_SECONDS = 180.0
_RENDER_TIMEOUT_SECONDS = 240.0
_LIST_TIMEOUT_SECONDS = 30.0
_RENDER_DPI = "300"

_PAGE_DIGITS = re.compile(r"(\d+)$")


def _page_number(path: Path) -> int:
    match = _PAGE_DIGITS.search(path.stem)
    return int(match.group(1)) if match else 0


def _is_lang_token(candidate: str) -> bool:
    return _LANG_PATTERN.match(candidate) is not None


class TesseractOcrAdapter(BinaryEngineMixin):
    """Tesseract ile görsel/taranmış PDF -> düz metin veya Markdown."""

    name = "tesseract"
    engine = "tesseract"
    install_hint = "sudo apt install tesseract-ocr"

    def __init__(self) -> None:
        self._installed_langs: tuple[str, ...] | None = None

    # ------------------------------------------------------------ kayit bilgisi
    def supported_pairs(self) -> list[ConversionPair]:
        return [
            ConversionPair(
                source=source,
                target=target,
                fidelity=Fidelity.BEST_EFFORT,
                engine=self.name,
            )
            for source in SOURCE_FORMATS
            for target in OCR_TARGETS
        ]

    # ------------------------------------------------------------------ diller
    def requested_languages(self) -> tuple[str, ...]:
        """``TESSERACT_LANG`` içeriği; geçersiz/boş ise güvenli varsayılanlar."""
        raw = os.environ.get(LANG_ENV_VAR, "")
        tokens = [token.strip().lower() for token in _LANG_SPLIT.split(raw)]
        valid = tuple(dict.fromkeys(token for token in tokens if _is_lang_token(token)))
        return valid or DEFAULT_LANGS

    def installed_languages(self) -> tuple[str, ...]:
        """``tesseract --list-langs`` çıktısı; motor yoksa/okunamazsa boş tuple."""
        if self._installed_langs is not None:
            return self._installed_langs
        try:
            listing = run(["tesseract", "--list-langs"], timeout=_LIST_TIMEOUT_SECONDS)
        except FileForgeError:
            return ()
        lines = (listing.stdout or "").splitlines() + (listing.stderr or "").splitlines()
        langs: list[str] = []
        for line in lines:
            candidate = line.strip().strip('"').lower()
            if _is_lang_token(candidate):
                langs.append(candidate)
        unique = tuple(dict.fromkeys(langs))
        if unique:
            self._installed_langs = unique
        return unique

    def resolve_languages(self) -> str:
        """İstenen dilleri kurulu dillerle doğrular; kırılmadan güvenli düşüş yapar."""
        requested = self.requested_languages()
        installed = self.installed_languages()
        if not installed:
            return "+".join(requested)

        chosen = [lang for lang in requested if lang in installed]
        if chosen:
            return "+".join(dict.fromkeys(chosen))

        text_langs = [lang for lang in installed if lang not in _NON_TEXT_LANGS] or list(installed)
        for fallback in ("eng", *text_langs):
            if fallback in installed:
                return fallback
        return "+".join(requested)

    # ------------------------------------------------------------------ komut
    def build_command(self, image: Path, output_base: Path, languages: str) -> list[str]:
        """Test edilebilir, güvenli tesseract argüman listesi üretir (shell yok)."""
        command = ["tesseract", str(image), str(output_base)]
        if languages:
            command.extend(["-l", languages])
        return command

    def build_render_command(
        self, source: Path, prefix: Path, *, first_page_only: bool
    ) -> list[str]:
        """PDF sayfalarını OCR için PNG görsellere çeviren poppler komutu."""
        command = ["pdftoppm", "-png", "-r", _RENDER_DPI]
        if first_page_only:
            command.extend(["-f", "1", "-l", "1"])
        command.extend([str(source), str(prefix)])
        return command

    # --------------------------------------------------------------- donusturum
    def convert(
        self,
        source: Path,
        destination: Path,
        source_format: str,
        target_format: str,
        *,
        first_page_only: bool = False,
    ) -> ConversionOutcome:
        if source_format not in SOURCE_FORMATS:
            raise ConversionError(f"Tesseract adaptörü girdiyi desteklemiyor: {source_format}")
        if target_format not in OCR_TARGETS:
            raise ConversionError(f"Tesseract hedefi desteklemiyor: {target_format}")
        self._require_engine()

        destination.parent.mkdir(parents=True, exist_ok=True)
        work_dir = destination.parent / f"{destination.stem}_ocr"
        work_dir.mkdir(parents=True, exist_ok=True)

        languages = self.resolve_languages()
        pages = self._extract_pages(
            source, source_format, work_dir, first_page_only=first_page_only
        )
        texts = [
            self._ocr_page(page, work_dir, index, languages) for index, page in enumerate(pages)
        ]
        readable = [text for text in texts if text]
        if not readable:
            raise ConversionError(
                f"Tesseract '{source.name}' içinden metin çıkaramadı "
                "(sayfalar boş, çok düşük çözünürlüklü veya okunaksız olabilir)"
            )

        destination.write_text(
            self._compose(texts, target_format=target_format),
            encoding="utf-8",
        )
        return ConversionOutcome(
            produced=destination,
            message=(f"tesseract OCR (dil={languages}); {len(readable)}/{len(pages)} sayfa okundu"),
        )

    # ------------------------------------------------------------------ yardim
    def _require_engine(self) -> None:
        if not self.is_available():
            raise MissingEngineError(f"Tesseract kurulu değil: {self.install_hint}")

    def _extract_pages(
        self,
        source: Path,
        source_format: str,
        work_dir: Path,
        *,
        first_page_only: bool,
    ) -> list[Path]:
        if source_format != "pdf":
            return [source.resolve()]
        if shutil.which("pdftoppm") is None:
            raise MissingEngineError(
                "Taranmış PDF OCR için poppler-utils gerekli: sudo apt install poppler-utils"
            )

        render_dir = work_dir / "pages"
        render_dir.mkdir(parents=True, exist_ok=True)
        prefix = render_dir / "page"
        run(
            self.build_render_command(
                source.resolve(), prefix.resolve(), first_page_only=first_page_only
            ),
            timeout=_RENDER_TIMEOUT_SECONDS,
            cwd=render_dir,
        )
        rendered = sorted(render_dir.glob("page*.png"), key=_page_number)
        if not rendered:
            raise ConversionError("pdftoppm OCR için PDF sayfası üretmedi")
        return rendered

    def _ocr_page(self, page: Path, work_dir: Path, index: int, languages: str) -> str:
        output_base = work_dir / f"text-{index + 1:04d}"
        run(
            self.build_command(page.resolve(), output_base.resolve(), languages),
            timeout=_OCR_TIMEOUT_SECONDS,
            cwd=work_dir,
        )
        produced = output_base.with_suffix(".txt")
        if not produced.is_file():
            raise ConversionError(f"Tesseract metin çıktısı üretmedi: {page.name}")
        return produced.read_text(encoding="utf-8", errors="replace").strip()

    @staticmethod
    def _compose(pages: Sequence[str], *, target_format: str) -> str:
        """Sayfa metinlerini sırasıyla tek çıktıda birleştirir."""
        kept = [(index, text) for index, text in enumerate(pages, start=1) if text]
        if target_format == "md" and len(pages) > 1:
            body = "\n\n".join(f"## Sayfa {index:03d}\n\n{text}" for index, text in kept)
        else:
            body = "\n\n".join(text for _, text in kept)
        return f"{body}\n"
