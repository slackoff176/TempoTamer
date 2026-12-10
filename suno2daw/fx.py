"""Mastering effects, written from scratch (numpy/scipy only, so the project stays MIT).

Each style in master.STYLES is a chain of these processors with its own settings:
multiband compression, transient shaping, harmonic exciter, tape colour, stereo imaging and a
short reverb. All work offline on (samples x 2) float arrays.
"""
from __future__ import annotations

import numpy as np
from scipy.signal import butter, fftconvolve, lfilter, sosfilt, sosfiltfilt


# ------------------------------------------------------------------ helpers
def _lp(x, fc, sr, order=4):
    return sosfiltfilt(butter(order, fc, "lowpass", fs=sr, output="sos"), x, axis=0)


def _hp(x, fc, sr, order=2):
    return sosfilt(butter(order, fc, "highpass", fs=sr, output="sos"), x, axis=0)


def split3(x, sr, lo=120.0, hi=4000.0):
    """Low / mid / high bands that add back up to x exactly (zero-phase complementary split)."""
    low = _lp(x, lo, sr)
    rest = x - low
    mid = _lp(rest, hi, sr)
    return low, mid, rest - mid


def _onepole(v, tau, sr):
    a = np.exp(-1.0 / (max(tau, 1e-4) * sr))
    return lfilter([1 - a], [1, -a], v, axis=0)


def _smooth_gain(gr_db, sr, attack, release):
    """Attack/release smoothing of a gain-reduction curve (dB, <= 0)."""
    return np.minimum(_onepole(gr_db, release, sr), _onepole(gr_db, attack, sr))


# ------------------------------------------------------------------ processors
def band_compress(x, sr, target_gr_db, ratio=3.0, attack=0.02, release=0.2):
    """Compressor whose threshold is set so the loud 10% of the band gets ~target_gr_db."""
    if target_gr_db <= 0.05:
        return x
    p = _onepole((x ** 2).mean(axis=1), 0.01, sr)
    lvl = 10 * np.log10(p + 1e-12)
    loud = np.percentile(lvl[lvl > lvl.max() - 60], 90)
    thr = loud - target_gr_db * ratio / (ratio - 1)
    gr = np.minimum(0.0, (thr - lvl) * (1 - 1 / ratio))
    return x * (10 ** (_smooth_gain(gr, sr, attack, release) / 20))[:, None]


def multiband(x, sr, low=0.0, mid=0.0, high=0.0, gains=(0.0, 0.0, 0.0), ratio=3.0, attack=0.02):
    """3-band compression (dB of gain reduction per band) plus per-band make-up/tilt gains."""
    lo, mi, hi = split3(x, sr)
    lo = band_compress(lo, sr, low, ratio, attack * 1.5, 0.25) * 10 ** (gains[0] / 20)
    mi = band_compress(mi, sr, mid, ratio, attack, 0.15) * 10 ** (gains[1] / 20)
    hi = band_compress(hi, sr, high, ratio, attack * 0.5, 0.08) * 10 ** (gains[2] / 20)
    return lo + mi + hi


def parallel(x, sr, mix, gr_db=10.0):
    """New York (parallel) compression: a heavily squashed copy blended under the original,
    so quiet details come up and the whole thing gets dense without killing the hits."""
    if mix < 0.01:
        return x
    sq = band_compress(x, sr, gr_db, ratio=8.0, attack=0.003, release=0.08)
    sq *= np.sqrt((x ** 2).mean()) / (np.sqrt((sq ** 2).mean()) + 1e-12)
    y = x + mix * sq
    return y * (np.sqrt((x ** 2).mean()) / (np.sqrt((y ** 2).mean()) + 1e-12))


def transient(x, sr, amount):
    """Transient shaper: lifts (amount > 0) or softens (< 0) the first few ms of each hit."""
    if abs(amount) < 0.02:
        return x
    r = np.abs(x).mean(axis=1)
    fast, slow = _onepole(r, 0.002, sr), _onepole(r, 0.04, sr)
    d = 20 * np.log10((fast + 1e-9) / (slow + 1e-9))
    g = np.clip(amount * np.maximum(d, 0), -6, 6)
    return x * (10 ** (_onepole(g, 0.001, sr) / 20))[:, None]


def exciter(x, sr, amount, freq=3000.0):
    """Harmonic exciter: gently saturates the top end (at 4x the sample rate, so nothing aliases)
    and mixes back only the newly created harmonics, scaled to the song's own top end (12 dB under
    it at amount 1), so a dark recording gets a touch of air instead of a wall of fizz."""
    if amount < 0.01:
        return x
    from scipy.signal import resample_poly
    h = _hp(x, freq, sr, 2)
    knee = np.sqrt((h ** 2).mean()) * 10 ** (6 / 20) + 1e-9
    up = resample_poly(h, 4, 1, axis=0)
    gen = resample_poly(np.tanh(up / knee) * knee - up, 1, 4, axis=0)[:len(x)]
    gen = _hp(gen, freq * 1.5, sr, 2)
    target = min(np.sqrt((h ** 2).mean()) * 10 ** (-12 / 20), np.sqrt((x ** 2).mean()) * 0.1)
    gen *= target / (np.sqrt((gen ** 2).mean()) + 1e-12)
    return x + amount * gen


