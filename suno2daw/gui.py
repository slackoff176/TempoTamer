"""Web UI for suno2daw: AI music alignment, audio and MIDI ("studio dark" look).

Run: suno2daw-gui  (or: python -m suno2daw.gui)
"""
from __future__ import annotations

from .i18n import tr as _tr
from . import i18n

import shutil
import tempfile
import zipfile
from pathlib import Path

try:
    import gradio as gr
except ImportError as e:  # pragma: no cover
    raise SystemExit(_tr("界面需要额外安装 gradio：pip install \"suno2daw[gui]\"")) from e

import mido

from . import __version__
from . import ui_parts as ui
from .core import Suno2dawError, do_arrange, do_grid, do_inspect, do_lock, do_master, fmt_bpm
from .master import STYLES
from .midi_tools import TempoMap
from .quantize import GRIDS
from .stream import run_streaming

PAGES = [_tr("锁 BPM"), _tr("母带导出"), _tr("分轨混音"), _tr("一键整理编曲"), _tr("节拍校正")]
AUDIO_TYPES = [".wav", ".mp3", ".flac", ".ogg", ".aif", ".aiff"]
BUG = _tr("出错了（程序问题，欢迎到 GitHub 提 Issue）")

GRID_HOW = _tr("\n### 为什么要做节拍校正\nSuno 生成的歌速度一直在微微变化，导出的 MIDI 也跟着忽快忽慢，导进 DAW 以后音符总是对不上格子。\n以前只能**一个小节一个小节地手动扣节奏**，费时费力还容易漏。\n\n这里像用节拍器把整首歌过一遍，**一次性把每个快了或慢了的小节拉回标准长度**，所有节奏都卡准在网格上：\n\n- **编辑轻松**：量化、复制粘贴段落、改编曲、换音色，都能像自己写的 MIDI 一样操作。\n- **音质自己掌控**：目的不是还原 Suno 的原音频，而是拿到干净可控的 MIDI，挂上你自己的高质量音源。\n- **少一分\"AI 味\"**：速度飘是 AI 音乐容易被听出来的原因之一，统一成稳定的节拍后这一点就没了。\n\n同时会保留吉他扫弦的自然错落，清理 AI 转录留下的碎音和重复音。\n**同一首歌的所有 MIDI（鼓、贝斯、吉他、钢琴……）一起上传**，它们会用同一个速度，导进 DAW 就是整齐的一套。\n")

ARRANGE_HOW = _tr("\n### 一键整理做了什么\n把 Suno Studio 导出的**所有分轨 MIDI 和分轨音频**一起放进来（文件名保持 Suno 导出的样子，比如 `归墟 (Edit) (Bass).mid` / `.wav`，程序靠文件名认乐器、自动配对）。\n\n1. **对齐**：自动测出每个 MIDI 比音频早多少（Suno 通常早 0.16–0.18 秒）。\n2. **删多余的音**：在这个乐器自己的音频里找不到的音，删掉。\n3. **补漏掉的音**：鼓的漏拍直接补；有音高的乐器只补\"音频里明显在响、而且在这首歌音阶里\"的音，宁可少补不乱加。\n4. **节拍校正**：整首歌一个固定 BPM，全部对准网格，吉他扫弦保留错落。\n5. **按编曲习惯整理**：每个乐器合并成一条轨道，设好乐器音色，力度调到正常范围，贝斯变成连贯的单音线，吉他最多 6 个音。\n\n**准确度（用真实 Suno 歌曲测试）**：故意塞进去的假音，吉他、键盘能删掉约 85%，鼓 97%，贝斯约 60%；真音被误删的不到 1%（贝斯约 4%）。\n补音比较保守：故意删掉的真音，鼓能补回约 87%，吉他、键盘、贝斯只能补回一部分，有些漏音补不回来。\n\n没有分轨音频的乐器只做节拍校正和整理，不删也不补。\n")

LOCK_HOW = _tr("\n### 什么时候用\n手上**没有 MIDI**，只有刚从 Suno（或 Udio、MiniMax 等任何平台）下载的**整首歌**，想拖进 DAW 跟着网格加乐器、剪辑、做混音。\n\n### 它做了什么\n1. **找拍子、认小节**：测出每一拍和每小节第一拍（Beat This 神经网络），修正漏检和多检，只保留真实的速度漂移。\n2. **识别不该拉的段落**：前奏随意弹、间奏散板、结尾渐慢这类段落**保留原样**，不硬拉出怪声。\n3. **逐拍变速**：用 Signalsmith 变速引擎一拍一拍地拉回标准长度，**音高不变**，拍与拍之间平滑衔接。\n4. **对齐网格**：开头补一小段静音，让小节第一拍落在 DAW 的小节线上。\n5. **节拍器对比**：A 是原曲，B 是锁定后；勾上「试听时加节拍器」，戴上耳机一听就知道哪里跑了、修好没有。\n\n### 在 DAW 里\n工程速度设成上面写的 BPM，把锁定后的 WAV 放在第 1 小节开头，**不要再开拉伸**。\n慢歌想按半速编（比如 163 当成 81.5）选「½×」，想要双倍速（比如三拍子 69 当成 138）选「2×」，再锁一次。\n")


def _player(label: str, **kw):
    """A listening-only player. It has no download button: the files to keep are always in the page's
    download box, and what plays here can be a comparison copy (metronome mixed in, loudness matched)."""
    import inspect
    known = inspect.signature(gr.Audio.__init__).parameters
    off = {"buttons": []} if "buttons" in known else {"show_download_button": False, "show_share_button": False}
    return gr.Audio(label=label, interactive=False, **off, **kw)


def _workdir() -> Path:
    return Path(tempfile.mkdtemp(prefix="suno2daw_"))


def _nice_copy(src: str, workdir: Path) -> str:
    """Gradio gives uploads odd temp names; keep the user's file name for outputs."""
    dst = workdir / Path(src).name
    shutil.copyfile(src, dst)
    return str(dst)


def _engine_rows():
    from .audiolock import have_beatthis, have_signalsmith
    try:
        import librosa  # noqa: F401
        lr = True
    except Exception:
        lr = False
    if have_beatthis():
        beat = ("Beat This ✓", True)
    else:
        beat = (_tr("librosa（备用）"), None) if lr else (_tr("未安装"), False)
    ss = have_signalsmith()
    from . import timbre as tb
    tim = tb.available()
    return [(_tr("找拍子引擎"), beat[0], beat[1]),
            (_tr("变速引擎"), "Signalsmith ✓" if ss else _tr("未安装"), True if ss else False),
            (_tr("音色识别"), "CLAP ✓" if tim else _tr("未安装（可选）"), True if tim else None),
            *_hw_rows(),
            (_tr('版本'), f"v{__version__}", None)]


