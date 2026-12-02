"""Güvenli subprocess sarmalayıcı.

Değiştirilemez kural: ``shell=True`` asla kullanılmaz. Komutlar argüman
listesi olarak çalıştırılır, çıktı bellek dostu sınırla yakalanır ve zaman
aşımında tüm süreç grubu sonlandırılır.
"""

from __future__ import annotations

import os
import shutil
import signal
import subprocess
import threading
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import IO

from fileforge.core.exceptions import (
    ConversionError,
    ConversionTimeoutError,
    MissingEngineError,
)

DEFAULT_TIMEOUT = 120.0
_MAX_CAPTURE_BYTES = 64 * 1024
_READ_CHUNK_BYTES = 4096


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


def _drain_tail(stream: IO[bytes] | None, max_bytes: int, out: bytearray) -> None:
    """Akışı son ``max_bytes`` byte'ı koruyarak tüketir (OOM önlemi)."""
    if stream is None:
        return
    try:
        while chunk := stream.read(_READ_CHUNK_BYTES):
            out.extend(chunk)
            if len(out) > max_bytes:
                del out[: len(out) - max_bytes]
    finally:
        stream.close()


def _kill_process_group(process: subprocess.Popen[bytes]) -> None:
    """Zaman aşımında yetim alt süreç kalmaması için tüm süreç grubunu sonlandırır."""
    if os.name == "posix":
        try:
            os.killpg(process.pid, signal.SIGTERM)
        except ProcessLookupError:
            return
        try:
            process.wait(timeout=0.2)
            return
        except subprocess.TimeoutExpired:
            pass
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            return
        try:
            process.wait(timeout=1.0)
        except subprocess.TimeoutExpired:
            pass
        return

    process.kill()
    process.wait()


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
        process = subprocess.Popen(  # noqa: S603 - argüman listesi, shell yok
            argv,
            shell=False,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            cwd=str(cwd) if cwd is not None else None,
            env=run_env,
            start_new_session=True,
        )
    except OSError as exc:
        raise ConversionError(f"Komut başlatılamadı: {argv[0]}: {exc}") from exc

    stdout_buf = bytearray()
    stderr_buf = bytearray()
    stdout_thread = threading.Thread(
        target=_drain_tail,
        args=(process.stdout, _MAX_CAPTURE_BYTES, stdout_buf),
        daemon=True,
    )
    stderr_thread = threading.Thread(
        target=_drain_tail,
        args=(process.stderr, _MAX_CAPTURE_BYTES, stderr_buf),
        daemon=True,
    )
    stdout_thread.start()
    stderr_thread.start()

    try:
        returncode = process.wait(timeout=timeout)
    except subprocess.TimeoutExpired as exc:
        _kill_process_group(process)
        stdout_thread.join(timeout=1.0)
        stderr_thread.join(timeout=1.0)
        raise ConversionTimeoutError(
            f"Komut {timeout:.0f}s içinde tamamlanmadı: {Path(argv[0]).name}"
        ) from exc

    stdout_thread.join(timeout=1.0)
    stderr_thread.join(timeout=1.0)

    stdout_text = bytes(stdout_buf).decode("utf-8", errors="replace")
    stderr_text = bytes(stderr_buf).decode("utf-8", errors="replace")

    if returncode != 0:
        stderr = stderr_text.strip()
        detail = stderr[-2000:] if stderr else "stderr boş"
        raise ConversionError(f"Komut başarısız (kod {returncode}): {Path(argv[0]).name}\n{detail}")

    return subprocess.CompletedProcess(
        args=argv,
        returncode=returncode,
        stdout=stdout_text,
        stderr=stderr_text,
    )
