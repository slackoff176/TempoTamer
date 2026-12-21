"""Lock a whole song's audio (straight from Suno, Udio, ...) to one constant BPM.

No MIDI needed. Steps:
1. find every beat, fix missed / extra beats, smooth detection jitter
2. trust only beats close to the song's main tempo; spans with no steady pulse
   (free piano intros, rubato breaks) are kept as played instead of being forced
3. stretch beat by beat with Signalsmith Stretch (pitch unchanged)
4. pad the start so the first steady beat sits on a grid line
5. optional: mix a metronome over the original and the locked version for A/B

Engines (all permissive licenses, pip-installable, no compiler):
  beats   Beat This! (MIT) run through onnxruntime; librosa as fallback
  stretch Signalsmith Stretch (MIT) via python-stretch
Needs the optional extras:  pip install "suno2daw[audio]"
"""
from __future__ import annotations

from .i18n import tr as _tr

from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional

import numpy as np
import soundfile as sf

from .audio_tools import HOP, click_sound, load_audio as _read_audio, to_mono
from .audio_tools import SR as AN_SR
TRUST_TOL = 0.04      # a beat is trusted if its local tempo is within 4 % of the main tempo
MIN_RUN = 4           # ...and it sits in a run of at least this many trusted beats
BURST_TOL = 0.03       # local tempo vs the wider neighbourhood: more than this = likely miscount
MAX_SECTION_DEV = 0.05  # a section more than 5 % away from the main tempo (e.g. a ritardando ending) is kept as played


class LockError(Exception):
    """A problem the user can fix (no rhythm found, missing extra, bad file)."""


def _librosa():
    try:
        import librosa  # noqa: F401
        return librosa
    except ImportError as e:
        raise LockError(_tr("音频锁 BPM 需要额外组件，请运行：pip install \"suno2daw[audio]\"（用「启动界面.bat」的话会自动安装）")) from e


# ---------------------------------------------------------------- analysis
def load_audio(path: str):
    try:
        audio, sr = _read_audio(path)
    except Exception as e:
        raise LockError(_tr("读不了这个音频文件（支持 WAV / FLAC / MP3 / OGG）：{0}", e)) from e
    if len(audio) < sr * 5:
        raise LockError(_tr("音频太短了，至少要 5 秒。"))
    return audio, sr


def to_analysis(audio: np.ndarray, sr: int) -> np.ndarray:
    return to_mono(audio, sr, AN_SR)


def track_beats(y: np.ndarray, start_bpm: Optional[float] = None) -> np.ndarray:
    librosa = _librosa()
    oenv = librosa.onset.onset_strength(y=y, sr=AN_SR, hop_length=HOP, aggregate=np.median)
    tempo = float(np.atleast_1d(librosa.feature.tempo(
        onset_envelope=oenv, sr=AN_SR, hop_length=HOP, start_bpm=start_bpm or 120))[0])
    # loose tightness so the tracker can follow drift
    _, beats = librosa.beat.beat_track(onset_envelope=oenv, sr=AN_SR, hop_length=HOP,
                                       bpm=tempo, tightness=60, trim=True, units="frames")
    w = int(0.035 * AN_SR / HOP)           # refine to the strongest onset within +-35 ms
    ref = [max(0, b - w) + int(np.argmax(oenv[max(0, b - w):b + w + 1])) for b in beats]
    return np.unique(librosa.frames_to_time(np.array(ref, int), sr=AN_SR, hop_length=HOP))


