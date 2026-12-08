"""Beat This! beat tracker running on onnxruntime + numpy (no PyTorch).

Re-implements the preprocessing, chunked inference and "minimal"
postprocessing of the official `beat_this` package (CPJKU, MIT license),
so results match the original model to within float rounding.

Model: Beat This! "final0" checkpoint (MIT), exported to ONNX.
Paper: Foscarin, Schlüter, Widmer — "Beat This! Accurate Beat Tracking
Without DBN Postprocessing", ISMIR 2024.
"""
from __future__ import annotations

import os
from pathlib import Path

import numpy as np

MODEL_NAME = "beat_this_final0.onnx"
MODEL_SHA256 = None  # filled in by fetch_model if a checksum file is present


def model_url(name: str = MODEL_NAME) -> str:
    """Download address for a model file: env TT_BEATTHIS_URL (Beat This only), else
    models/model_url.txt -- lines "file-name = url", or a bare URL meaning the Beat This model."""
    if name == MODEL_NAME and os.environ.get("TT_BEATTHIS_URL"):
        return os.environ["TT_BEATTHIS_URL"].strip()
    f = Path(__file__).resolve().parent / "models" / "model_url.txt"
    if f.is_file():
        for line in f.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            if "=" in line and not line.lower().startswith("http"):
                k, v = (x.strip() for x in line.split("=", 1))
                if k == name:
                    return v
            elif name == MODEL_NAME:
                return line
    return ""


SR = 22050
N_FFT = 1024
HOP = 441
FPS = 50
F_MIN, F_MAX, N_MELS = 30.0, 11000.0, 128
CHUNK, BORDER = 1500, 6


# ---------------------------------------------------------------- model file
def model_candidates() -> list[Path]:
    here = Path(__file__).resolve().parent
    c = []
    if os.environ.get("TT_BEATTHIS_MODEL"):
        c.append(Path(os.environ["TT_BEATTHIS_MODEL"]))
    c += [
        here / "models" / MODEL_NAME,
        here.parent / "models" / MODEL_NAME,
        here.parent.parent / "_models" / MODEL_NAME,
        Path.home() / ".cache" / "tempotamer" / MODEL_NAME,
    ]
    return c


def find_model() -> Path | None:
    for p in model_candidates():
        if p.is_file() and p.stat().st_size > 10_000_000:
            return p
    return None


def available() -> bool:
    try:
        import onnxruntime  # noqa: F401
        import soxr  # noqa: F401
    except Exception:
        return False
    return find_model() is not None


# ------------------------------------------------------------ preprocessing
def _hz_to_mel_slaney(f):
    f = np.asarray(f, dtype=np.float64)
    f_sp = 200.0 / 3
    min_log_hz = 1000.0
    min_log_mel = min_log_hz / f_sp
    logstep = np.log(6.4) / 27.0
    return np.where(f >= min_log_hz,
                    min_log_mel + np.log(np.maximum(f, 1e-10) / min_log_hz) / logstep,
                    f / f_sp)


def _mel_to_hz_slaney(m):
    m = np.asarray(m, dtype=np.float64)
    f_sp = 200.0 / 3
    min_log_hz = 1000.0
    min_log_mel = min_log_hz / f_sp
    logstep = np.log(6.4) / 27.0
    return np.where(m >= min_log_mel,
                    min_log_hz * np.exp(logstep * (m - min_log_mel)),
                    f_sp * m)


_FB = None


