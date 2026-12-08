"""Timbre labels: tables, feature extraction, stem mapping, track naming; full run if the model is installed."""
import numpy as np
import pytest

from suno2daw import timbre as T
from suno2daw.arrange import info_for, with_timbre


def test_text_embeddings_match_labels():
    t = T._load_text_emb()
    assert t.shape == (len(T.LABELS), 512)
    assert len({l[0] for l in T.LABELS}) == len(T.LABELS)


def test_candidates_exist():
    names = {l[0] for l in T.LABELS}
    cats = {l[3] for l in T.LABELS}
    for kind, (own, extra) in T.STEM_CANDIDATES.items():
        assert set(own) <= cats, kind
        assert set(extra) <= names, kind


def test_features_shape():
    y = np.random.default_rng(0).standard_normal(T.SR * 3).astype(np.float32) * 0.1
    f = T.features(y)
    assert f.shape == (1001, 64) and np.isfinite(f).all()


def test_active_chunks_skip_silence():
    sr = T.SR
    y = np.zeros(sr * 30, np.float32)
    y[sr * 5:sr * 17] = 0.2 * np.sin(2 * np.pi * 440 * np.arange(sr * 12) / sr)
    chunks, n = T._active_chunks(y)
    assert 11 <= n <= 13
    assert chunks[0][0] == 5 and sum(len(c) for _, c in chunks) // sr == n


def test_stem_type():
    assert T.stem_type("guitar#2") == "guitar" and T.stem_type("vocal") == "other"


def test_track_name_and_program():
    r = T.TimbreResult(stem="keys", name="Rhodes 电钢琴", english="Rhodes EP", gm=4)
    info = with_timbre(info_for("keys"), r)
    assert info["track"] == "Keyboard: Rhodes EP" and info["program"] == 4
    drums = with_timbre(info_for("drums"), T.TimbreResult(stem="drums", english="808 Drums", gm=None))
    assert drums["channel"] == 9 and drums["track"] == "Drums: 808 Drums"
    unsure = T.TimbreResult(stem="keys", english="X", gm=1, uncertain=True)
    assert with_timbre(info_for("keys"), unsure) == info_for("keys")


@pytest.mark.skipif(not T.available(), reason="timbre model not installed")
def test_identify_runs(tmp_path):
    import soundfile as sf
    sr = 48000
    t = np.arange(sr * 12) / sr
    y = sum(np.sin(2 * np.pi * 220 * k * t) / k for k in range(1, 8)) * 0.1
    p = tmp_path / "tone.wav"
    sf.write(p, y, sr)
    r = T.identify(str(p), "synth")
    assert r.candidates and abs(sum(c[1] for c in r.candidates) - 1) < 0.5 and r.name
