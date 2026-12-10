"""A small synthetic song for self-checks and tests (no recordings, no licences involved).

The same musical content can be rendered at any sample rate and channel count, so a check can
require that every feature gives the same answer whatever the file format. That catches the
class of bug where analysis audio and original audio get mixed up (e.g. a 22.05 kHz analysis
copy timed with the file's 44.1 kHz rate, which halves every position).

Layout at the default 120 BPM, 4/4, D major (I-V-vi-IV), 2 s per bar:
  bars 0-7   verse   (quiet, sparse)
  bars 8-11  chorus  (loud, busy, its own melody)
  bars 12-15 verse
  bars 16-19 chorus  (repeat)
  bars 20-21 outro   (fading chords)
"""
from __future__ import annotations

import numpy as np

BPM = 120.0
BEAT = 60.0 / BPM
BAR = 4 * BEAT
KEY_NAME = "D"
CHORDS = [[62, 66, 69], [57, 61, 64], [59, 62, 66], [55, 59, 62]]   # D  A  Bm  G
BASS = [38, 33, 35, 31]
VERSE_MELODY = [74, 76, 78, 76, 74, 73, 71, 73]
CHORUS_MELODY = [81, 78, 79, 81, 83, 81, 78, 76]
SECTIONS = ([("verse", b) for b in range(8)] + [("chorus", b) for b in range(8, 12)]
            + [("verse", b) for b in range(12, 16)] + [("chorus", b) for b in range(16, 20)]
            + [("outro", b) for b in range(20, 22)])
CHORUS_STARTS = (8 * BAR, 16 * BAR)
SECONDS = len(SECTIONS) * BAR


def hz(m):
    return 440.0 * 2 ** ((m - 69) / 12)


def _env(n, sr, attack=0.005, decay=0.3):
    t = np.arange(n) / sr
    return np.minimum(1.0, t / attack) * np.exp(-t / decay)


def _add(buf, start, sig):
    a = start
    end = min(len(buf), a + len(sig))
    if a < len(buf) and end > a:
        buf[a:end] += sig[:end - a]


def _tone(freq, seconds, sr, harmonics=(1.0,), decay=0.6, vibrato=0.0):
    n = int(seconds * sr)
    t = np.arange(n) / sr
    ph = 2 * np.pi * freq * (t + (vibrato / (2 * np.pi * 5.5)) * np.sin(2 * np.pi * 5.5 * t))
    y = sum(a * np.sin((k + 1) * ph) for k, a in enumerate(harmonics))
    return (y * _env(n, sr, 0.01, decay)).astype(np.float32)


def render_stems(sr: int = 44100, seed: int = 7) -> dict:
    """Mono stems: drums, bass, keys, vocals (each float32, same length)."""
    rng = np.random.default_rng(seed)
    n = int(SECONDS * sr)
    stems = {k: np.zeros(n, np.float32) for k in ("drums", "bass", "keys", "vocals")}
    for section, bar in SECTIONS:
        t0 = bar * BAR
        loud = {"verse": 0.45, "chorus": 1.0, "outro": 0.3}[section]
        chord = CHORDS[bar % 4]
        # drums
        if section != "outro":
            for beat in range(4):
                s = int((t0 + beat * BEAT) * sr)
                if beat in (0, 2) or (section == "chorus" and beat == 3):
                    k = int(0.25 * sr)
                    tt = np.arange(k) / sr
                    kick = np.sin(2 * np.pi * (50 + 90 * np.exp(-tt * 30)) * tt) * np.exp(-tt * 12)
                    _add(stems["drums"], s, (0.9 * loud * kick).astype(np.float32))
                if beat in (1, 3):
                    k = int(0.18 * sr)
                    sn = rng.standard_normal(k) * np.exp(-np.arange(k) / sr * 22)
                    _add(stems["drums"], s, (0.35 * loud * sn).astype(np.float32))
                for half in (0, 1):
                    k = int(0.05 * sr)
                    hh = np.diff(rng.standard_normal(k + 1)) * np.exp(-np.arange(k) / sr * 80)
                    _add(stems["drums"], s + int(half * BEAT / 2 * sr), (0.12 * loud * hh).astype(np.float32))
        # bass: root on every beat
        for beat in range(4):
            s = int((t0 + beat * BEAT) * sr)
            _add(stems["bass"], s, 0.5 * loud * _tone(hz(BASS[bar % 4]), BEAT, sr, (1, .5, .25), 0.4))
        # keys: whole-bar chord
        s = int(t0 * sr)
        for m in chord:
            _add(stems["keys"], s, 0.16 * loud * _tone(hz(m), BAR, sr, (1, .3, .1), 1.2))
        if section == "chorus":   # extra stabs make the chorus busier
            for beat in (1, 3):
                for m in chord:
                    _add(stems["keys"], int((t0 + beat * BEAT) * sr), 0.08 * _tone(hz(m + 12), BEAT, sr, (1,), 0.2))
        # vocals: two notes per bar
        if section != "outro":
            mel = CHORUS_MELODY if section == "chorus" else VERSE_MELODY
            for half in (0, 1):
                m = mel[(bar % 4) * 2 + half]
                _add(stems["vocals"], int((t0 + half * 2 * BEAT) * sr),
                     0.3 * (0.7 + 0.3 * loud) * _tone(hz(m), 2 * BEAT, sr, (1, .4, .2, .1), 0.9, vibrato=0.006))
    return stems


def render(sr: int = 44100, channels: int = 2, seed: int = 7) -> np.ndarray:
    """The full mix, shape (samples, channels), peak about -3 dBFS."""
    st = render_stems(sr, seed)
    if channels == 1:
        mix = sum(st.values())[:, None]
    else:
        # simple panning so the stereo checks have something to look at
        left = st["drums"] + st["bass"] + st["vocals"] + 0.8 * st["keys"]
        right = st["drums"] + st["bass"] + st["vocals"] + 1.2 * st["keys"]
        mix = np.stack([left, right], axis=1)
    mix = mix / (np.max(np.abs(mix)) + 1e-9) * 0.7
    return mix.astype(np.float32)
