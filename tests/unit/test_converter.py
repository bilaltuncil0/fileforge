"""ConversionService doğrudan birim testleri."""

from __future__ import annotations

import zipfile
from pathlib import Path

import pytest
from PIL import Image

from fileforge.adapters.base import ConverterAdapter
from fileforge.core.converter import ConversionService
from fileforge.core.models import ConversionOutcome, ConversionPair, Fidelity
from fileforge.core.registry import AdapterRegistry
from fileforge.core.router import Router


class MultiPageFakeAdapter:
    """ConverterAdapter protokolüne tam uyan sahte çok sayfalı adaptör."""

    name = "fake-multi"
    engine = "fake-multi"
    install_hint = "yok"

    def is_available(self) -> bool:
        return True

    def supported_pairs(self) -> list[ConversionPair]:
        return [
            ConversionPair(
                source="pdf",
                target="png",
                fidelity=Fidelity.HIGH,
                engine=self.name,
            )
        ]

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
        if first_page_only:
            destination.write_bytes(b"\x89PNG\r\n\x1a\n" + source.stem.encode())
            return ConversionOutcome(produced=destination, message="tek")

        p1 = destination.parent / "page-001.png"
        p2 = destination.parent / "page-002.png"
        p1.write_bytes(b"\x89PNG\r\n\x1a\n1:" + source.stem.encode())
        p2.write_bytes(b"\x89PNG\r\n\x1a\n2:" + source.stem.encode())
        return ConversionOutcome(produced=p1, extra_outputs=(p2,), message="2 sayfa")


def _pdf(path: Path) -> Path:
    Image.new("RGB", (20, 20), (255, 255, 255)).save(path, "PDF")
    return path


def test_fake_adapter_satisfies_protocol() -> None:
    adapter = MultiPageFakeAdapter()
    assert isinstance(adapter, ConverterAdapter)


def test_directory_multipage_outputs_do_not_overwrite_each_other(tmp_path: Path) -> None:
    service = ConversionService(Router(AdapterRegistry([MultiPageFakeAdapter()])))
    out_dir = tmp_path / "cikti"
    out_dir.mkdir()

    pdf_a = _pdf(tmp_path / "birinci.pdf")
    pdf_b = _pdf(tmp_path / "ikinci.pdf")

    res_a = service.convert(pdf_a, "png", out_dir, multi_output_prefix="birinci")
    res_b = service.convert(pdf_b, "png", out_dir, multi_output_prefix="ikinci")

    assert sorted(p.name for p in out_dir.iterdir()) == [
        "birinci-page-001.png",
        "birinci-page-002.png",
        "ikinci-page-001.png",
        "ikinci-page-002.png",
    ]
    assert len(res_a.outputs) == 2
    assert len(res_b.outputs) == 2


def test_dotted_existing_directory_is_treated_as_directory(tmp_path: Path) -> None:
    service = ConversionService(Router(AdapterRegistry([MultiPageFakeAdapter()])))
    dotted_dir = tmp_path / "out" / "v1.2"
    dotted_dir.mkdir(parents=True)

    pdf = _pdf(tmp_path / "rapor.pdf")
    result = service.convert(pdf, "png", dotted_dir, first_page_only=True)

    assert result.output == dotted_dir / "rapor.png"
    assert (dotted_dir / "rapor.png").is_file()


def test_write_archive_is_atomic_and_cleans_temp_on_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    p1 = tmp_path / "page-001.png"
    p1.write_bytes(b"png-bytes")
    archive_path = tmp_path / "out.zip"

    ConversionService._write_archive((p1,), archive_path)
    assert archive_path.is_file()
    with zipfile.ZipFile(archive_path) as zf:
        assert zf.namelist() == ["page-001.png"]
    assert list(tmp_path.glob("*.zip.tmp")) == []

    broken_target = tmp_path / "broken.zip"

    def _fail_replace(_src: Path, _dst: Path) -> None:
        raise OSError("disk hatası")

    monkeypatch.setattr("fileforge.core.converter.os.replace", _fail_replace)
    with pytest.raises(OSError):
        ConversionService._write_archive((p1,), broken_target)
    assert not broken_target.exists()
    assert list(tmp_path.glob("*.zip.tmp")) == []
