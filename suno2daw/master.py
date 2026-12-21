"""One-click mastering for AI-generated songs.

Steps (all on the stereo file, no stem-separation model needed):
  1. drums: lower the drum body (low/mid band) and keep the crack of each hit
     (high-band attacks); "auto" only lowers drums that are louder than in
     commercial releases (measured in the band a phone speaker plays)
  2. stereo: instruments parked hard on one side are pulled part-way to the
     centre, so one earbud / a phone speaker still hears them
  3. tone: gentle EQ toward the average spectrum of commercial pop releases,
     only where the song is outside their normal spread
  4. loudness: gentle glue compression + true-peak limiter, rendered once per
     target (streaming -14, Apple -16, loud/short-video, custom)

All DSP is our own numpy/scipy code (MIT); loudness is measured with
pyloudnorm (MIT) per ITU-R BS.1770.
"""
from __future__ import annotations

from .i18n import tr as _tr

from . import fx as FX
from dataclasses import dataclass, field

import numpy as np

# Average 1/3-octave spectrum of 6 commercially released Chinese pop songs,
# normalised to the 200 Hz-4 kHz mean, and the spread (std) across them.
REF_CENTRES = np.array([31.2, 39.4, 49.6, 62.5, 78.7, 99.2, 125.0, 157.5, 198.4, 250.0, 315.0, 396.9,
                        500.0, 630.0, 793.7, 1000.0, 1259.9, 1587.4, 2000.0, 2519.8, 3174.8, 4000.0,
                        5039.7, 6349.6, 8000.0, 10079.4, 12699.2, 16000.0])
REF_TARGET = np.array([4.62, 10.1, 14.85, 15.54, 14.58, 13.06, 11.21, 9.69, 10.19, 10.11, 9.02, 7.63,
                       5.17, 4.68, 3.73, 1.19, -2.1, -2.97, -7.23, -8.7, -9.76, -10.75, -13.6, -17.04,
                       -17.94, -19.13, -23.73, -30.81])
REF_SPREAD = np.array([5.69, 4.19, 3.13, 3.8, 4.0, 3.57, 2.57, 2.84, 3.13, 1.73, 2.35, 1.46, 2.02, 1.19,
                       1.46, 0.9, 0.88, 1.8, 1.0, 1.41, 1.46, 1.08, 0.99, 2.17, 3.35, 2.71, 2.54, 2.41])
# drum share of the phone band (300 Hz-9 kHz) of 6 commercial releases: -6.3 .. -10.3 dB
REF_DRUM_MEDIAN = -7.7

# (key, label, LUFS, true-peak ceiling)
PRESETS = [
    ("stream", _tr("流媒体（Spotify / YouTube 等）"), -14.0, -1.0),
    ("apple", "Apple Music", -16.0, -1.0),
    ("loud", _tr("短视频 / 外放（接近商业发行版，约 -10 LUFS）"), -10.0, -1.5),
]

