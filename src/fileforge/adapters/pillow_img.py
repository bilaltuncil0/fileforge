"""Pillow tabanlı raster görüntü dönüşümleri (PNG, JPG, WEBP, BMP, TIFF, PDF)."""

from __future__ import annotations

from pathlib import Path

from fileforge.core.models import ConversionOutcome, ConversionPair, Fidelity

RASTER_FORMATS = ("png", "jpg", "webp", "bmp", "tiff")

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
        from PIL import Image

        destination.parent.mkdir(parents=True, exist_ok=True)
        notes: list[str] = []

        with Image.open(source) as image:
            if getattr(image, "n_frames", 1) > 1:
                notes.append("çok sayfalı girdi: yalnızca ilk kare dönüştürüldü")
            if target_format == "pdf":
                image.convert("RGB").save(destination, _PIL_FORMAT["pdf"], resolution=150.0)
            elif target_format == "jpg":
                image.convert("RGB").save(
                    destination, _PIL_FORMAT["jpg"], quality=90, optimize=True
                )
            elif target_format == "webp":
                image.convert("RGBA" if image.mode in {"RGBA", "LA"} else "RGB").save(
                    destination, _PIL_FORMAT["webp"], quality=90
                )
            elif target_format in {"bmp", "tiff"}:
                image.convert("RGB").save(destination, _PIL_FORMAT[target_format])
            else:  # png
                image.save(destination, _PIL_FORMAT["png"])

        if target_format == "pdf":
            notes.append("raster görüntü PDF'e gömüldü (metin katmanı yok)")

        return ConversionOutcome(
            produced=destination,
            message="; ".join(notes) if notes else "tamamlandı",
        )
