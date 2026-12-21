"""The same song must give the same answers whatever the file looks like.

Sample rate (22.05 / 44.1 / 48 kHz), mono or stereo, WAV / FLAC / MP3: none of these may change
the detected tempo, key, loudness or stem balance. This class of check catches mix-ups between
the analysis copy of the audio and the original (a real bug once halved every chorus position).
"""
import numpy as np
import pytest
import soundfile as sf

from suno2daw import core, keydetect, master, stemmix, testsong
from suno2daw.audio_tools import SR, load_audio, to_mono

VARIANTS = [(22050, 1), (44100, 2), (48000, 2)]


def _song(tmp_path, sr, ch, fmt="wav"):
    p = tmp_path / f"song_{sr}_{ch}.{fmt}"
    sf.write(str(p), testsong.render(sr, ch), sr)
    return str(p)


@pytest.mark.parametrize("sr,ch", VARIANTS)
def test_key_same_at_any_rate(sr, ch):
    y = testsong.render(sr, ch)
    assert keydetect.detect_key(to_mono(y, sr), SR).name.startswith(testsong.KEY_NAME)


@pytest.mark.parametrize("sr,ch", [(22050, 1), (48000, 2)])
def test_lock_tempo_same_at_any_rate(tmp_path, sr, ch):
    r = core.do_lock(_song(tmp_path, sr, ch), str(tmp_path / "lock"), click=False)
    assert abs(r.bpm - testsong.BPM) < 0.6
    out, osr = load_audio(r.path)
    assert osr == sr and np.isfinite(out).all()
    assert abs(len(out) / osr - testsong.SECONDS) < 3.0


@pytest.mark.parametrize("sr,ch", [(22050, 1), (48000, 2)])
def test_master_hits_target_for_mono_and_stereo(tmp_path, sr, ch):
    src = _song(tmp_path, sr, ch)
    r = core.do_master(src, str(tmp_path / "m"), presets=("stream", "loud"), style="balanced")
    assert len(r.outputs) == 2
    for path, target in zip(r.outputs, (-14.0, -10.0)):
        z, zsr = load_audio(path)
        assert zsr == sr and z.shape[1] == 2 and np.isfinite(z).all()
        assert abs(len(z) / zsr - testsong.SECONDS) < 0.05
        assert abs(master.loudness(z, zsr) - target) < 0.5
        assert master.true_peak_db(z) <= -0.9


def test_stem_balance_same_at_any_rate(tmp_path):
    gains = {}
    for sr in (44100, 48000):
        d = tmp_path / str(sr)
        d.mkdir()
        paths = []
        for name, y in testsong.render_stems(sr).items():
            if name == "drums":
                y = y * 3.0          # make one stem clearly too loud so there is something to fix
            p = d / f"song ({name.capitalize()}).wav"
            sf.write(str(p), y, sr)
            paths.append(str(p))
        r = stemmix.balance_stems(paths, str(d / "out"))
        gains[sr] = {s.kind: s.gain_db for s in r.stems}
        mix, msr = load_audio(r.mix_path)
        assert msr == sr and np.isfinite(mix).all() and np.max(np.abs(mix)) <= 1.0
    assert gains[44100].keys() == gains[48000].keys()
    for k in gains[44100]:
        assert abs(gains[44100][k] - gains[48000][k]) < 0.6, (k, gains)
    assert gains[44100]["drums"] < -1.0       # the loud drums were turned down


@pytest.mark.parametrize("fmt", ["flac", "mp3"])
def test_formats_load_the_same(tmp_path, fmt):
    ref, rsr = load_audio(_song(tmp_path, 44100, 2, "wav"))
    y, ysr = load_audio(_song(tmp_path, 44100, 2, fmt))
    assert ysr == rsr and y.shape[1] == 2
    assert abs(len(y) - len(ref)) < 0.1 * rsr       # mp3 may pad a few ms
