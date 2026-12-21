"""Genre recognition and the automatic mastering choice.

Uses the same CLAP audio model as timbre recognition, compared against precomputed text
embeddings of genre descriptions (suno2daw/data/genre_text.b64). The recognised genre, plus a
few measurements of the song itself (dynamics, brightness, stereo width), pick a mastering style
and strength, with the reasons written out in plain words.
"""
from __future__ import annotations

from .i18n import tr as _tr

from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from . import timbre as T

TEXT_EMB = Path(__file__).resolve().parent / "data" / "genre_text.b64"
TEMPLATES = ["{}", "this is {}", "a recording of {}"]

# (中文, CLAP descriptions, mastering style, base strength). Several descriptions per genre, and the
# style is chosen by adding up the probabilities of all genres that map to it, which is far more
# robust than trusting the single top genre.
GENRES = [
    (_tr("流行"), ["pop music", "a mainstream pop song with vocals"], "balanced", 1.0),
    (_tr("流行抒情"), ["a slow emotional pop ballad with vocals", "a sad love ballad"], "vintage", 0.8),
    (_tr("钢琴独奏"), ["solo piano music", "a piano solo piece with no other instruments"], "balanced", 0.4),
    (_tr("古典 / 管弦"), ["classical orchestral music", "an orchestra playing classical music"], "epic", 0.7),
    (_tr("电影配乐"), ["epic cinematic film score", "movie soundtrack music"], "epic", 1.0),
    (_tr("氛围"), ["ambient atmospheric soundscape music", "drone ambient music"], "airy", 1.0),
    ("Lo-fi", ["lo-fi hip hop beats", "chill lofi beat with vinyl crackle"], "vintage", 1.0),
    (_tr("R&B / 灵魂乐"), ["r&b soul music", "smooth rnb song with groove"], "vintage", 0.9),
    (_tr("爵士"), ["jazz music", "jazz band with saxophone and upright bass"], "balanced", 0.45),
    (_tr("民谣 / 原声"), ["acoustic folk song with acoustic guitar", "singer songwriter acoustic music"], "balanced", 0.5),
    (_tr("嘻哈 / 说唱"), ["hip hop rap music", "rapper rapping over a beat"], "impact", 1.0),
    ("Trap", ["trap music with 808 bass and hi hats"], "impact", 1.1),
    (_tr("电子舞曲 EDM"), ["edm electronic dance music", "festival edm drop"], "full", 1.0),
    ("House / Techno", ["house music four on the floor", "techno club music"], "impact", 1.0),
    (_tr("摇滚"), ["rock music with electric guitars and drums", "rock band"], "full", 1.0),
    (_tr("金属"), ["heavy metal music with distorted guitars"], "full", 0.9),
    (_tr("City Pop / 复古"), ["80s city pop", "retro 80s funk pop"], "vintage", 1.0),
    (_tr("合成器流行"), ["synthpop with synthesizers"], "crisp", 1.0),
    (_tr("中国风 / 民乐"), ["chinese traditional music with guzheng and erhu"], "airy", 0.9),
    (_tr("乡村"), ["country music"], "balanced", 0.5),
    (_tr("Lounge / 轻音乐"), ["lounge music", "easy listening background music"], "balanced", 0.45),
]

STYLE_LABEL = {"balanced": _tr("均衡"), "full": _tr("饱满"), "crisp": _tr("透亮"), "vintage": _tr("复古"),
               "impact": _tr("冲击"), "airy": _tr("空灵"), "epic": _tr("史诗")}


def available() -> bool:
    return T.available() and TEXT_EMB.is_file()


_TEXT = None


def _text():
    global _TEXT
    if _TEXT is None:
        t = T._load_text_emb(TEXT_EMB).astype(np.float32)
        if t.shape[0] != len(GENRES):
            raise ValueError("genre_text.b64 does not match GENRES")
        _TEXT = t / np.linalg.norm(t, axis=1, keepdims=True)
    return _TEXT


@dataclass
class Advice:
    genres: list = field(default_factory=list)      # [(中文, probability)] top 3
    style: str = "balanced"
    strength: float = 1.0
    reasons: list = field(default_factory=list)
    measures: dict = field(default_factory=dict)

    @property
    def style_label(self) -> str:
        return STYLE_LABEL.get(self.style, self.style)

    def line(self) -> str:
        g = _tr('、').join(f"{n} {p:.0%}" for n, p in self.genres[:2])
        return _tr("听起来像：{0} → 推荐「{1}」，强度 {2:.1f}。", g, self.style_label, self.strength) + "".join(self.reasons)


def measure(x: np.ndarray, sr: int) -> dict:
    """Dynamics, brightness and stereo width of a (samples x 2) song."""
    from .master import third_octave_spectrum, REF_TARGET, REF_CENTRES
    mono = x.mean(axis=1)
    rms = np.sqrt((mono ** 2).mean()) + 1e-12
    # crest on 3 s windows' 95th percentile peak vs RMS: high = dynamic / sparse
    crest = 20 * np.log10(np.percentile(np.abs(mono), 99.9) / rms)
    spec = third_octave_spectrum(mono, sr)
    hi = (REF_CENTRES >= 4000) & (REF_CENTRES <= 12000)
    lo = REF_CENTRES <= 100
    bright = float(np.nanmean(spec[hi] - REF_TARGET[hi]))
    bass = float(np.nanmean(spec[lo] - REF_TARGET[lo]))
    m, s = (x[:, 0] + x[:, 1]) / 2, (x[:, 0] - x[:, 1]) / 2
    width = 10 * np.log10((s ** 2).mean() / ((m ** 2).mean() + 1e-12) + 1e-12)
    return dict(crest=round(float(crest), 1), bright=round(bright, 1), bass=round(bass, 1),
                width=round(float(width), 1))


