"""Audio BPM lock: a synthetic drum track drifting 117.7-124 BPM must come out on a constant grid."""
import numpy as np
import pytest
import soundfile as sf

pytest.importorskip("librosa")
pytest.importorskip("python_stretch")

from suno2daw.audiolock import lock_audio  # noqa: E402

SR = 44100


def make_drift(path, dur=40.0):
    rng = np.random.default_rng(0)

    def bpm_at(t):
        return 120 + 2.5 * np.sin(2 * np.pi * t / 37) + 1.5 * (np.tanh((t - 20) / 3) + 1) / 2

    beats = [0.5]
    while beats[-1] < dur - 1:
        beats.append(beats[-1] + 60 / bpm_at(beats[-1]))
    x = np.zeros(int(SR * dur))
    tt = np.arange(int(0.3 * SR)) / SR
    kick = np.sin(2 * np.pi * np.cumsum(50 + 100 * np.exp(-tt * 35)) / SR) * np.exp(-tt * 9)
    snare = rng.standard_normal(len(tt)) * np.exp(-tt * 22) * 0.5
    for i, b in enumerate(beats):
        s = kick if i % 2 == 0 else snare
        j = int(b * SR)
        seg = s[:len(x) - j]
        x[j:j + len(seg)] += seg
    x /= np.max(np.abs(x)) * 1.1
    sf.write(path, np.stack([x, x], 1), SR)
    return np.array(beats)


def test_lock_constant_grid(tmp_path):
    src = tmp_path / "drift.wav"
    make_drift(str(src))
    r = lock_audio(str(src), str(tmp_path / "out"), click=True)
    assert r.bpm in (121.0, 122.0, 120.0)
    assert r.before_range[1] - r.before_range[0] > 4      # it saw the drift
    assert r.error_ms_median < 8 and r.error_ms_p95 < 20   # and removed it
    assert r.click_before and r.click_after
    y, sr = sf.read(r.output)
    assert sr == SR and len(y) > SR * 35


def test_forced_bpm(tmp_path):
    src = tmp_path / "drift.wav"
    make_drift(str(src))
    r = lock_audio(str(src), str(tmp_path / "out"), bpm=60, click=False)
    assert r.bpm == 60.0 and r.error_ms_median < 10
