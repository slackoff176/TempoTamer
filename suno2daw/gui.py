"""Web UI for suno2daw: AI music alignment, audio and MIDI ("studio dark" look).

Run: suno2daw-gui  (or: python -m suno2daw.gui)
"""
from __future__ import annotations

import shutil
import tempfile
import zipfile
from pathlib import Path

try:
    import gradio as gr
except ImportError as e:  # pragma: no cover
    raise SystemExit("界面需要额外安装 gradio：pip install \"suno2daw[gui]\"") from e

import mido

from . import __version__
from . import ui_parts as ui
from .core import Suno2dawError, do_arrange, do_grid, do_inspect, do_lock, do_master, fmt_bpm
from .midi_tools import TempoMap
from .quantize import GRIDS

PAGES = ["锁 BPM", "母带导出", "一键整理编曲", "节拍校正"]
AUDIO_TYPES = [".wav", ".mp3", ".flac", ".ogg", ".aif", ".aiff"]
BUG = "出错了（程序问题，欢迎到 GitHub 提 Issue）"

GRID_HOW = """
### 为什么要做节拍校正
Suno 生成的歌速度一直在微微变化，导出的 MIDI 也跟着忽快忽慢，导进 DAW 以后音符总是对不上格子。
以前只能**一个小节一个小节地手动扣节奏**，费时费力还容易漏。

这里像用节拍器把整首歌过一遍，**一次性把每个快了或慢了的小节拉回标准长度**，所有节奏都卡准在网格上：

- **编辑轻松**：量化、复制粘贴段落、改编曲、换音色，都能像自己写的 MIDI 一样操作。
- **音质自己掌控**：目的不是还原 Suno 的原音频，而是拿到干净可控的 MIDI，挂上你自己的高质量音源。
- **少一分"AI 味"**：速度飘是 AI 音乐容易被听出来的原因之一，统一成稳定的节拍后这一点就没了。

同时会保留吉他扫弦的自然错落，清理 AI 转录留下的碎音和重复音。
**同一首歌的所有 MIDI（鼓、贝斯、吉他、钢琴……）一起上传**，它们会用同一个速度，导进 DAW 就是整齐的一套。
"""

ARRANGE_HOW = """
### 一键整理做了什么
把 Suno Studio 导出的**所有分轨 MIDI 和分轨音频**一起放进来（文件名保持 Suno 导出的样子，比如 `归墟 (Edit) (Bass).mid` / `.wav`，程序靠文件名认乐器、自动配对）。

1. **对齐**：自动测出每个 MIDI 比音频早多少（Suno 通常早 0.16–0.18 秒）。
2. **删多余的音**：在这个乐器自己的音频里找不到的音，删掉。
3. **补漏掉的音**：鼓的漏拍直接补；有音高的乐器只补"音频里明显在响、而且在这首歌音阶里"的音，宁可少补不乱加。
4. **节拍校正**：整首歌一个固定 BPM，全部对准网格，吉他扫弦保留错落。
5. **按编曲习惯整理**：每个乐器合并成一条轨道，设好乐器音色，力度调到正常范围，贝斯变成连贯的单音线，吉他最多 6 个音。

**准确度（用真实 Suno 歌曲测试）**：故意塞进去的假音，吉他、键盘能删掉约 85%，鼓 97%，贝斯约 60%；真音被误删的不到 1%（贝斯约 4%）。
补音比较保守：故意删掉的真音，鼓能补回约 87%，吉他、键盘、贝斯只能补回一部分，有些漏音补不回来。

没有分轨音频的乐器只做节拍校正和整理，不删也不补。
"""