def classify(x: np.ndarray, sr: int, n_chunks: int = 6) -> list:
    """[(中文, probability)] for the whole song, from up to n_chunks 10-second excerpts."""
    import librosa
    mono = x.mean(axis=1)
    y = librosa.resample(np.asarray(mono, np.float32), orig_sr=sr, target_sr=T.SR) if sr != T.SR else mono
    n = len(y) // (10 * T.SR)
    if n == 0:
        chunks = [y]
    else:
        starts = np.linspace(0, n - 1, min(n, n_chunks)).astype(int)
        chunks = [y[s * 10 * T.SR:(s + 1) * 10 * T.SR] for s in starts]
    E = T.embed(chunks)
    S = T.LOGIT_SCALE * E @ _text().T
    P = np.exp(S - S.max(axis=1, keepdims=True))
    P /= P.sum(axis=1, keepdims=True)
    pm = P.mean(axis=0)
    order = np.argsort(pm)[::-1]
    return [(GENRES[i][0], round(float(pm[i]), 3)) for i in order]


def advise(x: np.ndarray, sr: int) -> Advice:
    """Pick a style and strength for this song, with reasons."""
    adv = Advice(measures=measure(x, sr))
    m = adv.measures
    try:
        adv.genres = classify(x, sr) if available() else []
    except Exception:
        adv.genres = []
    if adv.genres:
        info = {g[0]: g for g in GENRES}
        score, wsum = {}, {}
        for name, p in adv.genres:
            st, k = info[name][2], info[name][3]
            score[st] = score.get(st, 0) + p
            wsum[st] = wsum.get(st, 0) + p * k
        best = max(score, key=score.get)
        adv.style, adv.strength = best, wsum[best] / score[best]
        adv.genres = adv.genres[:3]
        if score[best] < 0.3:                # unsure: stay neutral
            adv.style, adv.strength = "balanced", 1.0
            adv.reasons.append(_tr("曲风不太好判断，用最稳妥的「均衡」。"))
    else:
        adv.reasons.append(_tr("没有曲风识别模型，按歌曲本身的特点判断。"))
        adv.style = "balanced"
        if m["crest"] > 14:
            adv.strength = 0.5
    # the song's own character adjusts the choice
    if m["crest"] > 14:
        adv.strength = min(adv.strength, 0.7)
        if adv.style in ("full", "impact"):
            adv.style = "balanced"
        adv.reasons.append(_tr("动态很大（安静和响的部分差得多），处理放轻，免得压扁。"))
    if m["bright"] < -6 and adv.style == "vintage":
        adv.strength = min(adv.strength, 0.6)
        adv.reasons.append(_tr("原曲高频已经偏暗，「复古」只用一点。"))
    if m["bright"] > 4 and adv.style in ("crisp", "full"):
        adv.strength = min(adv.strength, 0.7)
        adv.reasons.append(_tr("原曲已经很亮，提亮放轻，避免刺耳。"))
    if m["width"] > -6 and adv.style in ("airy", "epic"):
        adv.strength = min(adv.strength, 0.7)
        adv.reasons.append(_tr("原曲立体声已经很宽，扩展放轻，手机外放不发虚。"))
    if m["bass"] > 5 and adv.style in ("impact", "epic"):
        adv.strength = min(adv.strength, 0.7)
        adv.reasons.append(_tr("原曲低频已经很多，低频加强放轻。"))
    adv.strength = round(float(np.clip(adv.strength, 0.3, 1.5)), 1)
    return adv


def check(orig: np.ndarray, out: np.ndarray, sr: int) -> list:
    """Plain-word warnings when a rendered version may sound worse than intended
    (both inputs at the same loudness)."""
    from .master import third_octave_spectrum, REF_CENTRES
    w = []
    so, sm = third_octave_spectrum(orig.mean(axis=1), sr), third_octave_spectrum(out.mean(axis=1), sr)
    d = sm - so
    hi = (REF_CENTRES >= 5000) & (REF_CENTRES <= 12000)
    lo = REF_CENTRES <= 90
    if np.nanmean(d[hi]) > 9:
        w.append(_tr("高频比原曲亮很多，可能刺耳"))
    if np.nanmean(d[lo]) > 6:
        w.append(_tr("低频比原曲多很多，小音箱可能发轰"))
    oo = measure(orig, sr)
    mo = measure(out, sr)
    if oo["crest"] - mo["crest"] > 4.5:
        w.append(_tr("动态被压得比较扁"))
    if mo["width"] > -4 and mo["width"] - oo["width"] > 2:
        w.append(_tr("立体声很宽，手机外放可能发虚"))
    return w
