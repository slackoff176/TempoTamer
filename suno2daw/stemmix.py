"""Stem balancing: re-level Suno's stem audio files like a mix engineer would.

Each stem's loudness is measured (gated LUFS, so a guitar that plays only in the chorus is judged
by how loud it is when it plays), then set to a target relative to the lead vocal from common
mixing practice: vocal on top, drums close behind, bass underneath, other instruments further
back - the more of them, the further back each goes. Only clear outliers are moved (Suno's own
balance is kept within 2.5 dB of the target), and boosts are capped harder than cuts, because
turning up a separated stem also turns up its artefacts. Optional clean-up: high-pass filters on
stems that carry no useful low end, and a small dip in the vocal's presence range on melodic
instruments so the vocal sits in front.
"""
from __future__ import annotations

from .i18n import tr as _tr

from dataclasses import dataclass, field
import os
from pathlib import Path

import numpy as np

# loudness target relative to the lead vocal (LU), and high-pass frequency for the clean-up
TARGETS = {
    "vocal":    dict(label=_tr("主唱"), offset=0.0, hp=80),
    "backing":  dict(label=_tr("和声"), offset=-7.0, hp=120),
    "drums":    dict(label=_tr("鼓"), offset=-1.5, hp=0),
    "perc":     dict(label=_tr("打击乐"), offset=-9.0, hp=150),
    "bass":     dict(label=_tr("贝斯"), offset=-4.0, hp=0),
    "guitar":   dict(label=_tr("吉他"), offset=-6.0, hp=90),
    "keys":     dict(label=_tr("键盘"), offset=-6.0, hp=0),
    "synth":    dict(label=_tr("合成器"), offset=-6.0, hp=0),
    "strings":  dict(label=_tr("弦乐"), offset=-7.0, hp=60),
    "brass":    dict(label=_tr("铜管"), offset=-6.0, hp=80),
    "woodwind": dict(label=_tr("木管"), offset=-8.0, hp=120),
    "fx":       dict(label=_tr("音效"), offset=-12.0, hp=100),
    "other":    dict(label=_tr("其他"), offset=-7.0, hp=0),
}
MELODIC = {"guitar", "keys", "synth", "strings", "brass", "woodwind", "other"}
VOCAL_TARGET = 0.0               # lead vocal about as loud as everything else together (rule of thumb)
MAX_BOOST, MAX_CUT = 4.0, 9.0   # boosting a quiet stem also boosts its separation artefacts, so go easy
TOLERANCE = 2.5                 # within this of the target, Suno's own balance is kept


@dataclass
class StemInfo:
    path: str
    kind: str
    label: str
    lufs_before: float
    gain_db: float = 0.0
    lufs_after: float = 0.0
    silent: bool = False


@dataclass
class StemMixResult:
    stems: list = field(default_factory=list)
    mix_path: str = ""
    stem_paths: list = field(default_factory=list)
    preview_before: str = ""
    preview_after: str = ""
    vocal_ratio_before: float | None = None     # vocal loudness minus everything else (LU)
    vocal_ratio_after: float | None = None
    clarity_db: list = field(default_factory=list)      # bus EQ applied to the accompaniment
    notes: list = field(default_factory=list)


def _peaking(x, sr, f0, gain_db, q=1.0):
    """RBJ peaking EQ biquad."""
    from scipy.signal import lfilter
    A = 10 ** (gain_db / 40)
    w = 2 * np.pi * f0 / sr
    alpha = np.sin(w) / (2 * q)
    b = np.array([1 + alpha * A, -2 * np.cos(w), 1 - alpha * A])
    a = np.array([1 + alpha / A, -2 * np.cos(w), 1 - alpha / A])
    return lfilter(b / a[0], a / a[0], x, axis=0)


def _highpass(x, sr, fc):
    from scipy.signal import butter, sosfilt
    return sosfilt(butter(2, fc, "highpass", fs=sr, output="sos"), x, axis=0)


def _lufs(x, sr) -> float:
    import pyloudnorm as pyln
    try:
        v = pyln.Meter(sr).integrated_loudness(x)
    except Exception:
        return -np.inf
    return float(v) if np.isfinite(v) else -np.inf


