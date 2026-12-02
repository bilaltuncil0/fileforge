"""Güvenlik / runner ve sandbox birim testleri."""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path

import pytest

from fileforge.core.exceptions import (
    ConversionError,
    ConversionTimeoutError,
    MissingEngineError,
    PathTraversalError,
)
from fileforge.runtime.runner import run
from fileforge.runtime.sandbox import JobSandbox


def test_run_captures_stdout() -> None:
    completed = run([sys.executable, "-c", "print('merhaba')"])
    assert completed.returncode == 0
    assert "merhaba" in completed.stdout


def test_shell_metacharacters_are_not_interpreted(tmp_path: Path) -> None:
    payload = f"a; touch {tmp_path / 'pwned'}"
    completed = run([sys.executable, "-c", "import sys; print(sys.argv[1])", payload])
    assert completed.stdout.strip() == payload
    assert not (tmp_path / "pwned").exists()


def test_timeout_raises() -> None:
    with pytest.raises(ConversionTimeoutError):
        run([sys.executable, "-c", "import time; time.sleep(5)"], timeout=0.2)


def test_nonzero_exit_raises_with_stderr() -> None:
    with pytest.raises(ConversionError, match="patladı"):
        run([sys.executable, "-c", "import sys; sys.stderr.write('patladı'); sys.exit(3)"])


def test_missing_engine_raises() -> None:
    with pytest.raises(MissingEngineError):
        run(["fileforge-kesinlikle-yok-binary"])


def test_sandbox_cleans_up() -> None:
    with JobSandbox() as sandbox:
        work = sandbox / "ara.txt"
        work.write_text("geçici", encoding="utf-8")
        assert work.exists()
        captured = sandbox
    assert not captured.exists()


def test_sandbox_child_blocks_traversal() -> None:
    sandbox = JobSandbox()
    with sandbox:
        with pytest.raises(PathTraversalError):
            sandbox.child("../kacis.txt")
        safe = sandbox.child("guvenli.txt")
        assert safe.parent == sandbox.path


def test_timeout_kills_child_process_group(tmp_path: Path) -> None:
    if os.name != "posix":
        pytest.skip("POSIX süreç grubu testi")
    pid_file = tmp_path / "child.pid"
    script = (
        "import pathlib, subprocess, sys, time; "
        "p = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(10)']); "
        f"pathlib.Path({str(pid_file)!r}).write_text(str(p.pid)); "
        "time.sleep(10)"
    )
    with pytest.raises(ConversionTimeoutError):
        run([sys.executable, "-c", script], timeout=0.3)

    if pid_file.exists():
        child_pid = int(pid_file.read_text())
        deadline = time.monotonic() + 1.0
        while time.monotonic() < deadline:
            try:
                os.kill(child_pid, 0)
            except ProcessLookupError:
                break
            time.sleep(0.05)
        else:
            pytest.fail(f"Yetim alt süreç {child_pid} hâlâ yaşıyor")


def test_large_output_capture_is_bounded() -> None:
    completed = run([sys.executable, "-c", "print('A' * 120000 + 'SON')"])
    assert len(completed.stdout.encode("utf-8")) <= 64 * 1024
    assert completed.stdout.strip().endswith("SON")


def test_env_isolation_strips_user_secrets(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("EVREN_API_KEY", "cok-gizli-anahtar")
    completed = run(
        [
            sys.executable,
            "-c",
            "import os; print(os.environ.get('EVREN_API_KEY', 'YOK'))",
        ]
    )
    assert completed.stdout.strip() == "YOK"


def test_non_executable_path_raises_missing_engine(tmp_path: Path) -> None:
    non_exec = tmp_path / "fake_tool"
    non_exec.write_text("#!/bin/sh\necho hi\n", encoding="utf-8")
    non_exec.chmod(0o644)
    with pytest.raises(MissingEngineError):
        run([str(non_exec)])


def test_timeout_sends_sigkill_to_grandchild_ignoring_sigterm(tmp_path: Path) -> None:
    if os.name != "posix":
        pytest.skip("POSIX süreç grubu testi")
    pid_file = tmp_path / "grandchild.pid"
    script = (
        "import pathlib, signal, subprocess, sys, time; "
        'grandchild_code = ("import signal, time; '
        'signal.signal(signal.SIGTERM, signal.SIG_IGN); time.sleep(10)"); '
        "p = subprocess.Popen([sys.executable, '-c', grandchild_code]); "
        f"pathlib.Path({str(pid_file)!r}).write_text(str(p.pid)); "
        "time.sleep(10)"
    )
    with pytest.raises(ConversionTimeoutError):
        run([sys.executable, "-c", script], timeout=0.3)

    if pid_file.exists():
        grandchild_pid = int(pid_file.read_text())
        deadline = time.monotonic() + 1.0
        while time.monotonic() < deadline:
            try:
                os.kill(grandchild_pid, 0)
            except ProcessLookupError:
                break
            time.sleep(0.05)
        else:
            pytest.fail(f"SIGTERM'i yok sayan torun süreç {grandchild_pid} hâlâ yaşıyor")
