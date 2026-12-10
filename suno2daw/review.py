"""Check Suno MIDI against its own stem audio: which notes are extra, which are missing.

* Pitched stems: a pitch-salience map (how strongly each semitone sounds over
  time, from harmonics vs. their neighbours) is built for every stem. A MIDI
  note that is weak in its own stem is "extra"; if it is strong in ANOTHER
  stem it probably leaked from that instrument. Strong new pitches in the
  audio that no MIDI note explains are "possibly missing".
* Drum stems: hits are checked per band (kick low, snare/clap mid, hats high).
"""
from __future__ import annotations

from .i18n import tr as _tr

from dataclasses import dataclass

import mido
import numpy as np
from scipy import signal
from scipy.ndimage import maximum_filter1d

from .audio_tools import HOP, SR, onset_envelope, FPS as ONSET_FPS
from .midi_tools import TempoMap

NFFT = 4096
PITCHES = np.arange(28, 101)            # E1 .. E7
NAMES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]


def pitch_name(p: int) -> str:
    return f"{NAMES[p % 12]}{p // 12 - 1}"


def fmt_time(sec: float) -> str:
    m, s = divmod(max(0.0, sec), 60)
    return f"{int(m)}:{s:05.2f}"


# ---------------------------------------------------------------- data


@dataclass
class MidiNote:
    track: int
    channel: int
    pitch: int
    velocity: int
    start_tick: int
    end_tick: int
    start: float = 0.0   # seconds in AUDIO time (offset applied)
    end: float = 0.0


def read_notes(mid: mido.MidiFile, offset: float) -> list:
    tm = TempoMap.from_midi(mid)
    out = []
    for ti, tr in enumerate(mid.tracks):
        t, op = 0, {}
        for m in tr:
            t += m.time
            if m.type == "note_on" and m.velocity > 0:
                op[(m.channel, m.note)] = (t, m.velocity)
            elif m.type in ("note_on", "note_off") and (m.channel, m.note) in op:
                s, v = op.pop((m.channel, m.note))
                out.append(MidiNote(ti, m.channel, m.note, v, s, t,
                                    tm.tick_to_sec(s) + offset, tm.tick_to_sec(t) + offset))
    return out


# ---------------------------------------------------------------- pitched


class Salience:
    """How strongly each semitone (28..100) sounds in each STFT frame."""

    def __init__(self, y: np.ndarray):
        f, t, Z = signal.stft(y, fs=SR, nperseg=NFFT, noverlap=NFFT - HOP, boundary=None,
                              padded=True)
        mag = np.abs(Z) + 1e-7
        self.times = t
        S = np.zeros((len(PITCHES), mag.shape[1]), dtype=np.float32)
        high = [(1, 1.0), (2, 0.6), (3, 0.4), (4, 0.3)]
        # Low notes: semitones are only a few Hz apart, finer than the STFT can
        # resolve at the fundamental, so lean on the (better resolved) overtones.
        low = [(1, 0.3), (2, 1.0), (3, 0.8), (4, 0.6), (5, 0.4)]
        for i, p in enumerate(PITCHES):
            f0 = 440 * 2 ** ((p - 69) / 12)
            acc, wsum = 0.0, 0.0
            for h, w in (low if f0 < 130 else high):
                fh = f0 * h
                if fh > 8000:
                    break
                lo, hi = np.searchsorted(f, [fh * 2 ** (-0.3 / 12), fh * 2 ** (0.3 / 12)])
                hi = max(hi, lo + 1)
                nlo, nhi = np.searchsorted(f, [fh * 2 ** (-1.5 / 12), fh * 2 ** (1.5 / 12)])
                peak = mag[lo:hi].max(axis=0)
                around = np.median(mag[nlo:max(nhi, nlo + 3)], axis=0)
                acc = acc + w * np.log10(peak / around)
                wsum += w
            S[i] = acc / wsum
        self.S = S
        # loudness gate: ignore near-silent frames
        e = mag.sum(axis=0)
        self.loud = e > np.percentile(e, 20) * 0.5

    def frames(self, t0: float, t1: float):
        a = int(np.searchsorted(self.times, t0))
        b = max(a + 1, int(np.searchsorted(self.times, t1)))
        return a, min(b, self.S.shape[1])

    def note_score(self, pitch: int, start: float, end: float) -> float:
        if pitch < PITCHES[0] or pitch > PITCHES[-1]:
            return 0.0
        # the STFT window is ~0.19 s long; skip the attack smear and look at the body
        a, b = self.frames(start + 0.05, min(end, start + 0.45) + 0.05)
        row = self.S[pitch - PITCHES[0], a:b]
        return float(np.mean(row)) if len(row) else 0.0


