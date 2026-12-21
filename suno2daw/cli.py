"""suno2daw command line.

Audio alignment:  lock
MIDI alignment:   grid, arrange, inspect
"""
from __future__ import annotations

from .i18n import tr as _tr

import argparse
from pathlib import Path
import sys

from . import __version__
from .core import Suno2dawError, do_arrange, do_grid, do_inspect, do_lock
from .quantize import GRIDS


def _print(res):
    print(res.text)


def cmd_inspect(args):
    _print(do_inspect(args.midi))


def cmd_arrange(args):
    out = args.out_dir or "suno2daw_output"
    res = do_arrange(args.files, out, args.bpm, not args.no_preview,
                     progress=lambda f, msg: print(f"[{f * 100:3.0f}%] {msg}"))
    _print(res)
    print(_tr("\n输出："))
    for p in res.outputs:
        print("  →", p)
    if res.preview_after:
        print("  →", res.preview_before)
        print("  →", res.preview_after)


def cmd_grid(args):
    res = do_grid(args.midi, args.out_dir, args.bpm, args.grid, args.strength / 100,
                  not args.no_strums, not args.no_cleanup, args.preview,
                  "full" if args.full_voices else "simple")
    _print(res)
    for p in res.outputs:
        print("  →", p)
    if args.preview:
        print(_tr("试听："), res.preview_before, "/", res.preview_after)


def cmd_lock(args):
    for f in args.audio:
        res = do_lock(f, args.out_dir if len(args.audio) == 1 else None, args.bpm,
                      not args.no_click, args.engine == "finer",
                      progress=lambda fr, msg: print(f"[{fr * 100:3.0f}%] {msg}"), half=args.half, double=args.double)
        _print(res)
        print(_tr("\n输出："))
        for p in res.outputs + [res.preview_before, res.preview_after]:
            if p:
                print("  →", p)


def cmd_timbre(args):
    from . import timbre as tb
    from .core import guess_instrument
    if not tb.available():
        print(_tr("没有找到音色识别模型（clap_music_audio_int8.onnx）。把它放进 suno2daw/models/ 再试。"))
        return 1
    for f in args.audio:
        key = guess_instrument(f) or "other"
        r = tb.identify(f, key)
        print(f"{Path(f).name}\n  {tb.describe(r)}")
        print(_tr('  候选：') + _tr('，').join(f"{n} {p * 100:.0f}%" for n, p in r.candidates))
    return 0


def cmd_master(args):
    from .core import do_master
    presets = tuple(args.preset) if args.preset else ("stream", "loud")
    for f in args.audio:
        res = do_master(f, args.out_dir if len(args.audio) == 1 else None, presets=presets,
                        custom_lufs=args.lufs, drum="auto" if args.drum is None else args.drum,
                        pan_amount=args.pan, eq_strength=args.eq, lock_first=args.lock,
                        style=args.style, strength=args.strength, user_eq=(args.low, args.mid, args.high),
                        reference=args.ref,
                        progress=lambda fr, msg: print(f"[{fr * 100:3.0f}%] {msg}"))
        _print(res)
        print(_tr("\n输出："))
        for p in res.outputs + [res.preview_before, res.preview_after]:
            if p:
                print("  →", p)


