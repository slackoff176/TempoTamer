"""Audio preview of MIDI with a metronome click (no SoundFont needed).

Each track gets a simple synthesized voice that fits its instrument, chosen
from the General MIDI program Suno writes into the file (or from the track
name). The goal is a pleasant, honest preview of timing and harmony, not a
replacement for real sample libraries.

Voices cover Suno's stem types: vocals, backing vocals, drums, bass, guitar,
keyboard, strings, brass, woodwinds, percussion, synth and FX.
"""
from __future__ import annotations

from .i18n import tr as _tr

import numpy as np
import soundfile as sf
from scipy import signal

from .audio_tools import click_sound
from .midi_tools import TempoMap

SR = 32000
_rng = np.random.default_rng(7)

# ---------------------------------------------------------------- building blocks


def _env(n: int, attack: float, release: float, sustain_n: int | None = None,
         decay: float = 0.0) -> np.ndarray:
    """Attack / (optional exponential decay) / release envelope, n samples long."""
    t = np.arange(n) / SR
    e = np.ones(n)
    a = max(1, int(attack * SR))
    e[:a] = np.linspace(0, 1, a) ** 1.5
    if decay:
        e *= np.exp(-t * decay)
    if sustain_n is not None and sustain_n < n:
        r = n - sustain_n
        e[sustain_n:] *= np.linspace(1, 0, r) ** 2
    else:
        r = min(n, max(1, int(release * SR)))
        e[-r:] *= np.linspace(1, 0, r) ** 2
    return e


def _lowpass(x: np.ndarray, cutoff: float, order: int = 2) -> np.ndarray:
    b, a = signal.butter(order, min(cutoff, SR * 0.45) / (SR / 2))
    return signal.lfilter(b, a, x)


def _harmonics(freq: float, n: int, amps, vibrato: float = 0.0, vib_rate: float = 5.5,
               vib_delay: float = 0.25) -> np.ndarray:
    """Sum of harmonics k*freq with given amplitudes, band-limited, optional vibrato."""
    t = np.arange(n) / SR
    if vibrato:
        ramp = np.clip((t - vib_delay) / 0.4, 0, 1)
        phase = 2 * np.pi * freq * (t + vibrato * ramp * np.sin(2 * np.pi * vib_rate * t)
                                    / (2 * np.pi * vib_rate))
    else:
        phase = 2 * np.pi * freq * t
    y = np.zeros(n)
    for k, a in enumerate(amps, start=1):
        if a and k * freq < SR * 0.42:
            y += a * np.sin(k * phase)
    return y


def _saw_amps(freq: float, limit: float = 7000, count: int = 30):
    kmax = int(min(count, limit / max(freq, 1)))
    return [1.0 / k for k in range(1, max(2, kmax) + 1)]


# ---------------------------------------------------------------- voices
# each returns a mono array for one note: freq (Hz), dur (s), vel (0..1)


def _guitar(freq, dur, vel, nylon=False):
    """Soft plucked string: Karplus-Strong with a mellow pluck and body filter."""
    n = int(SR * min(max(dur + 0.4, 0.5), 3.0))
    period = max(2, int(round(SR / freq)))
    burst = _rng.uniform(-1, 1, period)
    burst = _lowpass(burst, 1800 if nylon else 2600, 1)   # soft pick, not a scratchy one
    pick = period // 5                                     # plucked a fifth along the string
    burst = burst - 0.6 * np.roll(burst, pick)
    excite = np.zeros(n)
    excite[:period] = burst
    damp = 0.4985 if nylon else 0.4992
    a = np.zeros(period + 2)
    a[0], a[period], a[period + 1] = 1.0, -damp, -damp
    y = signal.lfilter([1.0], a, excite)
    y = _lowpass(y, 2400 if nylon else 3200, 2)            # tame the top end
    body = signal.lfilter(*signal.iirpeak(110 / (SR / 2), 2.0), y) * 0.25
    y = (y + body) * _env(n, 0.004, 0.12)
    return y / (np.abs(y).max() + 1e-9) * vel