LOCK_HOW = """
### 什么时候用
手上**没有 MIDI**，只有刚从 Suno（或 Udio、MiniMax 等任何平台）下载的**整首歌**，想拖进 DAW 跟着网格加乐器、剪辑、做混音。

### 它做了什么
1. **找拍子、认小节**：测出每一拍和每小节第一拍（Beat This 神经网络），修正漏检和多检，只保留真实的速度漂移。
2. **识别不该拉的段落**：前奏随意弹、间奏散板、结尾渐慢这类段落**保留原样**，不硬拉出怪声。
3. **逐拍变速**：用 Signalsmith 变速引擎一拍一拍地拉回标准长度，**音高不变**，拍与拍之间平滑衔接。
4. **对齐网格**：开头补一小段静音，让小节第一拍落在 DAW 的小节线上。
5. **节拍器对比**：A 是原曲加固定速度的节拍器，B 是锁定后加节拍器，戴上耳机一听就知道哪里跑了、修好没有。

### 在 DAW 里
工程速度设成上面写的 BPM，把锁定后的 WAV 放在第 1 小节开头，**不要再开拉伸**。
慢歌想按半速编（比如 163 当成 81.5）选「½×」，想要双倍速（比如三拍子 69 当成 138）选「2×」，再锁一次。
"""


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
        beat = ("librosa（备用）", None) if lr else ("未安装", False)
    ss = have_signalsmith()
    from . import timbre as tb
    tim = tb.available()
    return [("找拍子引擎", beat[0], beat[1]),
            ("变速引擎", "Signalsmith ✓" if ss else "未安装", True if ss else False),
            ("音色识别", "CLAP ✓" if tim else "未安装（可选）", True if tim else None),
            ("版本", f"v{__version__}", None)]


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
    return ui.svg_chart(xs, ys, "原始 MIDI 里的变速信息", "BPM", min_span=4)


EMPTY_TEMPO = ui.empty_panel("上传 MIDI 后，这里会显示它原来的速度曲线", 230)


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
              ui.empty_panel("锁定后，这里显示波形和拍子网格", 170),
              ui.empty_panel("锁定后，这里显示速度曲线", 230),
              ui.empty_panel("锁定后，这里显示报告", 230))


def _key_stat(x):
    key = x.get("key") or ""
    if not key:
        return ("调性", "—", "", "没能识别", False)
    tonic, mode = key.split(" ")
    if x.get("key_alt"):
        note = f"也可能是 {x['key_alt']}"
    elif x.get("key_changes"):
        t, n = x["key_changes"][0]
        more = f" 等 {len(x['key_changes'])} 处" if len(x["key_changes"]) > 1 else ""
        note = f"{int(t // 60)}:{int(t % 60):02d} 转 {n}{more}"
    else:
        note = "整首没有转调"
    return ("调性", tonic, mode, note, False)


def on_lock(audio, bpm, speed, fast, progress=gr.Progress()):
    if not audio:
        return LOCK_EMPTY[:6] + (ui.error_html("先拖入一首歌。"),)
    work = _workdir()
    src = _nice_copy(audio, work)
    try:
        res = do_lock(src, str(work / "锁定结果"), float(bpm) if bpm and bpm > 0 else None,
                      click=True, finer=not fast, half=(speed == "½×"), double=(speed == "2×"),
                      progress=lambda f, msg: progress(f, desc=msg))
    except Suno2dawError as e:
        return LOCK_EMPTY[:6] + (ui.error_html(f"出错了：{e}"),)
    except Exception as e:
        return LOCK_EMPTY[:6] + (ui.error_html(f"{BUG}：{type(e).__name__}: {e}"),)
    x = res.extra
    lo, hi = ui.smoothed_range(x["curve_before"])
    bars = "已对上小节线" if x["bar_aligned"] else "只保证每一拍对上网格"
    stats = ui.stats_html([
        ("DAW 工程速度设成", fmt_bpm(res.bpm), "BPM", f"原曲中位 {x['detected']:.2f}", True),
        ("原曲速度漂移", f"{lo:.1f}–{hi:.1f}", "BPM",
         "本来就很稳" if x["steady_dev"] < 0.3 else f"最大偏离 {x['steady_dev']:.2f} 拍", False),
        ("锁定后拍点误差", f"{x['err_median']:.1f}", "ms", f"95% 在 {x['err_p95']:.0f} ms 内", False),
        ("小节对齐", "✓" if x["bar_aligned"] else "—", "", bars, False),
        _key_stat(x),
    ])
    wave = ui.wave_svg(res.path, x["first_beat"], 60.0 / res.bpm, x["free"], x["pad"],
                       time_map=x.get("time_map"), key_changes=x.get("key_changes"))
    curve = ui.dual_tempo_svg(x["curve_before"], x["curve_after"], res.bpm, free=x["free"])
    report = ui.report_html(res.lines)
    return stats, res.path, res.preview_before, res.preview_after, wave, curve, report