def _snap_to_onsets(beats, down, audio, sr):
    """Network beat times sit a few tens of ms off the actual transients;
    snap each beat to the strongest onset within +-40 ms so hits land on the grid."""
    try:
        librosa = _librosa()
        y = to_analysis(audio, sr)
        oenv = librosa.onset.onset_strength(y=y, sr=AN_SR, hop_length=HOP, aggregate=np.median)
        w = int(0.04 * AN_SR / HOP)
        fr = np.round(beats * AN_SR / HOP).astype(int)
        snapped = []
        for f0, b in zip(fr, beats):
            a, z = max(0, f0 - w), min(len(oenv), f0 + w + 1)
            seg = oenv[a:z]
            if len(seg) and seg.max() > 1.5 * np.median(oenv):
                snapped.append((a + int(np.argmax(seg))) * HOP / AN_SR)
            else:
                snapped.append(b)
        shift = np.median(np.array(snapped) - beats)
        beats = np.array(snapped)
        down = down + shift
    except LockError:
        pass
    keep = beats > 0.02
    return np.unique(beats[keep]), down[down > 0.02]


def have_beatthis() -> bool:
    from . import beat_onnx
    return beat_onnx.available()


def track_beats_beatthis(audio: np.ndarray, sr: int):
    """Beats + downbeats with Beat This! (MIT code and weights, ISMIR 2024), on onnxruntime.

    Works at the musical beat level and knows where bars start, so it does not mix
    up on-beats and off-beats the way a plain onset tracker can on sparse songs.
    """
    from . import beat_onnx
    beats, down = beat_onnx.track(audio, sr)
    beats, down = np.asarray(beats, float), np.asarray(down, float)
    if len(beats) == 0:
        return beats, down
    return _snap_to_onsets(beats, down, audio, sr)


def clean_beats(t: np.ndarray) -> np.ndarray:
    """Fix missed / extra beats, then remove +-10 ms jitter while keeping slow drift."""
    if len(t) < 3:
        return t
    med = np.median(np.diff(t))
    out = [t[0]]
    for x in t[1:]:
        gap = x - out[-1]
        if gap < 0.6 * med:                 # extra beat
            continue
        n = int(round(gap / med))
        prev = out[-1]
        for k in range(1, n):               # missed beat(s)
            out.append(prev + gap * k / n)
        out.append(x)
    t = np.array(out)
    n, half = len(t), 4
    idx = np.arange(n)
    sm = np.empty(n)
    for i in range(n):
        a, z = max(0, i - half), min(n, i + half + 1)
        sm[i] = np.polyval(np.polyfit(idx[a:z], t[a:z], 1), i)
    return sm


