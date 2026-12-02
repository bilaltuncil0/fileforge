"""Dönüşüm yolu bulma.

Faz 1: yalnızca doğrudan (tek adaptör) rotalar. Çok adımlı BFS zincirleme
Faz 2 için ayrılmıştır; bu modül genişlemeye hazır bir arayüz sunar.
"""

from __future__ import annotations

from fileforge.core.exceptions import MissingEngineError, UnsupportedFormatError
from fileforge.core.models import ConversionPair, Route
from fileforge.core.registry import AdapterRegistry


class Router:
    """Kayıtlı eklentiler üzerinden dönüşüm rotası çözer."""

    def __init__(self, registry: AdapterRegistry) -> None:
        self._registry = registry

    def find_route(self, source: str, target: str) -> Route:
        """Doğrudan rotayı döndürür; yoksa tipli hata yükseltir."""
        matches = self._registry.find_pairs(source, target)
        if not matches:
            raise UnsupportedFormatError(f"Desteklenen doğrudan dönüşüm yok: {source} -> {target}")
        available = [(adapter, pair) for adapter, pair in matches if adapter.is_available()]
        if not available:
            engines = ", ".join(sorted({adapter.engine for adapter, _ in matches}))
            raise MissingEngineError(f"{source} -> {target} için motor kurulu değil: {engines}")
        adapter, pair = available[0]
        return Route(adapter=adapter, pair=pair)

    def direct_pairs(self) -> list[ConversionPair]:
        return self._registry.all_pairs()

    def supports(self, source: str, target: str) -> bool:
        return bool(self._registry.find_pairs(source, target))