def mel_filterbank() -> np.ndarray:
    """Same as torchaudio.functional.melscale_fbanks(norm=None, mel_scale='slaney')."""
    global _FB
    if _FB is None:
        n_freqs = N_FFT // 2 + 1
        all_freqs = np.linspace(0, SR // 2, n_freqs)
        m_pts = np.linspace(_hz_to_mel_slaney(F_MIN), _hz_to_mel_slaney(F_MAX), N_MELS + 2)
        f_pts = _mel_to_hz_slaney(m_pts)
        f_diff = f_pts[1:] - f_pts[:-1]
        slopes = f_pts[None, :] - all_freqs[:, None]
        down = -slopes[:, :-2] / f_diff[:-1]
        up = slopes[:, 2:] / f_diff[1:]
        _FB = np.maximum(0.0, np.minimum(down, up)).astype(np.float32)  # (513, 128)
    return _FB


def log_mel(y: np.ndarray) -> np.ndarray:
    """Mono float signal at 22050 Hz -> (frames, 128) float32."""
    y = np.asarray(y, dtype=np.float32)
    pad = N_FFT // 2
    if len(y) <= pad:
        y = np.pad(y, (0, pad + 1 - len(y)))
    y = np.pad(y, (pad, pad), mode="reflect")
    n_frames = 1 + (len(y) - N_FFT) // HOP
    win = (0.5 - 0.5 * np.cos(2 * np.pi * np.arange(N_FFT) / N_FFT)).astype(np.float32)
    fb = mel_filterbank()
    out = np.empty((n_frames, N_MELS), dtype=np.float32)
    step = 2048  # frames per block, keeps memory small
    idx = np.arange(N_FFT)[None, :]
    for b in range(0, n_frames, step):
        e = min(n_frames, b + step)
        frames = y[(np.arange(b, e) * HOP)[:, None] + idx] * win
        mag = np.abs(np.fft.rfft(frames, axis=1)).astype(np.float32) / np.sqrt(N_FFT)
        out[b:e] = mag @ fb
    return np.log1p(1000.0 * out)


# ---------------------------------------------------------------- inference
_SESSION = None


def _session():
    global _SESSION
    if _SESSION is None:
        import onnxruntime as ort
        path = find_model()
        if path is None:
            raise FileNotFoundError("Beat This 模型文件不存在：" + MODEL_NAME)
        so = ort.SessionOptions()
        so.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
        _SESSION = ort.InferenceSession(str(path), so, providers=["CPUExecutionProvider"])
    return _SESSION


def _split(spect):
    n = len(spect)
    starts = np.arange(-BORDER, n - BORDER, CHUNK - 2 * BORDER)
    if n > CHUNK - 2 * BORDER:
        starts[-1] = n - (CHUNK - BORDER)
    chunks = []
    for s in starts:
        part = spect[max(s, 0):min(s + CHUNK, n)]
        left = max(0, -s)
        right = max(0, min(BORDER, s + CHUNK - n))
        chunks.append(np.pad(part, ((left, right), (0, 0))))
    return chunks, starts


def frame_logits(spect: np.ndarray):
    sess = _session()
    n = len(spect)
    chunks, starts = _split(spect)
    beat = np.full(n, -1000.0, dtype=np.float32)
    down = np.full(n, -1000.0, dtype=np.float32)
    preds = []
    for c in chunks:
        b, d = sess.run(["beat", "downbeat"], {"spect": c[None].astype(np.float32)})
        preds.append((b[0][BORDER:-BORDER], d[0][BORDER:-BORDER]))
    for s, (b, d) in reversed(list(zip(starts, preds))):   # keep_first
        lo, hi = s + BORDER, s + CHUNK - BORDER
        a0, a1 = max(lo, 0), min(hi, n)
        beat[a0:a1] = b[a0 - lo:a1 - lo]
        down[a0:a1] = d[a0 - lo:a1 - lo]
    return beat, down


# ------------------------------------------------------------ postprocessing
def _peaks(logits):
    n = len(logits)
    padded = np.pad(logits, 3, constant_values=-np.inf)
    win = np.lib.stride_tricks.sliding_window_view(padded, 7)
    mx = win.max(axis=1)[:n]
    return np.nonzero((logits == mx) & (logits > 0))[0]


def _dedup(peaks, width=1):
    res = []
    if len(peaks) == 0:
        return np.array(res)
    p = float(peaks[0]); c = 1
    for p2 in peaks[1:]:
        p2 = int(p2)
        if p2 - p <= width:
            c += 1
            p += (p2 - p) / c
        else:
            res.append(p); p = float(p2); c = 1
    res.append(p)
    return np.array(res)


def postprocess(beat_logits, down_logits):
    bt = _dedup(_peaks(beat_logits)) / FPS
    dt = _dedup(_peaks(down_logits)) / FPS
    if len(bt):
        dt = np.array([bt[np.argmin(np.abs(bt - d))] for d in dt])
    return bt, np.unique(dt)


def track(audio: np.ndarray, sr: int):
    """audio: (n,) or (n, ch). Returns (beats_sec, downbeats_sec)."""
    y = np.asarray(audio, dtype=np.float64)
    if y.ndim == 2:
        y = y.mean(axis=1)
    if sr != SR:
        import soxr
        y = soxr.resample(y, sr, SR)
    spect = log_mel(y)
    return postprocess(*frame_logits(spect))