def robust_grid(t: np.ndarray, dur: float, force_free=None, trust_count: bool = False):
    """Returns (beats, trusted_fraction, free_sections).

    A beat is trusted when its spacing matches the *local* tempo (rolling median
    of ~16 beats), so a section that is steady but at a different tempo (a slower
    intro, a faster bridge) is still trusted and gets locked. Only spans that are
    irregular beat to beat (free playing, rubato, tracker confusion) are refilled
    with evenly spaced beats between trusted anchors, so they are not stretched.
    Nearby free spans are merged so a sparse intro is not chopped into pieces.
    """
    ibi = np.diff(t)
    glob = np.median(ibi)
    k = 8
    pad_ibi = np.r_[np.full(k, ibi[0]), ibi, np.full(k, ibi[-1])]
    local = np.array([np.median(pad_ibi[i:i + 2 * k + 1]) for i in range(len(ibi))])
    # a short burst that is faster / slower than the surrounding ~48 beats is almost
    # always a miscount (one extra or missing beat), not a real tempo change
    kw = 24
    pad_w = np.r_[np.full(kw, ibi[0]), ibi, np.full(kw, ibi[-1])]
    wide = np.array([np.median(pad_w[i:i + 2 * kw + 1]) for i in range(len(ibi))])
    ok_ibi = ((np.abs(ibi / local - 1) < TRUST_TOL)
              & (np.abs(local / wide - 1) < BURST_TOL)
              & (np.abs(local / glob - 1) < MAX_SECTION_DEV))
    ok = np.r_[ok_ibi[0], ok_ibi[1:] & ok_ibi[:-1], ok_ibi[-1]]

    def runs(mask):
        i = 0
        while i < len(mask):
            j = i
            while j < len(mask) and mask[j] == mask[i]:
                j += 1
            yield i, j, bool(mask[i])
            i = j

    if force_free:
        for a0, b0 in force_free:
            ok[(t >= a0) & (t <= b0)] = False
    for i, j, v in list(runs(ok)):           # drop short trusted runs
        if v and j - i < MIN_RUN:
            ok[i:j] = False
    for i, j, v in list(runs(ok)):           # merge free spans separated by < 5 s of trusted beats
        if v and i > 0 and j < len(ok) and t[min(j, len(t) - 1)] - t[i] < 5.0:
            ok[i:j] = False
    if ok.sum() < 8:
        raise LockError(_tr("没找到稳定的节拍：这首歌可能没有明显的鼓点，或者整首都是自由速度。"))
    free = []
    for i, j, v in runs(ok):
        if not v and j - i >= 6:
            free.append((0.0 if i == 0 else float(t[i - 1]), float(t[min(j, len(t) - 1)])))
    anc_idx = np.where(ok)[0]
    anc = t[ok]
    d = np.diff(anc)
    spb = float(np.median(d[np.abs(d / glob - 1) < 0.25]))
    if anc[0] > 8 * spb and not (free and free[0][0] == 0.0):
        free.insert(0, (0.0, float(anc[0])))
    out = []
    first_spb = float(np.median(np.diff(anc[:9])))
    x = anc[0]
    while x - first_spb > 0.05:
        x -= first_spb
        out.append(x)
    out.sort()
    for idx, (a, b) in enumerate(zip(anc[:-1], anc[1:])):
        # spacing to fill a gap: the local tempo around it, not the song's median
        nb = anc[max(0, idx - 4):idx + 6]
        loc_spb = float(np.median(np.diff(nb))) if len(nb) > 2 else spb
        n_round = max(1, int(round((b - a) / loc_spb)))
        n = n_round
        if trust_count:
            # the neural tracker keeps counting through quiet / loose passages, so its count across a
            # gap keeps the bars right -- unless using it would squash or stretch the gap
            # a lot (a real slow-down / speed-up): then keep the gap's own length
            n_t = max(1, int(anc_idx[idx + 1] - anc_idx[idx]))
            if abs(n_t * spb / (b - a) - 1) < MAX_SECTION_DEV:
                n = n_t
        out.extend(a + (b - a) * q / n for q in range(n))
    out.append(anc[-1])
    last_spb = float(np.median(np.diff(anc[-9:])))
    x = anc[-1]
    while x + last_spb < dur - 0.05:
        x += last_spb
        out.append(x)
    return np.array(out), float(ok.mean()), free


def pick_bpm(t: np.ndarray, forced: Optional[float] = None, lo: float = 70, hi: float = 180) -> float:
    if forced:
        return float(forced)
    b = 60.0 / np.median(np.diff(t))
    while b < lo:
        b *= 2
    while b > hi:
        b /= 2
    return float(round(b))


def match_beat_level(t: np.ndarray, bpm: float, downbeats=None) -> np.ndarray:
    """If the target BPM is double / half of the tracked beat rate, add / drop beats.

    When dropping every other beat, keep the half that the bar starts fall on,
    so half-speed counts on the strong beats, not the off-beats.
    """
    r = bpm / (60.0 / np.median(np.diff(t)))
    if r > 1.5:
        return np.sort(np.concatenate([t, (t[:-1] + t[1:]) / 2]))
    if r < 0.67:
        if downbeats is not None and len(downbeats):
            idx = [int(np.argmin(np.abs(t - d))) for d in downbeats
                   if np.min(np.abs(t - d)) < 0.08]
            if idx:
                odd = sum(i % 2 for i in idx)
                return t[1::2] if odd > len(idx) / 2 else t[::2]
        return t[::2]
    return t