# ---------------------------------------------------------------- MIDI: arrange / grid

MASTER_PRESETS = {"流媒体 −14 LUFS（Spotify / YouTube 等）": "stream",
                  "Apple Music −16 LUFS": "apple",
                  "短视频 / 外放 −10 LUFS（接近商业发行版）": "loud"}
MASTER_EMPTY = (ui.stats_html([("响度", "—", "LUFS", "母带后显示", True), ("鼓", "—", "", "自动判断", False),
                               ("EQ", "—", "", "向商业发行曲靠拢", False), ("声像", "—", "", "偏一边的乐器往中间收", False)]),
                None, None, None, None, None, ui.eq_svg([]), ui.empty_panel("母带后，这里显示报告", 230))


def on_master(audio, lock_first, presets, custom, drum_auto, drum_db, pan, eq, progress=gr.Progress()):
    if not audio:
        return MASTER_EMPTY[:7] + (ui.error_html("请先放入一首歌。"),)
    keys = tuple(MASTER_PRESETS[p] for p in (presets or []) if p in MASTER_PRESETS)
    custom_lufs = float(custom) if custom and float(custom) < 0 else None
    if not keys and custom_lufs is None:
        return MASTER_EMPTY[:7] + (ui.error_html("请至少选一个响度目标。"),)
    try:
        work = Path(tempfile.mkdtemp(prefix="tt_master_"))
        src = work / Path(audio).name
        shutil.copy(audio, src)
        res = do_master(str(src), str(work / "母带结果"), presets=keys, custom_lufs=custom_lufs,
                        drum="auto" if drum_auto else float(drum_db), pan_amount=float(pan),
                        eq_strength=float(eq), lock_first=bool(lock_first),
                        progress=lambda f, msg: progress(f, desc=msg))
    except Suno2dawError as e:
        return MASTER_EMPTY[:7] + (ui.error_html(f"出错了：{e}"),)
    except Exception as e:
        return MASTER_EMPTY[:7] + (ui.error_html(f"{BUG}：{type(e).__name__}: {e}"),)
    r = res.extra["r"]
    k0, (L0, tp0, plr0) = next(iter(r.after.items()))
    big = max((abs(v) for v in r.eq_db), default=0)
    items = [("母带后响度", f"{L0:.1f}", "LUFS", f"原曲 {r.before_lufs:.1f}，真峰值 {tp0:.1f}", True),
             ("鼓", f"{r.drum_db:.1f}" if r.drum_db < -0.05 else "不动", "dB" if r.drum_db < -0.05 else "",
              ("自动：偏响，已压" if r.drum_db < -0.05 else "自动：正常范围") if r.drum_auto else "手动", False),
             ("EQ", f"±{big:.1f}" if big > 0.3 else "基本不动", "dB" if big > 0.3 else "", "只修超出正常范围的部分", False),
             ("声像", f"{int(round(float(pan) * 100))}%", "", "偏一边的乐器往中间收", False)]
    if res.extra.get("bpm"):
        items.insert(1, ("BPM", fmt_bpm(res.extra["bpm"]), "", res.extra.get("key") or "", False))
    files = list(res.outputs)
    return (ui.stats_html(items), files, r.preview_before, r.preview_after, r.phone_before, r.phone_after,
            ui.eq_svg(r.eq_db), ui.report_html(res.lines))