EXTRA_T = 0.25      # below this a note is weak in its own stem
GONE_T = 0.0        # below this it is basically absent
LEAK_T = 0.6        # another stem this strong = the note probably belongs there


@dataclass
class Finding:
    instrument: str
    kind: str          # "多余" | "可疑" | "串音" | "可能漏掉"
    time: float
    pitch: int
    detail: str
    score: float
    note: MidiNote | None = None
    belongs_to: str | None = None
    duration: float = 0.25


def calibrate(notes: list, own: Salience) -> tuple:
    """Thresholds for this stem: (extra_t, miss_t).

    Low instruments (bass) measure weaker overall, so a fixed threshold would
    flag too many of their real notes. For such stems the line is set between
    the real notes and the same notes moved a semitone or two (wrong pitches).
    """
    real = np.array([own.note_score(n.pitch, n.start, n.end) for n in notes]) if notes else np.array([1.0])
    med = float(np.median(real))
    if med >= 0.7:
        return EXTRA_T, MISS_T
    wrong = np.array([own.note_score(n.pitch + d, n.start, n.end) for n in notes for d in (1, -1, 2)])
    extra_t = min(EXTRA_T, float(np.percentile(wrong, 75)))
    miss_t = max(0.35, med)
    return extra_t, miss_t


def check_pitched(name: str, notes: list, own: Salience, others: dict,
                  extra_t: float = EXTRA_T) -> list:
    """Flag extra / leaked notes in one pitched stem."""
    out = []
    for n in notes:
        s = own.note_score(n.pitch, n.start, n.end)
        if s >= extra_t:
            continue
        best_other, best_val = None, -9.0
        for oname, osal in others.items():
            v = osal.note_score(n.pitch, n.start, n.end)
            if v > best_val:
                best_other, best_val = oname, v
        if best_other and best_val >= LEAK_T and best_val > s + 0.4:
            out.append(Finding(name, _tr("串音"), n.start, n.pitch,
                               _tr("在{0}音频里很弱（{1:.2f}），在{2}音频里很明显（{3:.2f}）", name, s, best_other, best_val),
                               s, n, best_other, n.end - n.start))
        elif s < GONE_T:
            out.append(Finding(name, _tr("多余"), n.start, n.pitch,
                               _tr("{0}音频里没有这个音（{1:.2f}）", name, s), s, n, None, n.end - n.start))
        else:
            out.append(Finding(name, _tr("可疑"), n.start, n.pitch,
                               _tr("{0}音频里这个音很弱（{1:.2f}）", name, s), s, n, None, n.end - n.start))
    return out


MISS_T = 1.0        # a pitch must sound at least this clearly to be reported missing


