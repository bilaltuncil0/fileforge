"""İş başına izole geçici dizin ve otomatik temizlik."""

from __future__ import annotations

import tempfile
from pathlib import Path
from types import TracebackType

from fileforge.core.exceptions import PathTraversalError


class JobSandbox:
    """Her dönüşüm işi için benzersiz, otomatik temizlenen çalışma dizini.

    ``with`` bloğu çıkışında dizin tamamen silinir; böylece ara dosyalar ve
    LibreOffice kullanıcı profilleri diskte kalmaz.
    """

    def __init__(self, parent: Path | None = None) -> None:
        self._parent = parent
        self._path: Path | None = None

    @property
    def path(self) -> Path:
        if self._path is None:
            raise RuntimeError("Sandbox kullanımda değil; önce 'with' bloğuna girin")
        return self._path

    def __enter__(self) -> Path:
        self._path = Path(tempfile.mkdtemp(prefix="fileforge-", dir=self._parent)).resolve()
        return self._path

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        if self._path is not None:
            import shutil

            shutil.rmtree(self._path, ignore_errors=True)
        self._path = None

    def child(self, name: str) -> Path:
        """Sandbox içinde güvenli bir alt yol üretir (path traversal engeli)."""
        candidate_name = Path(name).name
        if candidate_name in {"", ".", ".."} or candidate_name != name:
            raise PathTraversalError(f"Geçersiz dosya adı: {name!r}")
        target = (self.path / candidate_name).resolve()
        if self.path not in target.parents and target != self.path:
            raise PathTraversalError(f"Sandbox dışına çıkan yol: {name!r}")
        return target
