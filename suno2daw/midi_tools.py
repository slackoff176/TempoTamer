"""MIDI side: read tempo maps, convert ticks <-> seconds, rewrite to a fixed BPM."""
from __future__ import annotations

import bisect
from dataclasses import dataclass, field
from typing import Optional

import mido

DEFAULT_TEMPO = 500000  # 120 BPM, MIDI default


@dataclass
class TempoMap:
    """Piecewise-constant tempo map built from every set_tempo event in the file."""

    tpb: int
    ticks: list = field(default_factory=list)   # tick where each segment starts
    tempos: list = field(default_factory=list)  # microseconds per beat
    secs: list = field(default_factory=list)    # seconds at the start of each segment

    @classmethod
    def from_midi(cls, mid: mido.MidiFile) -> "TempoMap":
        events = {}
        for track in mid.tracks:
            t = 0
            for msg in track:
                t += msg.time
                if msg.type == "set_tempo":
                    events[t] = msg.tempo  # last one at the same tick wins
        if 0 not in events:
            events[0] = DEFAULT_TEMPO
        tm = cls(tpb=mid.ticks_per_beat)
        sec = 0.0
        prev_tick, prev_tempo = None, None
        for tick in sorted(events):
            if prev_tick is not None:
                sec += (tick - prev_tick) * prev_tempo / 1e6 / tm.tpb
            tm.ticks.append(tick)
            tm.tempos.append(events[tick])
            tm.secs.append(sec)
            prev_tick, prev_tempo = tick, events[tick]
        return tm

    def tick_to_sec(self, tick: int) -> float:
        i = bisect.bisect_right(self.ticks, tick) - 1
        return self.secs[i] + (tick - self.ticks[i]) * self.tempos[i] / 1e6 / self.tpb

    def sec_to_tick(self, sec: float) -> int:
        i = max(0, bisect.bisect_right(self.secs, sec) - 1)
        return int(round(self.ticks[i] + (sec - self.secs[i]) * 1e6 * self.tpb / self.tempos[i]))

    def bpm_stats(self, until_sec: Optional[float] = None) -> dict:
        """Min / max / time-weighted median BPM over the song."""
        bpms = [mido.tempo2bpm(t) for t in self.tempos]
        end = until_sec if until_sec is not None else self.secs[-1] + 1.0
        durs = []
        for i in range(len(self.secs)):
            start = self.secs[i]
            stop = self.secs[i + 1] if i + 1 < len(self.secs) else max(end, start)
            durs.append(max(0.0, min(stop, end) - start))
        pairs = sorted((b, d) for b, d in zip(bpms, durs) if d > 0) or [(bpms[0], 1.0)]
        total = sum(d for _, d in pairs)
        acc, median = 0.0, pairs[-1][0]
        for b, d in pairs:
            acc += d
            if acc >= total / 2:
                median = b
                break
        used = [b for b, _ in pairs]
        return {"min": min(used), "max": max(used), "median": median,
                "changes": len(self.tempos)}


def note_onsets(mid: mido.MidiFile, tm: Optional[TempoMap] = None) -> list:
    """Seconds of every note-on (velocity > 0) across all tracks, sorted."""
    tm = tm or TempoMap.from_midi(mid)
    out = []
    for track in mid.tracks:
        t = 0
        for msg in track:
            t += msg.time
            if msg.type == "note_on" and msg.velocity > 0:
                out.append(tm.tick_to_sec(t))
    return sorted(out)


def readable_name(name: str) -> str:
    """MIDI text is bytes; mido reads it as Latin-1, but Suno writes UTF-8 (e.g. Chinese titles)."""
    try:
        return name.encode("latin-1").decode("utf-8")
    except (UnicodeEncodeError, UnicodeDecodeError):
        # Suno currently keeps only one byte per character of non-Latin titles,
        # which cannot be recovered; just hide the unprintable leftovers.
        return "".join(c if c.isprintable() else "?" for c in name)


def inspect(mid: mido.MidiFile) -> dict:
    tm = TempoMap.from_midi(mid)
    onsets = note_onsets(mid, tm)
    last = onsets[-1] if onsets else tm.secs[-1]
    stats = tm.bpm_stats(until_sec=last)
    tracks = []
    for i, track in enumerate(mid.tracks):
        n = sum(1 for m in track if m.type == "note_on" and m.velocity > 0)
        tracks.append({"index": i, "name": readable_name(track.name) or f"Track {i}", "notes": n})
    return {
        "ticks_per_beat": mid.ticks_per_beat,
        "tempo": stats,
        "first_note_sec": onsets[0] if onsets else None,
        "last_note_sec": last if onsets else None,
        "note_count": len(onsets),
        "tracks": tracks,
    }