def _hw_rows():
    try:
        from . import hwcheck
        hw = hwcheck.detect()
    except Exception:
        return []
    gpu = f"{hw.gpu.replace('NVIDIA ', '').replace('GeForce ', '')} {hw.vram_gb:g}G" if hw.gpu else _tr('无 N 卡')
    return [(_tr("显卡"), gpu, True if hwcheck.allows("ai_restore", hw) else None),
            (_tr("电脑等级"), _tr("进阶") if hwcheck.allows("ai_restore", hw) else _tr("基础"), True)]


def _tempo_svg(midi_path: str) -> str:
    mid = mido.MidiFile(midi_path)
    tm = TempoMap.from_midi(mid)
    xs, ys = [], []
    for i, (sec, tempo) in enumerate(zip(tm.secs, tm.tempos)):
        bpm = mido.tempo2bpm(tempo)
        if i:  # steps, not slopes, between tempo points
            xs.append(sec)
            ys.append(ys[-1])
        xs.append(sec)
        ys.append(bpm)
    xs.append(xs[-1] + 5)
    ys.append(ys[-1])
    return ui.svg_chart(xs, ys, _tr("原始 MIDI 里的变速信息"), "BPM", min_span=4)


EMPTY_TEMPO = ui.empty_panel(_tr("上传 MIDI 后，这里会显示它原来的速度曲线"), 230)


def on_inspect(files):
    """Show the tempo curve of the first uploaded MIDI, before beat correction."""
    midi = files[0] if isinstance(files, list) and files else files
    if not midi:
        return EMPTY_TEMPO
    try:
        do_inspect(midi)
        return _tempo_svg(midi)
    except Exception:
        return EMPTY_TEMPO


# ---------------------------------------------------------------- audio: lock BPM

LOCK_EMPTY = (ui.EMPTY_STATS, None, None, None,
              ui.empty_panel(_tr("锁定后，这里显示波形和拍子网格"), 170),
              ui.empty_panel(_tr("锁定后，这里显示速度曲线"), 230),
              ui.empty_panel(_tr("锁定后，这里显示报告"), 230), None)
# formats every browser plays; other originals (AIFF) are listened to through a copy
PLAYABLE = {".wav", ".mp3", ".flac", ".ogg"}


def _listen_copy(path: str) -> str:
    """The original song in a format the player can open."""
    if Path(path).suffix.lower() in PLAYABLE:
        return path
    import soundfile as sf
    y, sr = sf.read(path, dtype="float32")
    dst = Path(path).with_name(Path(path).stem + "_listen.wav")
    sf.write(str(dst), y, sr, subtype="PCM_16")
    return str(dst)


def on_metronome(paths, on):
    """Players A and B: the clean songs, or the same songs with the metronome mixed in."""
    if not paths:
        return None, None
    return tuple(paths["click"] if on else paths["clean"])