# Tone styles. Each is a few broad EQ moves (dB at a frequency, as shelves/peaks), plus
# glue compression (dB of gain reduction on loud passages), stereo width above 150 Hz and
# tape-style saturation. All scaled by the strength control (0 = off, 1 = normal, 2 = heavy).
STYLES = {
    # Our own seven styles. Each has a signature in the 300 Hz-4 kHz range (what earbuds and phones
    # actually play) and its own dynamics, so they sound different even at the same loudness. The
    # lightest touch is "balanced" at a low strength, so there is no separate "almost nothing" style.
    "balanced": dict(label=_tr("均衡"), desc=_tr("按商业发行曲的平均音色平衡，轻度多段压缩，适合大多数歌；强度调低就是最轻的处理"),
                     eq=[], glue=2.0, attack=0.03,
                     fx=dict(multiband=dict(gr=(1.5, 1.5, 1.0)), imager=(0.8, 1.0, 1.1))),
    "full": dict(label=_tr("饱满"), desc=_tr("又密又亮又响：并联压缩把整体填满，激励器加光泽，适合流行、电子、摇滚"),
                 eq=[("lshelf", 80, 3.5, 0), ("peak", 450, -2.0, 1.2), ("peak", 3000, 3.0, 1.5),
                     ("hshelf", 9000, 3.0, 0)], glue=4.0, attack=0.02,
                 fx=dict(parallel=0.6, multiband=dict(gr=(3.0, 3.0, 3.0), gains=(1.0, 0.0, 1.5)),
                         exciter=0.6, imager=(0.7, 1.15, 1.25))),
    "crisp": dict(label=_tr("透亮"), desc=_tr("人声和细节往前跳：挖掉浑浊的低中频，2～5 kHz 明显提出来"),
                  eq=[("peak", 300, -4.0, 1.2), ("peak", 3500, 4.0, 1.5), ("hshelf", 8000, 3.0, 0)],
                  glue=2.0, attack=0.03,
                  fx=dict(multiband=dict(gr=(1.0, 1.5, 0.0), gains=(-1.0, 0.0, 1.0)), exciter=0.8)),
    "vintage": dict(label=_tr("复古"), desc=_tr("老磁带的味道：200～500 Hz 厚起来，刺耳的 2～5 kHz 收回去，带一点饱和"),
                    eq=[("peak", 300, 4.0, 1.5), ("peak", 3500, -3.5, 1.5), ("hshelf", 8000, -3.0, 0)],
                    glue=2.5, attack=0.03,
                    fx=dict(tape=0.7, multiband=dict(gr=(2.0, 1.5, 0.5), gains=(0.5, 0.0, -1.5)),
                            imager=(0.8, 0.9, 0.85))),
    "impact": dict(label=_tr("冲击"), desc=_tr("鼓一下一下打在脸上：起音明显放大，低频收紧到中间，中低频挖空让鼓更清楚"),
                   eq=[("lshelf", 85, 4.0, 0), ("peak", 450, -4.0, 1.2), ("peak", 2500, 3.0, 1.2)],
                   glue=2.0, attack=0.08,
                   fx=dict(transient=1.0, multiband=dict(gr=(3.0, 1.0, 0.5), ratio=4.0, attack=0.04),
                           imager=(0.5, 1.0, 1.05))),
    "airy": dict(label=_tr("空灵"), desc=_tr("轻、亮、开阔：低中频收薄，人声上方加空气感，立体声最宽，中短混响，适合氛围和抒情"),
                 eq=[("peak", 250, -3.5, 1.4), ("peak", 4500, 2.5, 1.5), ("hshelf", 10000, 3.5, 0)],
                 glue=1.5, attack=0.03,
                 fx=dict(exciter=0.4, imager=(0.7, 1.8, 2.1), reverb=(0.22, 1.3))),
    "epic": dict(label=_tr("史诗"), desc=_tr("厚、暗、大：150～250 Hz 加厚度，刺耳的 2～4 kHz 收一点，长混响拉出纵深，整体压得更大气"),
                 eq=[("lshelf", 70, 3.0, 0), ("peak", 200, 3.5, 1.3), ("peak", 3000, -2.5, 1.5),
                     ("hshelf", 9000, -1.5, 0)], glue=3.0, attack=0.03,
                 fx=dict(multiband=dict(gr=(2.5, 2.0, 1.0), gains=(1.0, 0.5, -0.5)), transient=-0.2,
                         imager=(0.9, 1.2, 1.3), reverb=(0.32, 3.0))),
}

# names used before v1.2 (still accepted from the command line and old settings)
OLD_STYLE_NAMES = {"general": "balanced", "natural": "balanced", "fire": "full", "bright": "crisp",
                   "warm": "vintage", "punchy": "impact", "wide": "airy", "cinema": "epic"}


def band_curve(moves, freqs=None) -> np.ndarray:
    """dB on REF_CENTRES for a list of (kind, freq, gain_db, width_octaves) moves:
    shelves are smooth 2-octave transitions, peaks are gaussian in log-frequency."""
    f = np.log2(REF_CENTRES if freqs is None else np.asarray(freqs))
    out = np.zeros_like(f, dtype=float)
    for kind, fc, g, w in moves:
        d = f - np.log2(fc)
        if kind == "peak":
            out += g * np.exp(-0.5 * (d / (w / 2)) ** 2)
        elif kind == "hshelf":
            out += g / (1 + np.exp(-d * 2.5))
        elif kind == "lshelf":
            out += g / (1 + np.exp(d * 2.5))
    return out


def user_eq_curve(low=0.0, mid=0.0, high=0.0) -> np.ndarray:
    """The three knobs: low shelf at 120 Hz, broad mid at 1 kHz, high shelf at 8 kHz (dB each)."""
    return band_curve([("lshelf", 120, low, 0), ("peak", 1000, mid, 2.0), ("hshelf", 8000, high, 0)])


