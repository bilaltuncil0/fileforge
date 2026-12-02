"""Pillow tabanlı raster görüntü dönüşümleri (PNG, JPG, WEBP, BMP, TIFF, PDF)."""

from __future__ import annotations

import warnings
from pathlib import Path
from typing import TYPE_CHECKING

from fileforge.core.exceptions import ConversionError
from fileforge.core.models import ConversionOutcome, ConversionPair, Fidelity

if TYPE_CHECKING:
    from PIL import Image

RASTER_FORMATS = ("png", "jpg", "webp", "bmp", "tiff")
_MAX_IMAGE_PIXELS = 89_478_485

_PIL_FORMAT = {
    "png": "PNG",
    "jpg": "JPEG",
    "webp": "WEBP",
    "bmp": "BMP",
    "tiff": "TIFF",
    "pdf": "PDF",
}

# Bu hedefler kaynak ne olursa olsun yeniden kayıplı sıkıştırma uygular.
_LOSSY_TARGETS = {"jpg", "webp"}


def _has_alpha(image: Image.Image) -> bool:
    return image.mode in {"RGBA", "LA", "PA"} or (
        image.mode == "P" and "transparency" in image.info
    )


def _flatten_to_rgb(image: Image.Image) -> Image.Image:
    """Alfa kanalını beyaz zemin üzerine birleştirip RGB döndürür."""
    from PIL import Image as PILImage

    if _has_alpha(image):
        rgba = image if image.mode == "RGBA" else image.convert("RGBA")
        white_bg = PILImage.new("RGBA", rgba.size, (255, 255, 255, 255))
        return PILImage.alpha_composite(white_bg, rgba).convert("RGB")
    return image if image.mode == "RGB" else image.convert("RGB")


def _prepare_alpha_capable(image: Image.Image) -> Image.Image:
    """PNG/TIFF/WEBP için CMYK/P/LA modlarını güvenli RGB/RGBA'ya dönüştürür."""
    if _has_alpha(image):
        return image if image.mode == "RGBA" else image.convert("RGBA")
    if image.mode in {"RGB", "L", "1"}:
        return image
    return image.convert("RGB")


class PillowImageAdapter:
    """Görüntüleri Pillow ile dönüştürür; ek dış motor gerektirmez."""

    name = "pillow"
    engine = "pillow"
    install_hint = "Pillow Python paketi (pip install pillow)"

    def is_available(self) -> bool:
        try:
            from PIL import Image  # noqa: F401
        except ImportError:
            return False
        return True

    def supported_pairs(self) -> list[ConversionPair]:
        pairs: list[ConversionPair] = []
        targets = (*RASTER_FORMATS, "pdf")
        for source in RASTER_FORMATS:
            for target in targets:
                if source == target:
                    continue
                if target in _LOSSY_TARGETS:
                    fidelity = Fidelity.LOSSY
                elif target in {"png", "tiff", "bmp"}:
                    fidelity = Fidelity.LOSSLESS
                else:  # pdf
                    fidelity = Fidelity.HIGH
                pairs.append(
                    ConversionPair(
                        source=source,
                        target=target,
                        fidelity=fidelity,
                        engine=self.name,
                    )
                )
        return pairs

    def convert(
        self,
        source: Path,
        destination: Path,
        source_format: str,
        target_format: str,
        *,
        first_page_only: bool = False,
    ) -> ConversionOutcome:
        from PIL import Image, UnidentifiedImageError

        if target_format not in _PIL_FORMAT:
            raise ConversionError(f"Pillow hedef formatı desteklemiyor: {target_format}")

        Image.MAX_IMAGE_PIXELS = _MAX_IMAGE_PIXELS
        destination.parent.mkdir(parents=True, exist_ok=True)
        notes: list[str] = []

        try:
            with warnings.catch_warnings():
                warnings.simplefilter("error", Image.DecompressionBombWarning)
                with Image.open(source) as image:
                    if getattr(image, "n_frames", 1) > 1:
                        notes.append("çok sayfalı girdi: yalnızca ilk kare dönüştürüldü")
                    if target_format == "pdf":
                        _flatten_to_rgb(image).save(
                            destination, _PIL_FORMAT["pdf"], resolution=150.0
                        )
                    elif target_format == "jpg":
                        _flatten_to_rgb(image).save(
                            destination, _PIL_FORMAT["jpg"], quality=90, optimize=True
                        )
                    elif target_format == "bmp":
                        _flatten_to_rgb(image).save(destination, _PIL_FORMAT["bmp"])
                    elif target_format == "webp":
                        prepared = _prepare_alpha_capable(image)
                        if prepared.mode not in {"RGB", "RGBA"}:
                            prepared = prepared.convert("RGB")
                        prepared.save(destination, _PIL_FORMAT["webp"], quality=90)
                    else:  # png, tiff
                        prepared = _prepare_alpha_capable(image)
                        prepared.save(destination, _PIL_FORMAT[target_format])
        except (
            UnidentifiedImageError,
            Image.DecompressionBombError,
            Image.DecompressionBombWarning,
            OSError,
            ValueError,
        ) as exc:
            raise ConversionError(f"Görüntü dönüştürülemedi ({source.name}): {exc}") from exc

        if target_format == "pdf":
            notes.append("raster görüntü PDF'e gömüldü (metin katmanı yok)")

        return ConversionOutcome(
            produced=destination,
            message="; ".join(notes) if notes else "tamamlandı",
        )
