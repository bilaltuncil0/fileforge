"""Pydantic v2 alan modelleri."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import TYPE_CHECKING

from pydantic import BaseModel, ConfigDict, Field, field_validator

if TYPE_CHECKING:
    from fileforge.adapters.base import ConverterAdapter


class Fidelity(StrEnum):
    """Dönüşümün kalite/bütünlük taahhüdü."""

    LOSSLESS = "lossless"
    HIGH = "high"
    LOSSY = "lossy"
    BEST_EFFORT = "best-effort"


class FormatSpec(BaseModel):
    """Bir dosya formatının kanonik tanımı."""

    model_config = ConfigDict(frozen=True)

    name: str = Field(..., description="Kanonik format adı, örn. 'png'")
    mime_types: tuple[str, ...] = ()
    extensions: tuple[str, ...] = ()


class DetectedFormat(BaseModel):
    """Algılama sonucu; yöntem asla yalnızca uzantı olmamalıdır."""

    model_config = ConfigDict(frozen=True)

    format: str
    mime: str
    method: str = Field(..., description="magic | container | text-sniff | extension")
    path: Path


class ConversionPair(BaseModel):
    """Bir eklentinin sunduğu tek bir yönlü dönüşüm ve onun fidelity etiketi."""

    model_config = ConfigDict(frozen=True)

    source: str
    target: str
    fidelity: Fidelity
    engine: str


class ConversionRequest(BaseModel):
    """Tek bir çevirme isteği."""

    source: Path
    target_format: str
    output: Path | None = None

    @field_validator("target_format")
    @classmethod
    def _normalize_target(cls, value: str) -> str:
        normalized = value.strip().lower().lstrip(".")
        return "jpg" if normalized == "jpeg" else "tiff" if normalized == "tif" else normalized

    @field_validator("source", "output")
    @classmethod
    def _absolute(cls, value: Path | None) -> Path | None:
        return value.expanduser() if value is not None else None


class ConversionResult(BaseModel):
    """Tek bir çevirme işleminin sonucu."""

    success: bool
    source: Path
    output: Path | None = None
    source_format: str
    target_format: str
    fidelity: Fidelity | None = None
    engine: str | None = None
    message: str = ""
    duration_seconds: float = 0.0


class EngineStatus(BaseModel):
    """doctor komutu için motor durumu."""

    adapter: str
    engine: str
    available: bool
    install_hint: str


@dataclass(frozen=True, slots=True)
class Route:
    """Yönlendirici tarafından çözülmüş bir dönüşüm rotası."""

    adapter: ConverterAdapter
    pair: ConversionPair


@dataclass(frozen=True, slots=True)
class ConversionOutcome:
    """Adaptörün döndürdüğü ham sonuç (dosya sandbox içinde oluşur)."""

    produced: Path
    message: str = ""
