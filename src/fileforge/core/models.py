"""Pydantic v2 alan modelleri."""

from __future__ import annotations

from collections.abc import Iterable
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


FIDELITY_RANK: dict[Fidelity, int] = {
    Fidelity.LOSSLESS: 4,
    Fidelity.HIGH: 3,
    Fidelity.LOSSY: 2,
    Fidelity.BEST_EFFORT: 1,
}


def weakest_fidelity(fidelities: Iterable[Fidelity]) -> Fidelity:
    """Zincirin toplam fidelity'si: en zayıf halka."""
    values = list(fidelities)
    if not values:
        raise ValueError("En az bir fidelity değeri gerekli")
    return min(values, key=lambda fidelity: FIDELITY_RANK[fidelity])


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
    route: list[str] = Field(default_factory=list)
    outputs: list[Path] = Field(default_factory=list)
    is_archive: bool = False


class EngineStatus(BaseModel):
    """doctor komutu için motor durumu."""

    adapter: str
    engine: str
    available: bool
    install_hint: str


@dataclass(frozen=True, slots=True)
class RouteStep:
    """Zincirdeki tek bir adaptör adımı."""

    adapter: ConverterAdapter
    pair: ConversionPair


@dataclass(frozen=True, slots=True)
class Route:
    """BFS ile çözülmüş doğrudan veya çok adımlı dönüşüm rotası."""

    steps: tuple[RouteStep, ...]
    fidelity: Fidelity

    def __post_init__(self) -> None:
        if not self.steps:
            raise ValueError("Rota en az bir adım içermeli")

    @property
    def adapter(self) -> ConverterAdapter:
        """Son adımın adaptörü (tek adımlı rotalarda doğrudan eşleşir)."""
        return self.steps[-1].adapter

    @property
    def pair(self) -> ConversionPair:
        """Son adımın dönüşüm çifti."""
        return self.steps[-1].pair

    @property
    def chain(self) -> list[str]:
        """Format zinciri, örn. ['docx', 'pdf', 'png']."""
        return [self.steps[0].pair.source, *(step.pair.target for step in self.steps)]

    @property
    def chain_label(self) -> str:
        return " -> ".join(self.chain)

    @property
    def engines(self) -> list[str]:
        seen: list[str] = []
        for step in self.steps:
            if step.adapter.name not in seen:
                seen.append(step.adapter.name)
        return seen

    @property
    def available(self) -> bool:
        return all(step.adapter.is_available() for step in self.steps)

    @property
    def missing_engines(self) -> list[str]:
        missing: list[str] = []
        for step in self.steps:
            if not step.adapter.is_available() and step.adapter.engine not in missing:
                missing.append(step.adapter.engine)
        return missing

    @property
    def is_direct(self) -> bool:
        return len(self.steps) == 1


@dataclass(frozen=True, slots=True)
class ConversionOutcome:
    """Adaptörün döndürdüğü ham sonuç (dosyalar sandbox içinde oluşur)."""

    produced: Path
    message: str = ""
    extra_outputs: tuple[Path, ...] = ()

    @property
    def outputs(self) -> tuple[Path, ...]:
        return (self.produced, *self.extra_outputs)

    @property
    def is_multi(self) -> bool:
        return len(self.outputs) > 1