def find_missing(name: str, notes: list, own: Salience, others: dict, y: np.ndarray,
                 limit: int = 40, keep_related: bool = False, miss_t: float = MISS_T) -> list:
    """Strong new pitches in the stem audio that no MIDI note explains."""
    env = onset_envelope(y)
    peaks, _ = signal.find_peaks(env, height=0.12, distance=int(0.08 * ONSET_FPS))
    audio_onsets = peaks / ONSET_FPS + 0.0125
    # Soft attacks (keys, pads) often show no clear onset, and a missing chord
    # tone starts together with the chord tones that ARE written: so also check
    # every moment where a MIDI note starts.
    cand = np.sort(np.concatenate([audio_onsets, [n.start for n in notes]]))
    onsets = []
    for t in cand:
        if not onsets or t - onsets[-1] > 0.04:
            onsets.append(float(t))
    found = []
    by_pitch = {}
    for n in notes:
        by_pitch.setdefault(n.pitch, []).append(n)
    # only look inside the range this instrument actually plays (overtones and
    # string noise far above it are not missing notes)
    lo_p = min(n.pitch for n in notes) - 3 if notes else PITCHES[0]
    hi_p = max(n.pitch for n in notes) + 3 if notes else PITCHES[-1]

    def sounding(p, t):
        for n in by_pitch.get(p, ()):
            if n.start - 0.12 <= t <= n.end + 0.12:
                return True
        return False

    for t in onsets:
        a, b = own.frames(t + 0.05, t + 0.35)
        if b <= a or not own.loud[a]:
            continue
        sal = own.S[:, a:b].mean(axis=1)
        # local maxima across pitch, clearly present
        is_peak = (sal >= maximum_filter1d(sal, 3)) & (sal >= miss_t)
        for i in np.flatnonzero(is_peak):
            p = int(PITCHES[i])
            if p < lo_p or p > hi_p:
                continue
            # must keep sounding, not just a click
            if own.S[i, a:min(b + 6, own.S.shape[1])].mean() < miss_t * 0.8:
                continue
            # overtone of a stronger lower pitch (octave, octave+fifth, two octaves)?
            if any(i - k >= 0 and sal[i - k] >= sal[i] * 0.7 for k in (12, 19, 24)):
                continue
            if sounding(p, t):
                continue
            # An octave / fifth above a note that is already playing is most likely
            # its overtone (or a doubling we cannot tell apart): too unreliable to list.
            if not keep_related and any(sounding(p - k, t) for k in (12, 19, 24)) \
                    or not keep_related and sounding(p + 12, t):
                continue
            # bleed from another instrument?
            # Instruments often share chord tones, so only treat it as bleed when the
            # other stem is MUCH stronger (bleed is usually far quieter than the source).
            if any(o.note_score(p, t, t + 0.4) > sal[i] * 1.5 + 0.5 for o in others.values()):
                continue
            found.append(Finding(name, _tr("可能漏掉"), float(t), p,
                                 _tr("{0}音频里有明显的 {1}，MIDI 里没写（{2:.2f}）", name, pitch_name(p), sal[i]),
                                 float(sal[i])))
    # merge repeats of the same pitch within 0.25 s, keep strongest; cap the list
    found.sort(key=lambda f: (f.pitch, f.time))
    merged = []
    for f in found:
        if merged and merged[-1].pitch == f.pitch and f.time - merged[-1].time < 0.25:
            if f.score > merged[-1].score:
                merged[-1] = f
            continue
        merged.append(f)
    merged.sort(key=lambda f: -f.score)
    return sorted(merged[:limit], key=lambda f: f.time)


# ---------------------------------------------------------------- drums

DRUM_BANDS = {  # name: (low Hz, high Hz, GM notes)
    _tr("底鼓"): (30, 150, {35, 36}),
    _tr("军鼓/拍手"): (180, 2500, {37, 38, 39, 40}),
    _tr("通鼓"): (70, 400, {41, 43, 45, 47, 48, 50}),
    _tr("镲/沙锤"): (6000, 11000, {42, 44, 46, 49, 51, 52, 53, 54, 55, 57, 59, 69, 70, 75, 82}),
}


def band_envelopes(y: np.ndarray) -> dict:
    full = onset_envelope(y)
    out = {"_full": full / (np.percentile(full[full > 0], 99) + 1e-9) if np.any(full > 0) else full}
    for band, (lo, hi, _) in DRUM_BANDS.items():
        env = onset_envelope(y, fmin=lo, fmax=hi)
        out[band] = env / (np.percentile(env[env > 0], 99) + 1e-9) if np.any(env > 0) else env
    return out


def _band_of(note: int):
    for band, (_, _, notes) in DRUM_BANDS.items():
        if note in notes:
            return band
    return None