def ref_eq_curve(spec, ref_spec, strength=0.7, max_db=6.0) -> np.ndarray:
    """EQ toward a reference song's spectrum (both normalised the same way); differences under
    1 dB are left alone, the rest scaled, capped and smoothed."""
    diff = np.nan_to_num(ref_spec - spec)
    excess = np.sign(diff) * np.maximum(0.0, np.abs(diff) - 1.0)
    corr = np.clip(strength * excess, -max_db, max_db)
    corr[(REF_CENTRES < 40) & (corr > 0)] = 0.0
    return np.convolve(np.r_[corr[0], corr, corr[-1]], [0.25, 0.5, 0.25], mode="valid")


N_FFT, HOP = 2048, 256
CHUNK_S, PAD_S = 20.0, 2.0


class MasterError(Exception):
    pass


def _lr():
    import librosa
    return librosa


# ------------------------------------------------------------------ analysis
def third_octave_spectrum(mono: np.ndarray, sr: int) -> np.ndarray:
    librosa = _lr()
    S = np.abs(librosa.stft(mono.astype(np.float32), n_fft=8192, hop_length=4096)) ** 2
    f = librosa.fft_frequencies(sr=sr, n_fft=8192)
    P = S.mean(axis=1)
    out = []
    for c in REF_CENTRES:
        m = (f >= c / 2 ** (1 / 6)) & (f < c * 2 ** (1 / 6))
        out.append(10 * np.log10(P[m].mean() + 1e-20) if m.any() else np.nan)
    out = np.array(out)
    ref = (REF_CENTRES >= 200) & (REF_CENTRES <= 4000)
    return out - np.nanmean(out[ref])


def eq_curve(spec: np.ndarray, strength: float = 0.5, max_db: float = 4.0) -> np.ndarray:
    """dB correction per 1/3 octave: only the part outside the commercial spread,
    scaled by `strength`, capped, never boosting below 40 Hz, smoothed."""
    diff = REF_TARGET - spec
    excess = np.sign(diff) * np.maximum(0.0, np.abs(diff) - REF_SPREAD)
    corr = np.clip(strength * np.nan_to_num(excess), -max_db, max_db)
    corr[(REF_CENTRES < 40) & (corr > 0)] = 0.0
    corr = np.convolve(np.r_[corr[0], corr, corr[-1]], [0.25, 0.5, 0.25], mode="valid")
    return corr


def drum_ratio(mono: np.ndarray, sr: int) -> float:
    """Drum (percussive) share of the phone band, dB."""
    librosa = _lr()
    y = mono.astype(np.float32)
    if sr != 22050:
        y = librosa.resample(y, orig_sr=sr, target_sr=22050)
        sr = 22050
    S = np.abs(librosa.stft(y, n_fft=2048, hop_length=512))
    f = librosa.fft_frequencies(sr=sr, n_fft=2048)
    H, P = librosa.decompose.hpss(S, margin=1.0)
    band = (f > 300) & (f < 9000)
    return float(10 * np.log10((P[band] ** 2).sum() / ((S[band] ** 2).sum() + 1e-20) + 1e-20))


def auto_drum_db(ratio: float, cap: float = -6.0) -> float:
    """Body gain that moves the drum share toward the commercial median (0 if not louder).

    Scale calibrated on a listening test: an AI song at -6.1 dB drum share sounded best
    on a phone with -6 dB body (high-band attacks kept)."""
    excess = ratio - REF_DRUM_MEDIAN
    if excess <= 0.2:
        return 0.0
    return float(max(cap, -3.75 * excess))