def on_arrange(files, bpm, progress=gr.Progress()):
    if not files:
        return ui.error_html("先把同一首歌的 MIDI 和分轨音频拖进来。"), None, None, None, ""
    work = _workdir()
    srcs = [_nice_copy(f, work) for f in files]
    out_dir = work / "整理结果"
    try:
        res = do_arrange(srcs, str(out_dir), float(bpm) if bpm and bpm > 0 else None,
                         preview=True, progress=lambda f, msg: progress(f, desc=msg))
    except Suno2dawError as e:
        return ui.error_html(f"出错了：{e}"), None, None, None, ""
    except Exception as e:
        return ui.error_html(f"{BUG}：{type(e).__name__}: {e}"), None, None, None, ""
    singles = res.outputs[1:]
    files_out = [res.outputs[0]]
    if singles:
        zpath = work / f"{Path(res.outputs[0]).stem}_每个乐器单独.zip"
        with zipfile.ZipFile(zpath, "w") as z:
            for p in singles:
                z.write(p, Path(p).name)
        files_out.append(str(zpath))
    head = [f"整理完成：DAW 工程速度设成 {fmt_bpm(res.bpm)} BPM，导入「完整编曲」MIDI 就是一整套编曲。"]
    lines = [ln for ln in res.lines if not ln.startswith("音色（")]
    if res.extra.get("timbres"):
        lines = [ln for ln in lines if "听感：" not in ln and "几乎没有声音" not in ln]
    return (ui.report_html(head + lines), files_out, res.preview_before, res.preview_after,
            ui.timbre_html(res.extra.get("timbres", {})))


def on_grid(files, bpm, grid, strength, keep_strums, cleanup, full_voices=False,
            progress=gr.Progress()):
    if not files:
        return ui.error_html("先拖入一个或多个 MIDI 文件。"), None, None, None
    work = _workdir()
    srcs = [_nice_copy(f, work) for f in files]
    out_dir = work / "校正后"
    progress(0.2, desc="校正节拍中…")
    try:
        res = do_grid(srcs, str(out_dir), float(bpm) if bpm and bpm > 0 else None, grid,
                      strength / 100, keep_strums, cleanup, preview=True,
                      palette="full" if full_voices else "simple")
    except Suno2dawError as e:
        return ui.error_html(f"出错了：{e}"), None, None, None
    except Exception as e:
        return ui.error_html(f"{BUG}：{type(e).__name__}: {e}"), None, None, None
    files_out = list(res.outputs)
    if len(files_out) > 1:
        zpath = work / f"suno2daw_{fmt_bpm(res.bpm)}bpm_全部MIDI.zip"
        with zipfile.ZipFile(zpath, "w") as z:
            for p in res.outputs:
                z.write(p, Path(p).name)
        files_out.insert(0, str(zpath))
    head = [f"校正完成：DAW 工程速度设成 {fmt_bpm(res.bpm)} BPM。"]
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
        input_background_fill=ui.BG, input_border_color="#333741", input_border_color_focus=ui.ACCENT,
        input_placeholder_color=ui.FAINT, input_radius="8px", input_shadow="none",
        button_primary_background_fill=ui.ACCENT, button_primary_background_fill_hover="#FFB940",
        button_primary_text_color="#1A1404", button_primary_border_color=ui.ACCENT,
        button_secondary_background_fill="transparent", button_secondary_background_fill_hover="#1C1E24",
        button_secondary_text_color=ui.TEXT, button_secondary_border_color="#333741",
        button_large_radius="10px", button_small_radius="8px",
        checkbox_background_color=ui.BG, checkbox_background_color_selected=ui.ACCENT,
        checkbox_border_color="#333741", checkbox_border_color_selected=ui.ACCENT,
        checkbox_label_background_fill="transparent", checkbox_label_background_fill_selected="#2A2D35",
        checkbox_label_border_color="#333741", checkbox_label_text_color=ui.TEXT,
        checkbox_label_text_color_selected=ui.TEXT_HI,
        slider_color=ui.ACCENT, color_accent=ui.ACCENT, color_accent_soft="#2A2410",
        link_text_color=ui.ACCENT, link_text_color_hover="#FFC35C",
        panel_background_fill=ui.PANEL, panel_border_color=ui.LINE,
        table_border_color=ui.LINE, code_background_fill=ui.BG,
        loader_color=ui.ACCENT, stat_background_fill=ui.ACCENT,
        table_even_background_fill=ui.PANEL, table_odd_background_fill=ui.PANEL,
        table_row_focus="#1C1E24", table_text_color=ui.TEXT,
    )
    import inspect
    allowed = set(inspect.signature(gr.themes.Base.set).parameters)
    both = {k: v for k, v in dark.items() if k in allowed}
    # same colours in the browser's dark mode, so the look never flips to light
    both.update({k + "_dark": v for k, v in dark.items() if k + "_dark" in allowed})
    return gr.themes.Base(primary_hue="amber", neutral_hue="zinc", font=sans, font_mono=mono).set(**both)


