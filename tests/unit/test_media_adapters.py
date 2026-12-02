"""FFmpeg ve Pandoc adaptörlerinin komut üretimi ve güvenlik testleri."""

from __future__ import annotations

from pathlib import Path

from fileforge.adapters.ffmpeg_media import FFmpegMediaAdapter
from fileforge.adapters.pandoc_doc import PandocDocAdapter
from fileforge.core.models import Fidelity


def test_ffmpeg_pair_coverage_and_fidelity() -> None:
    adapter = FFmpegMediaAdapter()
    pairs = {(pair.source, pair.target): pair for pair in adapter.supported_pairs()}
    assert pairs[("mp4", "mp3")].fidelity is Fidelity.LOSSY
    assert pairs[("mp4", "gif")].fidelity is Fidelity.LOSSY
    assert pairs[("mp3", "wav")].fidelity is Fidelity.LOSSLESS
    assert pairs[("wav", "flac")].fidelity is Fidelity.LOSSLESS
    assert ("gif", "mp4") in pairs
    assert ("mp3", "mp4") not in pairs


def test_ffmpeg_audio_extraction_command_is_safe() -> None:
    adapter = FFmpegMediaAdapter()
    source = Path("/tmp/video; rm -rf ~.mp4")
    destination = Path("/tmp/out.mp3")
    command = adapter.build_command(source, destination, "mp4", "mp3")

    assert command[0] == "ffmpeg"
    assert command[1] == "-y"
    assert "-nostdin" in command
    assert command[command.index("-i") + 1] == str(source)
    assert command[-1] == str(destination)
    assert "-vn" in command
    assert "libmp3lame" in command
    # Enjeksiyon yok: tehlikeli ad tek bir argüman olarak kalır.
    assert sum(part == str(source) for part in command) == 1


def test_ffmpeg_video_and_gif_commands() -> None:
    adapter = FFmpegMediaAdapter()
    video_cmd = adapter.build_command(Path("a.mp4"), Path("b.webm"), "mp4", "webm")
    assert "libvpx-vp9" in video_cmd
    assert "-map" in video_cmd

    for target in ("mp4", "mkv", "mov"):
        h264_cmd = adapter.build_command(Path("a.gif"), Path(f"b.{target}"), "gif", target)
        assert "-pix_fmt" in h264_cmd
        assert h264_cmd[h264_cmd.index("-pix_fmt") + 1] == "yuv420p"
        assert "-vf" in h264_cmd
        assert h264_cmd[h264_cmd.index("-vf") + 1] == "scale=trunc(iw/2)*2:trunc(ih/2)*2"

    gif_cmd = adapter.build_command(Path("a.mp4"), Path("b.gif"), "mp4", "gif")
    assert "-vf" in gif_cmd
    assert "-an" in gif_cmd
    assert gif_cmd[-1] == "b.gif"
    assert sum(part == "a.mp4" for part in gif_cmd) == 1


def test_pandoc_pairs_and_commands() -> None:
    adapter = PandocDocAdapter()
    pairs = {(pair.source, pair.target) for pair in adapter.supported_pairs()}
    assert ("md", "html") in pairs
    assert ("md", "docx") in pairs
    assert ("rst", "epub") in pairs
    assert ("epub", "odt") in pairs
    assert ("md", "pdf") not in pairs  # TeX Live gerektiren doğrudan PDF yok

    html_cmd = adapter.build_command(Path("not.md"), Path("cikti.html"), "md", "html")
    assert html_cmd[0] == "pandoc"
    assert "--sandbox" in html_cmd
    assert html_cmd[html_cmd.index("-f") + 1] == "markdown"
    assert html_cmd[html_cmd.index("-t") + 1] == "html5"
    assert "--standalone" in html_cmd
    assert html_cmd[html_cmd.index("-o") + 1] == "cikti.html"

    docx_cmd = adapter.build_command(Path("x.html"), Path("y.docx"), "html", "docx")
    assert docx_cmd[docx_cmd.index("-t") + 1] == "docx"
    assert "--standalone" not in docx_cmd


def test_engine_availability_reports_missing(monkeypatch) -> None:
    monkeypatch.setattr("fileforge.adapters.base.shutil.which", lambda _name: None)
    assert FFmpegMediaAdapter().is_available() is False
    assert PandocDocAdapter().is_available() is False
    assert "apt install ffmpeg" in FFmpegMediaAdapter.install_hint
    assert "apt install pandoc" in PandocDocAdapter.install_hint
