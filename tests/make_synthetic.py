"""Build a fake 'Suno export': a drifting-tempo MIDI plus matching drum audio.

The tempo wanders between ~61 and ~66 BPM like a real Suno song, and the audio
starts with a short silence, so all three kinds of mismatch can be tested.
"""
from __future__ import annotations

import math
import sys
from pathlib import Path

import mido
import numpy as np
import soundfile as sf

SR = 44100
TPB = 480


def tempo_curve(bar: int, bars: int) -> float:
    x = bar / bars
    return 63.0 + 1.2 * math.sin(2 * math.pi * 3 * x) + (2.5 if 0.68 < x < 0.78 else 0.0)


def build_midi(bars: int = 40, tempo_map: bool = True, fixed_bpm: float = 63.0) -> mido.MidiFile:
    mid = mido.MidiFile(type=1, ticks_per_beat=TPB)
    conductor, drums, bass = mido.MidiTrack(), mido.MidiTrack(), mido.MidiTrack()
    conductor.name, drums.name, bass.name = "Tempo", "Drum Kit", "Bass"
    mid.tracks += [conductor, drums, bass]
    bar_ticks = 4 * TPB
    last = 0
    for b in range(bars):
        bpm = tempo_curve(b, bars) if tempo_map else fixed_bpm
        if tempo_map or b == 0:
            conductor.append(mido.MetaMessage("set_tempo", tempo=mido.bpm2tempo(bpm),
                                              time=b * bar_ticks - last))
            last = b * bar_ticks
    drum_events, bass_events = [], []
    eighth = TPB // 2
    rng = np.random.default_rng(1)
    for b in range(bars):
        # fills and ghost notes so the groove is not perfectly periodic, like real songs
        for e in range(16):
            if rng.random() < 0.12:
                drum_events.append((b * bar_ticks + e * (TPB // 4), 38, 60))
        base = b * bar_ticks
        for e in range(8):
            t = base + e * eighth
            if e in (0, 4) or (e == 7 and b % 2):
                drum_events.append((t, 36, 110))  # kick
            if e in (2, 6):
                drum_events.append((t, 38, 105))  # snare
            drum_events.append((t, 42, 70))       # hat
        for beat in (0, 2):
            bass_events.append((base + beat * TPB, 40 + (b % 4) * 2, 100))
    for track, events, ch, length in ((drums, drum_events, 9, 60), (bass, bass_events, 0, TPB)):
        msgs = []
        for t, note, vel in events:
            msgs.append((t, mido.Message("note_on", channel=ch, note=note, velocity=vel)))
            msgs.append((t + length, mido.Message("note_off", channel=ch, note=note, velocity=0)))
        msgs.sort(key=lambda x: (x[0], x[1].type == "note_on"))
        prev = 0
        for t, m in msgs:
            track.append(m.copy(time=t - prev))
            prev = t
    return mid


def render_drums(mid: mido.MidiFile, lead_silence: float = 0.35, tail: float = 3.0) -> np.ndarray:
    from suno2daw.midi_tools import TempoMap
    tm = TempoMap.from_midi(mid)
    hits = []
    for track in mid.tracks:
        t = 0
        for m in track:
            t += m.time
            if m.type == "note_on" and m.velocity > 0 and m.channel == 9:
                hits.append((tm.tick_to_sec(t) + lead_silence, m.note, m.velocity / 127))
    length = int((max(h[0] for h in hits) + tail) * SR)
    y = np.zeros(length, dtype=np.float32)
    rng = np.random.default_rng(0)
    n = int(0.25 * SR)
    tt = np.arange(n) / SR
    kick = np.sin(2 * np.pi * (50 + 120 * np.exp(-tt * 30)) * tt) * np.exp(-tt * 12)
    snare = (rng.standard_normal(n) * 0.6 + np.sin(2 * np.pi * 190 * tt)) * np.exp(-tt * 22)
    hat = np.diff(rng.standard_normal(n + 1)) * np.exp(-tt * 70) * 0.5
    sounds = {36: kick, 38: snare, 42: hat}
    for sec, note, vel in hits:
        i = int(round(sec * SR))
        s = sounds[note] * vel
        j = min(length, i + len(s))
        y[i:j] += s[: j - i].astype(np.float32)
    return y / (np.abs(y).max() + 1e-9) * 0.9


def main(out_dir: str = "examples"):
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    real = build_midi(tempo_map=True)
    real.save(out / "song_tempo_map.mid")
    sf.write(out / "drums.wav", render_drums(real), SR)
    # what you get if the tempo map is lost and the notes sit on a fixed 63 BPM grid
    build_midi(tempo_map=False, fixed_bpm=63.0).save(out / "song_grid_63.mid")
    # a plain wrong-tempo case: grid at 66 against audio that is really ~63
    build_midi(tempo_map=False, fixed_bpm=66.0).save(out / "song_grid_66.mid")
    print("written to", out)


if __name__ == "__main__":
    main(*sys.argv[1:])
