import numpy as np

from suno2daw import transcribe as T


def _tone(midi, dur, sr):
    f = 440 * 2 ** ((midi - 69) / 12)
    t = np.arange(int(dur * sr)) / sr
    env = np.minimum(1, t * 50) * np.exp(-t * 1.5)
    return 0.5 * env * (np.sin(2 * np.pi * f * t) + 0.3 * np.sin(4 * np.pi * f * t))


def test_bass_line_transcribed():
    sr = 22050
    line = [40, 40, 43, 45, 38]                      # includes a repeated note
    y = np.concatenate([_tone(p, 0.5, sr) for p in line] + [np.zeros(sr // 2)])
    notes = T.mono_notes(y, sr, "bass")
    pitches = [p for _, _, p, _ in notes]
    assert pitches[:5] == line or (len(pitches) >= 4 and set(line) <= set(pitches))
    assert T.agreement([n[:3] for n in notes], y, sr) > 0.8
    mid = T.to_midi(notes, 120)
    assert sum(1 for m in mid.tracks[0] if m.type == "note_on") == len(notes)


def test_strip_drum_channel_keeps_timing():
    import mido
    from suno2daw.arrange import strip_drum_channel
    mid = mido.MidiFile(ticks_per_beat=480)
    tr = mido.MidiTrack()
    mid.tracks.append(tr)
    tr += [mido.Message("note_on", note=36, velocity=90, channel=9, time=0),
           mido.Message("note_off", note=36, velocity=0, channel=9, time=240),
           mido.Message("note_on", note=40, velocity=90, channel=0, time=240),
           mido.Message("note_off", note=40, velocity=0, channel=0, time=480)]
    out, n = strip_drum_channel(mid)
    assert n == 1
    msgs = [m for m in out.tracks[0] if m.type == "note_on"]
    assert len(msgs) == 1 and msgs[0].note == 40 and msgs[0].time == 480
