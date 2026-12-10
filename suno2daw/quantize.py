"""Beat correction ("metronome filter"): put AI-made MIDI on a steady grid.

Suno writes a tempo map that follows the song's wandering tempo (one tempo
point per beat), and places notes on that moving grid. Dropping the tempo
map and playing the same ticks at ONE fixed BPM stretches every fast or slow
bar back to the same length. Then:

* a small systematic lead/lag (Suno's notes sit a few ticks early) is removed,
* note starts are quantized to the chosen grid (with adjustable strength),
* strummed chords keep their natural spread instead of becoming block chords,
* note ends are tidied, duplicates merged, overlaps fixed, crumbs removed.
"""
from __future__ import annotations

from .i18n import tr as _tr

from dataclasses import dataclass, field
from typing import Optional

import mido
import numpy as np

from .midi_tools import TempoMap, note_onsets

STRUM_MIN = 10  # ticks (at 480 per beat); smaller offsets inside a chord are just jitter
GRIDS = {"1/8": 2, "1/16": 4, "1/32": 8, _tr("1/8 三连音"): 3, _tr("1/16 三连音"): 6}


@dataclass
class Note:
    start: int
    end: int
    channel: int
    pitch: int
    velocity: int
    track: int


@dataclass
class GridReport:
    bpm: float
    original_bpm_range: tuple
    bias_ticks: float
    notes_in: int
    notes_out: int
    on_grid_before: float      # share of notes within a few ticks of the grid
    max_shift_ticks: int
    strum_groups: int
    removed_short: int
    merged_duplicates: int
    bar_len_range: tuple = field(default=(0.0, 0.0))  # seconds, before