# ---------------------------------------------------------------- stretching
def _stretch_signalsmith(audio, sr, src, dst, context=0.15, xfade=0.03, cheaper=False, max_shift=0.005,
                        beats_per_segment=1):
    """audio (n, ch) float32; src/dst increasing sample positions incl. 0 and the end
    (src[1:-1] are the beats). Returns the stretched audio (round(dst[-1]) x ch)."""
    import python_stretch as ps
    audio = np.ascontiguousarray(audio, dtype=np.float32)
    n, ch = audio.shape
    src = np.asarray(src, float)
    dst = np.asarray(dst, float)
    beats = src[1:-1]
    if len(beats) >= 2:
        mids = (beats[:-1] + beats[1:]) / 2
        if beats_per_segment > 1:
            mids = mids[beats_per_segment - 1::beats_per_segment]
        bounds = np.concatenate([[0.0], mids, [float(n)]])
    else:
        bounds = np.array([0.0, float(n)])
    dbounds = np.interp(bounds, src, dst)
    total = int(round(dst[-1]))
    out = np.zeros((total + 1, ch), np.float32)
    wsum = np.zeros(total + 1, np.float32)
    C = int(context * sr)
    X = int(xfade * sr / 2)
    st = ps.Signalsmith.Stretch()
    st.preset(ch, sr, cheaper)
    for i in range(len(bounds) - 1):
        s0, s1 = bounds[i], bounds[i + 1]
        d0, d1 = dbounds[i], dbounds[i + 1]
        if s1 - s0 < 2 or d1 - d0 < 2:
            continue
        f = (s1 - s0) / (d1 - d0)                  # >1 = faster
        cs, ce = int(max(0, np.floor(s0) - C)), int(min(n, np.ceil(s1) + C))
        st.timeFactor = f
        y = st.process(np.ascontiguousarray(audio[cs:ce].T))[0:ch].T  # (m, ch)
        o0 = (s0 - cs) / f                          # where this segment starts in y
        L = int(round(d1)) - int(round(d0))
        a = int(round(o0)) - X
        b = int(round(o0)) + L + X
        pa, pb = max(0, a), min(len(y), b)
        seg = y[pa:pb]
        w = np.ones(len(seg), np.float32)
        lead = pa - a                               # samples cut at the front
        if i > 0 and X > 0:                         # fade in over 2X around the boundary
            k = np.arange(len(seg)) + lead
            fin = np.clip(k / (2 * X), 0, 1)
            w *= np.sin(fin * np.pi / 2) ** 2
        if i < len(bounds) - 2 and X > 0:           # fade out
            k = (b - a) - (np.arange(len(seg)) + lead)
            fout = np.clip(k / (2 * X), 0, 1)
            w *= np.sin(fout * np.pi / 2) ** 2
        t0 = int(round(d0)) - X + lead
        if i > 0 and X > 0:
            # line the new segment's waveform up with what is already there over the
            # crossfade, within +-max_shift, so the two renderings add instead of cancel
            S = int(max_shift * sr)
            ov = 2 * X
            ref = out[max(0, t0):max(0, t0) + ov, :].mean(axis=1) if t0 >= 0 else None
            if ref is not None and len(ref) == ov and np.any(ref):
                best, best_lag = -np.inf, 0
                cand = seg[:, :].mean(axis=1)
                for lag in range(-S, S + 1, max(1, S // 40)):
                    j0 = -lag                       # seg index aligned with out[t0]
                    if j0 < 0 or j0 + ov > len(cand):
                        continue
                    c = cand[j0:j0 + ov]
                    sc = float(ref @ c) / (np.linalg.norm(ref) * np.linalg.norm(c) + 1e-9)
                    if sc > best:
                        best, best_lag = sc, lag
                # refine around the coarse best
                for lag in range(best_lag - S // 40, best_lag + S // 40 + 1):
                    j0 = -lag
                    if j0 < 0 or j0 + ov > len(cand):
                        continue
                    c = cand[j0:j0 + ov]
                    sc = float(ref @ c) / (np.linalg.norm(ref) * np.linalg.norm(c) + 1e-9)
                    if sc > best:
                        best, best_lag = sc, lag
                if best_lag:
                    j0 = -best_lag                  # drop the first j0 samples of seg (or pad)
                    if j0 > 0:
                        seg, w = seg[j0:], w[j0:]
                    elif j0 < 0:
                        seg = np.vstack([np.zeros((-j0, ch), np.float32), seg])
                        w = np.concatenate([np.zeros(-j0, np.float32), w])
        t1 = t0 + len(seg)
        q0, q1 = max(0, t0), min(total + 1, t1)
        if q1 <= q0:
            continue
        out[q0:q1] += seg[q0 - t0:q1 - t0] * w[q0 - t0:q1 - t0, None]
        wsum[q0:q1] += w[q0 - t0:q1 - t0]
    nz = wsum > 1e-6
    out[nz] /= wsum[nz, None]
    return out[:total]


def have_signalsmith() -> bool:
    try:
        import python_stretch  # noqa: F401  (availability check)
        return True
    except Exception:
        return False


def stretch(audio, sr, src, dst, finer=True):
    """Beat-by-beat time stretch with Signalsmith Stretch (MIT). finer=False is faster."""
    if not have_signalsmith():
        raise LockError(_tr("音频锁 BPM 需要变速组件，请运行：pip install \"suno2daw[audio]\""))
    return _stretch_signalsmith(audio, sr, src, dst, cheaper=not finer)


# ---------------------------------------------------------------- metronome
def click_track(n: int, sr: int, first: float, spb: float, accent_every: int = 4,
                bar_lines: bool = False) -> np.ndarray:
    out = np.zeros(n, np.float32)
    hi, lo = click_sound(sr, True), click_sound(sr, False)
    k, x = 0, first
    while x < n / sr:
        i = int(round(x * sr))
        beat_no = int(round(x / spb)) if bar_lines else k
        c = hi if beat_no % accent_every == 0 else lo
        seg = c[:max(0, n - i)]
        out[i:i + len(seg)] += seg
        k += 1
        x = first + k * spb
    return out


def save_click_mix(audio: np.ndarray, sr: int, first: float, spb: float, path: str,
                   bar_lines: bool = False) -> str:
    rms = float(np.sqrt(np.mean(audio.mean(axis=1) ** 2))) + 1e-9
    c = click_track(len(audio), sr, first, spb, bar_lines=bar_lines)
    mix = audio * 0.8 + c[:, None] * min(0.6, rms * 4)
    mix /= max(1.0, float(np.max(np.abs(mix))) / 0.98)
    sf.write(path, mix, sr, format="MP3" if path.lower().endswith(".mp3") else None)
    return path


# ---------------------------------------------------------------- main entry
@dataclass
class LockResult:
    bpm: float
    output: str
    detected_bpm: float
    before_range: tuple
    trusted: float
    free_sections: list
    first_beat: float
    pad: float
    error_ms_median: float
    error_ms_p95: float
    curve_before: tuple = field(default_factory=lambda: ([], []))
    curve_after: tuple = field(default_factory=lambda: ([], []))
    click_before: Optional[str] = None
    click_after: Optional[str] = None
    engine: str = "librosa"
    bar_aligned: bool = False
    stretch_median_pct: float = 0.0
    stretch_max_pct: float = 0.0
    steady_dev_beats: float = 99.0
    steady_bpm: float = 0.0
    compound_halved: bool = False
    time_map: tuple = ((), ())          # original seconds -> locked-file seconds (incl. padding)
    key: str = ""                       # e.g. "E♭ 大调"; pitch is unchanged by the lock
    key_alt: str = ""                   # close second guess, if any
    key_confidence: float = 0.0
    key_changes: list = field(default_factory=list)   # [(locked-file seconds, key name)]


def _in_spans(times, spans, offset=0.0):
    """Boolean mask: which times fall inside any (start, end) span (times shifted by -offset)."""
    times = np.asarray(times, float)
    mask = np.zeros(len(times), bool)
    for a, b in spans:
        mask |= (times - offset >= a) & (times - offset <= b)
    return mask


def _find_beats(audio, sr, y, dur, tracker):
    """Beats (cleaned, gaps repaired), which are trusted, free-time spans, downbeats, engine name."""
    downbeats = np.array([])
    if tracker == "auto":
        tracker = "beatthis" if have_beatthis() else "librosa"
    if tracker == "beatthis":
        raw, downbeats = track_beats_beatthis(audio, sr)
    else:
        raw = track_beats(y)
    if len(raw) < 8:
        raise LockError(_tr("没找到足够的拍子：这首歌可能没有明显的节奏。"))
    t = clean_beats(raw)
    if tracker == "beatthis":
        # neural trackers: right beat count and bars, but they smooth over free playing.
        # librosa's beat-to-beat irregularity tells which spans are really free.
        try:
            _, _, lfree = robust_grid(clean_beats(track_beats(y)), dur)
        except LockError:
            lfree = [(0.0, dur)]
        t, trusted, free = robust_grid(t, dur, force_free=lfree, trust_count=True)
    else:
        t, trusted, free = robust_grid(t, dur)
    return t, trusted, free, downbeats, tracker


def _per_bar(t, downbeats):
    return np.round(np.diff(downbeats) / np.median(np.diff(t)))


def _choose_tempo(t, downbeats, bpm, half, double, engine):
    """Target BPM; 3/4 and 6/8 songs counted at the real beat. Returns (beats, target, compound)."""
    target = pick_bpm(t, bpm, *((55, 200) if engine == "beatthis" else (70, 180)))
    compound = False
    if not bpm and not double and len(downbeats) > 4:
        # the network sometimes counts eighth notes in triple meter, giving 6 (or 8)
        # beats per bar at double speed. Count the real beat instead (3 per bar).
        per_bar = _per_bar(t, downbeats)
        triple = np.mean((per_bar == 3) | (per_bar == 6))
        six = np.mean(per_bar == 6)
        if target >= 100 and triple >= 0.7 and six >= 0.3:
            t = match_beat_level(t, target / 2, downbeats)
            target = target / 2
            compound = True
    if half and not bpm:
        target = target / 2                 # e.g. 163 -> 81.5: count the song at half speed
    elif double and not bpm:
        # 2x relative to the automatic result; a triple-meter song counted at the real
        # beat (69) simply keeps the eighth-note level the network found (138)
        triple_song = (len(downbeats) > 4 and target >= 100
                       and np.mean(np.isin(_per_bar(t, downbeats), (3, 6))) >= 0.7)
        if not triple_song:
            target = target * 2
    return t, target, compound


def _steadiness(t, free):
    """Was the song recorded to a click? (max deviation from a straight line in beats, its BPM)."""
    ts = t[~_in_spans(t, free)]
    if len(ts) <= 16:
        return 99.0, 60.0 / np.median(np.diff(t))
    kk = np.round((ts - ts[0]) / np.median(np.diff(ts)))
    pf = np.polyfit(kk, ts, 1)
    return float(np.max(np.abs(ts - np.polyval(pf, kk))) / pf[0]), 60.0 / pf[0]


def _lead_in(t, tgt, spb, downbeats, free, sub, compound):
    """Silence to add before the song so beats (and, if possible, bar lines) land on the DAW grid.
    Returns (seconds, bar_aligned)."""
    T0 = float(t[0])
    pad = int(np.ceil(T0 / spb - 1e-6)) * spb - T0
    if not len(downbeats) or sub != 1:
        return pad, False
    # put a downbeat from the steady part on a bar line, so bar 1 beat 1 is right
    trusted_db = [d for d in downbeats if not any(a <= d <= b for a, b in free) and d >= T0 - 1e-3]
    if not trusted_db:
        return pad, False
    if compound:
        bpb = 3
    elif len(downbeats) > 2:
        bpb = int(round(np.median(np.diff(downbeats)) / np.median(np.diff(t))))
    else:
        bpb = 4
    bpb = max(2, bpb)
    # bar phase by majority vote over all steady downbeats (a single early downbeat can sit
    # mid-bar), counted in grid beats from the first beat
    pos = (np.interp(trusted_db, t, tgt) - tgt[0]) / spb
    near = np.abs(pos - np.round(pos)) < 0.25
    if not near.sum():
        return pad, False
    phase = int(np.bincount(np.round(pos[near]).astype(int) % bpb, minlength=bpb).argmax())
    tgt_d0 = float(tgt[0] + phase * spb)
    bar = bpb * spb
    return int(np.ceil(tgt_d0 / bar - 1e-6)) * bar - tgt_d0, True


def _measure_result(z, sr, engine, target, grid0, pad, spb, sub, free):
    """Track the beats of the locked audio again. Returns (error_ms, beats, local_bpm, selected)."""
    if engine == "beatthis":
        t2, _ = track_beats_beatthis(z, sr)
    else:
        t2 = track_beats(to_analysis(z, sr), start_bpm=target)
    t2 = clean_beats(t2[t2 > 0.5]) if len(t2) > 3 else t2
    g = spb / sub                            # check at the finest beat level in the song
    if len(t2) > 3:
        med2 = float(np.median(np.diff(t2)))
        if med2 < g:
            g = g / max(1, round(g / med2))
    err = (t2 - (grid0 + np.round((t2 - grid0) / g) * g)) * 1000
    in_free = _in_spans(t2, free, pad)       # free sections are not on the grid by design
    err = err[~in_free] if (~in_free).sum() > 4 else err
    loc2 = 60.0 / np.diff(t2) if len(t2) > 2 else np.array([target])
    # half-time / double-time passages: the tracker counts every 2nd beat (or 8ths); fold to the grid level
    loc2 = loc2 * 2.0 ** np.round(np.log2(target / np.maximum(loc2, 1e-6)))
    out_free = _in_spans(t2[1:], free, pad)  # preserved on purpose: not compared with the grid
    sel = (loc2 > target * 0.88) & (loc2 < target * 1.12) & ~out_free
    return err, t2, loc2, sel


def _detect_key_safely(y):
    try:
        from .keydetect import detect_key
        return detect_key(y, AN_SR)
    except Exception:  # noqa: BLE001  key is a bonus, never fail the lock over it
        return None


def lock_audio(path: str, out_dir: str, bpm: Optional[float] = None, click: bool = True,
               finer: bool = True, pad_to_grid: bool = True,
               half: bool = False, double: bool = False, tracker: str = "auto",
               progress: Optional[Callable[[float, str], None]] = None,
               partial: Optional[Callable[[str, dict], None]] = None) -> LockResult:
    """Lock a whole song to one constant BPM: find beats → choose tempo → detect key → stretch
    beat by beat (pitch unchanged) → line up with the DAW grid → measure the result.

    partial(stage, data), if given, gets each result as soon as it exists, so the interface can
    show it early: "tempo" (bpm, detected), "key" (key, key_alt), "audio" (path of the locked WAV)."""
    say = progress or (lambda f, m: None)
    tell = partial or (lambda stage, data: None)
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)

    say(0.05, _tr("读取音频…"))
    audio, sr = load_audio(path)
    y = to_analysis(audio, sr)
    dur = len(audio) / sr

    say(0.15, _tr("找拍子…"))
    t, trusted, free, downbeats, engine = _find_beats(audio, sr, y, dur, tracker)
    t, target, compound = _choose_tempo(t, downbeats, bpm, half, double, engine)
    steady_dev, steady_bpm = _steadiness(t, free)
    sub = max(1, round((60.0 / np.median(np.diff(t))) / target))   # tracked beats per target beat
    t = match_beat_level(t, target, downbeats)
    spb = 60.0 / target
    loc = 60.0 / np.diff(t)
    detected = 60.0 / float(np.median(np.diff(t)))
    tell("tempo", {"bpm": target, "detected": detected})

    say(0.3, _tr("分析调性…"))
    key = _detect_key_safely(y)            # needs only the original audio, so it can come before stretching
    if key is not None:
        tell("key", {"key": key.name, "key_alt": key.alt})

    say(0.35, _tr("逐拍变速中（音高不变）…"))
    t = t[t > 0.01]
    T0 = float(t[0])
    tgt = T0 + np.arange(len(t)) * spb
    last_ratio = (tgt[-1] - tgt[-2]) / (t[-1] - t[-2])
    out_dur = tgt[-1] + (dur - t[-1]) * last_ratio
    z = stretch(audio, sr, np.r_[0.0, t, dur] * sr, np.r_[0.0, tgt, out_dur] * sr, finer)
    stretch_dev = np.abs(np.diff(tgt) / np.diff(t) - 1) * 100
    pad, bar_aligned = _lead_in(t, tgt, spb, downbeats, free, sub, compound) if pad_to_grid else (0.0, False)
    if pad_to_grid:
        z = np.vstack([np.zeros((int(round(pad * sr)), z.shape[1]), np.float32), z])
    peak = float(np.max(np.abs(z)))
    if peak > 0.999:
        z = z / peak * 0.999
    tag = f"{target:.2f}".rstrip("0").rstrip(".")
    locked = str(out / _tr("{0}_锁定{1}bpm.wav", Path(path).stem, tag))
    sf.write(locked, z, sr, subtype="PCM_24")
    tell("audio", {"path": locked})

    say(0.75, _tr("检查结果…"))
    grid0 = T0 + pad
    err, t2, loc2, sel = _measure_result(z, sr, engine, target, grid0, pad, spb, sub, free)
    in_free_b = _in_spans(t[1:], free)
    tm_src = np.r_[0.0, t, dur]
    tm_dst = np.r_[0.0, tgt, out_dur] + round(pad * sr) / sr

    res = LockResult(
        bpm=target, output=locked, detected_bpm=detected,
        before_range=(float(loc.min()), float(loc.max())), trusted=trusted,
        free_sections=free, first_beat=grid0, pad=pad,
        error_ms_median=float(np.median(np.abs(err))) if len(err) else 0.0,
        error_ms_p95=float(np.percentile(np.abs(err), 95)) if len(err) else 0.0,
        curve_before=(list(map(float, t[1:][~in_free_b])), list(map(float, loc[~in_free_b]))),
        curve_after=(list(map(float, t2[1:][sel])), list(map(float, loc2[sel]))),
        engine=engine, bar_aligned=bar_aligned,
        stretch_median_pct=float(np.median(stretch_dev)), stretch_max_pct=float(np.max(stretch_dev)),
        steady_dev_beats=steady_dev, steady_bpm=float(steady_bpm),
        compound_halved=compound,
        time_map=(list(np.round(tm_src, 4)), list(np.round(tm_dst, 4))),
    )
    if key is not None:
        res.key, res.key_alt, res.key_confidence = key.name, key.alt, key.confidence
        res.key_changes = [(round(float(np.interp(c, tm_src, tm_dst)), 1), n) for c, n in key.changes]
    if click:
        say(0.9, _tr("生成节拍器对比试听…"))
        res.click_before = save_click_mix(audio, sr, T0, spb, str(out / _tr("试听_原曲_带节拍器.mp3")))
        res.click_after = save_click_mix(z, sr, grid0, spb, str(out / _tr("试听_锁定后_带节拍器.mp3")),
                                         bar_lines=bar_aligned)
    say(1.0, _tr("完成"))
    return res
