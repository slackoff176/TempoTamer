"""What this computer can run.

Checks CPU, memory and an NVIDIA graphics card (via nvidia-smi), times a small standard
workload, and sorts the machine into a tier. Features that need more than the basic tier
(e.g. a future GPU-only AI restoration model) ask `allows(feature)` before they run, so a
weaker computer sees the feature greyed out with a reason instead of an error halfway through.
"""
from __future__ import annotations

from .i18n import tr as _tr

import os
import platform
import shutil
import subprocess
import time
from dataclasses import dataclass, field
from functools import lru_cache

import numpy as np

# Minimum requirements per feature. Basic features run on any computer that can run Python.
REQUIREMENTS = {
    "basic": dict(label=_tr("锁 BPM、调号、母带、MIDI 整理、音色识别"), ram_gb=4, vram_gb=0),
    "ai_restore": dict(label=_tr("AI 修复（以后的可选模型，需要 N 卡）"), ram_gb=16, vram_gb=8),
}


@dataclass
class Hardware:
    cpu: str = ""
    cores: int = 1
    ram_gb: float = 0.0
    gpu: str = ""
    vram_gb: float = 0.0
    cuda_runtime: bool = False          # onnxruntime can use the GPU
    bench_s: float = 0.0                # time for the standard workload (lower is faster)
    notes: list = field(default_factory=list)

    @property
    def speed(self) -> str:
        if self.bench_s <= 0:
            return _tr("未测")
        return _tr("快") if self.bench_s < 0.6 else _tr("中等") if self.bench_s < 1.5 else _tr("较慢")

    @property
    def tier(self) -> str:
        return _tr("进阶（可用 GPU 模型）") if allows("ai_restore", self) else _tr("基础（全部常用功能）")


def _ram_gb() -> float:
    try:
        import psutil
        return psutil.virtual_memory().total / 2 ** 30
    except Exception:
        pass
    if platform.system() == "Windows":
        try:
            import ctypes

            class MEM(ctypes.Structure):
                _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                            ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                            ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                            ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                            ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
            m = MEM()
            m.dwLength = ctypes.sizeof(MEM)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
            return m.ullTotalPhys / 2 ** 30
        except Exception:
            return 0.0
    try:
        return os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 2 ** 30
    except Exception:
        return 0.0


def _cpu_name() -> str:
    name = platform.processor() or ""
    if platform.system() == "Linux":
        try:
            with open("/proc/cpuinfo", encoding="utf-8", errors="ignore") as f:
                for line in f:
                    if line.startswith("model name"):
                        return line.split(":", 1)[1].strip()
        except Exception:
            pass
    if platform.system() == "Windows":
        try:
            import winreg
            k = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0")
            return winreg.QueryValueEx(k, "ProcessorNameString")[0].strip()
        except Exception:
            pass
    return name or platform.machine()


def _nvidia():
    """(name, total VRAM GB) of the biggest NVIDIA card, or ("", 0)."""
    exe = shutil.which("nvidia-smi")
    if not exe and platform.system() == "Windows":
        p = r"C:\Windows\System32\nvidia-smi.exe"
        exe = p if os.path.exists(p) else None
    if not exe:
        return "", 0.0
    try:
        out = subprocess.run([exe, "--query-gpu=name,memory.total", "--format=csv,noheader,nounits"],
                             capture_output=True, text=True, timeout=8,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
        best = ("", 0.0)
        for line in out.strip().splitlines():
            name, mem = [s.strip() for s in line.rsplit(",", 1)]
            gb = float(mem) / 1024
            if gb > best[1]:
                best = (name, gb)
        return best
    except Exception:
        return "", 0.0


def _bench() -> float:
    """Seconds for a fixed STFT-heavy workload, roughly what one song's analysis stresses."""
    rng = np.random.default_rng(0)
    x = rng.standard_normal(44100 * 20).astype(np.float32)
    t = time.perf_counter()
    win = np.hanning(2048).astype(np.float32)
    frames = np.lib.stride_tricks.sliding_window_view(x, 2048)[::256] * win
    for _ in range(3):
        np.abs(np.fft.rfft(frames, axis=1))
    return time.perf_counter() - t


@lru_cache(maxsize=1)
def detect(bench: bool = True) -> Hardware:
    hw = Hardware(cpu=_cpu_name(), cores=os.cpu_count() or 1, ram_gb=round(_ram_gb(), 1))
    hw.gpu, vram = _nvidia()
    hw.vram_gb = round(vram, 1)
    try:
        import onnxruntime as ort
        hw.cuda_runtime = "CUDAExecutionProvider" in ort.get_available_providers()
    except Exception:
        pass
    if bench:
        try:
            hw.bench_s = round(_bench(), 2)
        except Exception:
            pass
    return hw


def allows(feature: str, hw: Hardware | None = None) -> bool:
    req = REQUIREMENTS[feature]
    hw = hw or detect()
    return hw.ram_gb + 0.5 >= req["ram_gb"] and hw.vram_gb + 0.25 >= req["vram_gb"]


def why_not(feature: str, hw: Hardware | None = None) -> str:
    """Plain reason a feature is unavailable ('' if it is available)."""
    req = REQUIREMENTS[feature]
    hw = hw or detect()
    miss = []
    if req["vram_gb"] and hw.vram_gb + 0.25 < req["vram_gb"]:
        miss.append(_tr("需要 {0} GB 显存的 NVIDIA 显卡", req['vram_gb'])
                    + (_tr("（你的 {0} 是 {1:g} GB）", hw.gpu, hw.vram_gb) if hw.gpu else _tr("（没检测到 N 卡）")))
    if hw.ram_gb + 0.5 < req["ram_gb"]:
        miss.append(_tr("需要 {0} GB 内存（你的是 {1:g} GB）", req['ram_gb'], hw.ram_gb))
    return _tr("；").join(miss)


def summary(hw: Hardware | None = None) -> list[tuple[str, str]]:
    hw = hw or detect()
    rows = [(_tr("处理器"), _tr("{0}（{1} 线程）", hw.cpu, hw.cores)),
            (_tr('内存'), f"{hw.ram_gb:g} GB"),
            (_tr("显卡"), _tr("{0}（{1:g} GB 显存）", hw.gpu, hw.vram_gb) if hw.gpu else _tr("没检测到 NVIDIA 显卡")),
            (_tr("运算速度"), _tr("{0}（标准测试 {1:g} 秒）", hw.speed, hw.bench_s) if hw.bench_s else _tr("未测")),
            (_tr("可用等级"), hw.tier)]
    for key, req in REQUIREMENTS.items():
        ok = allows(key, hw)
        rows.append((req["label"], _tr("可以用") if ok else _tr("暂不可用：") + why_not(key, hw)))
    return rows


if __name__ == "__main__":
    for k, v in summary():
        print(_tr("{0}：{1}", k, v))