def check_drums(name: str, notes: list, envs: dict, other_envs: dict | None = None,
                win: float = 0.05) -> list:
    out = []
    w = int(win * ONSET_FPS)
    used = {b: [] for b in DRUM_BANDS}
    for n in notes:
        band = _band_of(n.pitch)
        if band is None:
            continue
        i = int(round(n.start * ONSET_FPS))
        env = envs[band]
        seg = env[max(0, i - w): i + w + 1]
        v = float(seg.max()) if len(seg) else 0.0
        used[band].append(n.start)
        if v < 0.08:
            out.append(Finding(name, _tr("多余"), n.start, n.pitch,
                               _tr("{0}：音频里这一下几乎没有声音（{1:.2f}）", band, v), v, n, None, 0.1))
    # missing: a clear hit in the audio where the MIDI has nothing at all.
    # Hits are found per band (hats are quiet next to kicks), then hits at the
    # same moment are merged and judged once, by their strongest band.
    all_times = np.array(sorted(n.start for n in notes))
    events = []   # (time, strength, band, frame)
    for band in (_tr("底鼓"), _tr("军鼓/拍手"), _tr("镲/沙锤")):
        env = envs[band]
        peaks, props = signal.find_peaks(env, height=0.35, distance=int(0.09 * ONSET_FPS))
        for k, h in zip(peaks, props["peak_heights"]):
            if other_envs is not None:   # much louder in the other drum stem = bleed
                o = other_envs[band][max(0, k - w): k + w + 1]
                if len(o) and o.max() > h * 1.2:
                    continue
            events.append((k / ONSET_FPS + 0.0125, float(h), band))
    events.sort()
    merged = []
    for e in events:              # one hit lights several bands: keep its strongest band
        if merged and e[0] - merged[-1][0] <= 0.06:
            if e[1] > merged[-1][1]:
                merged[-1] = e
            continue
        merged.append(e)
    for t, h, band in merged:
        if len(all_times) and np.min(np.abs(all_times - t)) <= 0.07:
            continue
        note = {_tr("底鼓"): 36, _tr("军鼓/拍手"): 38, _tr("镲/沙锤"): 42}[band]
        out.append(Finding(name, _tr("可能漏掉"), float(t), note,
                           _tr("音频里有一下明显的{0}，MIDI 里这时候什么都没写（{1:.2f}）", band, h), float(h)))
    return sorted(out, key=lambda f: f.time)


# ---------------------------------------------------------------- output

REVIEW_EXTRA = "REVIEW - maybe extra"     # 待确认：可能多余（MIDI 轨道名只能用西文字符）
REVIEW_MISSING = "REVIEW - maybe missing"  # 可能漏掉：建议听一下


def build_review_midi(mid: mido.MidiFile, offset: float, findings: list,
                      added_velocity: int = 90) -> mido.MidiFile:
    """Copy of the MIDI where flagged notes move to a "待确认" track and suggested
    missing notes are added on a "可能漏掉" track. Nothing is deleted.

    Works in the file's own timeline (tempo map kept); run regrid() afterwards
    for a fixed-BPM, on-grid version.
    """
    tm = TempoMap.from_midi(mid)
    flagged = {(f.note.track, f.note.channel, f.note.pitch, f.note.start_tick)
               for f in findings if f.note is not None}
    # instrument channel / program to reuse on the review tracks
    channel, program = 0, None
    for tr in mid.tracks:
        for m in tr:
            if m.type == "note_on":
                channel = m.channel
                break
            if m.type == "program_change" and program is None:
                program = m.program
        else:
            continue
        break
    out = mido.MidiFile(type=1, ticks_per_beat=mid.ticks_per_beat)
    moved = []
    for ti, tr in enumerate(mid.tracks):
        events, t, open_ = [], 0, {}
        for m in tr:
            t += m.time
            if m.type == "note_on" and m.velocity > 0:
                key = (ti, m.channel, m.note, t)
                if key in flagged:
                    open_[(m.channel, m.note)] = t
                    continue
            elif m.type in ("note_on", "note_off") and (m.channel, m.note) in open_:
                s0 = open_.pop((m.channel, m.note))
                moved.append((s0, t, m.channel, m.note))
                continue
            events.append((t, m))
        new, last = mido.MidiTrack(), 0
        for tt, m in events:
            new.append(m.copy(time=tt - last))
            last = tt
        out.tracks.append(new)

    def add_track(name, notes):
        tr = mido.MidiTrack()
        tr.append(mido.MetaMessage("track_name", name=name, time=0))
        ev = []
        if program is not None and channel != 9:
            ev.append((0, 0, mido.Message("program_change", channel=channel, program=program)))
        for s0, e0, ch, p in notes:
            ev.append((s0, 2, mido.Message("note_on", channel=ch, note=p, velocity=added_velocity)))
            ev.append((max(e0, s0 + 1), 1, mido.Message("note_off", channel=ch, note=p, velocity=0)))
        ev.sort(key=lambda x: (x[0], x[1]))
        last = 0
        for tt, _, m in ev:
            tr.append(m.copy(time=tt - last))
            last = tt
        out.tracks.append(tr)

    add_track(REVIEW_EXTRA, moved)
    tpb = mid.ticks_per_beat
    missing = []
    for f in findings:
        if f.kind == _tr("可能漏掉"):
            s0 = tm.sec_to_tick(f.time - offset)
            length = tpb // 8 if channel == 9 else tpb // 2
            missing.append((max(0, s0), max(0, s0) + length, 9 if channel == 9 else channel, f.pitch))
    add_track(REVIEW_MISSING, missing)
    return out
