"""Mastering: loudness targets, true peak, drum rebalance keeps attacks, pan narrowing, EQ limits."""
import numpy as np
import pytest

pytest.importorskip("librosa")
pytest.importorskip("pyloudnorm")
from suno2daw import master as M  # noqa: E402

SR = 44100


def _song(dur=12.0, left_guitar=False):
    rng = np.random.default_rng(0)
    n = int(SR * dur)
    t = np.arange(n) / SR
    pad = 0.2 * np.sin(2 * np.pi * 220 * t) + 0.1 * np.sin(2 * np.pi * 330 * t)
    x = np.stack([pad, pad], 1)
    tt = np.arange(int(0.2 * SR)) / SR
    kick = np.sin(2 * np.pi * (60 + 80 * np.exp(-tt * 30)) * tt) * np.exp(-tt * 12)
    snare = rng.standard_normal(len(tt)) * np.exp(-tt * 25) * 0.6
    for i, b in enumerate(np.arange(0.25, dur - 0.3, 0.5)):
        j = int(b * SR)
        d = kick if i % 2 == 0 else snare
        x[j:j + len(d)] += d[:, None] * 0.8
    if left_guitar:
        for k in range(int(dur * 4)):
            s = int(k * 0.25 * SR)
            seg = tt[:min(len(tt), n - s)]
            x[s:s + len(seg), 0] += 0.3 * np.sin(2 * np.pi * 392 * seg) * np.exp(-seg * 10)
    return (x * 0.3).astype(np.float32)


@pytest.mark.parametrize("lufs,ceil", [(-14, -1.0), (-10, -1.5)])
def test_finish_hits_target(lufs, ceil):
    x = _song()
    y, _, _ = M.finish(x, SR, lufs, ceil)
    assert abs(M.loudness(y, SR) - lufs) < 0.5
    assert M.true_peak_db(y) <= ceil + 0.3


def test_drum_rebalance_lowers_body():
    x = _song()
    t = np.arange(len(x)) / SR
    p = 0.3 * (0.2 * np.sin(2 * np.pi * 220 * t) + 0.1 * np.sin(2 * np.pi * 330 * t))
    pad = np.stack([p, p], 1)
    y = M.process_tone(x, SR, drum_db=-6.0, pan_amount=0.0, eq_db=None)
    from scipy.signal import butter, sosfilt
    lp = butter(4, 2000, fs=SR, output="sos")
    e = lambda s: np.sum(sosfilt(lp, s.mean(1)) ** 2)  # noqa: E731
    assert 10 * np.log10(e(y - pad) / e(x - pad)) < -1.5      # the drum part got quieter
    assert np.isfinite(y).all() and len(y) == len(x)


def test_pan_narrowing_brings_left_guitar_to_right():
    x = _song(left_guitar=True)
    base = _song(left_guitar=False)
    y = M.process_tone(x, SR, drum_db=0.0, pan_amount=0.6, eq_db=None)
    yb = M.process_tone(base, SR, drum_db=0.0, pan_amount=0.6, eq_db=None)
    right_gain = np.sum((y[:, 1] - yb[:, 1]) ** 2)
    assert right_gain > 0                      # guitar now also in the right channel


def test_eq_curve_limits():
    flat = M.REF_TARGET.copy()
    assert np.allclose(M.eq_curve(flat), 0, atol=1e-6)          # matching song: no change
    bright = M.REF_TARGET + np.where(M.REF_CENTRES > 6000, 12.0, 0.0)
    c = M.eq_curve(bright, strength=0.5, max_db=4.0)
    assert c[M.REF_CENTRES > 8000].max() < 0 and c.min() >= -4.0 - 1e-9


def test_auto_drum():
    assert M.auto_drum_db(-10.0) == 0.0
    assert M.auto_drum_db(-6.1) <= -5.5
    assert M.auto_drum_db(-3.0) == -6.0


def test_styles_and_user_eq_curves():
    from suno2daw.master import REF_CENTRES, STYLES, band_curve, user_eq_curve
    c = user_eq_curve(3, 0, -3)
    assert c[0] > 2.5 and c[-1] < -2.5 and abs(c[np.argmin(abs(REF_CENTRES - 1000))]) < 0.2
    for key, st in STYLES.items():
        assert st["label"] and st["desc"]
        assert np.all(np.abs(band_curve(st["eq"])) <= 7.0), key


def test_reference_eq_moves_toward_reference():
    from suno2daw.master import ref_eq_curve
    spec = np.zeros(28)
    ref = np.zeros(28)
    ref[20:] = 4.0                                   # reference brighter above ~3 kHz
    c = ref_eq_curve(spec, ref, strength=1.0)
    assert c[24] > 2.0 and abs(c[10]) < 0.1


def test_loudest_window_finds_loud_part():
    from suno2daw.master import loudest_window
    sr = 1000
    y = np.r_[0.01 * np.ones(60 * sr), 0.5 * np.ones(30 * sr), 0.01 * np.ones(60 * sr)]
    assert abs(loudest_window(y, sr, 30) - 60) <= 1


def test_fx_chain_runs_and_split_is_lossless():
    from suno2daw import fx
    from suno2daw.master import STYLES
    sr = 22050
    rng = np.random.default_rng(1)
    x = (0.2 * rng.standard_normal((sr * 2, 2))).astype(np.float32)
    lo, mi, hi = fx.split3(x, sr)
    assert np.allclose(lo + mi + hi, x, atol=1e-6)
    for key, st in STYLES.items():
        y = fx.chain(x, sr, st["fx"], 1.0)
        assert y.shape == x.shape and np.isfinite(y).all(), key


def _too_alike(styles):
    """Pairs of styles a listener can hardly tell apart: tone within 2.5 dB everywhere in
    300 Hz-4 kHz (what earbuds and phones play), stereo width within 0.5, and the same strong
    signature effects. "Wide" vs "Cinema" and "Natural" vs "General" (v1.1) failed this by ear."""
    import itertools
    from suno2daw.master import REF_CENTRES, band_curve
    band = (REF_CENTRES >= 300) & (REF_CENTRES <= 4000)

    def signature(fx):
        strong = {"parallel": fx.get("parallel", 0) >= 0.5, "transient": abs(fx.get("transient", 0)) >= 0.5,
                  "tape": fx.get("tape", 0) >= 0.5, "reverb": fx.get("reverb", (0, 0))[0] >= 0.2}
        return {k for k, on in strong.items() if on}

    def width(fx):
        return float(np.mean(fx.get("imager", (1, 1, 1))[1:]))

    bad = []
    for a, b in itertools.combinations(styles, 2):
        sa, sb = styles[a], styles[b]
        tone = np.max(np.abs(band_curve(sa["eq"])[band] - band_curve(sb["eq"])[band]))
        if tone < 2.5 and abs(width(sa["fx"]) - width(sb["fx"])) < 0.5 and signature(sa["fx"]) == signature(sb["fx"]):
            bad.append((a, b))
    return bad


def test_styles_are_audibly_different():
    from suno2daw.master import STYLES
    assert not _too_alike(STYLES)


def test_old_style_names_still_work():
    from suno2daw.master import OLD_STYLE_NAMES, STYLES
    assert all(v in STYLES for v in OLD_STYLE_NAMES.values())
    assert not set(OLD_STYLE_NAMES) & set(STYLES)
