"""Tesseract OCR adaptörü birim testleri.

Dış ikili çağrıları sahte bir ``run`` ile taklit edilir; yalnızca son iki test
gerçek ``tesseract`` kuruluysa çalışır (aksi halde atlanır).
"""

from __future__ import annotations

import shutil
from pathlib import Path
from subprocess import CompletedProcess

import pytest

from fileforge.adapters.tesseract_ocr import (
    LANG_ENV_VAR,
    TesseractOcrAdapter,
)
from fileforge.core.exceptions import ConversionError, MissingEngineError
from fileforge.core.models import Fidelity

FONT_CANDIDATES = (
    Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
    Path("/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf"),
)


class FakeRun:
    """tesseract/pdftoppm çağrılarını kaydeden ve çıktı dosyaları üreten sahte runner."""

    def __init__(
        self,
        *,
        langs: tuple[str, ...] = ("eng", "osd", "tur"),
        ocr_texts: list[str] | None = None,
        produce_file: bool = True,
        pdf_pages: int = 1,
    ) -> None:
        self.langs = langs
        self.ocr_texts = list(ocr_texts) if ocr_texts is not None else ["Merhaba Dünya"]
        self.produce_file = produce_file
        self.pdf_pages = pdf_pages
        self.calls: list[list[str]] = []

    def __call__(self, cmd, *, timeout=None, cwd=None, env=None):  # type: ignore[no-untyped-def]
        argv = [str(part) for part in cmd]
        self.calls.append(argv)
        working_dir = Path(cwd) if cwd is not None else Path.cwd()

        if argv[:2] == ["tesseract", "--list-langs"]:
            listing = "List of available languages (3):\n" + "\n".join(self.langs)
            return CompletedProcess(argv, 0, listing, "")

        if argv[0] == "pdftoppm":
            prefix = Path(argv[-1])
            for page in range(1, self.pdf_pages + 1):
                (working_dir / f"{prefix.name}-{page:02d}.png").write_bytes(b"png")
            return CompletedProcess(argv, 0, "", "")

        assert argv[0] == "tesseract", argv
        output_base = Path(argv[2])
        text = self.ocr_texts.pop(0) if self.ocr_texts else ""
        if self.produce_file:
            output_base.with_suffix(".txt").write_text(text, encoding="utf-8")
        return CompletedProcess(argv, 0, "", "")

    @property
    def ocr_commands(self) -> list[list[str]]:
        return [
            call for call in self.calls if call[0] == "tesseract" and "--list-langs" not in call
        ]


@pytest.fixture()
def adapter() -> TesseractOcrAdapter:
    return TesseractOcrAdapter()


def _install_fake_run(monkeypatch: pytest.MonkeyPatch, fake: FakeRun) -> FakeRun:
    monkeypatch.setattr("fileforge.adapters.tesseract_ocr.run", fake)
    monkeypatch.setattr(
        "fileforge.adapters.tesseract_ocr.shutil.which",
        lambda name: f"/usr/bin/{name}",
    )
    return fake


def test_registry_metadata(adapter: TesseractOcrAdapter) -> None:
    assert adapter.name == "tesseract"
    assert adapter.engine == "tesseract"
    assert adapter.install_hint == "sudo apt install tesseract-ocr"


def test_supported_pairs_cover_images_and_pdf(adapter: TesseractOcrAdapter) -> None:
    pairs = {(pair.source, pair.target) for pair in adapter.supported_pairs()}
    assert ("png", "txt") in pairs
    assert ("jpg", "md") in pairs
    assert ("tiff", "txt") in pairs
    assert ("bmp", "md") in pairs
    assert ("pdf", "txt") in pairs
    assert ("pdf", "md") in pairs
    assert ("jpeg", "txt") not in pairs  # kanonik ad jpg kullanılır
    assert all(pair.fidelity is Fidelity.BEST_EFFORT for pair in adapter.supported_pairs())


def test_build_command_is_safe_argv(adapter: TesseractOcrAdapter) -> None:
    command = adapter.build_command(Path("girdi.png"), Path("/tmp/sbx/metin"), "eng+tur")
    assert command == ["tesseract", "girdi.png", "/tmp/sbx/metin", "-l", "eng+tur"]
    assert all(" " not in part or part.endswith((".png", ".txt")) for part in command)
    assert not any(part in {"&&", ";", "|"} for part in command)


def test_render_command_limits_pages_when_first_page_only(adapter: TesseractOcrAdapter) -> None:
    full = adapter.build_render_command(Path("a.pdf"), Path("/tmp/x/page"), first_page_only=False)
    assert full[:3] == ["pdftoppm", "-png", "-r"]
    assert "-f" not in full

    single = adapter.build_render_command(Path("a.pdf"), Path("/tmp/x/page"), first_page_only=True)
    assert single[:4] == ["pdftoppm", "-png", "-r", "300"]
    assert single[4:8] == ["-f", "1", "-l", "1"]