def plan_gains(kinds_lufs: list, strength: float = 1.0, vocal_shift: float = 0.0) -> list:
    """Gain (dB) per stem from [(kind, lufs)]. vocal_shift > 0 pushes the vocal further forward."""
    n_mel = sum(1 for k, L in kinds_lufs if k in MELODIC and np.isfinite(L))
    crowd = -5 * np.log10(n_mel) if n_mel > 1 else 0.0          # 2 -> -1.5 dB, 4 -> -3 dB
    targets = []
    for k, _ in kinds_lufs:
        t = TARGETS.get(k, TARGETS["other"])["offset"]
        if k in MELODIC:
            t += crowd
        if k == "vocal":
            t += vocal_shift
        targets.append(t)
    live = [(L, t) for (k, L), t in zip(kinds_lufs, targets) if np.isfinite(L)]
    if not live:
        return [0.0] * len(kinds_lufs)
    # anchor: the median stem stays put, so the overall level hardly moves
    c = float(np.median([L - t for L, t in live]))
    gains = []
    for (_, L), t in zip(kinds_lufs, targets):
        if not np.isfinite(L):
            gains.append(0.0)
            continue
        d = c + t - L                                    # how far this stem is from its target
        g = np.sign(d) * max(0.0, abs(d) - TOLERANCE)    # only fix clear outliers
        gains.append(float(np.clip(g * strength, -MAX_CUT, MAX_BOOST)))
    return gains


def _vocal_ratio(stems, sr):
    voc = [y for k, y in stems if k == "vocal"]
    rest = [y for k, y in stems if k != "vocal"]
    if not voc or not rest:
        return None
    return round(_lufs(sum(voc), sr) - _lufs(sum(rest), sr), 1)


def clarity_curve(acc_spec, has_vocal: bool, strength: float = 1.0, max_cut: float = 7.0) -> np.ndarray:
    """Bus EQ (dB per third octave) for the accompaniment, from how far its spectrum is from the
    commercial average: excess low end and low mids are cut (the "muddy" part); a missing top end gets
    a little air. The 1-5 kHz vocal range is never boosted when there is a vocal."""
    from .master import REF_CENTRES, REF_SPREAD, REF_TARGET
    d = np.nan_to_num(acc_spec - REF_TARGET)
    excess = np.sign(d) * np.maximum(0.0, np.abs(d) - REF_SPREAD)
    c = -excess * 0.9 * strength
    f = REF_CENTRES
    c[(f < 1000) & (c > 0)] = 0.0                       # below 1 kHz: only cut
    if has_vocal:
        c[(f >= 1000) & (f <= 5000) & (c > 0)] = 0.0    # leave the vocal's range to the vocal
    c[(f >= 1000) & (f <= 5000)] = np.clip(c[(f >= 1000) & (f <= 5000)], -2.0, 3.0)
    c[f > 5000] = np.clip(c[f > 5000], -3.0, 3.0)
    c[f < 40] = np.minimum(c[f < 40], 0.0)
    c = np.clip(c, -max_cut, 3.0)
    return np.convolve(np.r_[c[0], c, c[-1]], [0.25, 0.5, 0.25], mode="valid")


def _load_stems(paths):
    """All stems as stereo float32 at the first file's rate, padded to the same length."""
    from .audio_tools import load_audio, to_stereo
    audio, sr0 = [], None
    for p in paths:
        a, sr = load_audio(str(p))
        x = to_stereo(a)
        if sr0 is None:
            sr0 = sr
        elif sr != sr0:
            import librosa
            x = librosa.resample(x.T, orig_sr=sr, target_sr=sr0).T.astype(np.float32)
        audio.append(x)
    n = max(len(x) for x in audio)
    return [np.pad(x, ((0, n - len(x)), (0, 0))) for x in audio], sr0


def _kinds(paths):
    from .core import guess_instrument
    kinds = []
    for p in paths:
        k = guess_instrument(str(p)) or "other"
        kinds.append(k if k in TARGETS else "other")
    return kinds


