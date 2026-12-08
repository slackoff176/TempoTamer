"""Key detection on synthetic chord progressions (needs librosa)."""
import numpy as np
import pytest

pytest.importorskip("librosa")
from suno2daw.keydetect import detect_key, key_name, relative  # noqa: E402

SR = 22050


def _tone(midi, d):
    t = np.arange(int(SR * d)) / SR
    f = 440 * 2 ** ((midi - 69) / 12)
    return sum(np.sin(2 * np.pi * f * h * t) / h for h in (1, 2, 3)) * np.exp(-t * 1.5)


def _prog(root, minor, bars):
    major = [(0, 4, 7), (9, 12, 16), (5, 9, 12), (7, 11, 14), (0, 4, 7), (2, 5, 9), (7, 11, 14), (0, 4, 7)]
    minr = [(0, 3, 7), (5, 8, 12), (7, 11, 14), (0, 3, 7), (8, 12, 15), (3, 7, 10), (7, 11, 14), (0, 3, 7)]
    out = []
    for b in range(bars):
        c = (minr if minor else major)[b % 8]
        seg = sum(_tone(48 + root + n, 1.0) for n in c) + 0.8 * _tone(36 + root + c[0], 1.0)
        out.append(seg + 0.5 * _tone(60 + root + c[1], 1.0))
    return np.concatenate(out) * 0.2


def test_names():
    assert key_name(3) == "E♭ 大调" and key_name(21) == "A 小调" and relative(0) == 21


@pytest.mark.parametrize("root,minor", [(0, 0), (9, 1), (3, 0), (6, 1)])
def test_global_key(root, minor):
    k = detect_key(_prog(root, minor, 40), SR)
    assert k.key == root + 12 * minor
    assert not k.changes


def test_modulation_up_a_tone():
    k = detect_key(np.concatenate([_prog(0, 0, 64), _prog(2, 0, 64)]), SR)
    assert k.name == "C 大调"
    assert len(k.changes) == 1 and k.changes[0][1] == "D 大调"
    assert 55 < k.changes[0][0] < 80
