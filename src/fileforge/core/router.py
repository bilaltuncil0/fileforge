"""BFS tabanlı dönüşüm rotası çözümleme.

Faz 2: formatlar düğüm, adaptör çiftleri kenar olan yönlü grafik üzerinde
Breadth-First Search. Kural:
- en kısa adımlı rota seçilir,
- eşit uzunluktaki rotalar arasında en yüksek (en zayıf halkası en güçlü)
  fidelity'li olan tercih edilir,
- döngüler yol bazında engellenir,
- mümkünse yalnızca kurulu motorlu (available) kenarlar kullanılır.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass

from fileforge.core.exceptions import MissingEngineError, UnsupportedFormatError
from fileforge.core.models import (
    FIDELITY_RANK,
    ConversionPair,
    Fidelity,
    Route,
    RouteStep,
)
from fileforge.core.registry import AdapterRegistry

_RANK_TO_FIDELITY: dict[int, Fidelity] = {
    rank: fidelity for fidelity, rank in FIDELITY_RANK.items()
}


@dataclass(frozen=True, slots=True)
class _Edge:
    target: str
    step: RouteStep
    rank: int


class Router:
    """Kayıtlı eklentiler üzerinden doğrudan veya zincirleme rota çözer."""

    def __init__(self, registry: AdapterRegistry) -> None:
        self._registry = registry

    # ------------------------------------------------------------------ graph
    def _adjacency(self, *, require_available: bool) -> dict[str, list[_Edge]]:
        adjacency: dict[str, list[_Edge]] = {}
        for adapter in self._registry.adapters:
            if require_available and not adapter.is_available():
                continue
            for pair in adapter.supported_pairs():
                adjacency.setdefault(pair.source, []).append(
                    _Edge(
                        target=pair.target,
                        step=RouteStep(adapter=adapter, pair=pair),
                        rank=FIDELITY_RANK[pair.fidelity],
                    )
                )
        for edges in adjacency.values():
            # Eşit uzunluk/fidelity'de deterministik seçim; HTML ara formatı
            # öne alınır (md -> html -> pdf gibi TeX'siz zincirler için).
            edges.sort(
                key=lambda edge: (
                    edge.target != "html",
                    edge.target,
                    -edge.rank,
                    edge.step.adapter.name,
                )
            )
        return adjacency

    def _reachable(self, source: str, *, require_available: bool) -> dict[str, Route]:
        """Tek BFS geçişiyle ``source``'tan ulaşılan her format için en iyi rota."""
        adjacency = self._adjacency(require_available=require_available)
        if source not in adjacency:
            return {}

        # fmt -> (derinlik, en_zayif_rank, adimlar)
        best: dict[str, tuple[int, int, tuple[RouteStep, ...]]] = {source: (0, 99, ())}
        queue: deque[tuple[str, tuple[RouteStep, ...], int]] = deque([(source, (), 99)])

        while queue:
            current, steps, weakest = queue.popleft()
            stored = best.get(current)
            if stored is None or stored[2] != steps:
                continue  # daha iyi bir yol bu düğümü zaten güncelledi

            depth = len(steps)
            used = {source, *(step.pair.target for step in steps)}
            for edge in adjacency.get(current, ()):
                if edge.target in used:
                    continue  # döngü koruması
                next_depth = depth + 1
                next_weakest = min(weakest, edge.rank)
                existing = best.get(edge.target)
                if existing is not None:
                    existing_depth, existing_weakest, _ = existing
                    if existing_depth < next_depth:
                        continue
                    if existing_depth == next_depth and existing_weakest >= next_weakest:
                        continue
                next_steps = (*steps, edge.step)
                best[edge.target] = (next_depth, next_weakest, next_steps)
                queue.append((edge.target, next_steps, next_weakest))

        routes: dict[str, Route] = {}
        for fmt, (depth, weakest, steps) in best.items():
            if depth == 0:
                continue
            routes[fmt] = Route(steps=steps, fidelity=_RANK_TO_FIDELITY[weakest])
        return routes

    # ----------------------------------------------------------------- public
    def find_route(self, source: str, target: str, *, require_available: bool = True) -> Route:
        """``source -> target`` için en iyi rotayı döndürür.

        ``require_available`` doğruysa önce yalnızca kurulu motorlarla rota
        aranır. Kurulu rota yok ama grafikte rota varsa ``MissingEngineError``,
        hiç rota yoksa ``UnsupportedFormatError`` yükseltilir.
        """
        full = self._reachable(source, require_available=False)
        if target not in full:
            raise UnsupportedFormatError(f"Desteklenen dönüşüm rotası yok: {source} -> {target}")

        if not require_available:
            return full[target]

        available = self._reachable(source, require_available=True)
        if target in available:
            return available[target]

        route = full[target]
        engines = ", ".join(route.missing_engines) or ", ".join(route.engines)
        raise MissingEngineError(
            f"{source} -> {target} ({route.chain_label}) için motor kurulu değil: {engines}"
        )

    def discover_routes(self, source: str, *, require_available: bool = False) -> list[Route]:
        """Bir kaynaktan ulaşılabilen tüm hedefleri rota bilgisiyle döndürür."""
        routes = self._reachable(source, require_available=require_available)
        return sorted(routes.values(), key=lambda route: (len(route.steps), route.chain[-1]))

    def all_routes(self, *, require_available: bool = False) -> list[Route]:
        """Grafikteki tüm kaynak formatlar için keşfedilen rotalar."""
        sources = sorted({pair.source for pair in self._registry.all_pairs()})
        routes: list[Route] = []
        seen: set[tuple[str, ...]] = set()
        for source in sources:
            for route in self.discover_routes(source, require_available=require_available):
                chain = tuple(route.chain)
                if chain not in seen:
                    seen.add(chain)
                    routes.append(route)
        return routes

    def direct_pairs(self) -> list[ConversionPair]:
        return self._registry.all_pairs()

    def supports(self, source: str, target: str) -> bool:
        return target in self._reachable(source, require_available=False)