def _bass(freq, dur, vel):
    n = int(SR * min(max(dur + 0.15, 0.25), 3.0))
    t = np.arange(n) / SR
    y = _harmonics(freq, n, [1.0, 0.45, 0.18, 0.08]) * np.exp(-t * 1.6)
    y = _lowpass(y, 1100, 2)
    return y * _env(n, 0.008, 0.08, int(SR * max(dur, 0.12))) * vel


def _piano(freq, dur, vel):
    n = int(SR * min(max(dur + 0.6, 0.8), 4.0))
    t = np.arange(n) / SR
    y = np.zeros(n)
    for k in range(1, 9):
        f = freq * k * (1 + 0.0004 * k * k)               # slight piano inharmonicity
        if f > SR * 0.42:
            break
        y += (0.9 / k ** 1.4) * np.sin(2 * np.pi * f * t) * np.exp(-t * (0.9 + 0.6 * k + freq / 900))
    hammer = _lowpass(_rng.standard_normal(n), 3000) * np.exp(-t * 90) * 0.04
    y = (y + hammer) * _env(n, 0.002, 0.15, int(SR * (dur + 0.25)))
    return y / (np.abs(y).max() + 1e-9) * vel


def _organ(freq, dur, vel):
    n = int(SR * (min(dur, 6.0) + 0.08))
    y = _harmonics(freq, n, [1.0, 0.6, 0.35, 0.2, 0, 0.12, 0, 0.08])
    return y / 2.4 * _env(n, 0.01, 0.06, int(SR * min(dur, 6.0))) * vel


def _strings(freq, dur, vel):
    n = int(SR * (min(dur, 8.0) + 0.3))
    y = _harmonics(freq, n, _saw_amps(freq, 5000), vibrato=0.004, vib_delay=0.15)
    y += _harmonics(freq * 1.003, n, _saw_amps(freq, 5000)) * 0.6     # ensemble shimmer
    y = _lowpass(y, 3500, 2)
    y *= _env(n, 0.12, 0.3, int(SR * min(dur, 8.0)))
    return y / (np.abs(y).max() + 1e-9) * vel


def _brass(freq, dur, vel):
    n = int(SR * (min(dur, 6.0) + 0.12))
    dull = _harmonics(freq, n, [1.0, 0.5, 0.25])
    bright = _harmonics(freq, n, _saw_amps(freq, 4500))
    t = np.arange(n) / SR
    open_ = 1 - np.exp(-t * 18)                                        # "blat" as the lips open
    y = dull * (1 - 0.6 * open_) + bright * 0.6 * open_
    y = _lowpass(y, 3000, 2) * _env(n, 0.035, 0.12, int(SR * min(dur, 6.0)))
    return y / (np.abs(y).max() + 1e-9) * vel


def _woodwind(freq, dur, vel):
    n = int(SR * (min(dur, 6.0) + 0.12))
    y = _harmonics(freq, n, [1.0, 0.08, 0.3, 0.05, 0.12], vibrato=0.005, vib_delay=0.2)
    breath = _lowpass(_rng.standard_normal(n), 2500) * 0.03
    y = (y + breath) * _env(n, 0.05, 0.1, int(SR * min(dur, 6.0)))
    return y / (np.abs(y).max() + 1e-9) * vel


def _voice(freq, dur, vel):
    """Soft 'ooh' for vocal melodies."""
    n = int(SR * (min(dur, 6.0) + 0.15))
    y = _harmonics(freq, n, [1.0, 0.3, 0.12, 0.05], vibrato=0.008, vib_rate=5.2, vib_delay=0.3)
    y = _lowpass(y, 1800, 2) * _env(n, 0.07, 0.15, int(SR * min(dur, 6.0)))
    return y / (np.abs(y).max() + 1e-9) * vel