def _fit_vocal_to_band(audio, sr, kinds, gains, strength, vocal_shift):
    """Per-stem targets don't guarantee the vocal sits right against the whole band, so check vocal
    vs everything else and move the band (cutting is cleaner than boosting the vocal)."""
    if "vocal" not in kinds or len(kinds) < 2:
        return gains

    def ratio(gs):
        v = [audio[i] * 10 ** (gs[i] / 20) for i, k in enumerate(kinds) if k == "vocal"]
        r = [audio[i] * 10 ** (gs[i] / 20) for i, k in enumerate(kinds) if k != "vocal"]
        return _lufs(sum(v), sr) - _lufs(sum(r), sr)

    r0 = ratio(gains)
    if not np.isfinite(r0):
        return gains
    miss = (VOCAL_TARGET + vocal_shift) - r0
    if abs(miss) <= 1.5:
        return gains
    move = float(np.clip(np.sign(miss) * (abs(miss) - 1.0) * strength, -6.0, 6.0))
    return [g if k == "vocal" else float(np.clip(g - move, -MAX_CUT - 3, MAX_BOOST))
            for g, k in zip(gains, kinds)]


def _apply_gains(paths, kinds, audio, lufs, gains, sr, cleanup, vocal_pocket, res, say):
    processed = []
    has_vocal = "vocal" in kinds
    for i, (p, k, x, loud, g) in enumerate(zip(paths, kinds, audio, lufs, gains)):
        y = x
        if cleanup and TARGETS[k]["hp"] and np.isfinite(loud):
            y = _highpass(y, sr, TARGETS[k]["hp"])
        if vocal_pocket and has_vocal and k in MELODIC and np.isfinite(loud):
            y = _peaking(y, sr, 2800, -2.5, q=0.9)                 # make room for the vocal
        y = (y * 10 ** (g / 20)).astype(np.float32)
        processed.append(y)
        info = StemInfo(path=str(p), kind=k, label=TARGETS[k]["label"], lufs_before=round(loud, 1),
                        gain_db=round(g, 1), silent=not np.isfinite(loud))
        info.lufs_after = round(_lufs(y, sr), 1) if np.isfinite(loud) else loud
        res.stems.append(info)
        say(0.3 + 0.3 * (i + 1) / len(paths), _tr("配平：{0}…", info.label))
    return processed


def _declutter(processed, kinds, lufs, sr, strength, res):
    """Cut the piled-up lows / low-mids of the band, open the centre for the vocal, clearer drums."""
    from . import fx as FX
    from .master import REF_CENTRES, process_tone, third_octave_spectrum
    has_vocal = "vocal" in kinds
    acc_idx = [i for i, k in enumerate(kinds) if k != "vocal" and np.isfinite(lufs[i])]
    if not acc_idx:
        return
    # judge muddiness on the whole mix (the vocal's chest range adds to the low mids too)
    whole = np.sum([processed[i] for i, loud in enumerate(lufs) if np.isfinite(loud)], axis=0)
    curve = clarity_curve(third_octave_spectrum(whole.mean(axis=1), sr), has_vocal, strength)
    res.clarity_db = [round(float(v), 1) for v in curve]
    for i in acc_idx:
        y = process_tone(processed[i], sr, 0.0, 0.0, curve)          # EQ only
        if kinds[i] in MELODIC and has_vocal:
            y = FX.imager(y, sr, 1.0, 1.35, 1.45)                    # open the centre for the vocal
        if kinds[i] in ("drums", "perc"):
            y = FX.transient(y, sr, 0.4 * strength)                  # clearer hits
        processed[i] = y.astype(np.float32)
        res.stems[i].lufs_after = round(_lufs(processed[i], sr), 1)
    # the vocal gets only a gentle share of the low-mid cut (boxiness), never the rest
    vcurve = np.where((REF_CENTRES >= 120) & (REF_CENTRES <= 500), np.maximum(curve * 0.5, -3.0), 0.0)
    if vcurve.min() < -0.5:
        for i, k in enumerate(kinds):
            if k == "vocal" and np.isfinite(lufs[i]):
                processed[i] = process_tone(processed[i], sr, 0.0, 0.0, vcurve).astype(np.float32)
                res.stems[i].lufs_after = round(_lufs(processed[i], sr), 1)
    lo = [v for f, v in zip(REF_CENTRES, curve) if abs(v) >= 1.0 and f < 700]
    hi = [v for f, v in zip(REF_CENTRES, curve) if abs(v) >= 1.0 and f > 5000]
    parts = []
    if lo:
        parts.append(_tr("伴奏的低频和低中频最多削了 {0:.1f} dB", -min(lo)))
    if hi and max(hi) > 0:
        parts.append(_tr("高频补了 {0:.1f} dB 空气感", max(hi)))
    if parts:
        res.notes.append(_tr("去浑浊：") + _tr("，").join(parts) + _tr("。"))


