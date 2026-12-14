"""Verify platform paths and fail-fast launcher behavior without network calls."""
import importlib.util
from pathlib import Path
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("review_launcher", ROOT / "review.py")
launcher = importlib.util.module_from_spec(spec)
spec.loader.exec_module(launcher)


def test_environment_paths():
    env = Path("environment")
    assert launcher.environment_python(env, "nt") == env / "Scripts/python.exe"
    assert launcher.environment_python(env, "posix") == env / "bin/python"


def test_check_failure_prevents_dashboard_start(tmp_path, monkeypatch):
    monkeypatch.setattr(launcher, "ROOT", tmp_path)
    python = launcher.environment_python(tmp_path / ".venv")
    python.parent.mkdir(parents=True)
    python.touch()
    calls = []

    def failing_run(executable, *args):
        calls.append(args)
        raise subprocess.CalledProcessError(1, list(args))

    monkeypatch.setattr(launcher, "run", failing_run)
    monkeypatch.setattr(sys, "argv", ["review.py", "--skip-install"])
    assert launcher.main() == 1
    assert calls == [("-m", "cpigraph.pipeline.verify_release")]


def test_check_only_uses_full_suite_and_no_server(tmp_path, monkeypatch):
    monkeypatch.setattr(launcher, "ROOT", tmp_path)
    python = launcher.environment_python(tmp_path / ".venv")
    python.parent.mkdir(parents=True)
    python.touch()
    calls = []
    monkeypatch.setattr(launcher, "run", lambda executable, *args: calls.append(args))
    monkeypatch.setattr(sys, "argv", ["review.py", "--skip-install", "--check-only", "--full-tests"])
    assert launcher.main() == 0
    assert calls == [("-m", "cpigraph.pipeline.verify_release"), ("-m", "pytest", "-q")]