def _synth_lead(freq, dur, vel):
    n = int(SR * (min(dur, 6.0) + 0.1))
    y = _harmonics(freq, n, _saw_amps(freq, 6000)) + _harmonics(freq * 1.006, n, _saw_amps(freq, 6000))
    y = _lowpass(y, 2600, 2) * _env(n, 0.01, 0.1, int(SR * min(dur, 6.0)))
    return y / (np.abs(y).max() + 1e-9) * vel


def _pad(freq, dur, vel):
    n = int(SR * (min(dur, 10.0) + 0.6))
    y = sum(_harmonics(freq * d, n, _saw_amps(freq, 3000)) for d in (0.997, 1.0, 1.004))
    y = _lowpass(y, 1400, 2) * _env(n, 0.35, 0.6, int(SR * min(dur, 10.0)))
    return y / (np.abs(y).max() + 1e-9) * vel


def _bell(freq, dur, vel):
    """Mallets / glockenspiel / celesta."""
    n = int(SR * min(max(dur + 0.8, 1.0), 3.0))
    t = np.arange(n) / SR
    y = (np.sin(2 * np.pi * freq * t) * np.exp(-t * 2.5)
         + 0.35 * np.sin(2 * np.pi * freq * 3.98 * t) * np.exp(-t * 7)
         + 0.15 * np.sin(2 * np.pi * freq * 9.1 * t) * np.exp(-t * 14))
    return y * _env(n, 0.002, 0.2) / 1.5 * vel


VOICES = {
    "guitar": _guitar, "nylon": lambda f, d, v: _guitar(f, d, v, nylon=True),
    "bass": _bass, "piano": _piano, "organ": _organ, "strings": _strings,
    "brass": _brass, "woodwind": _woodwind, "voice": _voice, "synth": _synth_lead,
    "pad": _pad, "bell": _bell,
}
# mix level of each voice, so the preview sounds balanced
GAIN = {"guitar": 0.55, "nylon": 0.55, "bass": 0.75, "piano": 0.5, "organ": 0.35,
        "strings": 0.3, "brass": 0.35, "woodwind": 0.35, "voice": 0.4, "synth": 0.3,
        "pad": 0.25, "bell": 0.3, "drums": 0.9}
SIMPLE_NAMES = {"piano": _tr("3号音色（吉他用）"), "bass": _tr("4号音色（键盘等）"), "drums": _tr("鼓")}
VOICE_NAMES = {"guitar": _tr("钢弦吉他"), "nylon": _tr("尼龙吉他"), "bass": _tr("贝斯"), "piano": _tr("钢琴"),
               "organ": _tr("风琴"), "strings": _tr("弦乐"), "brass": _tr("铜管"), "woodwind": _tr("木管"),
               "voice": _tr("人声"), "synth": _tr("合成器"), "pad": _tr("铺底"), "bell": _tr("铃音"),
               "drums": _tr("鼓")}


def voice_for_program(program: int) -> str:
    """General MIDI program (0-127) -> voice name."""
    families = [
        (0, 7, "piano"), (8, 15, "bell"), (16, 23, "organ"), (24, 24, "nylon"),
        (25, 31, "guitar"), (32, 39, "bass"), (40, 51, "strings"), (52, 54, "voice"),
        (55, 55, "pad"), (56, 63, "brass"), (64, 79, "woodwind"), (80, 87, "synth"),
        (88, 95, "pad"), (96, 103, "pad"), (104, 107, "guitar"), (108, 111, "woodwind"),
        (112, 119, "bell"), (120, 127, "pad"),
    ]
    for lo, hi, name in families:
        if lo <= program <= hi:
            return name
    return "piano"


