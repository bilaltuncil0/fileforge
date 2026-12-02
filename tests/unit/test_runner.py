"""Güvenlik / runner ve sandbox birim testleri."""

from __future__ import annotations

import sys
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