def build() -> "gr.Blocks":
    with gr.Blocks(title="TempoTamer · AI 音乐对齐") as demo:
        with gr.Row(elem_id="tt-shell", equal_height=False):
            with gr.Column(elem_id="tt-side", scale=0, min_width=220):
                gr.HTML(ui.logo_html(), elem_classes="tt-html")
                nav = gr.Radio(PAGES, value=PAGES[0], show_label=False, container=False, elem_id="tt-nav")
                gr.HTML(ui.status_html(_engine_rows()), elem_classes="tt-html")

            with gr.Column(elem_id="tt-main", scale=1):
                # ---- audio alignment
                with gr.Column(visible=True) as page_lock:
                    gr.HTML(ui.page_header("锁 BPM",
                                           "把 AI 生成的整首歌锁成一个固定速度，拖进 DAW 每一拍都在网格上。"))
                    with gr.Row(equal_height=True):
                        l_audio = gr.File(label="整首歌（WAV / MP3 / FLAC），不用 MIDI", file_types=AUDIO_TYPES,
                                          type="filepath", scale=2, height=200)
                        with gr.Column(scale=1, min_width=280, elem_classes="tt-card"):
                            l_bpm = gr.Number(value=0, label="目标 BPM（0 = 自动）", minimum=0, maximum=400)
                            l_speed = gr.Radio(["自动", "½×", "2×"], value="自动", label="速度（相对自动结果）",
                                               info="慢歌被测成两倍速选 ½×，想要双倍速选 2×")
                            l_fast = gr.Checkbox(value=False, label="快速模式（音质稍差）")
                    with gr.Row():
                        l_btn = gr.Button("开始锁定", variant="primary", size="lg", scale=2)
                        l_out = gr.File(label="下载锁定后的 WAV", interactive=False, scale=1, height=90)
                    l_stats = gr.HTML(LOCK_EMPTY[0], elem_classes="tt-html")
                    l_wave = gr.HTML(LOCK_EMPTY[4], elem_classes="tt-html")
                    with gr.Row():
                        l_before = gr.Audio(label="A · 原曲 + 节拍器", interactive=False, elem_id="tt-before")
                        l_after = gr.Audio(label="B · 锁定后 + 节拍器", interactive=False, elem_id="tt-after")
                    with gr.Row(equal_height=False):
                        with gr.Column(scale=3, min_width=420):
                            l_curve = gr.HTML(LOCK_EMPTY[5], elem_classes="tt-html")
                        with gr.Column(scale=2, min_width=300):
                            l_report = gr.HTML(LOCK_EMPTY[6], elem_classes="tt-html")
                    with gr.Accordion("使用说明", open=False):
                        gr.Markdown(LOCK_HOW)
                    l_btn.click(on_lock, [l_audio, l_bpm, l_speed, l_fast],
                                [l_stats, l_out, l_before, l_after, l_wave, l_curve, l_report])

                # ---- one-stop mastering export
                with gr.Column(visible=False) as page_master:
                    gr.HTML(ui.page_header("母带导出",
                                           "一站式：锁 BPM、识别调性、压鼓、平衡 EQ 和声像，按用途做响度，一次导出多个版本。"))
                    with gr.Row(equal_height=True):
                        m_audio = gr.File(label="整首歌（WAV / MP3 / FLAC）", file_types=AUDIO_TYPES,
                                          type="filepath", scale=2, height=220, elem_id="m-audio")
                        with gr.Column(scale=1, min_width=300, elem_classes="tt-card"):
                            m_lock = gr.Checkbox(value=True, label="先锁 BPM、识别调性（一站式）")
                            m_presets = gr.CheckboxGroup(list(MASTER_PRESETS), label="响度目标（可多选，每个导出一个文件）",
                                                         value=[list(MASTER_PRESETS)[0], list(MASTER_PRESETS)[2]])
                            m_custom = gr.Number(value=0, label="自定义响度 LUFS（0 = 不用，例如 -12）", maximum=0)
                    with gr.Accordion("处理细节（一般不用改）", open=False):
                        with gr.Row():
                            m_drum_auto = gr.Checkbox(value=True, label="鼓的音量自动判断")
                            m_drum = gr.Slider(-9, 0, value=-6, step=0.5, label="手动：鼓的中低频（dB）",
                                               info="关掉自动后生效；高频起头始终保留，鼓不会发闷")
                        with gr.Row():
                            m_pan = gr.Slider(0, 1, value=0.6, step=0.05, label="声像收拢",
                                              info="把长期偏一边的乐器往中间收；0 = 不动")
                            m_eq = gr.Slider(0, 1, value=0.5, step=0.05, label="EQ 力度",
                                             info="向商业发行曲的平均频谱靠拢的程度；0 = 不动")
                    with gr.Row(equal_height=False):
                        m_btn = gr.Button("开始制作", variant="primary", size="lg", scale=2)
                        m_out = gr.File(label="下载母带（每个响度目标一个 WAV）", interactive=False, scale=1, height=120)
                    m_stats = gr.HTML(MASTER_EMPTY[0], elem_classes="tt-html")
                    with gr.Row():
                        m_before = gr.Audio(label="A · 原曲（调到同样响度）", interactive=False)
                        m_after = gr.Audio(label="B · 母带后", interactive=False)
                    with gr.Row():
                        m_pbefore = gr.Audio(label="手机外放模拟 · 原曲", interactive=False)
                        m_pafter = gr.Audio(label="手机外放模拟 · 母带后", interactive=False)
                    with gr.Row(equal_height=False):
                        with gr.Column(scale=3, min_width=420):
                            m_eqplot = gr.HTML(MASTER_EMPTY[6], elem_classes="tt-html")
                        with gr.Column(scale=2, min_width=300):
                            m_report = gr.HTML(MASTER_EMPTY[7], elem_classes="tt-html")
                    m_btn.click(on_master, [m_audio, m_lock, m_presets, m_custom, m_drum_auto, m_drum, m_pan, m_eq],
                                [m_stats, m_out, m_before, m_after, m_pbefore, m_pafter, m_eqplot, m_report])

                # ---- MIDI alignment: one-click arrangement
                with gr.Column(visible=False) as page_arrange:
                    gr.HTML(ui.page_header("一键整理编曲",
                                           "放入同一首歌的所有分轨 MIDI 和分轨音频：删多余音、补漏音、固定 BPM、整理成一套编曲。"))
                    with gr.Row(equal_height=False):
                        a_files = gr.File(label="同一首歌的所有分轨 MIDI 和分轨音频（可以一次全选拖进来）",
                                          file_types=[".mid", ".midi"] + AUDIO_TYPES,
                                          file_count="multiple", type="filepath", scale=2)
                        with gr.Column(scale=1, min_width=280, elem_classes="tt-card"):
                            a_bpm = gr.Number(value=0, label="固定 BPM（0 = 自动）", minimum=0, maximum=400)
                            a_btn = gr.Button("一键整理", variant="primary", size="lg")
                    with gr.Row(equal_height=False):
                        with gr.Column(scale=2, min_width=320):
                            a_report = gr.HTML(ui.empty_panel("整理后，这里显示每个乐器删了、补了多少音", 200), elem_classes="tt-html")
                        with gr.Column(scale=1, min_width=280):
                            a_out = gr.File(label="下载：完整编曲 MIDI / 每个乐器单独的 MIDI",
                                            interactive=False, file_count="multiple", height=140)
                    with gr.Row():
                        a_before = gr.Audio(label="整理前（Suno 原始 MIDI + 节拍器，简易音色）", interactive=False)
                        a_after = gr.Audio(label="整理后（完整编曲 + 节拍器，简易音色）", interactive=False)
                    with gr.Accordion("使用说明", open=False):
                        gr.Markdown(ARRANGE_HOW)
                    a_timbre = gr.HTML("", elem_classes="tt-html")
                    a_btn.click(on_arrange, [a_files, a_bpm], [a_report, a_out, a_before, a_after, a_timbre])

                # ---- MIDI alignment: beat correction only
                with gr.Column(visible=False) as page_grid:
                    gr.HTML(ui.page_header("节拍校正",
                                           "只放 MIDI：把忽快忽慢的小节拉回标准长度，整首歌一个固定 BPM，音符对准网格。"))
                    with gr.Row(equal_height=False):
                        with gr.Column(scale=2, min_width=320):
                            g_files = gr.File(label="同一首歌的 MIDI（可以多选：鼓、贝斯、吉他、钢琴…）",
                                              file_types=[".mid", ".midi"], file_count="multiple",
                                              type="filepath")
                            g_tempo = gr.HTML(EMPTY_TEMPO, elem_classes="tt-html")
                        with gr.Column(scale=1, min_width=280, elem_classes="tt-card"):
                            g_bpm = gr.Number(value=0, label="固定 BPM（0 = 自动）", minimum=0, maximum=400)
                            g_grid = gr.Dropdown(list(GRIDS), value="1/16", label="对齐到网格")
                            g_strength = gr.Slider(0, 100, value=100, step=5,
                                                   label="量化力度 %（调低保留一点人味）")
                            g_strums = gr.Checkbox(value=True, label="保留扫弦的错落感")
                            g_clean = gr.Checkbox(value=True, label="清理碎音和重复音")
                            g_voices = gr.Checkbox(value=False, label="试听按乐器细分音色")
                            g_btn = gr.Button("开始校正", variant="primary", size="lg")
                    with gr.Row(equal_height=False):
                        with gr.Column(scale=2, min_width=320):
                            g_report = gr.HTML(ui.empty_panel("校正后，这里显示每个文件的结果", 160), elem_classes="tt-html")
                        with gr.Column(scale=1, min_width=280):
                            g_out = gr.File(label="下载校正后的 MIDI", interactive=False, file_count="multiple",
                                            height=140)
                    with gr.Row():
                        g_before = gr.Audio(label="校正前 + 节拍器（简易音色）", interactive=False)
                        g_after = gr.Audio(label="校正后 + 节拍器（简易音色）", interactive=False)
                    with gr.Accordion("使用说明", open=False):
                        gr.Markdown(GRID_HOW)
                    g_files.upload(on_inspect, [g_files], [g_tempo])
                    g_btn.click(on_grid, [g_files, g_bpm, g_grid, g_strength, g_strums, g_clean, g_voices],
                                [g_report, g_out, g_before, g_after])

        pages = [page_lock, page_master, page_arrange, page_grid]
        nav.change(lambda v: [gr.update(visible=(v == p)) for p in PAGES], nav, pages)
    return demo


def main():
    build().queue().launch(inbrowser=True, server_name="127.0.0.1",
                           theme=theme(), css=ui.CSS, head=ui.PLAYHEAD_JS, footer_links=[])


if __name__ == "__main__":
    main()
