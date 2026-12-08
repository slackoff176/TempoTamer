"""What does each stem *sound like*? Zero-shot timbre labels with CLAP.

Suno's stem names are broad ("Guitar", "Synth"); the actual sound may be a nylon guitar,
a synth pluck or a harp. This module compares each stem's audio with text descriptions of
~60 common timbres using LAION-CLAP (music checkpoint, CC0 weights; the audio encoder runs
as ONNX, the text side is precomputed in data/timbre_text.b64), restricted to timbres that
make sense for the stem type plus the ones it is commonly confused with.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

MODEL_NAME = "clap_music_audio_int8.onnx"
TEXT_EMB = Path(__file__).resolve().parent / "data" / "timbre_text.b64"


def _load_text_emb(path=TEXT_EMB):
    """Text embeddings stored as base64 float16 (plain text, so the repo has no binary data)."""
    import base64
    with open(path, encoding="ascii") as f:
        head = f.readline().split()
        raw = base64.b64decode("".join(f.read().split()))
    rows, cols = int(head[2]), int(head[3])
    return np.frombuffer(raw, dtype="<f2").reshape(rows, cols)
LOGIT_SCALE = 34.0          # exp(logit_scale_a) of the checkpoint (3.527)
SR = 48000

# (中文名, English short name for MIDI track names, CLAP prompt, category, GM program or None)
LABELS = [
    ("原声大钢琴", "Grand Piano", "an acoustic grand piano", "钢琴/键盘", 0),
    ("明亮流行钢琴", "Bright Piano", "a bright pop piano", "钢琴/键盘", 1),
    ("Rhodes 电钢琴", "Rhodes EP", "a Rhodes electric piano", "钢琴/键盘", 4),
    ("Wurlitzer 电钢琴", "Wurlitzer EP", "a Wurlitzer electric piano", "钢琴/键盘", 4),
    ("FM 电钢琴", "FM EP", "an FM DX7 electric piano", "钢琴/键盘", 5),
    ("Hammond 风琴", "Hammond Organ", "a Hammond organ", "钢琴/键盘", 16),
    ("教堂管风琴", "Pipe Organ", "a church pipe organ", "钢琴/键盘", 19),
    ("手风琴", "Accordion", "an accordion", "钢琴/键盘", 21),
    ("羽管键琴", "Harpsichord", "a harpsichord", "钢琴/键盘", 6),
    ("钢片琴 / 音乐盒", "Celesta / Music Box", "a celesta music box", "钢琴/键盘", 8),
    ("马林巴", "Marimba", "a marimba", "钢琴/键盘", 12),
    ("颤音琴", "Vibraphone", "a vibraphone", "钢琴/键盘", 11),
    ("尼龙弦古典吉他", "Nylon Guitar", "a nylon string classical guitar", "吉他", 24),
    ("钢弦民谣吉他", "Steel Acoustic Guitar", "a steel string acoustic guitar", "吉他", 25),
    ("干净电吉他", "Clean Electric Guitar", "a clean electric guitar", "吉他", 27),
    ("失真电吉他", "Distorted Guitar", "a distorted electric guitar", "吉他", 30),
    ("轻过载电吉他", "Crunch Guitar", "an overdriven crunchy electric guitar", "吉他", 29),
    ("爵士吉他", "Jazz Guitar", "a jazz guitar", "吉他", 26),
    ("滑棒吉他", "Slide Guitar", "a slide guitar", "吉他", 25),
    ("指弹电贝斯", "Finger Bass", "a fingered electric bass guitar", "贝斯", 33),
    ("拨片贝斯", "Pick Bass", "a picked electric bass", "贝斯", 34),
    ("合成器贝斯", "Synth Bass", "a synth bass", "贝斯", 38),
    ("808 贝斯", "808 Bass", "an 808 sub bass", "贝斯", 38),
    ("低音提琴", "Upright Bass", "an upright double bass", "贝斯", 32),
    ("弦乐组", "String Section", "an orchestral string section", "弦乐", 48),
    ("小提琴独奏", "Solo Violin", "a solo violin", "弦乐", 40),
    ("大提琴", "Cello", "a cello", "弦乐", 42),
    ("弦乐拨奏", "Pizzicato Strings", "pizzicato strings", "弦乐", 45),
    ("竖琴", "Harp", "a harp", "弦乐", 46),
    ("铜管组", "Brass Section", "a brass section", "管乐", 61),
    ("小号", "Trumpet", "a trumpet", "管乐", 56),
    ("长号 / 圆号", "Trombone / Horn", "a trombone or french horn", "管乐", 57),
    ("萨克斯", "Saxophone", "a saxophone", "管乐", 65),
    ("长笛", "Flute", "a flute", "管乐", 73),
    ("单簧管", "Clarinet", "a clarinet", "管乐", 71),
    ("合成器 Pad", "Synth Pad", "a warm synthesizer pad", "合成器", 89),
    ("合成器 Lead", "Synth Lead", "a synthesizer lead", "合成器", 81),
    ("合成器 Pluck", "Synth Pluck", "a plucky synth", "合成器", 84),
    ("合成器琶音", "Synth Arp", "an arpeggiated synthesizer", "合成器", 81),
    ("Supersaw", "Supersaw", "a supersaw trance synth", "合成器", 81),
    ("8-bit 芯片音", "8-bit Chiptune", "an 8-bit chiptune sound", "合成器", 80),
    ("合成铜管", "Synth Brass", "synth brass", "合成器", 62),
    ("合成弦乐", "Synth Strings", "synth strings", "合成器", 50),
    ("古筝", "Guzheng", "a guzheng Chinese zither", "中国风", 107),
    ("琵琶", "Pipa", "a pipa Chinese lute", "中国风", 105),
    ("二胡", "Erhu", "an erhu Chinese fiddle", "中国风", 110),
    ("笛子", "Dizi Flute", "a dizi Chinese bamboo flute", "中国风", 77),
    ("箫", "Xiao Flute", "a xiao Chinese vertical flute", "中国风", 77),
    ("扬琴", "Yangqin", "a yangqin hammered dulcimer", "中国风", 15),
    ("原声鼓组", "Acoustic Drums", "an acoustic drum kit", "鼓/打击乐", None),
    ("电子鼓机", "Drum Machine", "an electronic drum machine", "鼓/打击乐", None),
    ("808 鼓组", "808 Drums", "808 drums", "鼓/打击乐", None),
    ("Trap 鼓", "Trap Drums", "trap drums with hi-hat rolls", "鼓/打击乐", None),
    ("手鼓 / 拉丁打击乐", "Hand Percussion", "hand percussion and congas", "鼓/打击乐", None),
    ("响指", "Finger Snaps", "finger snaps", "鼓/打击乐", None),
    ("拍手", "Claps", "hand claps", "鼓/打击乐", None),
    ("沙锤 / 摇铃", "Shaker", "a shaker", "鼓/打击乐", None),
    ("铃鼓", "Tambourine", "a tambourine", "鼓/打击乐", None),
    ("人声合唱", "Choir", "a vocal choir", "其他", 52),
    ("人声切片", "Vocal Chops", "chopped vocal samples", "其他", 54),
    ("口哨", "Whistle", "whistling", "其他", 78),
]
TEMPLATES = ["the sound of {}", "{} playing", "a recording of {}", "a solo {} track"]

# stem type -> (own categories, extra timbres it is often confused with)
STEM_CANDIDATES = {
    "bass": (["贝斯"], []),
    "drums": (["鼓/打击乐"], []),
    "perc": (["鼓/打击乐"], ["马林巴", "颤音琴"]),
    "guitar": (["吉他"], ["合成器 Pluck", "竖琴", "古筝", "琵琶", "扬琴", "马林巴", "Rhodes 电钢琴"]),
    "keys": (["钢琴/键盘"], ["合成器 Pad", "合成器 Pluck", "合成器琶音", "合成弦乐"]),
    "synth": (["合成器"], ["Rhodes 电钢琴", "FM 电钢琴", "Hammond 风琴", "人声切片", "钢片琴 / 音乐盒"]),
    "strings": (["弦乐"], ["合成弦乐", "合成器 Pad", "二胡"]),
    "brass": (["管乐"], ["合成铜管"]),
    "woodwind": (["管乐"], ["笛子", "箫"]),
    "fx": (["钢琴/键盘", "吉他", "弦乐", "管乐", "合成器", "中国风", "其他"], []),
    "other": (["钢琴/键盘", "吉他", "弦乐", "管乐", "合成器", "中国风", "其他"], []),
}


# ------------------------------------------------------------------ model files
def model_candidates() -> list[Path]:
    from . import beat_onnx
    return [p.with_name(MODEL_NAME) for p in beat_onnx.model_candidates()]


def find_model() -> Path | None:
    for p in model_candidates():
        if p.is_file() and p.stat().st_size > 10_000_000:
            return p
    return None


def available() -> bool:
    try:
        import onnxruntime  # noqa: F401
    except Exception:
        return False
    return find_model() is not None and TEXT_EMB.is_file()


_SESSION = None
_TEXT = None
_MEL = None


def _session():
    global _SESSION
    if _SESSION is None:
        import onnxruntime as ort
        p = find_model()
        if p is None:
            raise FileNotFoundError("音色识别模型不存在：" + MODEL_NAME)
        _SESSION = ort.InferenceSession(str(p), providers=["CPUExecutionProvider"])
    return _SESSION


def _text():
    global _TEXT
    if _TEXT is None:
        t = _load_text_emb().astype(np.float32)
        if t.shape[0] != len(LABELS):
            raise ValueError("timbre_text.b64 does not match LABELS")
        _TEXT = t / np.linalg.norm(t, axis=1, keepdims=True)
    return _TEXT


def features(y48: np.ndarray) -> np.ndarray:
    """(1001, 64) log-mel like ClapFeatureExtractor (rand_trunc + repeatpad), from <=10 s at 48 kHz."""
    import librosa
    global _MEL
    if _MEL is None:
        _MEL = librosa.filters.mel(sr=SR, n_fft=1024, n_mels=64, fmin=50, fmax=14000, htk=False, norm="slaney")
    n = 10 * SR
    y = np.asarray(y48, np.float64)[:n]
    if len(y) < n:
        y = np.tile(y, int(n // max(len(y), 1)))
        y = np.pad(y, (0, n - len(y)))
    S = np.abs(librosa.stft(y, n_fft=1024, hop_length=480, window="hann", center=True, pad_mode="reflect")) ** 2
    return (10 * np.log10(np.maximum(_MEL @ S, 1e-10))).T.astype(np.float32)


def embed(chunks: list) -> np.ndarray:
    sess = _session()
    out = []
    for i in range(0, len(chunks), 4):
        x = np.stack([features(c) for c in chunks[i:i + 4]])[:, None]
        out.append(sess.run(None, {"feats": x})[0])
    return np.concatenate(out)


# ------------------------------------------------------------------ analysis
@dataclass
class TimbreResult:
    stem: str                                  # stem type key, e.g. "guitar"
    name: str = ""                             # display: "尼龙弦古典吉他" or "A / B" or "不确定"
    english: str = ""                          # for MIDI track names
    gm: int | None = None
    candidates: list = field(default_factory=list)   # [(中文名, probability)]
    changes: list = field(default_factory=list)      # [(start_sec, 中文名)] sections that sound different
    active_seconds: int = 0
    uncertain: bool = False
    silent: bool = False


def _active_chunks(y, sr=SR, win=10):
    n = len(y) // sr
    if n == 0:
        return [], 0
    r = np.sqrt((y[:n * sr].reshape(n, sr) ** 2).mean(axis=1) + 1e-12)
    thr = max(10 ** (-50 / 20), r.max() * 10 ** (-20 / 20))
    act = [i for i in range(n) if r[i] > thr]
    groups, cur = [], []
    for i in act:
        if cur and (i != cur[-1] + 1 or len(cur) >= win):
            groups.append(cur)
            cur = []
        cur.append(i)
    if cur:
        groups.append(cur)
    chunks = [(g[0], np.concatenate([y[i * sr:(i + 1) * sr] for i in g])) for g in groups if len(g) >= 2]
    return chunks, len(act)


def stem_type(key: str) -> str:
    k = key.split("#")[0]
    return k if k in STEM_CANDIDATES else "other"


def identify(audio_path: str, stem_key: str = "other") -> TimbreResult:
    from .audio_tools import load_audio
    import librosa
    kind = stem_type(stem_key)
    res = TimbreResult(stem=kind)
    a, sr = load_audio(audio_path)
    y = a.mean(axis=1) if a.ndim == 2 else a
    if sr != SR:
        y = librosa.resample(np.asarray(y, np.float32), orig_sr=sr, target_sr=SR)
    chunks, res.active_seconds = _active_chunks(np.asarray(y, np.float32))
    if not chunks:
        res.silent, res.name = True, "几乎没有声音"
        return res
    cats, extra = STEM_CANDIDATES[kind]
    idx = [i for i, l in enumerate(LABELS) if l[3] in cats or l[0] in extra]
    E = embed([c for _, c in chunks])
    S = LOGIT_SCALE * E @ _text()[idx].T
    P = np.exp(S - S.max(axis=1, keepdims=True))
    P /= P.sum(axis=1, keepdims=True)
    w = np.array([len(c) for _, c in chunks], float)
    pm = (P * (w / w.sum())[:, None]).sum(axis=0)
    order = np.argsort(pm)[::-1]
    top = [idx[i] for i in order[:3]]
    res.candidates = [(LABELS[j][0], round(float(pm[i]), 3)) for j, i in zip(top, order[:3])]
    p1, p2 = float(pm[order[0]]), float(pm[order[1]])
    best = LABELS[top[0]]
    res.gm, res.english = best[4], best[1]
    if p1 >= 0.45 and p1 - p2 >= 0.15:
        res.name = best[0]
    elif p1 >= 0.25:
        res.name = f"{best[0]} / {LABELS[top[1]][0]}"
        res.english = f"{best[1]} / {LABELS[top[1]][1]}"
    else:
        res.name, res.uncertain = f"不确定（{best[0]} / {LABELS[top[1]][0]}）", True
    shown = {LABELS[top[0]][0], LABELS[top[1]][0]} if " / " in res.name else {best[0]}
    # a section "sounds different" if two neighbouring chunks agree (p >= 0.5) or one is sure (p >= 0.7)
    labs = []
    for p in P:
        j = int(np.argmax(p))
        labs.append((LABELS[idx[j]][0], float(p[j])))
    last = None
    for k, ((t0, _), (lab, p)) in enumerate(zip(chunks, labs)):
        if lab in shown or p < 0.5:
            last = None
            continue
        nb = any(0 <= m < len(labs) and labs[m][0] == lab and labs[m][1] >= 0.5 for m in (k - 1, k + 1))
        if (nb or p >= 0.7) and lab != last:
            res.changes.append((int(t0), lab))
        last = lab if (nb or p >= 0.7) else None
    return res


def fmt_time(t: int) -> str:
    return f"{t // 60}:{t % 60:02d}"


def describe(r: TimbreResult) -> str:
    if r.silent:
        return "几乎没有声音"
    s = f"听感：{r.name}"
    if len(r.candidates) > 1 and " / " not in r.name:
        s += f"（其次：{r.candidates[1][0]}）"
    if r.changes:
        s += "；" + "，".join(f"{fmt_time(t)} 附近像 {lab}" for t, lab in r.changes[:4])
    return s
