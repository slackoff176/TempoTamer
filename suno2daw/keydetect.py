"""Musical key of an audio file (global key + likely key changes).

Chroma (librosa CQT, harmonic part only) correlated with three published
major/minor key profiles (Krumhansl-Kessler 1982, Temperley 2007,
Albrecht-Shanahan 2013); the three scores are averaged. No model files.
"""
from __future__ import annotations

from .i18n import tr as _tr

from dataclasses import dataclass, field

import numpy as np

_PROFILES = {
    "kk": ([6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88],
           [6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17]),
    "temperley": ([0.748, 0.060, 0.488, 0.082, 0.670, 0.460, 0.096, 0.715, 0.104, 0.366, 0.057, 0.400],
                  [0.712, 0.084, 0.474, 0.618, 0.049, 0.460, 0.105, 0.747, 0.404, 0.067, 0.133, 0.330]),
    "albrecht": ([0.238, 0.006, 0.111, 0.006, 0.137, 0.094, 0.016, 0.214, 0.009, 0.080, 0.008, 0.081],
                 [0.220, 0.006, 0.104, 0.123, 0.019, 0.103, 0.012, 0.214, 0.062, 0.022, 0.061, 0.052]),
}
MAJOR_NAMES = ["C", "D♭", "D", "E♭", "E", "F", "F♯", "G", "A♭", "A", "B♭", "B"]
MINOR_NAMES = ["C", "C♯", "D", "E♭", "E", "F", "F♯", "G", "G♯", "A", "B♭", "B"]


def key_name(idx: int) -> str:
    """0-11 = major on that tonic, 12-23 = minor."""
    return (MAJOR_NAMES[idx] + _tr(" 大调")) if idx < 12 else (MINOR_NAMES[idx - 12] + _tr(" 小调"))


def relative(idx: int) -> int:
    return (idx + 9) % 12 + 12 if idx < 12 else (idx - 12 + 3) % 12


def _major_tonic(idx: int) -> int:
    """Tonic of the major key with the same notes (A minor -> C)."""
    return idx if idx < 12 else (idx - 12 + 3) % 12


def _z(v):
    v = np.asarray(v, float)
    return (v - v.mean()) / (v.std() + 1e-12)


_TEMPLATES = None


def _templates():
    global _TEMPLATES
    if _TEMPLATES is None:
        T = np.zeros((len(_PROFILES), 24, 12))
        for p, (maj, mnr) in enumerate(_PROFILES.values()):
            for k in range(12):
                T[p, k] = _z(np.roll(maj, k))
                T[p, 12 + k] = _z(np.roll(mnr, k))
        _TEMPLATES = T
    return _TEMPLATES


def scores(chroma_vec: np.ndarray) -> np.ndarray:
    """Average Pearson correlation of a 12-bin chroma with the 24 keys."""
    c = _z(chroma_vec)
    return (_templates() @ c / 12.0).mean(axis=0)


@dataclass
class KeyResult:
    key: int                       # 0-23
    name: str
    confidence: float              # 0..1, margin over the next-best key
    alt: str = ""                  # close second guess (often the relative key)
    changes: list = field(default_factory=list)   # [(start_sec, name), ...]
    tuning_cents: float = 0.0


def chroma_frames(y: np.ndarray, sr: int, hop: int = 2048):
    import librosa
    yh = librosa.effects.harmonic(y, margin=2.0)
    tuning = float(librosa.estimate_tuning(y=yh, sr=sr))
    C = librosa.feature.chroma_cqt(y=yh, sr=sr, hop_length=hop, tuning=tuning, bins_per_octave=36)
    energy = C.sum(axis=0)
    C = C / (C.max(axis=0, keepdims=True) + 1e-9)
    C[:, energy < np.percentile(energy, 10)] = 0      # drop near-silent frames
    return C, hop / sr, tuning * 100, yh


