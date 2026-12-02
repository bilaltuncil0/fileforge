"""Güvenli subprocess sarmalayıcı.

Değiştirilemez kural: ``shell=True`` asla kullanılmaz. Komutlar argüman
listesi olarak çalıştırılır, çıktı yakalanır ve zaman aşımı uygulanır.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from collections.abc import Mapping, Sequence
from pathlib import Path

from fileforge.core.exceptions import (
    ConversionError,
    ConversionTimeoutError,
    MissingEngineError,
)

DEFAULT_TIMEOUT = 120.0


def _resolve_executable(executable: str) -> str:
    """Motorun gerçekten çağrılabilir olduğunu doğrular."""
    if os.sep in executable or (os.altsep and os.altsep in executable):
        path = Path(executable).expanduser()
        if path.is_file():
            return str(path)
        raise MissingEngineError(f"Motor bulunamadı: {executable}")
    found = shutil.which(executable)
    if found is None:
        raise MissingEngineError(f"Motor PATH üzerinde bulunamadı: {executable}")
    return found


def run(
    cmd: Sequence[str | Path],
    *,
    timeout: float = DEFAULT_TIMEOUT,
    cwd: Path | None = None,
    env: Mapping[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    """Bir dış komutu güvenle çalıştırır ve sonucu döndürür.

    Raises:
        MissingEngineError: Komut bulunamadı.
        ConversionTimeoutError: Süre aşıldı.
        ConversionError: Komut sıfırdan farklı çıkış kodu döndürdü.
    """
    if not cmd:
        raise ValueError("Boş komut çalıştırılamaz")

    argv = [str(part) for part in cmd]
    argv[0] = _resolve_executable(argv[0])

    run_env = dict(os.environ)
    if env is not None:
        run_env.update(env)

    try:
        completed = subprocess.run(  # noqa: S603 - argüman listesi, shell yok
            argv,
            shell=False,
            capture_output=True,
            text=True,
            timeout=timeout,
            cwd=str(cwd) if cwd is not None else None,
            env=run_env,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise ConversionTimeoutError(
            f"Komut {timeout:.0f}s içinde tamamlanmadı: {Path(argv[0]).name}"
        ) from exc
    except OSError as exc:
        raise ConversionError(f"Komut başlatılamadı: {argv[0]}: {exc}") from exc

    if completed.returncode != 0:
        stderr = (completed.stderr or "").strip()
        detail = stderr[-2000:] if stderr else "stderr boş"
        raise ConversionError(
            f"Komut başarısız (kod {completed.returncode}): {Path(argv[0]).name}\n{detail}"
        )
    return completed