# ------------------------------------------------------------------ STFT pass
def _process_chunk(x, sr, drum_db, high_db, pan_amount, eq_bins, width=1.0, spread=0.0):
    from scipy.ndimage import maximum_filter1d, uniform_filter1d
    librosa = _lr()
    X = np.stack([librosa.stft(x[:, c], n_fft=N_FFT, hop_length=HOP) for c in range(2)])
    gain = np.ones(X.shape[1:], np.float32)

    if drum_db < -0.05:
        mag = np.abs(X).mean(axis=0)
        H, P = librosa.decompose.hpss(mag, kernel_size=(int(31 * 512 / HOP), 31), margin=1.0)
        mask_p = P / (H + P + 1e-9)
        f = librosa.fft_frequencies(sr=sr, n_fft=N_FFT)
        w = np.clip((np.log2(np.maximum(f, 1)) - np.log2(2500)) / 1.0, 0, 1)   # 2.5k -> 5k
        flux = np.maximum(0, np.diff(P, axis=1, prepend=P[:, :1])).sum(axis=0)
        med = np.median(flux)
        mad = np.median(np.abs(flux - med)) + 1e-9
        peaks = (flux == maximum_filter1d(flux, 7)) & (flux > med + 3 * mad)
        keep = np.zeros(len(flux))
        n_att = max(1, int(round(0.015 * sr / HOP)))
        for i in np.nonzero(peaks)[0]:
            keep[i:i + n_att] = 1.0
        keep = np.clip(uniform_filter1d(keep, 2), 0, 1)
        gdb = (drum_db * (1 - w))[:, None] + (high_db * w)[:, None] * (1 - 0.8 * keep[None, :])
        gain *= (1 + (10 ** (gdb / 20) - 1) * mask_p).astype(np.float32)
    if eq_bins is not None:
        gain *= eq_bins[:, None].astype(np.float32)
    X = X * gain[None]

    if pan_amount > 0.01:
        L, R = X
        aL, aR = np.abs(L), np.abs(R)
        wgt = aL + aR
        pan = (aR - aL) / (wgt + 1e-9)
        n = int(0.5 * sr / HOP)
        pan_s = uniform_filter1d(pan * wgt, n, axis=1) / (uniform_filter1d(wgt, n, axis=1) + 1e-9)
        thr = 0.5
        c = pan_amount * np.clip(np.abs(pan_s) - thr, 0, None)
        left = pan_s < 0
        L2 = np.where(left, L * np.sqrt(1 - c), L + np.sqrt(c) * R)
        R2 = np.where(left, R + np.sqrt(c) * L, R * np.sqrt(1 - c))
        X = np.stack([L2, R2])

    if abs(width - 1.0) > 0.01 or spread > 0.01:
        f = librosa.fft_frequencies(sr=sr, n_fft=N_FFT)
        ramp = np.clip((f - 150) / 150, 0, 1)                           # lows stay mono-safe
        wv = (1 + (width - 1) * ramp)[:, None]
        M, S = (X[0] + X[1]) / 2, (X[0] - X[1]) / 2 * wv
        if spread > 0.01:
            # spectral spread: alternate third-octave bands lean left / right. Mono sum unchanged.
            band = np.floor(np.log2(np.maximum(f, 1) / 300) * 3)
            sign = np.where(band % 2 == 0, 1.0, -1.0) * np.clip((f - 300) / 300, 0, 1)
            S = S + spread * sign[:, None] * M
        X = np.stack([M + S, M - S])
    return np.stack([librosa.istft(X[c], hop_length=HOP, length=len(x)) for c in range(2)], axis=1)


def process_tone(x, sr, drum_db=0.0, pan_amount=0.6, eq_db=None, progress=None, width=1.0, spread=0.0):
    """Drums + stereo + EQ in 20 s chunks (bounded memory), 50 ms crossfades."""
    librosa = _lr()
    high_db = drum_db / 3.0
    eq_bins = None
    if eq_db is not None and np.any(np.abs(eq_db) > 0.05):
        f = librosa.fft_frequencies(sr=sr, n_fft=N_FFT)
        lf = np.log2(np.clip(f, REF_CENTRES[0], REF_CENTRES[-1]))
        eq_bins = 10 ** (np.interp(lf, np.log2(REF_CENTRES), eq_db) / 20)
    n = len(x)
    chunk, pad, xf = int(CHUNK_S * sr), int(PAD_S * sr), int(0.05 * sr)
    out = np.zeros_like(x, dtype=np.float32)
    wsum = np.zeros(n, np.float32)
    starts = list(range(0, n, chunk))
    for k, s in enumerate(starts):
        a, b = max(0, s - pad), min(n, s + chunk + pad)
        y = _process_chunk(x[a:b].astype(np.float32), sr, drum_db, high_db, pan_amount, eq_bins, width, spread)
        c0, c1 = max(0, s - xf), min(n, s + chunk + xf)
        w = np.ones(c1 - c0, np.float32)
        if c0 > 0:
            w[:2 * xf] = np.linspace(0, 1, 2 * xf)
        if c1 < n:
            w[-2 * xf:] = np.linspace(1, 0, 2 * xf)
        out[c0:c1] += y[c0 - a:c1 - a] * w[:, None]
        wsum[c0:c1] += w
        if progress:
            progress((k + 1) / len(starts))
    return out / np.maximum(wsum, 1e-6)[:, None]


