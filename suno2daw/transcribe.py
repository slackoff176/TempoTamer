"""Audio -> MIDI for single-line parts (bass, lead vocal), straight from the stem audio.

Suno's exported MIDI is itself a machine transcription of the generated audio and can be badly
off, so for every stem both are scored against the audio and the better one is kept. Here the
pitch comes from pYIN (a published signal-processing algorithm, no trained
model, so no training-data licence questions) and the note starts from onset detection, so a note
repeated on the same pitch is still split into separate hits.
"""
from __future__ import annotations

import numpy as np

SR = 22050
HOP = 256

RANGES = {"bass": (30.0, 400.0), "vocal": (70.0, 1100.0), "backing": (70.0, 1100.0)}


def mono_notes(y: np.ndarray, sr: int, kind: str = "bass", min_dur: float = 0.06) -> list:
    """[(start_s, end_s, midi_pitch, velocity)] for a single-line part."""
    import librosa
    from scipy.ndimage import median_filter
    if y.ndim == 2:
        y = y.mean(axis=1)
    if sr != SR:
        y = librosa.resample(np.asarray(y, np.float32), orig_sr=sr, target_sr=SR)
    fmin, fmax = RANGES.get(kind, RANGES["bass"])
    f0, voiced, prob = librosa.pyin(y, fmin=fmin, fmax=fmax, sr=SR, frame_length=4096 if kind == "bass" else 2048,
                                    hop_length=HOP)
    pitch = np.where(voiced & (prob > 0.3), librosa.hz_to_midi(np.nan_to_num(f0, nan=1.0)), np.nan)
    rounded = np.where(np.isnan(pitch), -1, np.round(pitch)).astype(int)
    rounded = median_filter(rounded, size=5, mode="nearest")
    rms = librosa.feature.rms(y=y, frame_length=2048, hop_length=HOP)[0]
    rms_db = 20 * np.log10(rms + 1e-9)
    on = set(librosa.onset.onset_detect(y=y, sr=SR, hop_length=HOP, backtrack=True, units="frames").tolist())
    t = librosa.frames_to_time(np.arange(len(rounded)), sr=SR, hop_length=HOP)
    loud = np.percentile(rms_db[rounded >= 0], 95) if (rounded >= 0).any() else -20

    notes, i, n = [], 0, len(rounded)
    while i < n:
        p = rounded[i]
        if p < 0:
            i += 1
            continue
        j = i + 1
        while j < n and rounded[j] == p and j not in on:
            j += 1
        if t[min(j, n - 1)] - t[i] >= min_dur:
            seg = rms_db[i:j]
            vel = int(np.clip(110 + (np.max(seg) - loud) * 2.5, 30, 120))
            notes.append((float(t[i]), float(t[min(j, n - 1)]), int(p), vel))
        i = j
    return notes


def to_midi(notes: list, bpm: float, name: str = "Bass", program: int = 33, channel: int = 1):
    """One-track MIDI at a constant tempo, note times taken from seconds."""
    import mido
    tpb = 480
    mid = mido.MidiFile(ticks_per_beat=tpb)
    tr = mido.MidiTrack()
    mid.tracks.append(tr)
    tr.append(mido.MetaMessage("track_name", name=name, time=0))
    tr.append(mido.MetaMessage("set_tempo", tempo=mido.bpm2tempo(bpm), time=0))
    tr.append(mido.Message("program_change", program=program, channel=channel, time=0))
    tick = lambda s: int(round(s * bpm / 60 * tpb))  # noqa: E731
    ev = []
    for s, e, p, v in notes:
        ev.append((tick(s), 1, mido.Message("note_on", note=p, velocity=v, channel=channel)))
        ev.append((max(tick(e), tick(s) + 1), 0, mido.Message("note_off", note=p, velocity=0, channel=channel)))
    ev.sort(key=lambda x: (x[0], x[1]))
    last = 0
    for t, _, m in ev:
        tr.append(m.copy(time=t - last))
        last = t
    return mid


def midi_notes_seconds(path: str, pitched_only: bool = True) -> list:
    """[(start_s, end_s, pitch)] from a MIDI file, following its tempo map. Drum-channel notes
    (channel 10) are skipped by default: Suno often puts stray drum hits into other stems' MIDI."""
    import mido
    mid = mido.MidiFile(path)
    tempo, now, on, out = 500000, 0.0, {}, []
    for msg in mido.merge_tracks(mid.tracks):
        now += mido.tick2second(msg.time, mid.ticks_per_beat, tempo)
        if msg.type == "set_tempo":
            tempo = msg.tempo
        elif msg.type in ("note_on", "note_off") and pitched_only and msg.channel == 9:
            continue
        elif msg.type == "note_on" and msg.velocity > 0:
            on.setdefault(msg.note, []).append(now)
        elif msg.type in ("note_off", "note_on") and on.get(msg.note):
            out.append((on[msg.note].pop(0), now, msg.note))
    return sorted(out)


def agreement(notes: list, y: np.ndarray, sr: int, lags=(0.0,)) -> float:
    """How well a note list matches the audio's pitch content over time (0-1, cosine of chroma),
    at the best of the given time shifts."""
    import librosa
    if y.ndim == 2:
        y = y.mean(axis=1)
    if sr != SR:
        y = librosa.resample(np.asarray(y, np.float32), orig_sr=sr, target_sr=SR)
    hop = 512
    C = librosa.feature.chroma_cqt(y=y, sr=SR, hop_length=hop, fmin=librosa.note_to_hz("C1"), n_octaves=6)
    T = C.shape[1]
    times = librosa.frames_to_time(np.arange(T), sr=SR, hop_length=hop)
    Cn = C / (np.linalg.norm(C, axis=0, keepdims=True) + 1e-9)
    best = 0.0
    for lag in lags:
        R = np.zeros((12, T))
        for n in notes:
            a, b = np.searchsorted(times, n[0] + lag), np.searchsorted(times, n[1] + lag)
            R[n[2] % 12, a:b] = 1
        act = R.sum(axis=0) > 0
        if act.sum() < 10:
            continue
        Rn = R[:, act] / np.linalg.norm(R[:, act], axis=0, keepdims=True)
        best = max(best, float((Cn[:, act] * Rn).sum(axis=0).mean()))
    return best
