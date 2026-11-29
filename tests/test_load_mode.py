"""The loader gate: run the plugin the way Hermes does, in an isolated interpreter.

An in-process test cannot catch an accidental absolute import — conftest puts the
repository root on ``sys.path``, so ``import card_action_bridge`` would succeed here
and fail in the gateway. ``python -I`` starts with a clean path, which is why this
check has to run as a subprocess.
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_package_loads_without_any_sys_path_help():
    result = subprocess.run(
        [sys.executable, "-I", str(ROOT / "tests" / "load_probe.py"), str(ROOT)],
        capture_output=True, text=True, timeout=120,
    )
    assert result.returncode == 0, f"loader probe failed:\n{result.stdout}\n{result.stderr}"
    assert "ok" in result.stdout