def song_title(paths) -> str:
    """The song name shared by all stem files: 'rnb (Edit) (Bass).wav' -> 'rnb'."""
    names = [Path(p).stem.split("(")[0] for p in paths]
    common = os.path.commonprefix(names).strip(" _-") if names else ""
    return common or "song"


def _write_outputs(out, paths, audio, processed, sr, res):
    import soundfile as sf
    mix = np.sum(processed, axis=0)
    orig = np.sum(audio, axis=0)
    # headroom: the mix file sits around -16 LUFS with peaks under -1 dBFS, ready for mastering
    lm = _lufs(mix, sr)
    g_mix = (-16.0 - lm) if np.isfinite(lm) else 0.0
    pk = np.abs(mix).max() * 10 ** (g_mix / 20)
    if pk > 0.89:
        g_mix -= 20 * np.log10(pk / 0.89)
    scale = 10 ** (g_mix / 20)
    for st, y in zip(res.stems, processed):
        q = out / _tr("配平后的分轨") / _tr("{0}_配平.wav", Path(st.path).stem)
        sf.write(str(q), y * scale, sr, subtype="PCM_24")
        res.stem_paths.append(str(q))
    res.mix_path = str(out / _tr("{0}_分轨配平混音.wav", song_title(paths)))
    sf.write(res.mix_path, mix * scale, sr, subtype="PCM_24")
    return orig, mix


def _write_previews(out, orig, mix, sr, res):
    import soundfile as sf
    from .master import finish
    a, _, _ = finish(orig, sr, -14.0, -1.0)
    b, _, _ = finish(mix, sr, -14.0, -1.0)
    res.preview_before = str(out / _tr("试听_Suno原始配比.mp3"))
    res.preview_after = str(out / _tr("试听_配平后.mp3"))
    sf.write(res.preview_before, np.clip(a, -1, 1), sr, format="MP3")
    sf.write(res.preview_after, np.clip(b, -1, 1), sr, format="MP3")


def balance_stems(paths, out_dir, strength=1.0, vocal_shift=0.0, cleanup=True, vocal_pocket=True,
                  clarity=True, progress=None) -> StemMixResult:
    """Rebalance one song's stems: measure, set gains, clean up, declutter, mix, write previews."""
    say = progress or (lambda f, m: None)
    out = Path(out_dir)
    (out / _tr("配平后的分轨")).mkdir(parents=True, exist_ok=True)
    res = StemMixResult()

    say(0.02, _tr("读取分轨…"))
    audio, sr = _load_stems(paths)
    kinds = _kinds(paths)
    if "vocal" not in kinds:
        res.notes.append(_tr("没找到主唱分轨，以鼓为基准配平。"))

    say(0.15, _tr("测量每一轨的响度…"))
    lufs = [_lufs(x, sr) for x in audio]
    gains = plan_gains(list(zip(kinds, lufs)), strength, vocal_shift)
    gains = _fit_vocal_to_band(audio, sr, kinds, gains, strength, vocal_shift)

    say(0.3, _tr("配平和清理…"))
    processed = _apply_gains(paths, kinds, audio, lufs, gains, sr, cleanup, vocal_pocket, res, say)
    if clarity:
        say(0.6, _tr("去浑浊…"))
        _declutter(processed, kinds, lufs, sr, strength, res)
    res.vocal_ratio_before = _vocal_ratio(list(zip(kinds, audio)), sr)
    res.vocal_ratio_after = _vocal_ratio(list(zip(kinds, processed)), sr)

    say(0.65, _tr("混合…"))
    orig, mix = _write_outputs(out, paths, audio, processed, sr, res)
    say(0.8, _tr("生成对比试听…"))
    _write_previews(out, orig, mix, sr, res)
    say(1.0, _tr("完成"))
    return res