def tape(x, sr, amount):
    """Tape colour: gentle asymmetric saturation, a little low-end bump and a top-end roll-off.

    The drive is referenced to the song's average level (not its peaks), so only the loudest
    hits reach the curve's knee; it runs at 4x the sample rate so the new harmonics don't fold
    back as harsh aliasing; and very dynamic material (solo piano, acoustic) gets less of it,
    because there is nothing to hide distortion behind."""
    if amount < 0.01:
        return x
    from scipy.signal import resample_poly
    rms = np.sqrt((x ** 2).mean()) + 1e-9
    crest_db = 20 * np.log10(np.percentile(np.abs(x), 99.9) / rms + 1e-9)
    amt = amount * float(np.clip(1.6 - crest_db / 15, 0.35, 1.0))      # ~14 dB crest -> ~0.65x
    knee = rms * 10 ** (9 / 20)                                       # curve starts biting ~9 dB above average
    bias = 0.05 * amt
    up = resample_poly(x, 4, 1, axis=0)
    u = up / knee
    sat = (np.tanh(u + bias) - np.tanh(bias)) * knee
    y = resample_poly((1 - 0.6 * amt) * up + 0.6 * amt * sat, 1, 4, axis=0)[:len(x)]
    y = y + amt * 0.25 * (_lp(y, 110, sr, 2) - _lp(y, 45, sr, 2))     # head bump
    top = _lp(y, 13000 - 4000 * amt, sr, 2)
    y = y + 0.6 * amt * (top - y)                                     # gentle HF roll-off
    return y * (rms / (np.sqrt((y ** 2).mean()) + 1e-12))


def imager(x, sr, low=1.0, mid=1.0, high=1.0):
    """Stereo width per band (side gain); lows are usually narrowed for a solid centre."""
    if max(abs(low - 1), abs(mid - 1), abs(high - 1)) < 0.01:
        return x
    out = 0
    for band, w in zip(split3(x, sr, 150, 4000), (low, mid, high)):
        m, s = (band[:, 0] + band[:, 1]) / 2, (band[:, 0] - band[:, 1]) / 2 * w
        out = out + np.stack([m + s, m - s], axis=1)
    return out


def reverb(x, sr, mix, rt60=1.6, predelay=0.02, seed=7):
    """Short plate-like reverb from decaying, filtered stereo noise (decorrelated L/R)."""
    if mix < 0.005:
        return x
    rng = np.random.default_rng(seed)
    n = int(rt60 * sr)
    t = np.arange(n) / sr
    env = np.exp(-6.9 * t / rt60)
    ir = rng.standard_normal((n, 2)) * env[:, None]
    ir = _hp(_lp(ir, 7000, sr, 2), 250, sr, 2)
    ir /= np.sqrt((ir ** 2).sum(axis=0, keepdims=True))
    ir = np.vstack([np.zeros((int(predelay * sr), 2)), ir])
    mono = x.mean(axis=1)
    wet = np.stack([fftconvolve(mono, ir[:, c])[:len(x)] for c in range(2)], axis=1)
    return x + mix * wet


def chain(x, sr, fx: dict, k: float = 1.0) -> np.ndarray:
    """Run a style's effect chain; `k` (0-2) scales every amount."""
    if not fx or k < 0.01:
        return x
    y = x
    if "multiband" in fx:
        m = fx["multiband"]
        y = multiband(y, sr, *(v * k for v in m.get("gr", (0, 0, 0))),
                      gains=tuple(v * k for v in m.get("gains", (0, 0, 0))),
                      ratio=m.get("ratio", 3.0), attack=m.get("attack", 0.02))
    if "parallel" in fx:
        y = parallel(y, sr, min(1.0, fx["parallel"] * k))
    if "transient" in fx:
        y = transient(y, sr, fx["transient"] * k)
    if "tape" in fx:
        y = tape(y, sr, min(1.0, fx["tape"] * k))
    if "exciter" in fx:
        y = exciter(y, sr, fx["exciter"] * k)
    if "imager" in fx:
        lo, mi, hi = fx["imager"]
        y = imager(y, sr, 1 + (lo - 1) * k, 1 + (mi - 1) * k, 1 + (hi - 1) * k)
    if "reverb" in fx:
        mix, rt = fx["reverb"]
        y = reverb(y, sr, mix * k, rt)
    return y