_KEYWORDS = [
    (("backing vocal", "vocal", "voice", "choir", _tr("人声"), _tr("和声")), "voice"),
    (("drum", "percussion", _tr("鼓"), _tr("打击")), "drums"),
    (("bass", _tr("贝斯"), _tr("低音")), "bass"),
    (("nylon", "classical guitar", _tr("尼龙")), "nylon"),
    (("guitar", _tr("吉他")), "guitar"),
    (("piano", "keys", "keyboard", _tr("钢琴"), _tr("键盘")), "piano"),
    (("organ", _tr("风琴")), "organ"),
    (("string", "violin", "cello", _tr("弦乐"), _tr("小提琴"), _tr("大提琴")), "strings"),
    (("brass", "trumpet", "trombone", "horn", _tr("铜管"), _tr("小号"), _tr("长号")), "brass"),
    (("woodwind", "flute", "sax", "clarinet", "oboe", _tr("木管"), _tr("长笛"), _tr("萨克斯")), "woodwind"),
    (("pad", "fx", _tr("铺底"), _tr("音效")), "pad"),
    (("synth", "lead", _tr("合成")), "synth"),
    (("bell", "glock", "mallet", "marimba", _tr("铃")), "bell"),
]


def voice_for_name(name: str) -> str | None:
    """Voice from a track name. 'Guitar: Synth Pluck' (stem: what it sounds like) -> the sound wins."""
    parts = [name.split(":", 1)[1], name] if ":" in name else [name]
    for part in parts:
        low = part.lower()
        for words, voice in _KEYWORDS:
            if any(w in low for w in words):
                return voice
    return None


# The user's pick after listening to all voices: keep two pitched sounds.
#   No.3 (the "piano" voice)  -> guitars
#   No.4 (the "bass" voice)   -> everything else that is pitched (keys, piano, strings, ...)
#   drums keep the drum kit.
SIMPLE_PALETTE = {"guitar": "piano", "nylon": "piano", "drums": "drums"}
SIMPLE_OTHER = "bass"


def palette_voice(voice: str, palette: str = "simple") -> str:
    if palette != "simple":
        return voice
    return SIMPLE_PALETTE.get(voice, SIMPLE_OTHER)


def track_voices(mid, palette: str = "full") -> dict:
    """(track index, channel) -> voice, from program changes, then names.

    palette="simple" maps the detected instrument onto the two-voice preview set.
    """
    if palette == "simple":
        return {k: palette_voice(v) for k, v in track_voices(mid).items()}
    file_hint = voice_for_name(mid.tracks[0].name) if mid.tracks else None
    out = {}
    for ti, track in enumerate(mid.tracks):
        name_hint = voice_for_name(track.name)
        programs = {}
        chans = set()
        for msg in track:
            if msg.type == "program_change":
                programs[msg.channel] = msg.program
            if msg.type == "note_on":
                chans.add(msg.channel)
        for ch in chans:
            if ch == 9:
                out[(ti, ch)] = "drums"
            elif name_hint in VOICES:      # explicit names beat a generic program
                out[(ti, ch)] = name_hint
            elif ch in programs:
                out[(ti, ch)] = voice_for_program(programs[ch])
            elif file_hint in VOICES:
                out[(ti, ch)] = file_hint
            else:
                out[(ti, ch)] = "piano"
    return out


# ---------------------------------------------------------------- drums and click


