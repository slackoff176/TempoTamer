"""Palinote (the project's sibling model): stem audio + Suno's MIDI -> corrected notes.

The model (palinote.onnx, https://github.com/slackoff176/Palinote) is trained on data that project generates itself
(rule-based music rendered by its own synth), so it carries no third-party data or model licence.
Optional: when the model file isn't present, everything else works as before.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np

MODEL_NAME = "palinote.onnx"
SR, HOP, N_FFT, LOW, N_PITCH, BPS = 22050, 256, 4096, 21, 88, 3
CHUNK, CTX = 1600, 200            # frames per run (~18.6 s) and overlap kept on each side


def model_candidates() -> list:
    here = Path(__file__).resolve().parent
    return [here / "models" / MODEL_NAME, here.parent.parent / "Palinote" / "training" / MODEL_NAME,
            here.parent.parent / "_models" / MODEL_NAME, Path.home() / ".cache" / "palinote" / MODEL_NAME,
            Path.home() / ".cache" / "tempotamer" / MODEL_NAME]


def find_model():
    return next((p for p in model_candidates() if p.is_file()), None)


def available() -> bool:
    try:
        import onnxruntime  # noqa: F401
    except ImportError:
        return False
    return find_model() is not None


def _filterbank():
    freqs = np.fft.rfftfreq(N_FFT, 1 / SR)
    n_bins = N_PITCH * BPS
    centres = 440 * 2 ** ((LOW - 69 + (np.arange(n_bins + 2) - 1) / BPS) / 12)
    fb = np.zeros((len(freqs), n_bins), np.float32)
    for i in range(n_bins):
        lo, c, hi = centres[i], centres[i + 1], centres[i + 2]
        fb[:, i] = np.maximum(0, np.minimum((freqs - lo) / (c - lo), (hi - freqs) / (hi - c)))
        if fb[:, i].sum() == 0:
            fb[np.argmin(np.abs(freqs - c)), i] = 1.0
        fb[:, i] /= fb[:, i].sum()
    return fb


def features(y: np.ndarray) -> np.ndarray:
    """Same front end as training/model.py features_np."""
    pad = N_FFT // 2
    yp = np.pad(y.astype(np.float32), pad, mode="reflect")
    n = 1 + (len(yp) - N_FFT) // HOP
    win = np.hanning(N_FFT + 1)[:-1].astype(np.float32)
    out = np.empty((n, N_PITCH * BPS), np.float32)
    fb = _filterbank()
    for a in range(0, n, 2000):                       # chunked to keep memory small
        b = min(n, a + 2000)
        idx = np.arange(N_FFT)[None, :] + HOP * np.arange(a, b)[:, None]
        mag = np.abs(np.fft.rfft(yp[idx] * win, axis=1)).astype(np.float32)
        out[a:b] = np.log1p(100 * (mag @ fb))
    return out


def notes_to_roll(notes, n_frames: int) -> np.ndarray:
    r = np.zeros((n_frames, N_PITCH), np.float32)
    for n in notes:
        s, e, p = n[0], n[1], n[2]
        if not (LOW <= p < LOW + N_PITCH):
            continue
        a = int(round(s * SR / HOP))
        b = max(a + 1, int(round(e * SR / HOP)))
        if a < n_frames and b > 0:
            r[max(0, a):min(n_frames, b), p - LOW] = 1
    return r


_SESS = None


def _session():
    global _SESS
    if _SESS is None:
        import onnxruntime as ort
        _SESS = ort.InferenceSession(str(find_model()), providers=["CPUExecutionProvider"])
    return _SESS


def predict(y: np.ndarray, sr: int, notes) -> tuple:
    """Frame and onset probabilities (T, 88) for a mono stem, given (start_s, end_s, pitch) notes in
    the audio's time."""
    if sr != SR:
        import librosa
        y = librosa.resample(np.asarray(y, np.float32), orig_sr=sr, target_sr=SR)
    spec = features(y)
    T = len(spec)
    roll = notes_to_roll(notes, T)
    frame = np.zeros((T, N_PITCH), np.float32)
    onset = np.zeros((T, N_PITCH), np.float32)
    sess = _session()
    a = 0
    while a < T:
        lo, hi = max(0, a - CTX), min(T, a + CHUNK + CTX)
        out = sess.run(None, {"spec": spec[None, lo:hi], "roll": roll[None, lo:hi]})[0][0]
        keep = slice(a - lo, a - lo + min(CHUNK, T - a))
        frame[a:a + CHUNK] = 1 / (1 + np.exp(-out[0][keep]))
        onset[a:a + CHUNK] = 1 / (1 + np.exp(-out[1][keep]))
        a += CHUNK
    return frame, onset


def decode(frame: np.ndarray, onset: np.ndarray, thr: float = 0.5, min_frames: int = 4) -> list:
    """Probabilities -> notes [(start_s, end_s, pitch, velocity)]; a strong onset inside a held
    note splits it into two hits."""
    notes = []
    T = len(frame)
    for k in range(N_PITCH):
        on = frame[:, k] > thr
        t = 0
        while t < T:
            if not on[t]:
                t += 1
                continue
            s = t
            t += 1
            while t < T and on[t] and not (onset[t, k] > 0.6 and onset[t, k] >= onset[max(0, t - 1), k]
                                           and t - s >= min_frames):
                t += 1
            if t - s >= min_frames:
                vel = int(np.clip(50 + 60 * frame[s:t, k].mean(), 40, 110))
                notes.append((s * HOP / SR, t * HOP / SR, k + LOW, vel))
    return sorted(notes)


def fix(y: np.ndarray, sr: int, notes) -> list:
    if y.ndim == 2:
        y = y.mean(axis=1)
    frame, onset = predict(y, sr, notes)
    return decode(frame, onset)
