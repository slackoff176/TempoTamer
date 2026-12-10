"""Keep the code healthy: no unused / undefined names, no likely bugs, no function so tangled that
the next change to it is risky (complexity limit 20, settings in pyproject.toml). Uses ruff when it
is installed (体检.bat installs it); skipped otherwise."""
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def _ruff():
    exe = shutil.which("ruff")
    if exe:
        return [exe]
    try:
        import ruff  # noqa: F401
        return [sys.executable, "-m", "ruff"]
    except ImportError:
        return None


def test_lint_clean():
    cmd = _ruff()
    if not cmd:
        pytest.skip("ruff not installed")
    p = subprocess.run(cmd + ["check", "suno2daw", "tools", "tests", "--output-format", "concise"],
                       cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace")
    assert p.returncode == 0, p.stdout[-3000:]