def _key_stat(x):
    key = x.get("key") or ""
    if not key:
        return (_tr("调性"), "—", "", _tr("没能识别"), False)
    tonic, mode = key.split(" ")
    if x.get("key_alt"):
        note = _tr("也可能是 {0}", x['key_alt'])
    elif x.get("key_changes"):
        t, n = x["key_changes"][0]
        more = _tr(" 等 {0} 处", len(x['key_changes'])) if len(x["key_changes"]) > 1 else ""
        note = _tr("{0}:{1:02d} 转 {2}{3}", int(t // 60), int(t % 60), n, more)
    else:
        note = _tr("整首没有转调")
    return (_tr("调性"), tonic, mode, note, False)


def _pending(label):
    """A stats card for a number that is still being worked out."""
    return (label, "…", "", _tr("计算中"), False, 0)


def _lock_stats_so_far(seen):
    """Stats cards while locking: BPM and key appear as soon as they are known."""
    t, k = seen.get("tempo"), seen.get("key")
    bpm_card = ((_tr("DAW 工程速度设成"), fmt_bpm(t["bpm"]), "BPM", _tr("原曲中位 {0:.2f}", t['detected']), True,
                 t["bpm"] / 200)
                if t else _pending(_tr("DAW 工程速度设成")))
    return ui.stats_html([bpm_card, _pending(_tr('原曲速度漂移')), _pending(_tr('锁定后拍点误差')),
                          _pending(_tr("小节对齐")), _key_stat(k) if k else _pending(_tr("调性"))])


def _lock_outputs(res, src):
    """Everything the lock page shows once the job is finished."""
    x = res.extra
    lo, hi = ui.smoothed_range(x["curve_before"])
    bars = _tr("已对上小节线") if x["bar_aligned"] else _tr("只保证每一拍对上网格")
    stats = ui.stats_html([
        (_tr("DAW 工程速度设成"), fmt_bpm(res.bpm), "BPM", _tr("原曲中位 {0:.2f}", x['detected']), True,
         res.bpm / 200),
        (_tr('原曲速度漂移'), f"{lo:.1f}–{hi:.1f}", "BPM",
         _tr("本来就很稳") if x["steady_dev"] < 0.3 else _tr("最大偏离 {0:.2f} 拍", x['steady_dev']), False,
         (hi - lo) / 10),
        (_tr('锁定后拍点误差'), f"{x['err_median']:.1f}", "ms", _tr("95% 在 {0:.0f} ms 内", x['err_p95']), False,
         x['err_median'] / 30),
        (_tr("小节对齐"), "✓" if x["bar_aligned"] else "—", "", bars, False, 1 if x["bar_aligned"] else 0),
        _key_stat(x),
    ])
    wave = ui.wave_svg(res.path, x["first_beat"], 60.0 / res.bpm, x["free"], x["pad"],
                       time_map=x.get("time_map"), key_changes=x.get("key_changes"))
    curve = ui.dual_tempo_svg(x["curve_before"], x["curve_after"], res.bpm, free=x["free"])
    report = ui.report_html(res.lines)
    # the players start with the clean songs; the metronome is only for comparing
    paths = {"clean": (_listen_copy(src), res.path), "click": (res.preview_before, res.preview_after)}
    return (stats, res.path) + paths["clean"] + (wave, curve, report, paths)


def on_lock(audio, bpm, speed, fast, progress=gr.Progress()):
    """A generator: the page fills in step by step (BPM → key → WAV download → everything else)."""
    if not audio:
        yield LOCK_EMPTY[:6] + (ui.error_html(_tr("先拖入一首歌。")), None)
        return
    work = _workdir()
    src = _nice_copy(audio, work)
    seen = {}
    yield (_lock_stats_so_far(seen),) + LOCK_EMPTY[1:]

    def job(partial):
        return do_lock(src, str(work / _tr("锁定结果")), float(bpm) if bpm and bpm > 0 else None,
                       click=True, finer=not fast, half=(speed == "½×"), double=(speed == "2×"),
                       progress=lambda f, msg: progress(f, desc=msg), partial=partial)
    keep = gr.update()
    try:
        for stage, data in run_streaming(job):
            if stage == "done":
                yield _lock_outputs(data, src)
                return
            seen[stage] = data
            yield (_lock_stats_so_far(seen), data["path"] if stage == "audio" else keep) + (keep,) * 6
    except Suno2dawError as e:
        yield LOCK_EMPTY[:6] + (ui.error_html(_tr("出错了：{0}", e)), None)
    except Exception as e:
        yield LOCK_EMPTY[:6] + (ui.error_html(_tr("{0}：{1}: {2}", BUG, type(e).__name__, e)), None)


# ---------------------------------------------------------------- MIDI: arrange / grid

MASTER_PRESETS = {_tr("流媒体 −14 LUFS（Spotify / YouTube 等）"): "stream",
                  "Apple Music −16 LUFS": "apple",
                  _tr("短视频 / 外放 −10 LUFS（接近商业发行版）"): "loud"}
MASTER_EMPTY = (ui.stats_html([(_tr("响度"), "—", "LUFS", _tr("母带后显示"), True), (_tr("鼓"), "—", "", _tr("自动判断"), False),
                               ("EQ", "—", "", _tr("向商业发行曲靠拢"), False), (_tr("声像"), "—", "", _tr("偏一边的乐器往中间收"), False)]),
                None, None, None, None, None, ui.eq_svg([]), ui.empty_panel(_tr("母带后，这里显示报告"), 230))

PRESET_SHORT = dict(zip(MASTER_PRESETS, (_tr("流媒体\n−14 LUFS"), "Apple Music\n−16 LUFS", _tr("短视频 / 外放\n−10 LUFS"))))
AUTO_LABEL = _tr("自动（AI 推荐）")
MASTER_STYLES = {AUTO_LABEL: "auto", **{v["label"]: k for k, v in STYLES.items()}}
STYLE_DESC = {AUTO_LABEL: _tr("AI 先听曲风（R&B、抒情、EDM、钢琴……）和歌曲本身的动态、亮度、宽度，再自动选风格和强度"),
              **{v["label"]: v["desc"] for v in STYLES.values()}}


def _master_stats_so_far(seen, lock_first, strength, ref):
    """Stats cards while mastering: BPM / key, the chosen style and the loudness appear as soon as
    each is known; drums, EQ and pan come with the final result."""
    out = seen.get("outputs")
    if out:
        L0, tp0, _ = next(iter(out["after"].values()))
        items = [(_tr('母带后响度'), f"{L0:.1f}", "LUFS", _tr("原曲 {0:.1f}，真峰值 {1:.1f}", out["before_lufs"], tp0), True)]
    else:
        items = [_pending(_tr('母带后响度'))]
    if lock_first:
        t, k = seen.get("tempo"), seen.get("key")
        items.append(("BPM", fmt_bpm(t["bpm"]), "", (k or {}).get("key") or "", False) if t else _pending("BPM"))
    items.append(_pending(_tr('鼓')))
    st = seen.get("style")
    if ref:
        items.append((_tr("风格"), _tr("参考曲"), "", _tr("向「{0}」靠拢", Path(ref).stem[:12]), False))
    elif st:
        items.append((_tr("风格"), STYLES.get(st["style"], STYLES["balanced"])["label"], "",
                      _tr("强度 {0:.1f}", float(strength)), False))
    else:
        items.append(_pending(_tr("风格")))
    items += [_pending("EQ"), _pending(_tr('声像'))]
    return ui.stats_html(items)


def _master_outputs(res, strength, pan):
    """Everything the mastering page shows once the job is finished."""
    r = res.extra["r"]
    k0, (L0, tp0, plr0) = next(iter(r.after.items()))
    big = max((abs(v) for v in r.eq_db), default=0)
    items = [(_tr('母带后响度'), f"{L0:.1f}", "LUFS", _tr("原曲 {0:.1f}，真峰值 {1:.1f}", r.before_lufs, tp0), True),
             (_tr('鼓'), f"{r.drum_db:.1f}" if r.drum_db < -0.05 else _tr('不动'), "dB" if r.drum_db < -0.05 else "",
              (_tr("自动：偏响，已压") if r.drum_db < -0.05 else _tr("自动：正常范围")) if r.drum_auto else _tr("手动"), False),
             (_tr("风格"), _tr("参考曲") if r.reference else STYLES.get(r.style, STYLES["balanced"])["label"], "",
              _tr("向「{0}」靠拢", Path(r.reference).stem[:12]) if r.reference else _tr("强度 {0:.1f}", float(strength)), False),
             ("EQ", f"±{big:.1f}" if big > 0.3 else _tr('基本不动'), "dB" if big > 0.3 else "", _tr('最大调整量'), False),
             (_tr('声像'), f"{int(round(float(pan) * 100))}%", "", _tr('偏一边的乐器往中间收'), False)]
    if res.extra.get("bpm"):
        items.insert(1, ("BPM", fmt_bpm(res.extra["bpm"]), "", res.extra.get("key") or "", False))
    files = list(res.outputs)
    return (ui.stats_html(items), files, r.preview_before, r.preview_after, r.phone_before, r.phone_after,
            ui.eq_svg(r.eq_db), ui.report_html(res.lines))


def on_master(audio, lock_first, presets, custom, drum_auto, drum_db, pan, eq, style, strength,
              eq_low, eq_mid, eq_high, ref, ref_loud, progress=gr.Progress()):
    """A generator: BPM / key, then the style, then the WAV downloads appear as each step finishes;
    the A/B previews and the full report come last."""
    if not audio:
        yield MASTER_EMPTY[:7] + (ui.error_html(_tr("请先放入一首歌。")),)
        return
    keys = tuple(MASTER_PRESETS[p] for p in (presets or []) if p in MASTER_PRESETS)
    custom_lufs = float(custom) if custom and float(custom) < 0 else None
    if not keys and custom_lufs is None and not (ref and ref_loud):
        yield MASTER_EMPTY[:7] + (ui.error_html(_tr("请至少选一个响度目标。")),)
        return
    seen = {}
    yield (_master_stats_so_far(seen, lock_first, strength, ref),) + MASTER_EMPTY[1:]

    def job(partial):
        work = Path(tempfile.mkdtemp(prefix="tt_master_"))
        src = work / Path(audio).name
        shutil.copy(audio, src)
        return do_master(str(src), str(work / _tr("母带结果")), presets=keys, custom_lufs=custom_lufs,
                         drum="auto" if drum_auto else float(drum_db), pan_amount=float(pan),
                         eq_strength=float(eq), lock_first=bool(lock_first),
                         style=MASTER_STYLES.get(style, "auto"), strength=float(strength),
                         user_eq=(float(eq_low), float(eq_mid), float(eq_high)),
                         reference=ref or None, match_ref_loudness=bool(ref_loud),
                         progress=lambda f, msg: progress(f, desc=msg), partial=partial)
    keep = gr.update()
    try:
        for stage, data in run_streaming(job):
            if stage == "done":
                yield _master_outputs(data, strength, pan)
                return
            seen[stage] = data
            yield ((_master_stats_so_far(seen, lock_first, strength, ref),
                    data["paths"] if stage == "outputs" else keep) + (keep,) * 6)
    except Suno2dawError as e:
        yield MASTER_EMPTY[:7] + (ui.error_html(_tr("出错了：{0}", e)),)
    except Exception as e:
        yield MASTER_EMPTY[:7] + (ui.error_html(_tr("{0}：{1}: {2}", BUG, type(e).__name__, e)),)


def on_style_preview(audio, strength, eq_low, eq_mid, eq_high, ref, drum_auto, drum_db, pan, eq,
                     progress=gr.Progress()):
    if not audio:
        return ui.error_html(_tr("请先放入一首歌。"))
    from .master import style_previews
    try:
        work = Path(tempfile.mkdtemp(prefix="tt_styles_"))
        items, t0, advice = style_previews(audio, str(work), strength=float(strength),
                                   user_eq=(float(eq_low), float(eq_mid), float(eq_high)), reference=ref or None,
                                   drum="auto" if drum_auto else float(drum_db), pan_amount=float(pan),
                                   eq_strength=float(eq), progress=lambda f, msg: progress(f, desc=msg))
    except Exception as e:
        return ui.error_html(_tr("{0}：{1}: {2}", BUG, type(e).__name__, e))
    return ui.style_switch_html(items, t0, advice)


def on_stemmix(files, strength, vocal, cleanup, pocket, clarity, do_master_too, progress=gr.Progress()):
    from .stemmix import balance_stems
    paths = [f for f in (files or []) if Path(f).suffix.lower() in set(AUDIO_TYPES)]
    if len(paths) < 2:
        return ui.error_html(_tr("请放入同一首歌的至少两条分轨音频（WAV / MP3 / FLAC）。")), None, None, None
    try:
        work = Path(tempfile.mkdtemp(prefix="tt_stems_"))
        local = []
        for p in paths:
            q = work / _tr("输入") / Path(p).name
            q.parent.mkdir(exist_ok=True)
            shutil.copy(p, q)
            local.append(str(q))
        out = work / _tr("分轨混音结果")
        res = balance_stems(local, str(out), strength=float(strength), vocal_shift=float(vocal),
                            cleanup=bool(cleanup), vocal_pocket=bool(pocket), clarity=bool(clarity),
                            progress=lambda f, m: progress(f * (0.6 if do_master_too else 1.0), desc=m))
        files_out = [res.mix_path]
        zip_path = shutil.make_archive(str(out / _tr("配平后的分轨")), "zip", str(out / _tr("配平后的分轨")))
        files_out.append(zip_path)
        if do_master_too:
            from .master import master_audio
            mr = master_audio(res.mix_path, str(out / _tr("母带")), presets=("stream", "loud"), style="auto",
                              progress=lambda f, m: progress(0.6 + 0.4 * f, desc=_tr("母带：") + m))
            files_out = list(mr.outputs.values()) + files_out
            if mr.advice:
                res.notes.append(_tr("母带 AI 推荐：") + mr.advice)
    except Exception as e:
        return ui.error_html(_tr("{0}：{1}: {2}", BUG, type(e).__name__, e)), None, None, None
    return ui.stemmix_html(res), files_out, res.preview_before, res.preview_after


def on_arrange(files, bpm, progress=gr.Progress()):
    if not files:
        return ui.error_html(_tr("先把同一首歌的 MIDI 和分轨音频拖进来。")), None, None, None, ""
    work = _workdir()
    srcs = [_nice_copy(f, work) for f in files]
    out_dir = work / _tr("整理结果")
    try:
        res = do_arrange(srcs, str(out_dir), float(bpm) if bpm and bpm > 0 else None,
                         preview=True, progress=lambda f, msg: progress(f, desc=msg))
    except Suno2dawError as e:
        return ui.error_html(_tr("出错了：{0}", e)), None, None, None, ""
    except Exception as e:
        return ui.error_html(_tr("{0}：{1}: {2}", BUG, type(e).__name__, e)), None, None, None, ""
    singles = res.outputs[1:]
    files_out = [res.outputs[0]]
    if singles:
        zpath = work / _tr("{0}_每个乐器单独.zip", Path(res.outputs[0]).stem)
        with zipfile.ZipFile(zpath, "w") as z:
            for p in singles:
                z.write(p, Path(p).name)
        files_out.append(str(zpath))
    head = [_tr("整理完成：DAW 工程速度设成 {0} BPM，导入「完整编曲」MIDI 就是一整套编曲。", fmt_bpm(res.bpm))]
    lines = [ln for ln in res.lines if not ln.startswith(_tr("音色（"))]
    if res.extra.get("timbres"):
        lines = [ln for ln in lines if _tr("听感：") not in ln and _tr("几乎没有声音") not in ln]
    return (ui.report_html(head + lines), files_out, res.preview_before, res.preview_after,
            ui.timbre_html(res.extra.get("timbres", {})))


def on_grid(files, bpm, grid, strength, keep_strums, cleanup, full_voices=False,
            progress=gr.Progress()):
    if not files:
        return ui.error_html(_tr("先拖入一个或多个 MIDI 文件。")), None, None, None
    work = _workdir()
    srcs = [_nice_copy(f, work) for f in files]
    out_dir = work / _tr("校正后")
    progress(0.2, desc=_tr("校正节拍中…"))
    try:
        res = do_grid(srcs, str(out_dir), float(bpm) if bpm and bpm > 0 else None, grid,
                      strength / 100, keep_strums, cleanup, preview=True,
                      palette="full" if full_voices else "simple")
    except Suno2dawError as e:
        return ui.error_html(_tr("出错了：{0}", e)), None, None, None
    except Exception as e:
        return ui.error_html(_tr("{0}：{1}: {2}", BUG, type(e).__name__, e)), None, None, None
    files_out = list(res.outputs)
    if len(files_out) > 1:
        zpath = work / _tr("suno2daw_{0}bpm_全部MIDI.zip", fmt_bpm(res.bpm))
        with zipfile.ZipFile(zpath, "w") as z:
            for p in res.outputs:
                z.write(p, Path(p).name)
        files_out.insert(0, str(zpath))
    head = [_tr("校正完成：DAW 工程速度设成 {0} BPM。", fmt_bpm(res.bpm))]
    return ui.report_html(head + res.lines), files_out, res.preview_before, res.preview_after


# ---------------------------------------------------------------- look and layout

def theme():
    # System fonts only: no Google Fonts download (slow or blocked in some regions).
    sans = ["Segoe UI", "Microsoft YaHei", "PingFang SC", "Noto Sans CJK SC", "system-ui", "sans-serif"]
    mono = ["Consolas", "Menlo", "Noto Sans Mono CJK SC", "monospace"]
    dark = dict(
        body_background_fill=ui.BG, body_text_color=ui.TEXT, body_text_color_subdued=ui.MUTED,
        background_fill_primary=ui.PANEL, background_fill_secondary=ui.BG,
        block_background_fill=ui.PANEL, block_border_color=ui.LINE, block_border_width="1px",
        block_label_background_fill=ui.PANEL, block_label_text_color=ui.MUTED,
        block_title_text_color=ui.MUTED, block_radius="12px", block_shadow="none",
        border_color_primary=ui.LINE, border_color_accent=ui.ACCENT,
        input_background_fill=ui.BG, input_border_color="#45423E", input_border_color_focus=ui.ACCENT,
        input_placeholder_color=ui.FAINT, input_radius="8px", input_shadow="none",
        button_primary_background_fill=ui.ACCENT, button_primary_background_fill_hover="#EBA383",
        button_primary_text_color="#FFFFFF", button_primary_border_color=ui.ACCENT,
        button_secondary_background_fill="transparent", button_secondary_background_fill_hover="#2B2926",
        button_secondary_text_color=ui.TEXT, button_secondary_border_color="#45423E",
        button_large_radius="10px", button_small_radius="8px",
        checkbox_background_color=ui.BG, checkbox_background_color_selected=ui.ACCENT,
        checkbox_border_color="#45423E", checkbox_border_color_selected=ui.ACCENT,
        checkbox_label_background_fill="transparent", checkbox_label_background_fill_selected="#3A3835",
        checkbox_label_border_color="#45423E", checkbox_label_text_color=ui.TEXT,
        checkbox_label_text_color_selected=ui.TEXT_HI,
        slider_color=ui.ACCENT, color_accent=ui.ACCENT, color_accent_soft="#3A2620",
        link_text_color=ui.ACCENT, link_text_color_hover="#EBA383",
        panel_background_fill=ui.PANEL, panel_border_color=ui.LINE,
        table_border_color=ui.LINE, code_background_fill=ui.BG,
        loader_color=ui.ACCENT, stat_background_fill=ui.ACCENT,
        table_even_background_fill=ui.PANEL, table_odd_background_fill=ui.PANEL,
        table_row_focus="#2B2926", table_text_color=ui.TEXT,
    )
    import inspect
    allowed = set(inspect.signature(gr.themes.Base.set).parameters)
    both = {k: v for k, v in dark.items() if k in allowed}
    # same colours in the browser's dark mode, so the look never flips to light
    both.update({k + "_dark": v for k, v in dark.items() if k + "_dark" in allowed})
    return gr.themes.Base(primary_hue="orange", neutral_hue="zinc", font=sans, font_mono=mono).set(**both)


LANGS = {"中文": "zh", "English": "en"}
RESTART_CODE = 3
# Switching language restarts the server (all labels are built at start-up); the page waits for the
# new server and reloads itself.
LANG_JS = """(v) => {
  const note = document.createElement('div');
  note.textContent = v === 'English' ? 'Switching to English…' : '正在切换到中文…';
  note.style.cssText = 'position:fixed;inset:0;display:flex;align-items:center;justify-content:center;' +
    'background:rgba(14,15,18,.92);color:#EDEAE4;font-size:18px;z-index:99999';
  document.body.appendChild(note);
  const poll = () => fetch(location.href, {cache: 'no-store'})
    .then((r) => r.ok ? location.reload() : setTimeout(poll, 1000))
    .catch(() => setTimeout(poll, 1000));
  setTimeout(poll, 2500);
  return v;
}"""
LANG_CSS = """
#tt-lang { background: transparent !important; border: none !important; padding: 0 8px !important; }
#tt-lang .wrap { display: flex; gap: 6px; }
#tt-lang label { flex: 1; justify-content: center; background: #242320 !important; border: 1px solid #363431 !important;
                 color: #A3A09A !important; border-radius: 8px !important; padding: 6px 8px !important; font-size: 12px !important;
                 box-shadow: none !important; cursor: pointer; }
#tt-lang label input { display: none !important; }
#tt-lang label.selected, #tt-lang label:has(input:checked) { color: #EDEAE4 !important; border-color: #5A5752 !important; }
"""


def on_lang(choice):
    code = LANGS.get(choice, "zh")
    if code == i18n.LANG:
        return
    i18n.save_lang(code)
    import os
    import threading
    threading.Timer(0.4, lambda: os._exit(RESTART_CODE)).start()


def build() -> "gr.Blocks":
    with gr.Blocks(title=_tr("TempoTamer · AI 音乐对齐"), fill_width=True) as demo:
        with gr.Row(elem_id="tt-shell", equal_height=False):
            with gr.Column(elem_id="tt-side", scale=0, min_width=220):
                gr.HTML(ui.logo_html(), elem_classes="tt-html")
                nav = gr.Radio(PAGES, value=PAGES[0], show_label=False, container=False, elem_id="tt-nav")
                gr.HTML(ui.status_html(_engine_rows()), elem_classes="tt-html")
                lang = gr.Radio(list(LANGS), value=next(k for k, v in LANGS.items() if v == i18n.LANG),
                                show_label=False, container=False, elem_id="tt-lang")
                lang.change(on_lang, lang, None, js=LANG_JS)

            with gr.Column(elem_id="tt-main", scale=1):
                # ---- audio alignment
                with gr.Column(visible=True) as page_lock:
                    gr.HTML(ui.page_header(_tr("锁 BPM"),
                                           _tr("把 AI 生成的整首歌锁成一个固定速度，拖进 DAW 每一拍都在网格上。")))
                    with gr.Row(equal_height=True):
                        l_audio = gr.File(label=_tr("整首歌（WAV / MP3 / FLAC），不用 MIDI"), file_types=AUDIO_TYPES,
                                          type="filepath", scale=2, height=200)
                        with gr.Column(scale=1, min_width=280, elem_classes="tt-card"):
                            l_bpm = gr.Number(value=0, label=_tr("目标 BPM（0 = 自动）"), minimum=0, maximum=400)
                            l_speed = gr.Radio([_tr("自动"), "½×", "2×"], value=_tr("自动"), label=_tr("速度（相对自动结果）"),
                                               info=_tr("慢歌被测成两倍速选 ½×，想要双倍速选 2×"), elem_classes="tt-tiles tt-tiles-solid")
                            l_fast = gr.Checkbox(value=False, label=_tr("快速模式（音质稍差）"))
                    with gr.Row():
                        l_btn = gr.Button(_tr("开始锁定"), variant="primary", size="lg", scale=2)
                        l_out = gr.File(label=_tr("下载锁定后的 WAV"), interactive=False, scale=1, height=90)
                    l_stats = gr.HTML(LOCK_EMPTY[0], elem_classes="tt-html")
                    l_wave = gr.HTML(LOCK_EMPTY[4], elem_classes="tt-html")
                    with gr.Row():
                        l_before = _player(_tr("A · 原曲"), elem_id="tt-before")
                        l_after = _player(_tr("B · 锁定后"), elem_id="tt-after")
                    l_paths = gr.State(None)
                    l_click = gr.Checkbox(value=False, label=_tr("试听时加节拍器"),
                                          info=_tr("只是听的时候加上，用来对比拍子准不准；下载的 WAV 永远不带节拍器"))
                    with gr.Row(equal_height=False):
                        with gr.Column(scale=3, min_width=420):
                            l_curve = gr.HTML(LOCK_EMPTY[5], elem_classes="tt-html")
                        with gr.Column(scale=2, min_width=300):
                            l_report = gr.HTML(LOCK_EMPTY[6], elem_classes="tt-html")
                    with gr.Accordion(_tr("使用说明"), open=False):
                        gr.Markdown(LOCK_HOW)
                    l_btn.click(on_lock, [l_audio, l_bpm, l_speed, l_fast],
                                [l_stats, l_out, l_before, l_after, l_wave, l_curve, l_report, l_paths]
                                ).then(on_metronome, [l_paths, l_click], [l_before, l_after], show_progress="hidden")
                    l_click.input(on_metronome, [l_paths, l_click], [l_before, l_after], show_progress="hidden",
                                  js="(...a) => { window.ttKeepPlace.save(); return a; }"
                                  ).then(None, js="() => window.ttKeepPlace.restore()")

                # ---- one-stop mastering export
                with gr.Column(visible=False) as page_master:
                    with gr.Row(equal_height=True, elem_classes="tt-headrow"):
                        gr.HTML(ui.page_header(_tr("母带导出"),
                                               _tr("一站式：锁 BPM、识别调性、压鼓、选风格、平衡 EQ 和声像，可以匹配参考曲，按用途做响度，一次导出多个版本。")),
                                elem_classes="tt-html", scale=1)
                        m_btn = gr.Button(_tr("导出母带"), variant="primary", size="lg", scale=0, min_width=170,
                                          elem_classes="tt-export")
                    # B2 layout: [song + loudness | result cards] / style tiles / [strength + EQ | A/B listening]
                    with gr.Row(equal_height=True, elem_classes="tt-toprow"):
                        with gr.Column(scale=2, min_width=340, elem_classes="tt-card tt-songcard"):
                            m_audio = gr.File(label=_tr("整首歌（WAV / MP3 / FLAC）"), file_types=AUDIO_TYPES,
                                              type="filepath", height=100, elem_id="m-audio")
                            m_lock = gr.Checkbox(value=True, label=_tr("先锁 BPM、识别调性（一站式）"))
                            m_presets = gr.CheckboxGroup([(PRESET_SHORT[k], k) for k in MASTER_PRESETS],
                                                         label=_tr("响度目标（可多选，每个导出一个文件）"),
                                                         value=[list(MASTER_PRESETS)[0], list(MASTER_PRESETS)[2]],
                                                         elem_classes="tt-tiles tt-tiles-2line")
                        with gr.Column(scale=4, min_width=520, elem_classes="tt-topstats"):
                            m_stats = gr.HTML(MASTER_EMPTY[0], elem_classes="tt-html")
                    with gr.Column(elem_classes="tt-card"):
                        m_style = gr.Radio([(_tr("自动") if k == AUTO_LABEL else k, k) for k in MASTER_STYLES],
                                           value=AUTO_LABEL, label=_tr("风格"), info=STYLE_DESC[AUTO_LABEL],
                                           elem_classes="tt-tiles tt-tiles-solid tt-tiles-style")
                    with gr.Row(equal_height=True):
                        with gr.Column(scale=2, min_width=320, elem_classes="tt-card"):
                            m_strength = gr.Slider(0, 2, value=1, step=0.1, label=_tr("强度"),
                                                   info=_tr("0 = 只做响度 · 1 = 正常 · 2 = 重"))
                            m_low = gr.Slider(-6, 6, value=0, step=0.5, label=_tr("低频"))
                            m_mid = gr.Slider(-6, 6, value=0, step=0.5, label=_tr("中频"))
                            m_high = gr.Slider(-6, 6, value=0, step=0.5, label=_tr("高频"))
                        with gr.Column(scale=3, min_width=420, elem_classes="tt-card"):
                            m_cmp = gr.Button(_tr("🎧 一键试听全部风格（约半分钟，挑好再导出）"), variant="primary",
                                              elem_classes="tt-cmp")
                            m_switch = gr.HTML(ui.style_switch_html([]), elem_classes="tt-html")
                    with gr.Accordion(_tr("高级设置：参考曲匹配、自定义响度、压鼓、声像"), open=False):
                        gr.Markdown(_tr("**参考曲匹配**：上传一首喜欢的歌，音色和响度向它靠拢"))
                        with gr.Row(equal_height=True):
                            m_ref = gr.File(label=_tr("参考曲（可选）"), file_types=AUDIO_TYPES, type="filepath",
                                            scale=2, height=120)
                            m_ref_loud = gr.Checkbox(value=True, label=_tr("另外导出一个和参考曲一样响的版本"), scale=1)
                        m_custom = gr.Number(value=0, label=_tr("自定义响度 LUFS（0 = 不用，例如 -12）"), maximum=0)
                        with gr.Row():
                            m_drum_auto = gr.Checkbox(value=True, label=_tr("鼓的音量自动判断"))
                            m_drum = gr.Slider(-9, 0, value=-6, step=0.5, label=_tr("手动：鼓的中低频（dB）"),
                                               info=_tr("关掉自动后生效；高频起头始终保留，鼓不会发闷"))
                        with gr.Row():
                            m_pan = gr.Slider(0, 1, value=0.6, step=0.05, label=_tr("声像收拢"),
                                              info=_tr("把长期偏一边的乐器往中间收；0 = 不动"))
                            m_eq = gr.Slider(0, 1, value=0.5, step=0.05, label=_tr("EQ 力度"),
                                             info=_tr("向商业发行曲的平均频谱靠拢的程度；0 = 不动"))
                    # results: hidden until the first export starts, so no empty boxes before that
                    with gr.Column(visible=False) as m_results:
                        m_out = gr.File(label=_tr("下载母带（每个响度目标一个 WAV）"), interactive=False, height=120)
                        with gr.Row(equal_height=False):
                            with gr.Column(scale=3, min_width=420):
                                m_eqplot = gr.HTML(MASTER_EMPTY[6], elem_classes="tt-html")
                            with gr.Column(scale=2, min_width=300):
                                m_report = gr.HTML(MASTER_EMPTY[7], elem_classes="tt-html")
                        with gr.Accordion(_tr("单独试听：原曲 / 母带后 / 手机外放模拟"), open=False):
                            with gr.Row():
                                m_before = _player(_tr("A · 原曲（调到同样响度）"))
                                m_after = _player(_tr("B · 母带后"))
                            with gr.Row():
                                m_pbefore = _player(_tr("手机外放模拟 · 原曲"))
                                m_pafter = _player(_tr("手机外放模拟 · 母带后"))
                    m_style.change(lambda v: gr.update(info=STYLE_DESC.get(v, "")), m_style, m_style)
                    m_cmp.click(on_style_preview, [m_audio, m_strength, m_low, m_mid, m_high, m_ref,
                                                   m_drum_auto, m_drum, m_pan, m_eq], [m_switch])
                    m_btn.click(lambda: gr.update(visible=True), None, m_results)
                    m_btn.click(on_master, [m_audio, m_lock, m_presets, m_custom, m_drum_auto, m_drum, m_pan, m_eq,
                                             m_style, m_strength, m_low, m_mid, m_high, m_ref, m_ref_loud],
                                [m_stats, m_out, m_before, m_after, m_pbefore, m_pafter, m_eqplot, m_report])

                # ---- audio: stem balancing
                with gr.Column(visible=False) as page_stems:
                    gr.HTML(ui.page_header(_tr("分轨混音"),
                                           _tr("放入 Suno 导出的分轨音频：自动测出每一轨的响度，按商业混音的常规比例重新配平，再清理低频、给人声让位，可以接着一键母带。")))
                    with gr.Row(equal_height=False):
                        s_files = gr.File(label=_tr("同一首歌的所有分轨音频（人声、鼓、贝斯、吉他……一次全选拖进来）"),
                                          file_types=AUDIO_TYPES, file_count="multiple", type="filepath", scale=2)
                        with gr.Column(scale=1, min_width=300, elem_classes="tt-card"):
                            s_strength = gr.Slider(0, 1.5, value=1.0, step=0.1, label=_tr("配平力度"),
                                                   info=_tr("0 = 保持 Suno 原样 · 1 = 正常 · 1.5 = 更接近标准比例"))
                            s_vocal = gr.Slider(-3, 3, value=0, step=0.5, label=_tr("人声突出程度 dB"),
                                                info=_tr("正数 = 人声更靠前，负数 = 更融进伴奏"))
                            s_clean = gr.Checkbox(value=True, label=_tr("清理没用的超低频（低频更干净）"))
                            s_pocket = gr.Checkbox(value=True, label=_tr("乐器给人声让位（人声更清楚）"))
                            s_clarity = gr.Checkbox(value=True, label=_tr("去浑浊（削掉堆积的低频和低中频，乐器往两边展开，鼓更清楚）"))
                            s_master = gr.Checkbox(value=True, label=_tr("配平后接着一键母带（AI 自动选风格）"))
                            s_btn = gr.Button(_tr("开始配平"), variant="primary", size="lg")
                    with gr.Row(equal_height=False):
                        with gr.Column(scale=2, min_width=320):
                            s_report = gr.HTML(ui.empty_panel(_tr("配平后，这里显示每条分轨调了多少"), 200),
                                               elem_classes="tt-html")
                        with gr.Column(scale=1, min_width=280):
                            s_out = gr.File(label=_tr("下载：母带 / 配平混音 / 配平后的分轨（zip，拖进 DAW）"),
                                            interactive=False, file_count="multiple", height=160)
                    with gr.Row():
                        s_before = _player(_tr("A：Suno 原始配比（响度对齐）"))
                        s_after = _player(_tr("B：配平后（响度对齐）"))
                    s_btn.click(on_stemmix, [s_files, s_strength, s_vocal, s_clean, s_pocket, s_clarity, s_master],
                                [s_report, s_out, s_before, s_after])

                # ---- MIDI alignment: one-click arrangement
                with gr.Column(visible=False) as page_arrange:
                    gr.HTML(ui.page_header(_tr("一键整理编曲"),
                                           _tr("放入同一首歌的所有分轨 MIDI 和分轨音频：删多余音、补漏音、固定 BPM、整理成一套编曲。")))
                    with gr.Row(equal_height=False):
                        a_files = gr.File(label=_tr("同一首歌的所有分轨 MIDI 和分轨音频（可以一次全选拖进来）"),
                                          file_types=[".mid", ".midi"] + AUDIO_TYPES,
                                          file_count="multiple", type="filepath", scale=2)
                        with gr.Column(scale=1, min_width=280, elem_classes="tt-card"):
                            a_bpm = gr.Number(value=0, label=_tr("固定 BPM（0 = 自动）"), minimum=0, maximum=400)
                            a_btn = gr.Button(_tr("一键整理"), variant="primary", size="lg")
                    with gr.Row(equal_height=False):
                        with gr.Column(scale=2, min_width=320):
                            a_report = gr.HTML(ui.empty_panel(_tr("整理后，这里显示每个乐器删了、补了多少音"), 200), elem_classes="tt-html")
                        with gr.Column(scale=1, min_width=280):
                            a_out = gr.File(label=_tr("下载：完整编曲 MIDI / 每个乐器单独的 MIDI"),
                                            interactive=False, file_count="multiple", height=140)
                    with gr.Row():
                        a_before = _player(_tr("整理前（Suno 原始 MIDI + 节拍器，简易音色）"))
                        a_after = _player(_tr("整理后（完整编曲 + 节拍器，简易音色）"))
                    with gr.Accordion(_tr("使用说明"), open=False):
                        gr.Markdown(ARRANGE_HOW)
                    a_timbre = gr.HTML("", elem_classes="tt-html")
                    a_btn.click(on_arrange, [a_files, a_bpm], [a_report, a_out, a_before, a_after, a_timbre])

                # ---- MIDI alignment: beat correction only
                with gr.Column(visible=False) as page_grid:
                    gr.HTML(ui.page_header(_tr("节拍校正"),
                                           _tr("只放 MIDI：把忽快忽慢的小节拉回标准长度，整首歌一个固定 BPM，音符对准网格。")))
                    with gr.Row(equal_height=False):
                        with gr.Column(scale=2, min_width=320):
                            g_files = gr.File(label=_tr("同一首歌的 MIDI（可以多选：鼓、贝斯、吉他、钢琴…）"),
                                              file_types=[".mid", ".midi"], file_count="multiple",
                                              type="filepath")
                            g_tempo = gr.HTML(EMPTY_TEMPO, elem_classes="tt-html")
                        with gr.Column(scale=1, min_width=280, elem_classes="tt-card"):
                            g_bpm = gr.Number(value=0, label=_tr("固定 BPM（0 = 自动）"), minimum=0, maximum=400)
                            g_grid = gr.Dropdown(list(GRIDS), value="1/16", label=_tr("对齐到网格"))
                            g_strength = gr.Slider(0, 100, value=100, step=5,
                                                   label=_tr("量化力度 %（调低保留一点人味）"))
                            g_strums = gr.Checkbox(value=True, label=_tr("保留扫弦的错落感"))
                            g_clean = gr.Checkbox(value=True, label=_tr("清理碎音和重复音"))
                            g_voices = gr.Checkbox(value=False, label=_tr("试听按乐器细分音色"))
                            g_btn = gr.Button(_tr("开始校正"), variant="primary", size="lg")
                    with gr.Row(equal_height=False):
                        with gr.Column(scale=2, min_width=320):
                            g_report = gr.HTML(ui.empty_panel(_tr("校正后，这里显示每个文件的结果"), 160), elem_classes="tt-html")
                        with gr.Column(scale=1, min_width=280):
                            g_out = gr.File(label=_tr("下载校正后的 MIDI"), interactive=False, file_count="multiple",
                                            height=140)
                    with gr.Row():
                        g_before = _player(_tr("校正前 + 节拍器（简易音色）"))
                        g_after = _player(_tr("校正后 + 节拍器（简易音色）"))
                    with gr.Accordion(_tr("使用说明"), open=False):
                        gr.Markdown(GRID_HOW)
                    g_files.upload(on_inspect, [g_files], [g_tempo])
                    g_btn.click(on_grid, [g_files, g_bpm, g_grid, g_strength, g_strums, g_clean, g_voices],
                                [g_report, g_out, g_before, g_after])

        pages = [page_lock, page_master, page_stems, page_arrange, page_grid]
        nav.change(lambda v: [gr.update(visible=(v == p)) for p in PAGES], nav, pages)
    return demo


def _free_port(start=7860, tries=100) -> int:
    import socket
    for port in range(start, start + tries):
        with socket.socket() as sk:
            try:
                sk.bind(("127.0.0.1", port))
                return port
            except OSError:
                continue
    return start


def serve():
    import os
    port = int(os.environ.get("TEMPOTAMER_PORT") or 0) or None
    browser = os.environ.get("TEMPOTAMER_NO_BROWSER") != "1"
    build().queue().launch(inbrowser=browser, server_name="127.0.0.1", server_port=port,
                           theme=theme(), css=ui.CSS + ui.STYLE_SWITCH_CSS + ui.B2_CSS + LANG_CSS, head=ui.PLAYHEAD_JS + ui.B2_JS + ui.KEEP_PLACE_HEAD,
                           footer_links=[], favicon_path=str(Path(__file__).resolve().parent / "data" / "icon.ico"))


def main():
    """Run the interface in a child process, and start it again when the language is switched."""
    import os
    import subprocess
    import sys
    if os.environ.get("TEMPOTAMER_CHILD") == "1":
        serve()
        return
    env = dict(os.environ, TEMPOTAMER_CHILD="1", TEMPOTAMER_PORT=str(_free_port()))
    while True:
        try:
            code = subprocess.call([sys.executable, "-m", "suno2daw.gui"], env=env)
        except KeyboardInterrupt:
            break
        if code != RESTART_CODE:
            sys.exit(code)
        env["TEMPOTAMER_NO_BROWSER"] = "1"
        env.pop("TEMPOTAMER_LANG", None)


if __name__ == "__main__":
    main()
