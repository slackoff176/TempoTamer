import numpy as np
import pytest

from suno2daw import genre


def test_genre_table_matches_embeddings():
    if not genre.TEXT_EMB.is_file():
        pytest.skip("no embeddings")
    assert genre._text().shape == (len(genre.GENRES), 512)
    assert all(g[2] in genre.STYLE_LABEL for g in genre.GENRES)


def test_check_flags_harsh_and_boomy():
    sr = 22050
    rng = np.random.default_rng(0)
    x = (0.1 * rng.standard_normal((sr * 6, 2))).astype(np.float32)
    from scipy.signal import butter, sosfilt
    dark = sosfilt(butter(4, 3000, "lowpass", fs=sr, output="sos"), x, axis=0)
    assert genre.check(dark, dark, sr) == []
    assert any("高频" in w for w in genre.check(dark, x, sr))


def test_advise_without_model_still_answers(monkeypatch):
    monkeypatch.setattr(genre, "available", lambda: False)
    sr = 22050
    x = (0.1 * np.random.default_rng(1).standard_normal((sr * 12, 2))).astype(np.float32)
    a = genre.advise(x, sr)
    assert a.style in genre.STYLE_LABEL and 0.3 <= a.strength <= 1.5
