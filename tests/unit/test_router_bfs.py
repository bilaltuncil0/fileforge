"""BFS zincirleme rota ve fidelity birim testleri."""

from __future__ import annotations

from pathlib import Path

import pytest

from fileforge.core.exceptions import MissingEngineError, UnsupportedFormatError
from fileforge.core.models import (
    ConversionOutcome,
    ConversionPair,
    Fidelity,
    weakest_fidelity,
)
from fileforge.core.registry import AdapterRegistry
from fileforge.core.router import Router


class GraphAdapter:
    """Yalnızca grafik testi için sahte adaptör."""

    install_hint = "pip install fake"

    def __init__(
        self,
        name: str,
        pairs: list[tuple[str, str, Fidelity]],
        *,
        available: bool = True,
        engine: str | None = None,
    ) -> None:
        self.name = name
        self.engine = engine or name
        self._pairs = pairs
        self._available = available

    def is_available(self) -> bool:
        return self._available

    def supported_pairs(self) -> list[ConversionPair]:
        return [
            ConversionPair(source=source, target=target, fidelity=fidelity, engine=self.name)
            for source, target, fidelity in self._pairs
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
        destination.write_bytes(b"x")
        return ConversionOutcome(produced=destination)


def _router(*adapters: GraphAdapter) -> Router:
    return Router(AdapterRegistry(adapters))


def test_bfs_builds_two_step_chain() -> None:
    router = _router(
        GraphAdapter("lo", [("docx", "pdf", Fidelity.HIGH)]),
        GraphAdapter("poppler", [("pdf", "png", Fidelity.HIGH)]),
    )
    route = router.find_route("docx", "png")
    assert route.chain == ["docx", "pdf", "png"]
    assert route.chain_label == "docx -> pdf -> png"
    assert len(route.steps) == 2
    assert route.fidelity is Fidelity.HIGH
    assert route.engines == ["lo", "poppler"]
    assert not route.is_direct


def test_chain_fidelity_is_weakest_link() -> None:
    router = _router(
        GraphAdapter("a", [("docx", "pdf", Fidelity.LOSSLESS)]),
        GraphAdapter("b", [("pdf", "png", Fidelity.LOSSY)]),
    )
    route = router.find_route("docx", "png")
    assert route.fidelity is Fidelity.LOSSY
    assert weakest_fidelity([Fidelity.LOSSLESS, Fidelity.LOSSY]) is Fidelity.LOSSY
    assert weakest_fidelity([Fidelity.HIGH, Fidelity.LOSSLESS]) is Fidelity.HIGH
    assert weakest_fidelity([Fidelity.BEST_EFFORT, Fidelity.LOSSY]) is Fidelity.BEST_EFFORT


def test_direct_route_beats_longer_chain() -> None:
    router = _router(
        GraphAdapter(
            "direct",
            [("docx", "png", Fidelity.LOSSY)],
        ),
        GraphAdapter(
            "chain-a",
            [("docx", "pdf", Fidelity.LOSSLESS), ("pdf", "png", Fidelity.LOSSLESS)],
        ),
    )
    route = router.find_route("docx", "png")
    assert route.is_direct
    assert route.fidelity is Fidelity.LOSSY


def test_equal_length_prefers_higher_fidelity() -> None:
    router = _router(
        GraphAdapter(
            "lossy-path",
            [("a", "b", Fidelity.HIGH), ("b", "d", Fidelity.HIGH)],
        ),
        GraphAdapter(
            "clean-path",
            [("a", "c", Fidelity.LOSSLESS), ("c", "d", Fidelity.LOSSLESS)],
        ),
    )
    route = router.find_route("a", "d")
    assert route.chain == ["a", "c", "d"]
    assert route.fidelity is Fidelity.LOSSLESS


def test_cycle_is_not_followed() -> None:
    router = _router(
        GraphAdapter(
            "cyclic",
            [
                ("a", "b", Fidelity.HIGH),
                ("b", "a", Fidelity.HIGH),
                ("b", "c", Fidelity.HIGH),
            ],
        )
    )
    route = router.find_route("a", "c")
    assert route.chain == ["a", "b", "c"]
    assert router.find_route("a", "c").available


def test_unreachable_target_raises() -> None:
    router = _router(GraphAdapter("only", [("a", "b", Fidelity.HIGH)]))
    with pytest.raises(UnsupportedFormatError):
        router.find_route("a", "zzz")
    assert not router.supports("a", "zzz")
    assert router.supports("a", "b")


def test_missing_engine_raises_when_no_available_route() -> None:
    router = _router(GraphAdapter("missing", [("a", "b", Fidelity.HIGH)], available=False))
    with pytest.raises(MissingEngineError):
        router.find_route("a", "b")


def test_available_longer_route_preferred_over_missing_direct() -> None:
    router = _router(
        GraphAdapter("missing-direct", [("a", "c", Fidelity.HIGH)], available=False),
        GraphAdapter(
            "working-chain",
            [("a", "b", Fidelity.HIGH), ("b", "c", Fidelity.HIGH)],
        ),
    )
    route = router.find_route("a", "c")
    assert route.chain == ["a", "b", "c"]
    assert route.available


def test_discover_routes_returns_targets_sorted_by_steps() -> None:
    router = _router(
        GraphAdapter(
            "graph",
            [
                ("a", "b", Fidelity.HIGH),
                ("b", "c", Fidelity.HIGH),
                ("a", "d", Fidelity.LOSSLESS),
            ],
        )
    )
    routes = router.discover_routes("a")
    assert [route.chain[-1] for route in routes] == ["b", "d", "c"]
    assert {route.chain_label for route in routes} == {"a -> b", "a -> d", "a -> b -> c"}


def test_real_registry_route_examples() -> None:
    from fileforge.core.registry import build_default_registry

    router = Router(build_default_registry())
    direct = router.find_route("docx", "png", require_available=False)
    assert direct.chain == ["docx", "pdf", "png"]
    pandoc_chain = router.find_route("md", "pdf", require_available=False)
    assert pandoc_chain.chain[0] == "md"
    assert pandoc_chain.chain[-1] == "pdf"
    assert len(pandoc_chain.steps) >= 2


def test_only_engines_prefers_forced_adapter() -> None:
    router = _router(
        GraphAdapter("poppler", [("pdf", "txt", Fidelity.LOSSY)]),
        GraphAdapter("tesseract", [("pdf", "txt", Fidelity.BEST_EFFORT)]),
    )
    assert router.find_route("pdf", "txt").pair.engine == "poppler"
    forced = router.find_route("pdf", "txt", only_engines=["tesseract"])
    assert forced.pair.engine == "tesseract"
    assert forced.fidelity is Fidelity.BEST_EFFORT


def test_only_engines_matches_motor_binary_name() -> None:
    router = _router(
        GraphAdapter(
            "libreoffice",
            [("docx", "pdf", Fidelity.HIGH)],
            engine="soffice",
        )
    )
    assert router.find_route("docx", "pdf", only_engines=["soffice"]).pair.engine == "libreoffice"


def test_only_engines_restricts_chained_route() -> None:
    router = _router(
        GraphAdapter("first", [("a", "b", Fidelity.HIGH)]),
        GraphAdapter("second", [("b", "c", Fidelity.HIGH)]),
    )
    with pytest.raises(UnsupportedFormatError):
        router.find_route("a", "c", only_engines=["first"])
    assert router.find_route("a", "c").chain == ["a", "b", "c"]


def test_only_engines_missing_binary_reports_missing_engine() -> None:
    router = _router(
        GraphAdapter("tesseract", [("png", "txt", Fidelity.BEST_EFFORT)], available=False)
    )
    with pytest.raises(MissingEngineError):
        router.find_route("png", "txt", only_engines=["tesseract"])


def test_empty_engine_filter_is_ignored() -> None:
    router = _router(GraphAdapter("only", [("a", "b", Fidelity.HIGH)]))
    assert router.find_route("a", "b", only_engines=[]).pair.engine == "only"
    assert router.find_route("a", "b", only_engines=["  "]).pair.engine == "only"
