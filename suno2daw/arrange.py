"""Turn a song's Suno MIDI stems into one clean, normal-looking arrangement.

Per instrument, automatically:
  * drop notes that are absent from the instrument's own audio (review.py),
  * add missing notes only when confident (drums: clear hits; pitched: clearly
    sounding AND in the song's key),
  * drop short, weak notes outside the key (typical transcription crumbs),
  * put everything on a steady grid at one BPM (quantize.regrid),
  * merge Suno's section-split tracks into one track, set a proper instrument,
    even out velocities, make the bass a connected single line, cap guitar
    polyphony at six strings.
All instruments are written into one multi-track MIDI file.
"""
from __future__ import annotations

from .i18n import tr as _tr

from dataclasses import dataclass, field

import bisect

import mido
import numpy as np

from .audio_tools import load_mono
from .quantize import regrid
from .review import (REVIEW_EXTRA, REVIEW_MISSING, Finding, Salience, band_envelopes,
                     build_review_midi, calibrate, check_drums, check_pitched, find_missing,
                     read_notes)

MAJOR = [6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88]
MINOR = [6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17]
KEY_NAMES = ["C", "C#", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B"]

INSTRUMENTS = {
    "drums":    dict(label=_tr("鼓组"),   track="Drums",           program=0,  channel=9, kind="drums"),
    "perc":     dict(label=_tr("打击乐"), track="Percussion",      program=0,  channel=9, kind="drums"),
    "bass":     dict(label=_tr("贝斯"),   track="Bass",            program=33, channel=1, kind="bass"),
    "guitar":   dict(label=_tr("吉他"),   track="Acoustic Guitar", program=25, channel=2, kind="guitar"),
    "keys":     dict(label=_tr("键盘"),   track="Piano",           program=0,  channel=3, kind="keys"),
    "strings":  dict(label=_tr("弦乐"),   track="Strings",         program=48, channel=4, kind="keys"),
    "brass":    dict(label=_tr("铜管"),   track="Brass",           program=61, channel=5, kind="keys"),
    "woodwind": dict(label=_tr("木管"),   track="Woodwinds",       program=73, channel=6, kind="keys"),
    "synth":    dict(label=_tr("合成器"), track="Synth",           program=81, channel=7, kind="keys"),
    "vocal":    dict(label=_tr("人声旋律"), track="Vocal Melody",  program=53, channel=8, kind="keys"),
    "backing":  dict(label=_tr("和声"),   track="Backing Vocals",  program=52, channel=10, kind="keys"),
    "fx":       dict(label="FX",     track="FX",              program=99, channel=11, kind="keys"),
}


def base_key(key: str) -> str:
    """'guitar#2' -> 'guitar' (a song can have two stems of one instrument)."""
    return key.split("#")[0]


def info_for(key: str) -> dict:
    return INSTRUMENTS[base_key(key)]


def estimate_key(notes: list) -> tuple:
    """Which seven notes the song uses, and which of them feels like home.

    The scale is the diatonic set (any rotation of the major scale) that covers
    the most played time: a fixed major/minor template would miss modal songs,
    e.g. F with Eb and no E. The tonic is the template that fits best among
    the modes of that set. Returns (tonic name, mode name, scale pitch classes).
    """
    hist = np.zeros(12)
    for n in notes:
        hist[n.pitch % 12] += max(0.05, min(2.0, n.end - n.start))
    major_steps = [0, 2, 4, 5, 7, 9, 11]
    best_set, best_cover = None, -1.0
    for root in range(12):
        sset = {(root + s) % 12 for s in major_steps}
        cover = sum(hist[i] for i in sset)
        if cover > best_cover:
            best_set, best_cover = sset, cover
    modes = {0: _tr("大调（Ionian）"), 2: "Dorian", 4: "Phrygian", 5: "Lydian",
             7: "Mixolydian", 9: _tr("小调（Aeolian）"), 11: "Locrian"}
    major_root = next(r for r in range(12) if {(r + s) % 12 for s in major_steps} == best_set)
    best = None
    for tonic in best_set:
        for prof in (MAJOR, MINOR):
            r = np.corrcoef(hist, np.roll(prof, tonic))[0, 1]
            if best is None or r > best[0]:
                best = (r, tonic)
    tonic = best[1]
    mode = modes[(tonic - major_root) % 12]
    return KEY_NAMES[tonic], mode, best_set


@dataclass
class Stem:
    key: str
    midi: str
    audio: str | None
    offset: float          # seconds the audio is later than the MIDI


@dataclass
class StemResult:
    key: str
    midi: mido.MidiFile    # cleaned, fixed BPM, one track
    removed_extra: int = 0
    removed_out_of_key: int = 0
    added_missing: int = 0
    notes_out: int = 0
    notes_in: int = 0
    skipped_checks: bool = False
    notes: list = field(default_factory=list)
    stray_drums: int = 0


def _confident_missing(findings: list, scale: set, kind: str, miss_t: float) -> list:
    out = []
    for f in findings:
        if f.kind != _tr("可能漏掉"):
            continue
        if kind == "drums":
            if f.score >= 0.5:
                out.append(f)
        elif f.pitch % 12 in scale and f.score >= miss_t * 1.1:
            out.append(f)
    return out


def _out_of_key_crumbs(notes: list, sal: Salience, scale: set, name: str) -> list:
    out = []
    for n in notes:
        if n.pitch % 12 in scale:
            continue
        if n.end - n.start < 0.25 and sal.note_score(n.pitch, n.start, n.end) < 0.6:
            out.append(Finding(name, _tr("调外碎音"), n.start, n.pitch, _tr("调外的短弱音"), 0.0, n))
    return out


def _collect(mid: mido.MidiFile) -> list:
    notes = []
    for tr in mid.tracks:
        t, op = 0, {}
        for m in tr:
            t += m.time
            if m.type == "note_on" and m.velocity > 0:
                op[(m.channel, m.note)] = (t, m.velocity)
            elif m.type in ("note_on", "note_off") and (m.channel, m.note) in op:
                s, v = op.pop((m.channel, m.note))
                notes.append([s, max(t, s + 1), m.note, v])
    return sorted(notes)


def _tidy(notes: list, kind: str, tpb: int) -> list:  # noqa: C901  技术债：下次改到这里时拆成小函数
    """Arrangement clean-up on fixed-BPM ticks. notes: [start, end, pitch, vel]."""
    # merge exact duplicates
    seen = {}
    for n in notes:
        k = (n[0], n[2])
        if k in seen:
            seen[k][1] = max(seen[k][1], n[1])
            seen[k][3] = max(seen[k][3], n[3])
        else:
            seen[k] = n
    notes = sorted(seen.values())
    if kind == "bass":
        # one connected line: lowest note wins at each start, no overlaps, close small gaps
        by_start = {}
        for n in notes:
            if n[0] not in by_start or n[2] < by_start[n[0]][2]:
                by_start[n[0]] = n
        notes = sorted(by_start.values())
        for a, b in zip(notes, notes[1:]):
            if a[1] > b[0]:
                a[1] = b[0]
            elif b[0] - a[1] < tpb // 2:
                a[1] = b[0]
    elif kind == "guitar":
        # a guitar has six strings
        groups = {}
        for n in notes:
            groups.setdefault(n[0] // (tpb // 8), []).append(n)
        keep = []
        for g in groups.values():
            g.sort(key=lambda n: -n[3])
            keep.extend(g[:6])
        notes = sorted(keep)
        # strumming a new chord stops the strings that were still ringing
        # (>= 3 different pitches together), and only on nearby strings: a note within a few
        # semitones of the new chord's notes; notes of the same strum (rolled chord) are not cut
        chords = {}
        for n in notes:
            near = {m[2] for m in notes if abs(m[0] - n[0]) <= tpb // 8}
            if len(near) >= 3:
                chords[n[0]] = near
        chord_starts = sorted(chords)
        for n in notes:
            i = bisect.bisect_right(chord_starts, n[0] + tpb // 4)     # skip its own strum
            while i < len(chord_starts) and chord_starts[i] < n[1]:
                if any(abs(p - n[2]) <= 4 for p in chords[chord_starts[i]]):
                    n[1] = chord_starts[i]
                    break
                i += 1
    elif kind == "keys":
        for n in notes:
            n[1] = max(n[1], n[0] + tpb // 4)
    # same pitch must not overlap itself
    notes.sort(key=lambda n: (n[2], n[0]))
    for a, b in zip(notes, notes[1:]):
        if a[2] == b[2] and a[1] > b[0]:
            a[1] = max(a[0] + 1, b[0])
    notes.sort()
    # velocities: keep the original dynamics. Only a part that is flat (all one velocity,
    # common in exported MIDI) or far too quiet / loud is moved into a natural range.
    if notes:
        v = np.array([n[3] for n in notes], dtype=float)
        lo, hi = np.percentile(v, 5), np.percentile(v, 95)
        med = float(np.median(v))
        top, bottom = (115, 55) if kind == "drums" else (105, 55)
        if hi - lo < 10 or med < 35 or med > 118:
            for n in notes:
                x = 0.5 if hi <= lo else (n[3] - lo) / (hi - lo)
                n[3] = int(np.clip(bottom + x * (top - bottom), bottom - 15, top + 8))
    return notes


def with_timbre(info: dict, timbre) -> dict:
    """Track name 'Guitar (sounds like Nylon Guitar)' and the matching GM program."""
    if timbre is None or getattr(timbre, "silent", False) or getattr(timbre, "uncertain", False):
        return info
    out = dict(info)
    generic = {_tr("鼓组"): "Drums", _tr("打击乐"): "Percussion", _tr("贝斯"): "Bass", _tr("吉他"): "Guitar", _tr("键盘"): "Keyboard",
               _tr("弦乐"): "Strings", _tr("铜管"): "Brass", _tr("木管"): "Woodwinds", _tr("合成器"): "Synth", "FX": "FX"}
    try:
        timbre.english.encode("latin-1")
        out["track"] = f"{generic.get(info['label'], info['track'])}: {timbre.english}"
    except UnicodeEncodeError:
        pass
    if info["channel"] != 9 and timbre.gm is not None:
        out["program"] = int(timbre.gm)
    return out


def strip_drum_channel(mid: mido.MidiFile) -> tuple:
    """Remove drum-channel (10) notes from a pitched stem's MIDI, keeping all timing.
    Suno often writes stray drum hits into the bass / guitar / keys MIDI."""
    out = mido.MidiFile(ticks_per_beat=mid.ticks_per_beat, type=mid.type)
    removed = 0
    for tr in mid.tracks:
        nt, carry = mido.MidiTrack(), 0
        for msg in tr:
            if msg.type in ("note_on", "note_off") and msg.channel == 9:
                removed += msg.type == "note_on" and msg.velocity > 0
                carry += msg.time
                continue
            nt.append(msg.copy(time=msg.time + carry))
            carry = 0
        if any(m.type == "note_on" for m in nt) or not any(m.type == "note_on" for m in tr):
            out.tracks.append(nt)
        else:
            # track only held drum notes: keep its meta/tempo events so timing stays identical
            out.tracks.append(mido.MidiTrack([m for m in nt if m.is_meta]))
    return out, removed


def clean_stem(stem: Stem, bpm: float, scale: set | None, sal_cache: dict,
               env_cache: dict, other_drum: str | None, timbre=None) -> StemResult:
    info = with_timbre(info_for(stem.key), timbre)
    mid = mido.MidiFile(stem.midi)
    stray = 0
    if info["kind"] != "drums":
        mid, stray = strip_drum_channel(mid)
    notes = read_notes(mid, stem.offset)
    res = StemResult(stem.key, mid, notes_in=len(notes) + stray)
    res.stray_drums = stray
    drop, add = [], []
    if stem.audio:
        if info["kind"] == "drums":
            other = env_cache.get(other_drum) if other_drum else None
            fs = check_drums(info["label"], notes, env_cache[stem.key], other)
            drop = [f for f in fs if f.note is not None]
            add = _confident_missing(fs, set(), "drums", 0)
        else:
            sal = sal_cache[stem.key]
            others = {k: v for k, v in sal_cache.items() if k != stem.key}
            extra_t, miss_t = calibrate(notes, sal)
            drop = check_pitched(info["label"], notes, sal, others, extra_t)
            dropped = {id(f.note) for f in drop}
            crumbs = [f for f in _out_of_key_crumbs(notes, sal, scale, info["label"])
                      if id(f.note) not in dropped]
            res.removed_out_of_key = len(crumbs)
            drop += crumbs
            fs = find_missing(info["label"], notes, sal, others, load_mono(stem.audio),
                              miss_t=miss_t, limit=200)
            add = _confident_missing(fs, scale, info["kind"], miss_t)
    else:
        res.skipped_checks = True
    res.removed_extra = len(drop) - res.removed_out_of_key
    res.added_missing = len(add)
    med_v = int(np.median([n.velocity for n in notes])) if notes else 90
    rev = build_review_midi(mid, stem.offset, drop + add, added_velocity=med_v)
    rev.tracks = [t for t in rev.tracks if t.name != REVIEW_EXTRA]   # the dropped notes
    for t in rev.tracks:
        if t.name == REVIEW_MISSING:
            t.name = info["track"]                                     # added notes join in
    fixed, _ = regrid(rev, bpm=bpm)
    tpb = fixed.ticks_per_beat
    notes = _tidy(_collect(fixed), info["kind"], tpb)
    res.notes = notes
    res.notes_out = len(notes)
    out = mido.MidiFile(type=1, ticks_per_beat=tpb)
    out.tracks.append(_track(info, notes, bpm, tempo_track=True))
    res.midi = out
    return res


def _track(info: dict, notes: list, bpm: float, tempo_track: bool = False) -> mido.MidiTrack:
    tr = mido.MidiTrack()
    tr.append(mido.MetaMessage("track_name", name=info["track"], time=0))
    if tempo_track:
        tr.append(mido.MetaMessage("set_tempo", tempo=mido.bpm2tempo(bpm), time=0))
        tr.append(mido.MetaMessage("time_signature", numerator=4, denominator=4, time=0))
    ch = info["channel"]
    if ch != 9:
        tr.append(mido.Message("program_change", channel=ch, program=info["program"], time=0))
    ev = []
    for s, e, p, v in notes:
        ev.append((s, 1, mido.Message("note_on", channel=ch, note=p, velocity=v)))
        ev.append((e, 0, mido.Message("note_off", channel=ch, note=p, velocity=0)))
    ev.sort(key=lambda x: (x[0], x[1]))
    last = 0
    for t, _, m in ev:
        tr.append(m.copy(time=t - last))
        last = t
    return tr


def arrange(stems: list, bpm: float = 65, title: str = "Song", timbres: dict | None = None) -> tuple:
    """Clean every stem and combine. Returns (combined MidiFile, {key: StemResult}, key info)."""
    pitched_notes, sal_cache, env_cache = [], {}, {}
    for st in stems:
        kind = info_for(st.key)["kind"]
        if kind != "drums":
            pitched_notes += read_notes(mido.MidiFile(st.midi), st.offset)
        if st.audio:
            y = load_mono(st.audio)
            if kind == "drums":
                env_cache[st.key] = band_envelopes(y)
            else:
                sal_cache[st.key] = Salience(y)
    tonic, mode, scale = estimate_key(pitched_notes) if pitched_notes else ("C", "?", set(range(12)))
    drum_keys = [s.key for s in stems if info_for(s.key)["kind"] == "drums" and s.audio]
    results = {}
    for st in stems:
        other = next((k for k in drum_keys if k != st.key), None)
        results[st.key] = clean_stem(st, bpm, scale, sal_cache, env_cache, other,
                                     (timbres or {}).get(st.key))
    tpb = next(iter(results.values())).midi.ticks_per_beat
    combined = mido.MidiFile(type=1, ticks_per_beat=tpb)
    head = mido.MidiTrack()
    try:
        title.encode("latin-1")          # MIDI track names are Latin-1 only
    except UnicodeEncodeError:
        title = "Song"
    head.append(mido.MetaMessage("track_name", name=title, time=0))
    head.append(mido.MetaMessage("set_tempo", tempo=mido.bpm2tempo(bpm), time=0))
    head.append(mido.MetaMessage("time_signature", numerator=4, denominator=4, time=0))
    combined.tracks.append(head)
    order = list(INSTRUMENTS)
    for k in sorted(results, key=lambda k: (order.index(base_key(k)), k)):
        combined.tracks.append(_track(with_timbre(info_for(k), (timbres or {}).get(k)), results[k].notes, bpm))
    return combined, results, (tonic, mode, sorted(KEY_NAMES[i] for i in scale))