def main(argv=None):
    p = argparse.ArgumentParser(
        prog="suno2daw",
        description=_tr("AI 音乐对齐：把 AI 生成的整首歌（音频）或导出的 MIDI 锁成固定速度、对准网格，方便拖进 DAW。"))
    p.add_argument("--version", action="version", version=f"suno2daw {__version__}")
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("arrange", help=_tr("一键整理编曲：放入一首歌的所有 MIDI 和分轨音频（推荐）"))
    s.add_argument("files", nargs="+", help=_tr("同一首歌的 MIDI 和分轨音频，文件名里带乐器名（Suno 导出默认就有）"))
    s.add_argument("--bpm", type=float, help=_tr("目标速度，默认取原曲速度中位数并取整"))
    s.add_argument("--out-dir", help=_tr("输出文件夹，默认 suno2daw_output"))
    s.add_argument("--no-preview", action="store_true", help=_tr("不生成试听 MP3"))
    s.set_defaults(func=cmd_arrange)

    s = sub.add_parser("lock", help=_tr("音频锁 BPM：直接放整首歌（不用 MIDI），锁成固定速度"))
    s.add_argument("audio", nargs="+", help=_tr("刚从 Suno 等平台下载的整首歌（WAV / MP3 / FLAC）"))
    s.add_argument("--bpm", type=float, help=_tr("目标速度，默认取原曲速度中位数并取整"))
    s.add_argument("--out-dir", help=_tr("输出文件夹，默认在原文件旁边新建「<歌名>_锁定BPM」"))
    s.add_argument("--half", action="store_true", help=_tr("按半速数拍子（比如 163 当成 81.5），慢歌常用"))
    s.add_argument("--double", action="store_true", help=_tr("按双倍速数拍子（比如 69 当成 138）"))
    s.add_argument("--no-click", action="store_true", help=_tr("不生成节拍器对比试听"))
    s.add_argument("--engine", choices=["finer", "faster"], default="finer",
                   help=_tr("变速引擎：finer 音质更好（默认），faster 更快"))
    s.set_defaults(func=cmd_lock)

    s = sub.add_parser("timbre", help=_tr("音色识别：每条分轨听起来像什么音色（文件名里带乐器名更准）"))
    s.add_argument("audio", nargs="+", help=_tr("分轨音频（WAV / MP3 / FLAC）"))
    s.set_defaults(func=cmd_timbre)

    s = sub.add_parser("master", help=_tr("母带导出：压鼓、平衡 EQ 和声像，按用途做响度（可先锁 BPM）"))
    s.add_argument("audio", nargs="+", help=_tr("整首歌（WAV / MP3 / FLAC）"))
    s.add_argument("--lock", action="store_true", help=_tr("先锁 BPM、识别调性，再做母带（一站式）"))
    s.add_argument("--preset", action="append", choices=["stream", "apple", "loud"],
                   help=_tr("响度目标，可重复：stream=-14 LUFS，apple=-16 LUFS，loud=-10 LUFS（默认 stream + loud）"))
    s.add_argument("--lufs", type=float, help=_tr("再加一个自定义响度，例如 -12"))
    s.add_argument("--drum", type=float, help=_tr("鼓的中低频增益 dB（例如 -6）；不填 = 自动判断"))
    s.add_argument("--pan", type=float, default=0.6, help=_tr("声像收拢 0–1，默认 0.6"))
    s.add_argument("--eq", type=float, default=0.5, help=_tr("EQ 力度 0–1，默认 0.5"))
    s.add_argument("--style", default="auto",
                   choices=["auto", "balanced", "full", "crisp", "vintage", "impact", "airy", "epic",
                            "general", "fire", "bright", "warm", "punchy", "wide", "cinema", "natural"],
                   help=_tr("风格：auto 自动（AI 推荐，默认）/ balanced 均衡 / full 饱满 / crisp 透亮 / vintage 复古 / impact 冲击 / airy 空灵 / epic 史诗（旧名字也还能用）"))
    s.add_argument("--strength", type=float, default=1.0, help=_tr("风格强度 0–2，默认 1"))
    s.add_argument("--low", type=float, default=0.0, help=_tr("低频微调 dB（-6 到 6）"))
    s.add_argument("--mid", type=float, default=0.0, help=_tr("中频微调 dB"))
    s.add_argument("--high", type=float, default=0.0, help=_tr("高频微调 dB"))
    s.add_argument("--ref", help=_tr("参考曲：音色向它靠拢，并多导出一个和它一样响的版本"))
    s.add_argument("--out-dir", help=_tr("输出文件夹，默认在原文件旁边新建「<歌名>_母带」"))
    s.set_defaults(func=cmd_master)

    s = sub.add_parser("grid", help=_tr("节拍校正：固定 BPM、对准网格"))
    s.add_argument("midi", nargs="+", help=_tr("同一首歌的一个或多个 MIDI"))
    s.add_argument("--bpm", type=float, help=_tr("目标速度，默认取原曲速度中位数并取整"))
    s.add_argument("--grid", default="1/16", choices=list(GRIDS), help=_tr("量化网格，默认 1/16"))
    s.add_argument("--strength", type=float, default=100, help=_tr("量化力度 0–100，默认 100"))
    s.add_argument("--no-strums", action="store_true", help=_tr("扫弦也对齐成柱式和弦"))
    s.add_argument("--no-cleanup", action="store_true", help=_tr("不清理碎音和重复音"))
    s.add_argument("--preview", action="store_true", help=_tr("同时生成带节拍器的试听 MP3"))
    s.add_argument("--full-voices", action="store_true",
                   help=_tr("试听按乐器细分音色（默认：吉他用 3 号、其他用 4 号、鼓用鼓）"))
    s.add_argument("--out-dir", help=_tr("输出文件夹，默认和原文件放一起"))
    s.set_defaults(func=cmd_grid)

    s = sub.add_parser("inspect", help=_tr("查看 MIDI 的速度信息（节拍校正前看看速度飘得多厉害）"))
    s.add_argument("midi")
    s.set_defaults(func=cmd_inspect)

    args = p.parse_args(argv)
    try:
        args.func(args)
    except Suno2dawError as e:
        sys.exit(_tr("出错了：{0}", e))


if __name__ == "__main__":
    main()
