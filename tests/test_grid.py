"""Beat correction on a synthetic 'Suno-like' file: drifting tempo map, notes a
few ticks early with jitter, plus strummed chords. Run: python tests/test_grid.py"""
import sys
from pathlib import Path

import mido
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from make_synthetic import build_midi, TPB  # noqa: E402
from suno2daw.midi_tools import TempoMap  # noqa: E402
from suno2daw.quantize import regrid  # noqa: E402


def notes_of(mid):
    out = []
    for ti, tr in enumerate(mid.tracks):
        t, open_ = 0, {}
        for m in tr:
            t += m.time
            if m.type == "note_on" and m.velocity > 0:
                open_[(m.channel, m.note)] = t
            elif m.type in ("note_on", "note_off") and (m.channel, m.note) in open_:
                out.append((ti, open_.pop((m.channel, m.note)), t, m.channel, m.note))
    return sorted(out)


def suno_like():
    """Clean grid song, then roughen it the way Suno exports look."""
    clean = build_midi(tempo_map=True)
    rng = np.random.default_rng(5)
    rough = mido.MidiFile(type=1, ticks_per_beat=TPB)
    truth = []
    for ti, tr in enumerate(clean.tracks):
        events, t = [], 0
        for m in tr:
            t += m.time
            if m.type in ("note_on", "note_off"):
                if m.type == "note_on" and m.velocity > 0:
                    truth.append((ti, t, m.channel, m.note))
                shift = -6 + int(rng.integers(-4, 5)) if m.type == "note_on" else 0
                events.append((max(0, t + shift), m))
            else:
                events.append((t, m))
        # add a strummed chord (guitar track) every 4 bars: 4 notes 25 ticks apart
        if ti == 2:
            for bar in range(0, 40, 4):
                base = bar * 4 * TPB + 2 * TPB - 6
                for k, p in enumerate((52, 57, 62, 66)):
                    events.append((base + 25 * k, mido.Message("note_on", channel=0, note=p, velocity=90)))
                    events.append((base + TPB, mido.Message("note_off", channel=0, note=p, velocity=0)))
        events.sort(key=lambda e: (e[0], e[1].type == "note_on"))
        new, last = mido.MidiTrack(), 0
        for t, m in events:
            new.append(m.copy(time=t - last))
            last = t
        rough.tracks.append(new)
    return rough, truth


def test_regrid_restores_the_grid():
    rough, truth = suno_like()
    out, rep = regrid(rough)
    tm = TempoMap.from_midi(out)
    assert len(tm.tempos) == 1, "must end with one fixed tempo"
    assert rep.bpm == round(rep.bpm), rep.bpm
    assert -8 <= rep.bias_ticks <= -4, rep.bias_ticks
    got = notes_of(out)
    strum_pitches = {52, 57, 62, 66}
    plain = sorted((ti, s, ch, p) for ti, s, e, ch, p in got
                   if not (ti == 2 and p in strum_pitches))
    # the test song contains a few exact duplicates (same pitch, same moment); cleanup merges them
    assert plain == sorted(set(truth)), "every original note back on its exact grid position"
    assert rep.merged_duplicates == len(truth) - len(set(truth))
    # strums: first note on the beat, the rest keep their 25-tick spacing
    for bar in range(0, 40, 4):
        base = bar * 4 * TPB + 2 * TPB
        starts = sorted(s for ti, s, e, ch, p in got if ti == 2 and p in strum_pitches
                        and base - 30 <= s <= base + 120)
        want = [base, base + 25, base + 50, base + 75]
        assert len(starts) == 4 and starts[0] == base, (bar, starts)
        assert all(abs(a - b) <= 3 for a, b in zip(starts, want)), (bar, starts)
    print(f"regrid: {rep.notes_out} notes, bias {rep.bias_ticks:+.0f} ticks, "
          f"{rep.strum_groups} strums kept, bars were {rep.bar_len_range[0]:.2f}-"
          f"{rep.bar_len_range[1]:.2f}s -> {240 / rep.bpm:.2f}s")


