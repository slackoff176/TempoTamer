"""Windows launcher files must keep Windows line endings (CRLF).

A .bat saved with Linux line endings (LF only) makes cmd misread lines that contain Chinese text:
the window flashes and closes. This happened once to 体检.bat after an automated edit."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_bat_files_use_crlf():
    bad = []
    for f in ROOT.glob("*.bat"):
        data = f.read_bytes()
        if data.count(b"\n") != data.count(b"\r\n"):
            bad.append(f.name)
    assert not bad, f"these .bat files lost their Windows line endings: {bad}"
