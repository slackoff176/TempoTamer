import numpy as np

from suno2daw.stemmix import MAX_BOOST, MAX_CUT, plan_gains


def test_outliers_fixed_balanced_left_alone():
    # vocal -20, drums 6 dB too loud, bass about right, guitar way too quiet
    g = plan_gains([("vocal", -20.0), ("drums", -15.5), ("bass", -24.0), ("guitar", -40.0)])
    assert g[0] == 0.0 or abs(g[0]) < 1.0
    assert g[1] < -2.5                      # loud drums come down
    assert abs(g[2]) < 0.5                  # bass within tolerance: untouched
    assert 0 < g[3] <= MAX_BOOST            # quiet guitar up, but boost capped


def test_strength_zero_and_silent_stems():
    assert plan_gains([("vocal", -20.0), ("drums", -10.0)], strength=0.0) == [0.0, 0.0]
    g = plan_gains([("vocal", -20.0), ("fx", -np.inf)])
    assert g[1] == 0.0
    assert all(-MAX_CUT <= x <= MAX_BOOST for x in plan_gains([("vocal", -5.0), ("drums", -60.0)]))


def test_stem_names_with_underscores():
    from suno2daw.core import guess_instrument
    assert guess_instrument("rnb_suno___Vocals_.wav") == "vocal"
    assert guess_instrument("rnb_suno__Edit___Backing_Vocals_.wav") == "backing"
    assert guess_instrument("song (Edit) (Bass) (1).wav") == "bass"


def test_clarity_curve_cuts_mud_never_boosts_lows():
    from suno2daw.master import REF_CENTRES, REF_TARGET
    from suno2daw.stemmix import clarity_curve
    muddy = REF_TARGET.copy()
    muddy[REF_CENTRES < 400] += 10                  # big low-end pile-up
    muddy[(REF_CENTRES > 1200) & (REF_CENTRES < 5000)] -= 6
    c = clarity_curve(muddy, has_vocal=True)
    assert c[REF_CENTRES < 300].min() < -4
    assert c[REF_CENTRES < 1000].max() <= 0.01
    assert c[(REF_CENTRES >= 1000) & (REF_CENTRES <= 5000)].max() <= 0.8   # smoothing only


def test_mix_named_after_the_song_not_one_stem():
    from suno2daw.stemmix import song_title
    names = ["x/rnb (Edit) (Backing Vocals).wav", "x/rnb (Edit) (Bass).wav", "x/rnb (Vocals).wav"]
    assert song_title(names) == "rnb"
    assert song_title(["归墟 (Edit) (Bass).wav"]) == "归墟"
    assert song_title(["a/drums.wav", "a/bass.wav"]) == "song"
