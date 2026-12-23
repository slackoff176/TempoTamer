"""Step-by-step results: each step must reach the UI before the job ends, in order, with the same
values as the final result, and the files it points at must already exist."""
import os
import threading

from pathlib import Path

import pytest
import soundfile as sf

from suno2daw.stream import run_streaming


def test_steps_arrive_before_the_job_ends():
    gate = threading.Event()

    def job(partial):
        partial("a", 1)
        partial("b", 2)
        gate.wait(5)                 # the job is still running when the steps are read
        return "result"

    it = run_streaming(job)
    assert next(it) == ("a", 1)
    assert next(it) == ("b", 2)
    gate.set()
    assert next(it) == ("done", "result")
    with pytest.raises(StopIteration):
        next(it)


def test_error_comes_after_the_steps_before_it():
    def job(partial):
        partial("a", 1)
        raise ValueError("boom")

    it = run_streaming(job)
    assert next(it) == ("a", 1)
    with pytest.raises(ValueError, match="boom"):
        next(it)


pytest.importorskip("librosa")
pytest.importorskip("python_stretch")
pytest.importorskip("pyloudnorm")
from suno2daw import testsong  # noqa: E402
from suno2daw.audiolock import lock_audio  # noqa: E402
from suno2daw.master import master_audio  # noqa: E402


def _recorder():
    got = []

    def partial(stage, data):
        if stage in ("audio", "outputs"):          # the file must already be there when announced
            paths = [data["path"]] if stage == "audio" else data["paths"]
            data = dict(data, exist=all(os.path.getsize(p) > 0 for p in paths))
        got.append((stage, data))
    return got, partial


@pytest.mark.parametrize("sr,ch", [(44100, 2), (48000, 1)])
def test_lock_steps(tmp_path, sr, ch):
    src = tmp_path / "song.wav"
    sf.write(src, testsong.render(sr=sr, channels=ch), sr)
    got, partial = _recorder()
    r = lock_audio(str(src), str(tmp_path / "out"), click=True, finer=False, partial=partial)
    stages = [s for s, _ in got]
    assert stages[0] == "tempo" and stages[-1] == "audio"
    assert stages.index("audio") > stages.index("tempo")
    d = dict(got)
    assert d["tempo"]["bpm"] == r.bpm
    assert d["audio"]["path"] == r.output and d["audio"]["exist"]
    if "key" in d:
        assert stages.index("key") < stages.index("audio")
        assert d["key"]["key"] == r.key and d["key"]["key_alt"] == r.key_alt
    else:
        assert not r.key


@pytest.mark.parametrize("sr,ch", [(44100, 2), (48000, 1)])
def test_master_steps(tmp_path, sr, ch):
    src = tmp_path / "song.wav"
    sf.write(src, testsong.render(sr=sr, channels=ch), sr)
    got, partial = _recorder()
    r = master_audio(str(src), str(tmp_path / "out"), presets=("stream", "loud"), style="balanced",
                     partial=partial)
    assert [s for s, _ in got] == ["style", "outputs"]
    d = dict(got)
    assert d["style"]["style"] == r.style
    assert d["outputs"]["paths"] == list(r.outputs.values()) and d["outputs"]["exist"]
    assert d["outputs"]["after"] == r.after


def test_master_steps_with_lock(tmp_path):
    from suno2daw.core import do_master
    src = tmp_path / "song.wav"
    sf.write(src, testsong.render(sr=44100), 44100)
    got, partial = _recorder()
    res = do_master(str(src), str(tmp_path / "out"), presets=("stream",), lock_first=True,
                    style="balanced", partial=partial)
    stages = [s for s, _ in got]
    assert stages[0] == "tempo" and stages[-2:] == ["style", "outputs"]
    assert "audio" not in stages                    # the intermediate locked file is not offered
    assert dict(got)["tempo"]["bpm"] == res.extra["bpm"]


def test_lock_page_fills_in_step_by_step(tmp_path):
    pytest.importorskip("gradio")
    from suno2daw import gui
    src = tmp_path / "song.wav"
    sf.write(src, testsong.render(sr=44100), 44100)
    frames = list(gui.on_lock(str(src), 0, gui._tr("自动"), True, progress=lambda *a, **k: None))
    assert len(frames) >= 3                         # empty page, at least one step, final
    assert all(len(f) == 8 for f in frames)
    assert "DAW" in frames[1][0] and "…" in frames[1][0]   # BPM shown while other cards still pending
    assert any(isinstance(f[1], str) and f[1].endswith(".wav") for f in frames[1:-1])  # download early
    final = frames[-1]
    assert isinstance(final[1], str) and final[2] and final[3]
    assert not any("tt-error" in str(x) for x in final)
    # the players start clean, B is the very file offered for download; the metronome is opt-in
    assert final[2] and "节拍器" not in Path(final[2]).name and final[3] == final[1]
    assert final[7]["clean"] != final[7]["click"]
    assert gui.on_metronome(final[7], True) == tuple(final[7]["click"])
    assert gui.on_metronome(final[7], False) == tuple(final[7]["clean"])


def test_players_have_no_download_button():
    """Players can hold comparison copies (metronome, matched loudness): never offer them as files."""
    gr = pytest.importorskip("gradio")
    from suno2daw import gui
    players = [b for b in gui.build().blocks.values() if isinstance(b, gr.Audio)]
    assert len(players) == 12
    for p in players:
        assert not (p.buttons if hasattr(p, "buttons") else p.show_download_button)
