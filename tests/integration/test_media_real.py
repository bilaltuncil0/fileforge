"""CI'da kurulu gerçek FFmpeg ve Pandoc motorlarıyla dönüşüm entegrasyon testleri."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

from fileforge.adapters.ffmpeg_media import FFmpegMediaAdapter
from fileforge.adapters.pandoc_doc import PandocDocAdapter
from fileforge.core.detection import detect_format


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg kurulu değil")
def test_ffmpeg_real_wav_to_mp3_and_synthetic_video(tmp_path: Path) -> None:
    wav_in = tmp_path / "tone.wav"
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:duration=0.3",
            str(wav_in),
        ],
        check=True,
        capture_output=True,
    )
    mp3_out = tmp_path / "tone.mp3"
    outcome = FFmpegMediaAdapter().convert(wav_in, mp3_out, "wav", "mp3")
    assert outcome.produced.is_file()
    assert detect_format(mp3_out).format == "mp3"

    # Tek piksel boyutlu GIF -> MKV (yuv420p + çift sayı scale filtresi doğrulaması)
    odd_gif = tmp_path / "odd.gif"
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "testsrc=size=65x49:rate=10:duration=0.3",
            str(odd_gif),
        ],
        check=True,
        capture_output=True,
    )
    mkv_out = tmp_path / "out.mkv"
    FFmpegMediaAdapter().convert(odd_gif, mkv_out, "gif", "mkv")
    assert mkv_out.is_file() and mkv_out.stat().st_size > 0
    assert detect_format(mkv_out).format == "mkv"


@pytest.mark.skipif(shutil.which("pandoc") is None, reason="pandoc kurulu değil")
def test_pandoc_real_md_to_html_and_docx(tmp_path: Path) -> None:
    md_in = tmp_path / "notlar.md"
    md_in.write_text("# Başlık\n\nMerhaba **FileForge**.\n", encoding="utf-8")

    adapter = PandocDocAdapter()
    html_out = tmp_path / "notlar.html"
    adapter.convert(md_in, html_out, "md", "html")
    assert html_out.is_file()
    assert detect_format(html_out).format == "html"
    assert "FileForge" in html_out.read_text(encoding="utf-8")

    docx_out = tmp_path / "notlar.docx"
    adapter.convert(md_in, docx_out, "md", "docx")
    assert docx_out.is_file()
    assert detect_format(docx_out).format == "docx"
