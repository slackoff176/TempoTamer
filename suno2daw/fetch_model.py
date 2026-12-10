"""Make sure the model files are present; download them once if a URL is configured.

    python -m suno2daw.fetch_model          # check / download
Beat This (beat tracking, falls back to librosa without it) and the optional CLAP timbre
model (the timbre labels are simply skipped without it).
Exit code 0 = Beat This ready, 1 = not available.
"""
from __future__ import annotations

from .i18n import tr as _tr

import sys
import urllib.request
from pathlib import Path

from . import beat_onnx


def _download(url: str, dst: Path, label: str, size: str, verbose: bool) -> Path | None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_suffix(".part")
    if verbose:
        print(_tr("正在下载{0}（约 {1}，只需要一次）：{2}", label, size, url))
    try:
        with urllib.request.urlopen(url, timeout=60) as r, open(tmp, "wb") as f:
            total = int(r.headers.get("Content-Length") or 0)
            got = 0
            while True:
                buf = r.read(1 << 20)
                if not buf:
                    break
                f.write(buf)
                got += len(buf)
                if verbose and total:
                    print(f"\r  {got * 100 // total}%", end="", flush=True)
        if verbose:
            print()
        if tmp.stat().st_size < 10_000_000:
            raise IOError(_tr("下载的文件太小，可能不是模型"))
        tmp.replace(dst)
        return dst
    except Exception as e:  # noqa: BLE001
        tmp.unlink(missing_ok=True)
        if verbose:
            print(_tr("{0}下载失败（{1}）。", label, e))
        return None


def ensure_timbre(verbose: bool = True) -> Path | None:
    from . import timbre
    p = timbre.find_model()
    if p:
        if verbose:
            print(_tr("音色识别模型已就绪：{0}", p))
        return p
    url = beat_onnx.model_url(timbre.MODEL_NAME)
    if not url:
        return None                       # optional: stay quiet
    dst = Path(__file__).resolve().parent / "models" / timbre.MODEL_NAME
    return _download(url, dst, _tr("音色识别模型"), "75 MB", verbose)


def ensure(verbose: bool = True) -> Path | None:
    p = beat_onnx.find_model()
    if p:
        if verbose:
            print(_tr("Beat This 模型已就绪：{0}", p))
        return p
    url = beat_onnx.model_url()
    if not url:
        if verbose:
            print(_tr("没有找到 Beat This 模型，也没有配置下载地址：会用 librosa 备用方案找拍子。"))
            print(_tr("可以把 {0} 放进 suno2daw/models/ 文件夹。", beat_onnx.MODEL_NAME))
        return None
    dst = Path(__file__).resolve().parent / "models" / beat_onnx.MODEL_NAME
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_suffix(".part")
    if verbose:
        print(_tr("正在下载 Beat This 模型（约 83 MB，只需要一次）：{0}", url))
    try:
        with urllib.request.urlopen(url, timeout=60) as r, open(tmp, "wb") as f:
            total = int(r.headers.get("Content-Length") or 0)
            got = 0
            while True:
                buf = r.read(1 << 20)
                if not buf:
                    break
                f.write(buf)
                got += len(buf)
                if verbose and total:
                    print(f"\r  {got * 100 // total}%", end="", flush=True)
        if verbose:
            print()
        if tmp.stat().st_size < 10_000_000:
            raise IOError(_tr("下载的文件太小，可能不是模型"))
        tmp.replace(dst)
    except Exception as e:  # noqa: BLE001
        tmp.unlink(missing_ok=True)
        if verbose:
            print(_tr("模型下载失败（{0}），会用 librosa 备用方案找拍子。", e))
        return None
    return dst


def main() -> int:
    ok = ensure()
    ensure_timbre()
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