def _drum_bank() -> dict:
    n = int(0.45 * SR)
    t = np.arange(n) / SR
    noise = _rng.standard_normal(n)
    kick = np.sin(2 * np.pi * (48 + 95 * np.exp(-t * 32)) * t) * np.exp(-t * 8)
    kick += _lowpass(noise, 3000) * np.exp(-t * 200) * 0.15
    snare = (_lowpass(noise, 6000) * 0.5 + 0.55 * np.sin(2 * np.pi * 190 * t)
             * np.exp(-t * 25)) * np.exp(-t * 16)
    clap = _lowpass(noise, 5000) * np.exp(-t * 26) * 0.8
    hiss = signal.lfilter(*signal.butter(2, 7000 / (SR / 2), "high"), noise)
    hat = hiss * np.exp(-t * 55) * 0.3
    open_hat = hiss * np.exp(-t * 8) * 0.2
    crash = hiss * np.exp(-t * 3) * 0.25
    tom = np.sin(2 * np.pi * (115 + 55 * np.exp(-t * 18)) * t) * np.exp(-t * 9)
    shaker = hiss * np.exp(-((t - 0.02) / 0.015) ** 2) * 0.25
    bank = {35: kick, 36: kick, 37: clap * 0.6, 38: snare, 39: clap, 40: snare,
            42: hat, 44: hat, 46: open_hat, 49: crash, 51: open_hat * 0.8, 52: crash,
            53: open_hat, 55: crash, 57: crash, 59: open_hat * 0.8, 69: shaker,
            70: shaker, 82: shaker, 54: shaker, 75: hat * 0.8}
    for p in (41, 43, 45, 47, 48, 50):
        bank[p] = tom
    return bank


def _click(accent: bool) -> np.ndarray:
    return click_sound(SR, accent, gain=0.35)


# ---------------------------------------------------------------- render


def render(midis: list, click_bpm: float | None = None, beats_per_bar: int = 4,
           start_sec: float = 0.0, length_sec: float | None = None,
           voice_override: dict | None = None, palette: str = "simple") -> np.ndarray:
    """Mix several MIDI files (each played with its own tempo map).

    voice_override maps a file index to a voice name to force one sound for that file.
    """
    bank = _drum_bank()
    events = []
    end = 0.0
    for fi, mid in enumerate(midis):
        tm = TempoMap.from_midi(mid)
        voices = track_voices(mid, palette)
        forced = (voice_override or {}).get(fi)
        for ti, track in enumerate(mid.tracks):
            t, open_ = 0, {}
            for msg in track:
                t += msg.time
                if msg.type == "note_on" and msg.velocity > 0:
                    open_[(msg.channel, msg.note)] = (t, msg.velocity)
                elif msg.type in ("note_off", "note_on") and (msg.channel, msg.note) in open_:
                    s, v = open_.pop((msg.channel, msg.note))
                    a, b = tm.tick_to_sec(s), tm.tick_to_sec(t)
                    voice = voices.get((ti, msg.channel), "piano")
                    if forced and voice != "drums":
                        voice = forced
                    events.append((a, b - a, voice, msg.note, v / 127))
                    end = max(end, b)
    stop = start_sec + length_sec if length_sec else end + 2.5
    y = np.zeros(int((stop - start_sec) * SR) + 4 * SR)

    def add(sec, sound):
        i = int(round((sec - start_sec) * SR))
        if i < 0 or i >= len(y):
            return
        j = min(len(y), i + len(sound))
        y[i:j] += sound[: j - i]

    cache = {}
    for sec, dur, voice, note, vel in events:
        if sec < start_sec - 4 or sec > stop:
            continue
        gain = GAIN.get(voice, 0.4)
        if voice == "drums":
            add(sec, bank.get(note, bank[42]) * vel * gain)
            continue
        key = (voice, note, round(dur, 2))
        if key not in cache:
            cache[key] = VOICES[voice](440 * 2 ** ((note - 69) / 12), dur, 1.0)
        add(sec, cache[key] * (0.35 + 0.65 * vel) * gain)
    if click_bpm:
        beat = 60.0 / click_bpm
        k = int(np.ceil(start_sec / beat))
        while k * beat < stop:
            add(k * beat, _click(k % beats_per_bar == 0))
            k += 1
    y = y[: int((stop - start_sec) * SR)]
    peak = np.abs(y).max()
    if peak > 0:
        y = np.tanh(y / peak * 1.2) * 0.85        # gentle limiting instead of hard scaling
    return y.astype(np.float32)


def save(y: np.ndarray, path: str) -> str:
    sf.write(path, y, SR, format="MP3" if path.lower().endswith(".mp3") else None)
    return path
