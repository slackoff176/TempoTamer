"""Shared audio helpers: loading, onset envelopes, the metronome click, and
measuring how far a MIDI file sits from its audio.

Everything that reads audio or analyses it at the common analysis rate goes
through here, so the MIDI side (arrange / review) and the audio side
(audiolock) agree on sample rate, hop size and file handling.
"""
from __future__ import annotations

from math import gcd

import numpy as np
import soundfile as sf
from scipy import signal
from scipy.ndimage import gaussian_filter1d, median_filter

SR = 22050           # analysis sample rate
HOP = 256
FPS = SR / HOP       # ~86 frames per second, ~11.6 ms per frame
ONSET_BIAS = 0.0125  # spectral flux peaks ~12 ms before the attack (measured on synthetic drums)
AUDIO_EXT = {".wav", ".mp3", ".flac", ".ogg", ".aif", ".aiff", ".m4a"}


def load_audio(path: str):
    """Full-quality audio as (samples x channels float32, sample rate)."""
    y, sr = sf.read(path, always_2d=True, dtype="float32")
    return y, int(sr)


def to_stereo(audio: np.ndarray) -> np.ndarray:
    """Two channels: mono (1-D or one column) is duplicated, extra channels are dropped."""
    a = audio if audio.ndim == 2 else audio[:, None]
    if a.shape[1] == 1:
        a = np.repeat(a, 2, axis=1)
    return a[:, :2].astype(np.float32)