# ------------------------------------------------------------------ dynamics
def true_peak_db(x: np.ndarray) -> float:
    from scipy.signal import resample_poly
    return float(20 * np.log10(np.abs(resample_poly(x, 4, 1, axis=0)).max() + 1e-12))


def compress(x, sr, ratio=2.0, target_gr_db=2.5, attack=0.03, release=0.25):
    """Gentle broadband glue: threshold set so loud passages get ~target_gr_db. The detector is
    high-passed at 150 Hz, so bass doesn't pump the mix or get squashed back after an EQ boost."""
    from scipy.ndimage import uniform_filter1d
    from scipy.signal import butter, lfilter, sosfilt
    det = sosfilt(butter(2, 150, "highpass", fs=sr, output="sos"), x, axis=0)
    p = uniform_filter1d((det ** 2).mean(axis=1), max(1, int(0.03 * sr)))
    lvl = 10 * np.log10(p + 1e-12)
    loud = np.percentile(lvl, 90)
    thr = loud - target_gr_db * ratio / (ratio - 1)
    gr = np.minimum(0.0, (thr - lvl) * (1 - 1 / ratio))
    a = np.exp(-1 / (release * sr))
    sm = lfilter([1 - a], [1, -a], gr)              # smooth (release-ish both ways, gentle)
    sm = np.minimum(sm, lfilter([1 - np.exp(-1 / (attack * sr))], [1, -np.exp(-1 / (attack * sr))], gr))
    return x * (10 ** (sm / 20))[:, None]


def limit(x, sr, ceiling_db=-1.0, release=0.08, lookahead=0.005, block=32):
    """Look-ahead limiter on a 4x-oversampled peak estimate; recursion per 32-sample block."""
    from scipy.ndimage import minimum_filter1d
    from scipy.signal import resample_poly
    ceil = 10 ** (ceiling_db / 20)
    up = np.abs(resample_poly(x, 4, 1, axis=0)).max(axis=1)
    pk = up[:len(x) * 4].reshape(len(x), 4).max(axis=1) if len(up) >= len(x) * 4 else np.abs(x).max(axis=1)
    need = np.minimum(1.0, ceil / (pk + 1e-12))
    la = max(1, int(lookahead * sr))
    g = minimum_filter1d(need, 2 * la + 1)
    nb = int(np.ceil(len(g) / block))
    gb = np.pad(g, (0, nb * block - len(g)), constant_values=1.0).reshape(nb, block).min(axis=1)
    a = np.exp(-block / (release * sr))
    out = np.empty(nb)
    cur = 1.0
    for i, v in enumerate(gb):
        cur = v if v < cur else a * cur + (1 - a) * v
        out[i] = cur
    gs = np.repeat(out, block)[:len(g)]
    gs = np.minimum(gs, g)                            # never above the needed gain
    return x * gs[:, None], float(-20 * np.log10(gs.min() + 1e-12)), float(-20 * np.log10(np.mean(gs) + 1e-12))


def soft_clip(x, ceiling_lin):
    """Soft clipper: untouched below 0.7 x ceiling, smoothly bent toward 1.25 x ceiling above
    (the limiter then catches what is left). Applied once, before limiting."""
    k0, top = 0.7 * ceiling_lin, 1.25 * ceiling_lin
    ax = np.abs(x)
    over = ax > k0
    y = x.copy()
    y[over] = np.sign(x[over]) * (k0 + (top - k0) * np.tanh((ax[over] - k0) / (top - k0)))
    return y


def loudness(x, sr) -> float:
    import pyloudnorm as pyln
    return float(pyln.Meter(sr).integrated_loudness(x))


