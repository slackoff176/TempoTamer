"""Beat This on onnxruntime: mel frontend sanity + beats on a synthetic 120 BPM drum loop."""
import numpy as np
import pytest

from suno2daw import beat_onnx

SR = 22050


def test_mel_shape_and_range():
    x = np.random.default_rng(0).standard_normal(SR * 3).astype(np.float32) * 0.3
    m = beat_onnx.log_mel(x)
    assert m.shape == (1 + len(x) // beat_onnx.HOP, 128)
    assert np.isfinite(m).all() and m.min() >= 0


def test_split_covers_piece():
    spect = np.zeros((4000, 128), np.float32)
    chunks, starts = beat_onnx._split(spect)
    assert all(len(c) == beat_onnx.CHUNK for c in chunks)
    covered = np.zeros(4000, bool)
    for s in starts:
        covered[max(0, s + beat_onnx.BORDER):s + beat_onnx.CHUNK - beat_onnx.BORDER] = True
    assert covered.all()


@pytest.mark.skipif(not beat_onnx.available(), reason="Beat This model not installed")
def test_tracks_120bpm():
    dur, bpm = 20.0, 120.0
    x = np.zeros(int(SR * dur), np.float32)
    tt = np.arange(int(0.25 * SR)) / SR
    kick = np.sin(2 * np.pi * np.cumsum(50 + 100 * np.exp(-tt * 35)) / SR) * np.exp(-tt * 9)
    snare = np.random.default_rng(1).standard_normal(len(tt)) * np.exp(-tt * 22) * 0.5
    for i, b in enumerate(np.arange(0.5, dur - 0.5, 60 / bpm)):
        j = int(b * SR)
        s = kick if i % 2 == 0 else snare
        x[j:j + len(s)] += s[:len(x) - j]
    beats, _ = beat_onnx.track(x, SR)
    assert len(beats) > 20
    assert abs(np.median(np.diff(beats)) - 0.5) < 0.03
