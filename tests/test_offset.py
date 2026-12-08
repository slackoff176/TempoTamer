"""measure_offset: how much later a stem's audio is than its MIDI (used by one-click arrange)."""
import sys
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from make_synthetic import SR, build_midi, render_drums  # noqa: E402
from suno2daw.core import measure_offset  # noqa: E402


@pytest.mark.parametrize("tempo_map", [True, False])
@pytest.mark.parametrize("lead", [0.10, 0.17, 0.35])
def test_offset_found(tmp_path, tempo_map, lead):
    mid = build_midi(tempo_map=tempo_map)
    mp, ap = tmp_path / "m.mid", tmp_path / "a.wav"
    mid.save(mp)
    y = render_drums(mid, lead_silence=lead)
    y = y + 0.3 * np.random.default_rng(0).standard_normal(len(y)) * np.std(y)
    sf.write(ap, y, SR)
    assert abs(measure_offset(str(mp), str(ap)) - lead) < 0.01


def test_offset_falls_back_on_bad_audio(tmp_path):
    mid = build_midi()
    mp = tmp_path / "m.mid"
    mid.save(mp)
    assert measure_offset(str(mp), str(tmp_path / "missing.wav")) == 0.17
