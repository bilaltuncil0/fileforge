"""FFmpeg adaptörü: video/ses dönüşümü ve videodan ses/GIF çıkarma.

Tüm çağrılar argüman listesiyle (``shell=False``) ve zaman aşımıyla yapılır.
FFmpeg kurulu değilse yalnızca ilgili rotalar devre dışı kalır.
"""

from __future__ import annotations

from pathlib import Path

from fileforge.adapters.base import BinaryEngineMixin
from fileforge.core.exceptions import ConversionError
from fileforge.core.models import ConversionOutcome, ConversionPair, Fidelity
from fileforge.runtime.runner import run

VIDEO_FORMATS = ("mp4", "mkv", "webm", "mov")
AUDIO_FORMATS = ("mp3", "wav", "flac", "ogg", "m4a")
GIF_FORMAT = "gif"

# Hedef formatın bu adımda eklediği kayıp düzeyi.
_TARGET_FIDELITY: dict[str, Fidelity] = {
    "mp4": Fidelity.LOSSY,
    "mkv": Fidelity.LOSSY,
    "webm": Fidelity.LOSSY,
    "mov": Fidelity.LOSSY,
    "gif": Fidelity.LOSSY,
    "mp3": Fidelity.LOSSY,
    "ogg": Fidelity.LOSSY,
    "m4a": Fidelity.LOSSY,
    "wav": Fidelity.LOSSLESS,
    "flac": Fidelity.LOSSLESS,
}

_AUDIO_CODECS: dict[str, list[str]] = {
    "mp3": ["-c:a", "libmp3lame", "-q:a", "2"],
    "wav": ["-c:a", "pcm_s16le"],
    "flac": ["-c:a", "flac"],
    "ogg": ["-c:a", "libvorbis", "-q:a", "5"],
    "m4a": ["-c:a", "aac", "-b:a", "192k"],
}

_H264_CODEC = [
    "-vf",
    "scale=trunc(iw/2)*2:trunc(ih/2)*2",
    "-c:v",
    "libx264",
    "-pix_fmt",
    "yuv420p",
    "-preset",
    "medium",
    "-crf",
    "23",
    "-c:a",
    "aac",
    "-b:a",
    "192k",
]

_VIDEO_CODECS: dict[str, list[str]] = {
    "mp4": _H264_CODEC,
    "mkv": _H264_CODEC,
    "mov": _H264_CODEC,
    "webm": ["-c:v", "libvpx-vp9", "-crf", "32", "-b:v", "0", "-c:a", "libopus"],
}

_TIMEOUT_SECONDS = 300.0


class FFmpegMediaAdapter(BinaryEngineMixin):
    """FFmpeg ile medya formatları arasında dönüşüm yapar."""

    name = "ffmpeg"
    engine = "ffmpeg"
    install_hint = "sudo apt install ffmpeg"

    def supported_pairs(self) -> list[ConversionPair]:
        pairs: list[ConversionPair] = []
        for source in VIDEO_FORMATS:
            for target in (*VIDEO_FORMATS, *AUDIO_FORMATS, GIF_FORMAT):
                if source != target:
                    pairs.append(self._pair(source, target))
        for source in AUDIO_FORMATS:
            for target in AUDIO_FORMATS:
                if source != target:
                    pairs.append(self._pair(source, target))
        for target in VIDEO_FORMATS:
            pairs.append(self._pair(GIF_FORMAT, target))
        return pairs

    def _pair(self, source: str, target: str) -> ConversionPair:
        return ConversionPair(
            source=source,
            target=target,
            fidelity=_TARGET_FIDELITY[target],
            engine=self.name,
        )

    def build_command(
        self,
        source: Path,
        destination: Path,
        source_format: str,
        target_format: str,
    ) -> list[str]:
        """Test edilebilir, güvenli ffmpeg argüman listesi üretir."""
        command = [
            "ffmpeg",
            "-y",
            "-nostdin",
            "-hide_banner",
            "-loglevel",
            "error",
            "-i",
            str(source),
        ]
        if target_format in AUDIO_FORMATS:
            command.extend(["-vn", *_AUDIO_CODECS[target_format]])
        elif target_format == GIF_FORMAT:
            command.extend(
                [
                    "-an",
                    "-vf",
                    "fps=10,scale=480:-1:flags=lanczos",
                    "-loop",
                    "0",
                ]
            )
        elif target_format in _VIDEO_CODECS:
            command.extend(["-map", "0:v:0", "-map", "0:a?", *_VIDEO_CODECS[target_format]])
        else:
            raise ConversionError(f"FFmpeg hedef formatı desteklemiyor: {target_format}")
        command.append(str(destination))
        return command

    def convert(
        self,
        source: Path,
        destination: Path,
        source_format: str,
        target_format: str,
        *,
        first_page_only: bool = False,
    ) -> ConversionOutcome:
        destination.parent.mkdir(parents=True, exist_ok=True)
        run(
            self.build_command(
                source.resolve(), destination.resolve(), source_format, target_format
            ),
            timeout=_TIMEOUT_SECONDS,
            cwd=destination.parent,
        )
        if not destination.is_file():
            raise ConversionError("FFmpeg çıktı üretmedi")
        return ConversionOutcome(
            produced=destination,
            message=f"ffmpeg {source_format} -> {target_format}",
        )