def test_missing_binary_raises_missing_engine(
    adapter: TesseractOcrAdapter,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    monkeypatch.setattr("fileforge.adapters.tesseract_ocr.shutil.which", lambda _name: None)
    source = tmp_path / "girdi.png"
    source.write_bytes(b"png")

    with pytest.raises(MissingEngineError, match="Tesseract kurulu değil"):
        adapter.convert(source, tmp_path / "out" / "metin.txt", "png", "txt")


def test_image_to_txt_writes_ocr_text(
    adapter: TesseractOcrAdapter, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    fake = _install_fake_run(monkeypatch, FakeRun(ocr_texts=["Birinci sayfa metni"]))
    source = tmp_path / "girdi.png"
    source.write_bytes(b"png")

    outcome = adapter.convert(source, tmp_path / "out" / "metin.txt", "png", "txt")

    assert outcome.produced.is_file()
    assert outcome.produced.read_text(encoding="utf-8") == "Birinci sayfa metni\n"
    assert "dil=eng+tur" in outcome.message
    assert "1/1 sayfa okundu" in outcome.message
    assert fake.ocr_commands[0][:2] == ["tesseract", str(source.resolve())]
    assert fake.ocr_commands[0][3:] == ["-l", "eng+tur"]


def test_image_to_md_produces_markdown_file(
    adapter: TesseractOcrAdapter, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _install_fake_run(monkeypatch, FakeRun(ocr_texts=["Başlık\n\nparagraf"]))
    source = tmp_path / "girdi.jpg"
    source.write_bytes(b"jpg")

    destination = tmp_path / "out" / "metin.md"
    outcome = adapter.convert(source, destination, "jpg", "md")

    assert outcome.produced == destination
    assert destination.read_text(encoding="utf-8").startswith("Başlık")
    assert "## Sayfa" not in destination.read_text(encoding="utf-8")


def test_multipage_pdf_pages_are_ocr_in_order(
    adapter: TesseractOcrAdapter, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    fake = _install_fake_run(monkeypatch, FakeRun(pdf_pages=3, ocr_texts=["bir", "iki", "üç"]))
    source = tmp_path / "taranmis.pdf"
    source.write_bytes(b"%PDF")

    txt = tmp_path / "out" / "metin.txt"
    outcome = adapter.convert(source, txt, "pdf", "txt")
    assert outcome.produced.read_text(encoding="utf-8") == "bir\n\niki\n\nüç\n"
    assert "3/3 sayfa okundu" in outcome.message

    renders = [call for call in fake.calls if call[0] == "pdftoppm"]
    assert len(renders) == 1
    assert [call[1] for call in fake.ocr_commands] == [
        str(tmp_path / "out" / "metin_ocr" / "pages" / "page-01.png"),
        str(tmp_path / "out" / "metin_ocr" / "pages" / "page-02.png"),
        str(tmp_path / "out" / "metin_ocr" / "pages" / "page-03.png"),
    ]


def test_multipage_pdf_markdown_adds_page_headings(
    adapter: TesseractOcrAdapter, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _install_fake_run(monkeypatch, FakeRun(pdf_pages=2, ocr_texts=["birinci", "ikinci"]))
    source = tmp_path / "taranmis.pdf"
    source.write_bytes(b"%PDF")

    markdown = tmp_path / "out" / "metin.md"
    adapter.convert(source, markdown, "pdf", "md")

    body = markdown.read_text(encoding="utf-8")
    assert body.index("## Sayfa 001") < body.index("birinci")
    assert body.index("birinci") < body.index("## Sayfa 002")
    assert body.index("## Sayfa 002") < body.index("ikinci")


def test_empty_ocr_text_raises_meaningful_error(
    adapter: TesseractOcrAdapter, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _install_fake_run(monkeypatch, FakeRun(ocr_texts=["   \n  "]))
    source = tmp_path / "bos.png"
    source.write_bytes(b"png")

    with pytest.raises(ConversionError, match="metin çıkaramadı"):
        adapter.convert(source, tmp_path / "out" / "metin.txt", "png", "txt")


def test_missing_ocr_output_file_raises(
    adapter: TesseractOcrAdapter, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _install_fake_run(monkeypatch, FakeRun(produce_file=False))
    source = tmp_path / "girdi.png"
    source.write_bytes(b"png")

    with pytest.raises(ConversionError, match="metin çıktısı üretmedi"):
        adapter.convert(source, tmp_path / "out" / "metin.txt", "png", "txt")


def test_pdf_without_poppler_raises_missing_engine(
    adapter: TesseractOcrAdapter, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _install_fake_run(monkeypatch, FakeRun())
    monkeypatch.setattr(
        "fileforge.adapters.tesseract_ocr.shutil.which",
        lambda name: "/usr/bin/tesseract" if name == "tesseract" else None,
    )
    source = tmp_path / "taranmis.pdf"
    source.write_bytes(b"%PDF")

    with pytest.raises(MissingEngineError, match="poppler-utils"):
        adapter.convert(source, tmp_path / "out" / "metin.txt", "pdf", "txt")


def test_first_page_only_renders_single_page(
    adapter: TesseractOcrAdapter, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    fake = _install_fake_run(monkeypatch, FakeRun(pdf_pages=1, ocr_texts=["sadece bir"]))
    source = tmp_path / "taranmis.pdf"
    source.write_bytes(b"%PDF")

    outcome = adapter.convert(
        source, tmp_path / "out" / "metin.txt", "pdf", "txt", first_page_only=True
    )

    assert outcome.produced.read_text(encoding="utf-8") == "sadece bir\n"
    render = next(call for call in fake.calls if call[0] == "pdftoppm")
    assert render[4:8] == ["-f", "1", "-l", "1"]


def test_language_selection_prefers_installed_requested(
    adapter: TesseractOcrAdapter, monkeypatch: pytest.MonkeyPatch
) -> None:
    _install_fake_run(monkeypatch, FakeRun(langs=("eng", "osd", "tur")))
    monkeypatch.setenv(LANG_ENV_VAR, "tur")
    assert adapter.resolve_languages() == "tur"


def test_language_falls_back_when_requested_missing(
    adapter: TesseractOcrAdapter, monkeypatch: pytest.MonkeyPatch
) -> None:
    _install_fake_run(monkeypatch, FakeRun(langs=("eng", "osd")))
    monkeypatch.setenv(LANG_ENV_VAR, "deu+jpn")
    assert adapter.resolve_languages() == "eng"


def test_language_falls_back_to_first_text_language(
    adapter: TesseractOcrAdapter, monkeypatch: pytest.MonkeyPatch
) -> None:
    _install_fake_run(monkeypatch, FakeRun(langs=("osd", "fra")))
    monkeypatch.setenv(LANG_ENV_VAR, "eng,tur")
    assert adapter.resolve_languages() == "fra"


def test_invalid_language_env_falls_back_to_defaults(
    adapter: TesseractOcrAdapter, monkeypatch: pytest.MonkeyPatch
) -> None:
    _install_fake_run(monkeypatch, FakeRun(langs=("eng", "tur")))
    monkeypatch.setenv(LANG_ENV_VAR, "../../etc/passwd")
    assert adapter.requested_languages() == ("eng", "tur")
    assert adapter.resolve_languages() == "eng+tur"


def test_unsupported_source_or_target(adapter: TesseractOcrAdapter, tmp_path: Path) -> None:
    source = tmp_path / "rapor.docx"
    source.write_bytes(b"docx")
    with pytest.raises(ConversionError, match="desteklemiyor"):
        adapter.convert(source, tmp_path / "out.docx", "docx", "txt")

    with pytest.raises(ConversionError, match="hedefi desteklemiyor"):
        adapter.convert(source, tmp_path / "out.pdf", "png", "pdf")


def _font_path() -> Path | None:
    for candidate in FONT_CANDIDATES:
        if candidate.is_file():
            return candidate
    return None


def _synthetic_image(path: Path, text: str) -> Path:
    from PIL import Image, ImageDraw, ImageFont

    font_file = _font_path()
    assert font_file is not None
    image = Image.new("RGB", (900, 220), "white")
    draw = ImageDraw.Draw(image)
    draw.text((40, 70), text, font=ImageFont.truetype(str(font_file), 72), fill="black")
    image.save(path, "PNG")
    return path


@pytest.mark.skipif(shutil.which("tesseract") is None, reason="Tesseract kurulu değil")
@pytest.mark.skipif(_font_path() is None, reason="Deneme yazı tipi bulunamadı")
def test_real_ocr_reads_synthetic_image(
    adapter: TesseractOcrAdapter, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(LANG_ENV_VAR, "eng")
    image = _synthetic_image(tmp_path / "etiket.png", "FILEFORGE OCR")

    outcome = adapter.convert(image, tmp_path / "out" / "metin.txt", "png", "txt")

    compact = "".join(outcome.produced.read_text(encoding="utf-8").split()).upper()
    assert "FILEFORGE" in compact


@pytest.mark.skipif(
    shutil.which("tesseract") is None or shutil.which("pdftoppm") is None,
    reason="Tesseract veya Poppler kurulu değil",
)
@pytest.mark.skipif(_font_path() is None, reason="Deneme yazı tipi bulunamadı")
def test_real_ocr_reads_scanned_pdf(
    adapter: TesseractOcrAdapter, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from PIL import Image

    monkeypatch.setenv(LANG_ENV_VAR, "eng")
    first = _synthetic_image(tmp_path / "sayfa1.png", "FILEFORGE")
    second = _synthetic_image(tmp_path / "sayfa2.png", "OCR")
    pdf = tmp_path / "taranmis.pdf"
    pages = [Image.open(first), Image.open(second)]
    pages[0].save(pdf, "PDF", save_all=True, append_images=pages[1:])

    outcome = adapter.convert(pdf, tmp_path / "out" / "metin.md", "pdf", "md")

    body = outcome.produced.read_text(encoding="utf-8")
    compact = "".join(body.split()).upper()
    assert "## Sayfa 001" in body
    assert "FILEFORGE" in compact
    assert "OCR" in compact