def test_strength_half_moves_half_way():
    rough, truth = suno_like()
    full, _ = regrid(rough, strength=1.0, keep_strums=False, cleanup=False)
    half, _ = regrid(rough, strength=0.5, keep_strums=False, cleanup=False)
    def starts(mid):
        out = []
        for tr in mid.tracks:
            t = 0
            for m in tr:
                t += m.time
                if m.type == "note_on" and m.velocity > 0:
                    out.append((m.channel, m.note, t))
        return np.array(sorted(out))
    a, b = starts(full), starts(half)
    assert len(a) == len(b)
    # same notes, half-strength positions sit between the original and the grid
    d = np.abs(np.sort(a[:, 2]) - np.sort(b[:, 2]))
    assert 0 < d.mean() < 6, d.mean()


def test_preview_voices():
    from suno2daw.preview import VOICES, voice_for_name, voice_for_program
    assert voice_for_program(25) == "guitar" and voice_for_program(24) == "nylon"
    assert voice_for_program(33) == "bass" and voice_for_program(0) == "piano"
    assert voice_for_program(48) == "strings" and voice_for_program(56) == "brass"
    assert voice_for_program(73) == "woodwind" and voice_for_program(81) == "synth"
    for stem, want in [("Vocals", "voice"), ("Backing Vocals", "voice"), ("Drums", "drums"),
                       ("Bass", "bass"), ("Guitar", "guitar"), ("Keyboard", "piano"),
                       ("Strings", "strings"), ("Brass", "brass"), ("Woodwinds", "woodwind"),
                       ("Percussion", "drums"), ("Synth", "synth"), ("FX", "pad")]:
        assert voice_for_name(f"Song (Edit) ({stem})") == want, stem
    from suno2daw.preview import palette_voice
    assert palette_voice("guitar") == "piano" and palette_voice("nylon") == "piano"   # No.3
    assert palette_voice("strings") == "bass" and palette_voice("piano") == "bass"    # No.4
    assert palette_voice("drums") == "drums" and palette_voice("strings", "full") == "strings"
    for name, fn in VOICES.items():
        x = fn(220.0, 0.5, 1.0)
        assert np.isfinite(x).all() and 0.2 < np.abs(x).max() <= 1.3, name



def test_key_and_tidy():
    from suno2daw.arrange import estimate_key, _tidy
    from suno2daw.review import MidiNote
    # F with Eb and no E: must come out as F Mixolydian, not F major
    seq = [65, 67, 69, 70, 72, 74, 75, 65, 72, 65, 70, 75]
    notes = [MidiNote(0, 0, p, 80, 0, 0, i * 0.5, i * 0.5 + 0.4) for i, p in enumerate(seq * 4)]
    tonic, mode, scale = estimate_key(notes)
    assert 3 in scale and 4 not in scale, scale          # Eb in, E out
    # the tonic of a short made-up line is ambiguous (F or Bb); the scale is what cleanup uses
    assert tonic in ("F", "Bb"), (tonic, mode)
    tpb = 480
    bass = _tidy([[0, 300, 40, 80], [480, 700, 43, 80], [480, 900, 55, 80]], "bass", tpb)
    assert [n[2] for n in bass] == [40, 43] and bass[0][1] == 480   # mono line, gap closed
    gtr = _tidy([[0, 2000, p, 80] for p in (40, 45, 50, 55, 59, 64, 69)] +
                [[960, 1500, p, 80] for p in (41, 48, 53)], "guitar", tpb)
    assert sum(1 for n in gtr if n[0] == 0) == 6                        # six strings
    first = {n[2]: n[1] for n in gtr if n[0] == 0}
    assert all(first[p] <= 960 for p in (40, 45, 50, 55))       # strings near the new chord stop
    assert first[59] == 2000                                     # a far string keeps ringing
    rolled = _tidy([[0, 1900, 51, 80], [40, 1900, 55, 80], [70, 1900, 58, 80], [100, 1900, 62, 80]],
                   "guitar", tpb)
    assert all(n[1] == 1900 for n in rolled)                     # a rolled chord does not cut itself


if __name__ == "__main__":
    test_regrid_restores_the_grid()
    print("PASS test_regrid_restores_the_grid")
    test_strength_half_moves_half_way()
    print("PASS test_strength_half_moves_half_way")
    test_preview_voices()
    print("PASS test_preview_voices")
    test_key_and_tidy()
    print("PASS test_key_and_tidy")