def finish(x, sr, lufs, ceiling_db, glue_db=None, attack=0.03):
    """Glue compression + soft clip (loud targets only), then gain + true-peak limiter,
    iterated to hit `lufs`. Returns (audio, max limiter gain reduction dB, 0)."""
    y = x.astype(np.float64)
    ceil = 10 ** ((ceiling_db - 0.2) / 20)
    cur = loudness(y, sr)
    loud = lufs > -12.5
    need = min(4.0, (lufs - cur) / 2.5) if lufs - cur > 3 else 0.0
    gr_db = need if glue_db is None else max(glue_db, need if glue_db > 0 else need * 0.5)
    if gr_db > 0.3:
        y = compress(y, sr, target_gr_db=min(6.0, gr_db), attack=attack)
    if loud:
        y = y * 10 ** ((lufs - loudness(y, sr)) / 20)
        y = soft_clip(y, ceil)
    y, max_gr, _ = limit(y, sr, ceiling_db - 0.2)       # measure only limited audio below
    for _ in range(16):
        cur = loudness(y, sr)
        if abs(cur - lufs) < 0.15:
            break
        y = y * 10 ** ((lufs - cur) / 20 * (1.6 if cur < lufs else 1.0))   # the limiter eats part of a boost
        y, gr, _ = limit(y, sr, ceiling_db - 0.2)
        max_gr = max(max_gr, gr)
    y, gr, _ = limit(y, sr, ceiling_db - 0.2)
    return y.astype(np.float32), max(max_gr, gr), 0.0


def phone_sim(x, sr):
    from scipy.signal import butter, sosfilt
    m = sosfilt(butter(4, [300, 9000], btype="band", fs=sr, output="sos"), x.mean(axis=1))
    return np.stack([m, m], axis=1).astype(np.float32)


# ------------------------------------------------------------------ top level
@dataclass
class MasterResult:
    outputs: dict = field(default_factory=dict)          # preset key -> path
    before_lufs: float = 0.0
    before_tp: float = 0.0
    after: dict = field(default_factory=dict)            # key -> (lufs, true peak, PLR = peak - loudness)
    drum_db: float = 0.0
    drum_ratio_before: float = 0.0
    drum_auto: bool = True
    pan_amount: float = 0.0
    eq_db: list = field(default_factory=list)
    style: str = "balanced"
    strength: float = 1.0
    reference: str = ""
    reference_lufs: float | None = None
    advice: str = ""
    warnings: list = field(default_factory=list)
    preview_before: str = ""
    preview_after: str = ""
    phone_before: str = ""
    phone_after: str = ""