def _bass_chroma(yh, sr):
    import librosa
    Cb = librosa.feature.chroma_cqt(y=yh, sr=sr, hop_length=2048, fmin=librosa.note_to_hz("C1"),
                                    n_octaves=3, bins_per_octave=36)
    b = (Cb / (Cb.max(axis=0, keepdims=True) + 1e-9)).sum(axis=1)
    return b / (b.sum() + 1e-9)


def detect_key(y: np.ndarray, sr: int, window: float = 30.0) -> KeyResult:
    C, fdur, cents, yh = chroma_frames(y, sr)
    s = scores(C.sum(axis=1))
    order = np.argsort(s)[::-1]
    best, second = int(order[0]), int(order[1])
    conf = float(np.clip((s[best] - s[second]) / 0.15, 0, 1))
    alt = key_name(second) if s[best] - s[second] < 0.05 else ""

    # key changes: 30 s windows, runs of >= 2 windows (~45 s) in a key that is not the
    # current key or its relative count as a change; scored again over the whole run
    w = max(1, int(window / fdur))
    hop = max(1, w // 2)
    starts = list(range(0, max(1, C.shape[1] - w + 1), hop))
    wk = []
    for a in starts:
        sv = scores(C[:, a:a + w].sum(axis=1))
        o = np.argsort(sv)[::-1]
        wk.append(int(o[0]) if sv[o[0]] - sv[o[1]] > 0.03 else -1)
    runs = []                                      # [first_window, last_window, key]
    for i, k in enumerate(wk):
        same = runs and (k == -1 or k == runs[-1][2] or k == relative(runs[-1][2]))
        if same:
            runs[-1][1] = i
        else:
            runs.append([i, i, k])
    merged = []
    for r in runs:                                 # absorb short runs into the previous one
        if merged and (r[1] - r[0] + 1 < 2 or r[2] == -1):
            merged[-1][1] = r[1]
        else:
            merged.append(r)
    changes = []
    if len(merged) > 1:
        seg_keys = []
        for a, b, _ in merged:
            f0 = starts[a]
            f1 = starts[b] + w if b < len(starts) - 1 else C.shape[1]
            sv = scores(C[:, f0:f1].sum(axis=1))
            seg_keys.append((f0 * fdur, int(np.argmax(sv)), sv))
        best = seg_keys[0][1]
        s = seg_keys[0][2]
        order = np.argsort(s)[::-1]
        second = int(order[1])
        conf = float(np.clip((s[best] - s[second]) / 0.15, 0, 1))
        alt = key_name(second) if s[best] - s[second] < 0.05 else ""
        cur = best
        seen = {best}
        back = False
        for t0, k, _ in seg_keys[1:]:
            if k == cur or k == relative(cur):
                continue
            if k in seen:                          # back to an earlier key: a section
                back = True                        # colour, not a modulation
                break
            step = (_major_tonic(k) - _major_tonic(cur)) % 12
            if step in (5, 7):                     # IV / V emphasis, not a modulation
                continue
            changes.append((round(t0 + window / 4, 1), key_name(k)))
            seen.add(k)
            cur = k
        if back or not changes:                    # no real modulation: one key for the whole song
            changes = []
            s = scores(C.sum(axis=1))
            order = np.argsort(s)[::-1]
            best, second = int(order[0]), int(order[1])
            conf = float(np.clip((s[best] - s[second]) / 0.15, 0, 1))
            alt = key_name(second) if s[best] - s[second] < 0.08 else ""
    if not changes and alt and s[best] - s[second] < 0.03 and best % 12 != second % 12:
        # near tie (often a key and its IV/V): the tonic usually sits in the bass
        bass = _bass_chroma(yh, sr)
        if bass[second % 12] > bass[best % 12] * 1.05:
            best, second = second, best
            alt = key_name(second)
    if changes:
        alt = ""
    return KeyResult(best, key_name(best), conf, alt, changes, round(cents, 1))