def to_mono(audio: np.ndarray, sr: int, target_sr: int = SR) -> np.ndarray:
    """Mix down and resample (default: the analysis rate)."""
    y = audio.mean(axis=1) if audio.ndim == 2 else audio
    if sr != target_sr:
        g = gcd(int(sr), int(target_sr))
        y = signal.resample_poly(y, int(target_sr) // g, int(sr) // g)
    return y.astype(np.float32)


def load_mono(path: str, sr: int = SR) -> np.ndarray:
    audio, file_sr = load_audio(path)
    return to_mono(audio, file_sr, sr)


def click_sound(sr: int, accent: bool, gain: float = 1.0) -> np.ndarray:
    """One metronome click: higher and louder on the bar's first beat."""
    t = np.arange(int(0.03 * sr)) / sr
    freq, amp = (2500, 1.0) if accent else (1500, 0.7)
    return (np.sin(2 * np.pi * freq * t) * np.exp(-t * 160) * amp * gain).astype(np.float32)


def onset_envelope(y: np.ndarray, sr: int = SR, hop: int = HOP, n_fft: int = 2048,
                   fmin: float = 0.0, fmax: float = np.inf) -> np.ndarray:
    """Spectral-flux onset strength, one value per hop, optionally for one band."""
    f, _, Z = signal.stft(y, fs=sr, nperseg=n_fft, noverlap=n_fft - hop,
                          boundary=None, padded=True)
    Z = Z[(f >= fmin) & (f < fmax)]
    mag = np.log1p(100.0 * np.abs(Z))
    flux = np.maximum(0.0, np.diff(mag, axis=1)).sum(axis=0)
    flux = np.concatenate([[0.0], flux])
    # STFT frame i is centred at i*hop + n_fft/2; shift so index = time*FPS
    lead = int(round((n_fft / 2) / hop))
    flux = np.concatenate([np.zeros(lead), flux])
    flux -= median_filter(flux, size=int(FPS))  # remove slow loudness changes
    flux = np.maximum(flux, 0.0)
    return flux / (flux.max() + 1e-9)


def midi_envelope(onsets_sec, n_frames: int, fps: float = FPS) -> np.ndarray:
    env = np.zeros(n_frames)
    for s in onsets_sec:
        i = int(round(s * fps))
        if 0 <= i < n_frames:
            env[i] += 1.0
    env = gaussian_filter1d(env, sigma=1.0)
    return env / (env.max() + 1e-9)


def _parabolic(y_m1, y0, y_p1) -> float:
    denom = y_m1 - 2 * y0 + y_p1
    return 0.0 if denom == 0 else 0.5 * (y_m1 - y_p1) / denom


def global_lag(audio_env, midi_env, first_note_sec: float, max_lag_sec: float = 0.25,
               head_sec: float = 10.0, fps: float = FPS) -> tuple:
    """Starting offset. Positive = audio is later than MIDI (move MIDI later).

    Suno's audio and MIDI both begin at the start of the song, so the first
    clear attack in the audio is matched to the first MIDI note. That rough
    guess is then refined by cross-correlating the opening seconds. Matching
    the first attack avoids the classic mistake of locking one beat off,
    which pure correlation is prone to because grooves repeat every beat.
    """
    # ignore the very first frames: a sound already playing at sample 0 shows up
    # there as a fake "attack" caused by the start of the file
    skip = int(0.05 * fps)
    thr = 0.3 * np.percentile(audio_env[audio_env > 0], 99) if np.any(audio_env > 0) else 0.0
    hits = np.flatnonzero(audio_env[skip:] > thr) + skip
    first_audio = hits[0] / fps if len(hits) else 0.0
    guess = first_audio - first_note_sec
    start = max(0, int((first_note_sec + min(guess, 0)) * fps))
    n = int(head_sec * fps)
    a = audio_env[start:start + n]
    a = a - a.mean()
    g = int(round(guess * fps))
    K = int(max_lag_sec * fps)
    scores = []
    for k in range(g - K, g + K + 1):
        lo = start - k
        b = np.zeros(n)
        src_lo, src_hi = max(0, lo), max(0, min(len(midi_env), lo + n))
        if src_hi > src_lo:
            b[src_lo - lo: src_hi - lo] = midi_env[src_lo:src_hi]
        b = b[:len(a)] - b[:len(a)].mean()
        r = float(a @ b / (np.linalg.norm(a) * np.linalg.norm(b) + 1e-9))
        scores.append(r)
    scores = np.array(scores)
    i = int(np.argmax(scores))
    frac = _parabolic(scores[i - 1], scores[i], scores[i + 1]) if 0 < i < len(scores) - 1 else 0.0
    best_lag = (g - K + i + frac) / fps
    return best_lag + ONSET_BIAS, float(scores[i])


def refine_lag(audio_env, midi_env, guess: float, max_lag_sec: float = 0.35,
               fps: float = FPS) -> tuple:
    """Exact offset near a rough guess, using the whole song's attacks."""
    a = audio_env - audio_env.mean()
    g, K = int(round(guess * fps)), int(max_lag_sec * fps)
    scores = []
    for k in range(g - K, g + K + 1):
        b = np.roll(midi_env, k)
        if k > 0:
            b[:k] = 0
        elif k < 0:
            b[k:] = 0
        b = b - b.mean()
        scores.append(float(a @ b / (np.linalg.norm(a) * np.linalg.norm(b) + 1e-9)))
    scores = np.array(scores)
    i = int(np.argmax(scores))
    frac = _parabolic(scores[i - 1], scores[i], scores[i + 1]) if 0 < i < len(scores) - 1 else 0.0
    return (g - K + i + frac) / fps + ONSET_BIAS, float(scores[i])


def measure_offset(audio_env: np.ndarray, midi_onsets: list) -> tuple:
    """How much later the audio is than the MIDI (seconds) and the match score.

    First attack <-> first note gives a rough guess that cannot lock one beat off;
    the whole song's attacks then pin it down exactly.
    """
    n = max(len(audio_env), int((midi_onsets[-1] + 5) * FPS))
    a = np.pad(audio_env, (0, n - len(audio_env)))
    m = midi_envelope(midi_onsets, n)
    rough, _ = global_lag(a, m, midi_onsets[0])
    return refine_lag(a, m, rough - ONSET_BIAS)