def master_audio(path, out_dir, presets=("stream",), custom_lufs=None, drum="auto", pan_amount=0.6,
                 eq_strength=0.5, progress=None, style="balanced", strength=1.0, user_eq=(0.0, 0.0, 0.0),
                 reference=None, match_ref_loudness=True, partial=None) -> MasterResult:
    """style: a STYLES key; strength 0-2 scales the style and the auto EQ; user_eq = (low, mid,
    high) dB; reference: a song whose tone (and, by default, loudness) to match instead of the
    built-in commercial average.

    partial(stage, data), if given, gets each result as soon as it exists: "style" (style, strength,
    advice) once the style is chosen, "outputs" (paths, after, before_lufs) once the mastered WAVs
    are written, before the comparison previews are made."""
    import soundfile as sf
    from pathlib import Path
    from .audio_tools import load_audio, to_stereo

    say = progress or (lambda f, m: None)
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    say(0.02, _tr("读取音频…"))
    audio, sr = load_audio(str(path))
    x = to_stereo(audio)
    if len(x) < sr:
        raise MasterError(_tr("音频太短"))
    mono = x.mean(axis=1)

    advice = None
    if style == "auto":
        from .genre import advise
        say(0.05, _tr("AI 分析曲风和歌曲特点…"))
        advice = advise(x, sr)
        style, strength = advice.style, advice.strength * strength
    style = OLD_STYLE_NAMES.get(style, style)
    st = STYLES.get(style, STYLES["balanced"])
    k = float(np.clip(strength, 0.0, 2.0))
    res = MasterResult(before_lufs=loudness(x, sr), before_tp=true_peak_db(x), pan_amount=pan_amount,
                       style=style if style in STYLES else "balanced", strength=k)
    if advice is not None:
        res.advice = advice.line()
    tell = partial or (lambda stage, data: None)
    tell("style", {"style": res.style, "strength": k, "advice": res.advice})
    say(0.08, _tr("分析鼓的音量…"))
    res.drum_ratio_before = drum_ratio(mono, sr)
    if drum == "auto":
        res.drum_db = auto_drum_db(res.drum_ratio_before)
    else:
        res.drum_db, res.drum_auto = float(drum), False
    say(0.15, _tr("分析频谱…"))
    spec = third_octave_spectrum(mono, sr)
    if reference:
        say(0.17, _tr("分析参考曲…"))
        ra, rsr = load_audio(str(reference))
        rx = to_stereo(ra)
        eq = ref_eq_curve(spec, third_octave_spectrum(rx.mean(axis=1), rsr), strength=0.7 * max(k, 0.3))
        res.reference = str(reference)
        res.reference_lufs = round(loudness(rx, rsr), 1)
    else:
        eq = eq_curve(spec, eq_strength * st.get("auto_eq", 1.0) * min(k, 1.0)) if eq_strength > 0 \
            else np.zeros(len(REF_CENTRES))
        eq = eq + k * band_curve(st["eq"])
    eq = eq + user_eq_curve(*user_eq)
    res.eq_db = [round(float(v), 2) for v in eq]

    say(0.2, _tr("调整鼓、声像和 EQ…"))
    y = process_tone(x, sr, res.drum_db, pan_amount, eq,
                     progress=lambda f: say(0.2 + 0.5 * f, _tr("调整鼓、声像和 EQ…")))
    say(0.7, _tr("效果器链：{0}…", st['label']))
    y = FX.chain(y, sr, st["fx"], k)
    glue = st["glue"] * k

    targets = [p for p in PRESETS if p[0] in presets]
    if res.reference_lufs is not None and match_ref_loudness:
        rl = float(np.clip(res.reference_lufs, -18.0, -8.0))
        targets.append(("ref", _tr("和参考曲一样响（{0:g} LUFS）", rl), rl, -1.0 if rl <= -13 else -1.5))
    if custom_lufs is not None:
        targets.append(("custom", _tr("自定义 {0:g} LUFS", custom_lufs), float(custom_lufs), -1.0 if custom_lufs <= -14 else -2.0))
    if not targets:
        targets = [PRESETS[0]]
    stem = Path(path).stem
    finished = {}
    for i, (key, label, lufs, ceil) in enumerate(targets):
        say(0.72 + 0.18 * i / len(targets), _tr("做响度：{0}…", label))
        z, gr, frac = finish(y, sr, lufs, ceil, glue_db=glue, attack=st["attack"])
        name = {"stream": _tr("流媒体-14LUFS"), "apple": "AppleMusic-16LUFS", "loud": _tr("短视频外放-10LUFS"),
                "ref": _tr("参考曲响度{0:g}LUFS", lufs)}.get(key, _tr("自定义{0:g}LUFS", lufs))
        if res.style != "balanced":
            name = f"{st['label']}_{name}"
        p = out / _tr("{0}_母带_{1}.wav", stem, name)
        sf.write(str(p), z, sr, subtype="PCM_24")
        res.outputs[key] = str(p)
        L, tp = loudness(z, sr), true_peak_db(z)
        res.after[key] = (round(L, 1), round(tp, 1), round(tp - L, 1))
        finished[key] = (z, lufs)
    tell("outputs", {"paths": list(res.outputs.values()), "after": dict(res.after), "before_lufs": res.before_lufs})

    say(0.92, _tr("生成对比试听…"))
    key0 = targets[0][0]
    z, lufs0 = finished[key0]
    # loudness-matched: the original at the same LUFS (only gain + limiter), so the A/B is fair
    orig, _, _ = finish(x, sr, lufs0, -1.0) if lufs0 <= -13 else finish(x, sr, lufs0, targets[0][3])
    try:
        from .genre import check
        res.warnings = check(orig, z, sr)
    except Exception:
        pass
    for attr, sig in (("preview_before", orig), ("preview_after", z),
                      ("phone_before", phone_sim(orig, sr)), ("phone_after", phone_sim(z, sr))):
        p = out / {"preview_before": _tr("试听_原曲_响度对齐.mp3"), "preview_after": _tr("试听_母带后.mp3"),
                   "phone_before": _tr("试听_手机外放_原曲.mp3"), "phone_after": _tr("试听_手机外放_母带后.mp3")}[attr]
        sf.write(str(p), np.clip(sig, -1, 1), sr, format="MP3")
        setattr(res, attr, str(p))
    say(1.0, _tr("完成"))
    return res


# ------------------------------------------------------------------ quick style comparison
def loudest_window(mono, sr, seconds=30.0):
    """Start (s) of the loudest `seconds`-long stretch (usually the chorus)."""
    n = int(seconds * sr)
    if len(mono) <= n:
        return 0.0
    hop = int(sr)
    e = np.array([(mono[i:i + hop] ** 2).mean() for i in range(0, len(mono) - hop, hop)])
    k = int(seconds)
    win = np.convolve(e, np.ones(k), mode="valid")
    return float(np.argmax(win))