def _collect(mid: mido.MidiFile):
    notes, others = [], []
    for ti, track in enumerate(mid.tracks):
        t = 0
        open_ = {}
        for msg in track:
            t += msg.time
            if msg.type == "note_on" and msg.velocity > 0:
                key = (msg.channel, msg.note)
                if key in open_:  # re-trigger without note-off: close the old one
                    s, v = open_.pop(key)
                    notes.append(Note(s, t, msg.channel, msg.note, v, ti))
                open_[key] = (t, msg.velocity)
            elif msg.type in ("note_off", "note_on"):
                key = (msg.channel, msg.note)
                if key in open_:
                    s, v = open_.pop(key)
                    notes.append(Note(s, max(t, s + 1), msg.channel, msg.note, v, ti))
            elif msg.type not in ("set_tempo", "end_of_track"):
                others.append((ti, t, msg))
        for (ch, p), (s, v) in open_.items():
            notes.append(Note(s, s + mid.ticks_per_beat // 4, ch, p, v, ti))
    return notes, others


def grid_bias(starts: np.ndarray, step: int) -> float:
    """Typical lead (-) or lag (+) of notes relative to the grid, in ticks."""
    r = ((starts + step // 2) % step) - step // 2
    near = r[np.abs(r) <= step / 4]
    return float(np.median(near)) if len(near) else 0.0


def _snap(x: float, step: int) -> int:
    return int(round(x / step) * step)


def regrid(mid: mido.MidiFile, bpm: Optional[float] = None, grid: str = "1/16",  # noqa: C901  技术债：下次改到这里时拆成小函数
           strength: float = 1.0, keep_strums: bool = True, tidy_ends: bool = True,
           cleanup: bool = True) -> tuple:
    """Return (new MidiFile at one fixed BPM, GridReport)."""
    tpb = mid.ticks_per_beat
    step = tpb // GRIDS.get(grid, 4)
    tm = TempoMap.from_midi(mid)
    onsets = note_onsets(mid, tm)
    stats = tm.bpm_stats(until_sec=onsets[-1] if onsets else None)
    if bpm is None:
        bpm = float(round(stats["median"]))
    notes, others = _collect(mid)
    if not notes:
        raise ValueError("MIDI has no notes")

    # bar lengths before correction (for the report)
    last_tick = max(n.end for n in notes)
    bar = 4 * tpb
    bar_secs = [tm.tick_to_sec(b + bar) - tm.tick_to_sec(b) for b in range(0, last_tick, bar)]

    starts = np.array([n.start for n in notes])
    fine = tpb // 4
    on_grid_before = float(np.mean(np.abs(((starts + fine // 2) % fine) - fine // 2) <= 8))
    bias = grid_bias(starts, step)

    removed = 0
    if cleanup:
        keep = []
        for n in notes:
            is_drum = n.channel == 9
            if not is_drum and n.end - n.start < tpb // 16:  # shorter than a 1/64 note
                removed += 1
                continue
            keep.append(n)
        notes = keep

    # group strums: notes of one chord that start within a 1/32 of each other
    notes.sort(key=lambda n: (n.track, n.channel == 9, n.start, n.pitch))
    groups, strum_groups = [], 0
    gap_limit, span_limit = tpb // 12, tpb // 2   # strum: notes <=1/48 apart, whole strum <=1/8
    for n in notes:
        g = groups[-1] if groups else None
        same_lane = bool(g) and n.track == g[0].track and (n.channel == 9) == (g[0].channel == 9)
        if same_lane and n.start == g[0].start:
            g.append(n)                                   # block chord / layered hits
        elif (same_lane and keep_strums and n.channel != 9
              and n.start - g[-1].start <= gap_limit and n.start - g[0].start <= span_limit):
            g.append(n)                                   # strummed chord
        else:
            groups.append([n])
    max_shift = 0
    for g in groups:
        front = [n.start for n in g if n.start - g[0].start < STRUM_MIN]
        g0 = sum(front) / len(front)
        anchor = g0 - bias
        target = _snap(anchor, step)
        move = (target - anchor) * strength - bias
        if g[-1].start - g[0].start >= STRUM_MIN:
            # a grace run / pickup leading into a beat lands with its LAST note: anchor
            # whichever end of the group needs the smaller move, never drag it earlier
            end_anchor = max(n.start for n in g) - bias
            end_move = (_snap(end_anchor, step) - end_anchor) * strength - bias
            if abs(end_move) < abs(move):
                move = end_move
        strum = any(n.start - g[0].start >= STRUM_MIN for n in g)
        strum_groups += strum
        for n in g:
            length = n.end - n.start
            rel = n.start - g0
            if n.start - g[0].start < STRUM_MIN:          # a few ticks apart is jitter, not a strum
                rel = 0
            n.start = max(0, int(round(g0 + move + rel)))   # real strums keep their spread
            n.end = n.start + length
        max_shift = max(max_shift, int(round(abs(move))))
        if tidy_ends:
            grid_start = max(0, int(round(g[0].start)))
            for n in g:
                if n.channel == 9:
                    continue
                n.end = max(_snap(n.end, step), grid_start + step)

    merged = 0
    if cleanup:
        by_key = {}
        for n in notes:
            k = (n.track, n.channel, n.pitch, n.start)
            if k in by_key:
                merged += 1
                o = by_key[k]
                o.velocity = max(o.velocity, n.velocity)
                o.end = max(o.end, n.end)
            else:
                by_key[k] = n
        notes = list(by_key.values())
        # same pitch overlapping the next one: cut the first short
        notes.sort(key=lambda n: (n.track, n.channel, n.pitch, n.start))
        for a, b in zip(notes, notes[1:]):
            if (a.track, a.channel, a.pitch) == (b.track, b.channel, b.pitch) and a.end > b.start:
                a.end = max(a.start + 1, b.start)

    out = mido.MidiFile(type=1, ticks_per_beat=tpb)
    n_tracks = len(mid.tracks)
    per_track = [[] for _ in range(n_tracks)]
    for ti, t, msg in others:
        # tempo-related meta stays where it was; other events follow nearest grid line
        per_track[ti].append((t, 0, msg))
    for n in notes:
        per_track[n.track].append((n.start, 2, mido.Message("note_on", channel=n.channel,
                                                            note=n.pitch, velocity=n.velocity)))
        per_track[n.track].append((n.end, 1, mido.Message("note_off", channel=n.channel,
                                                          note=n.pitch, velocity=0)))
    per_track[0].append((0, -1, mido.MetaMessage("set_tempo", tempo=mido.bpm2tempo(bpm))))
    for events in per_track:
        events.sort(key=lambda e: (e[0], e[1]))
        tr = mido.MidiTrack()
        last = 0
        for t, _, msg in events:
            tr.append(msg.copy(time=t - last))
            last = t
        out.tracks.append(tr)

    report = GridReport(
        bpm=bpm, original_bpm_range=(stats["min"], stats["max"]), bias_ticks=bias,
        notes_in=len(starts), notes_out=len(notes), on_grid_before=on_grid_before,
        max_shift_ticks=max_shift, strum_groups=strum_groups, removed_short=removed,
        merged_duplicates=merged,
        bar_len_range=(min(bar_secs), max(bar_secs)) if bar_secs else (0.0, 0.0))
    return out, report