def style_previews(path, out_dir, strength=1.0, user_eq=(0.0, 0.0, 0.0), reference=None, drum="auto",
                   pan_amount=0.6, eq_strength=0.5, seconds=30.0, lufs=-14.0, progress=None):
    """Render the loudest `seconds` of the song in every style (plus the untouched original and,
    if given, the reference match), all at the same loudness, for instant A/B switching.
    Analysis (drums, spectrum) uses the whole song, so each excerpt sounds as the full export would.
    Returns ([(label, mp3 path, warnings)], start seconds, genre.Advice or None)."""
    import soundfile as sf
    from pathlib import Path
    from .audio_tools import load_audio, to_stereo

    say = progress or (lambda f, m: None)
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    say(0.02, _tr("读取音频…"))
    audio, sr = load_audio(str(path))
    x = to_stereo(audio)
    mono = x.mean(axis=1)
    k = float(np.clip(strength, 0.0, 2.0))
    say(0.08, _tr("分析鼓和频谱…"))
    d_db = auto_drum_db(drum_ratio(mono, sr)) if drum == "auto" else float(drum)
    spec = third_octave_spectrum(mono, sr)
    auto_eq = eq_curve(spec, eq_strength * min(k, 1.0)) if eq_strength > 0 else np.zeros(len(REF_CENTRES))
    ueq = user_eq_curve(*user_eq)

    t0 = loudest_window(mono, sr, seconds)
    a, b = int(t0 * sr), int(min(len(x), (t0 + seconds) * sr))
    pad = int(2 * sr)
    pa, pb = max(0, a - pad), min(len(x), b + pad)
    seg = x[pa:pb]
    fade = int(0.5 * sr)

    def cut(z):
        z = z[a - pa:a - pa + (b - a)].copy()
        ramp = np.linspace(0, 1, fade)[:, None]
        z[:fade] *= ramp
        z[-fade:] *= ramp[::-1]
        return z

    advice = None
    try:
        from .genre import advise
        say(0.1, _tr("AI 分析曲风…"))
        advice = advise(x, sr)
    except Exception:
        pass
    jobs = [(_tr("原曲"), None)] + [(st["label"], key) for key, st in STYLES.items()]
    ref_eq = None
    if reference:
        ra, rsr = load_audio(str(reference))
        rx = to_stereo(ra)
        ref_eq = ref_eq_curve(spec, third_octave_spectrum(rx.mean(axis=1), rsr), strength=0.7 * max(k, 0.3))
        jobs.append((_tr("参考曲匹配"), "ref"))
    say(0.25, _tr("压鼓、收拢声像…"))
    y0 = process_tone(seg, sr, d_db, pan_amount, None)          # style-independent part, once

    def render(item):
        i, (label, key) = item
        if key is None:
            z, _, _ = finish(seg, sr, lufs, -1.0)
        else:
            st = STYLES["balanced"] if key == "ref" else STYLES[key]
            eq = (ref_eq if key == "ref" else auto_eq * st.get("auto_eq", 1.0) + k * band_curve(st["eq"])) + ueq
            y = process_tone(y0, sr, 0.0, 0.0, eq)                                  # EQ only
            y = FX.chain(y, sr, st["fx"], k)
            z, _, _ = finish(y, sr, lufs, -1.0, glue_db=st["glue"] * k, attack=st["attack"])
        p = out / _tr("风格试听_{0}_{1}.mp3", i, label)
        zc = np.clip(cut(z), -1, 1)
        sf.write(str(p), zc, sr, format="MP3")
        return label, str(p), zc

    from concurrent.futures import ThreadPoolExecutor
    res, done = [None] * len(jobs), 0
    with ThreadPoolExecutor(max_workers=4) as ex:
        futs = {ex.submit(render, it): it[0] for it in enumerate(jobs)}
        from concurrent.futures import as_completed
        for f in as_completed(futs):
            res[futs[f]] = f.result()
            done += 1
            say(0.35 + 0.63 * done / len(jobs), _tr("渲染试听 {0}/{1}…", done, len(jobs)))
    from .genre import check
    ref = res[0][2]
    items = [(label, p, [] if j == 0 else check(ref, zc, sr)) for j, (label, p, zc) in enumerate(res)]
    say(1.0, _tr("完成"))
    return items, t0, advice
