"""Operations shared by the command line and the web UI.

Two goals, one place:
- MIDI alignment:  do_grid (beat correction), do_arrange (one-click arrangement
  of Suno MIDI stems, checked against their audio), do_inspect (what's in a MIDI)
- audio alignment: do_lock (lock a whole song's audio to one BPM)

Each returns a Result with human-readable report lines (Chinese) and the
files it wrote.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

import mido

from .audio_tools import AUDIO_EXT, load_mono, onset_envelope
from .audio_tools import measure_offset as _measure_offset
from .midi_tools import TempoMap, inspect, note_onsets


class Suno2dawError(Exception):
    """A problem the user can fix (bad file, nothing to compare, ...)."""


@dataclass
class Result:
    lines: list = field(default_factory=list)
    path: Optional[str] = None
    bpm: Optional[float] = None
    outputs: list = field(default_factory=list)
    preview_before: Optional[str] = None
    preview_after: Optional[str] = None
    extra: dict = field(default_factory=dict)

    @property
    def text(self) -> str:
        return "\n".join(self.lines)


def fmt_bpm(x: float) -> str:
    return f"{x:.2f}".rstrip("0").rstrip(".")


def out_path(src: str, out: Optional[str], suffix: str) -> str:
    if out:
        return out
    p = Path(src)
    return str(p.with_name(f"{p.stem}_{suffix}.mid"))


def _load_midi(path: str) -> mido.MidiFile:
    try:
        return mido.MidiFile(path)
    except Exception as e:  # mido raises several kinds of errors on bad files
        raise Suno2dawError(f"读不了这个 MIDI 文件：{e}") from e


def _load_audio(path: str):
    try:
        return load_mono(path)
    except Exception as e:
        raise Suno2dawError(f"读不了这个音频文件（支持 WAV/FLAC/MP3/OGG）：{e}") from e


def do_inspect(midi_path: str) -> Result:
    mid = _load_midi(midi_path)
    r = inspect(mid)
    t = r["tempo"]
    res = Result()
    say = res.lines.append
    say(f"文件：{Path(midi_path).name}")
    say(f"分辨率：{r['ticks_per_beat']} ticks/拍，音符 {r['note_count']} 个")
    if t["changes"] <= 1 or abs(t["max"] - t["min"]) < 0.01:
        say(f"速度：固定 {fmt_bpm(t['median'])} BPM")
    else:
        say(f"速度：变速，{fmt_bpm(t['min'])}–{fmt_bpm(t['max'])} BPM，"
            f"共 {t['changes']} 个速度点，中位数 {fmt_bpm(t['median'])} BPM")
        say("  → FL Studio 等软件常常忽略 MIDI 里的变速信息，建议做一次「节拍校正」。")
    if r["first_note_sec"] is not None:
        say(f"第一个音符：{r['first_note_sec']:.3f} 秒，最后一个：{r['last_note_sec']:.1f} 秒")
    for tr in r["tracks"]:
        say(f"  轨道 {tr['index']}: {tr['name']}（{tr['notes']} 个音符）")
    res.bpm = t["median"]
    return res


GRID_HELP = "节拍校正：把每个忽快忽慢的小节拉回标准长度，整首歌用一个固定 BPM，音符对准网格。"


def do_grid(midi_paths: list, out_dir: Optional[str] = None, bpm: Optional[float] = None,
            grid: str = "1/16", strength: float = 1.0, keep_strums: bool = True,
            cleanup: bool = True, preview: bool = False, palette: str = "simple") -> Result:
    """Beat-correct one or more MIDI files from the same song (same fixed BPM for all)."""
    if out_dir:
        Path(out_dir).mkdir(parents=True, exist_ok=True)
    from .quantize import GRIDS, regrid
    if not midi_paths:
        raise Suno2dawError("没有收到 MIDI 文件。")
    if grid not in GRIDS:
        raise Suno2dawError(f"不认识的网格：{grid}（可选：{'、'.join(GRIDS)}）")
    mids = [(_load_midi(p), p) for p in midi_paths]
    if bpm is None:
        tm = TempoMap.from_midi(mids[0][0])
        on = note_onsets(mids[0][0], tm)
        bpm = float(round(tm.bpm_stats(until_sec=on[-1] if on else None)["median"]))
    res = Result(bpm=bpm)
    say = res.lines.append
    first = None
    for mid, path in mids:
        try:
            out, rep = regrid(mid, bpm=bpm, grid=grid, strength=strength,
                              keep_strums=keep_strums, cleanup=cleanup)
        except ValueError:
            say(f"跳过 {Path(path).name}：里面没有音符。")
            continue
        p = Path(path)
        dst = Path(out_dir) / f"{p.stem}_{fmt_bpm(bpm)}bpm_grid.mid" if out_dir else \
            p.with_name(f"{p.stem}_{fmt_bpm(bpm)}bpm_grid.mid")
        out.save(dst)
        res.outputs.append(str(dst))
        first = first or rep
        lo, hi = rep.original_bpm_range
        extra = []
        if rep.strum_groups:
            extra.append(f"保留了 {rep.strum_groups} 处扫弦")
        if rep.removed_short:
            extra.append(f"清掉 {rep.removed_short} 个碎音")
        if rep.merged_duplicates:
            extra.append(f"合并 {rep.merged_duplicates} 个重复音")
        say(f"✓ {p.name}：{rep.notes_out} 个音符，原来 {fmt_bpm(lo)}–{fmt_bpm(hi)} BPM"
            + (f"，{'，'.join(extra)}" if extra else ""))
    if not res.outputs:
        raise Suno2dawError("这些文件里都没有音符。")
    lo_bar, hi_bar = first.bar_len_range
    std_bar = 240.0 / bpm
    res.lines[:0] = [
        f"整首歌统一成 {fmt_bpm(bpm)} BPM，网格 {grid}，量化力度 {strength * 100:.0f}%。",
        f"原来每小节长 {lo_bar:.2f}–{hi_bar:.2f} 秒，现在全部是 {std_bar:.2f} 秒。",
        f"Suno 的音符整体{'提前' if first.bias_ticks < 0 else '延后'}了约 "
        f"{abs(first.bias_ticks):.0f} tick（{abs(first.bias_ticks) / mids[0][0].ticks_per_beat * 60000 / bpm:.0f} 毫秒），已一并修正。",
        "",
    ]
    say("")
    say(f"在 DAW 里把工程速度设成 {fmt_bpm(bpm)}，导入这些 MIDI，就都在网格上了。")
    if preview:
        from .preview import SIMPLE_NAMES, VOICE_NAMES, render, save, track_voices
        label = SIMPLE_NAMES if palette == "simple" else VOICE_NAMES
        names = []
        for mid, path in mids:
            vs = sorted({label.get(v, v) for v in track_voices(mid, palette).values()})
            if vs:
                names.append(f"{Path(path).stem}：{'、'.join(vs)}")
        if names:
            say("试听音色（按 MIDI 里的乐器自动选择）：" + "；".join(names))
        base = Path(res.outputs[0]).parent
        res.preview_before = save(render([m for m, _ in mids], click_bpm=bpm, palette=palette),
                                  str(base / "试听_校正前_带节拍器.mp3"))
        res.preview_after = save(render([mido.MidiFile(p) for p in res.outputs], click_bpm=bpm,
                                        palette=palette),
                                 str(base / "试听_校正后_带节拍器.mp3"))
    return res


# ---------------------------------------------------------------- one-click arrangement

MIDI_EXT = {".mid", ".midi"}
_NAME_HINTS = [
    (("backing", "和声"), "backing"), (("vocal", "人声", "主唱"), "vocal"),
    (("percussion", "打击"), "perc"), (("drum", "鼓"), "drums"),
    (("bass", "贝斯", "低音"), "bass"), (("guitar", "吉他"), "guitar"),
    (("keyboard", "keys", "piano", "键盘", "钢琴"), "keys"),
    (("string", "弦乐"), "strings"), (("brass", "铜管"), "brass"),
    (("woodwind", "木管"), "woodwind"), (("synth", "合成"), "synth"), (("fx", "音效"), "fx"),
]


def guess_instrument(path: str):
    """Instrument key from a Suno stem file name, e.g. '归墟 (Edit) (Bass) (1).wav' -> 'bass'."""
    import re
    name = Path(path).stem.lower()
    for words, key in _NAME_HINTS:
        for w in words:
            if (re.search(rf"\b{w}", name) if w.isascii() else w in name):
                return key
    return None


def _instrument_from_midi(mid: mido.MidiFile):
    from .preview import track_voices
    voices = set(track_voices(mid).values())
    for v, key in (("drums", "drums"), ("bass", "bass"), ("guitar", "guitar"), ("nylon", "guitar"),
                   ("strings", "strings"), ("brass", "brass"), ("woodwind", "woodwind"),
                   ("synth", "synth"), ("voice", "vocal"), ("piano", "keys"), ("organ", "keys")):
        if v in voices:
            return key
    return "keys"


def pair_stems(paths: list) -> tuple:
    """Group uploaded files into (instrument key, midi path, audio path or None)."""
    midis, audios, notes = {}, {}, []
    for p in paths:
        ext = Path(p).suffix.lower()
        key = guess_instrument(p)
        if ext in MIDI_EXT:
            if key is None:
                key = _instrument_from_midi(_load_midi(p))
            k, i = key, 2
            while k in midis:
                k, i = f"{key}#{i}", i + 1
            midis[k] = p
        elif ext in AUDIO_EXT:
            if key is None:
                notes.append(f"认不出 {Path(p).name} 是哪个乐器（文件名里没有乐器名），没有用到。")
                continue
            audios.setdefault(key, p)
        else:
            notes.append(f"跳过 {Path(p).name}：不是 MIDI 或音频文件。")
    pairs = []
    for k, m in midis.items():
        pairs.append((k, m, audios.get(k.split("#")[0])))
    used = {k.split("#")[0] for k in midis}
    for k, a in audios.items():
        if k not in used:
            notes.append(f"{Path(a).name} 没有对应的 MIDI（比如人声、FX 通常导不出 MIDI），只当参考用。")
    return pairs, notes


def measure_offset(midi_path: str, audio_path: str, default: float = 0.17) -> float:
    """How much later the audio is than the MIDI (Suno: usually ~0.16-0.18 s)."""
    try:
        mid = _load_midi(midi_path)
        onsets = note_onsets(mid, TempoMap.from_midi(mid))
        lag, score = _measure_offset(onset_envelope(_load_audio(audio_path)), onsets)
        return float(lag) if (-1.0 < lag < 1.0 and score > 0.1) else default
    except Exception:
        return default


def song_title(paths: list) -> str:
    """'归墟 (Edit) (Bass).mid' -> '归墟'."""
    import re
    for p in paths:
        t = re.sub(r"\s*[\(（].*$", "", Path(p).stem).strip()
        if t:
            return t
    return "Song"


def _safe_part(s: str) -> str:
    import re
    return re.sub(r'[\\/:*?"<>|]+', "", s).replace(" ", "")


def do_arrange(paths: list, out_dir: str, bpm: Optional[float] = None, preview: bool = True,
               title: Optional[str] = None, progress=None, timbre: bool = True) -> Result:
    """One click: clean every stem and write one multi-track arrangement at a fixed BPM."""
    from .arrange import Stem, arrange, info_for
    pairs, notes = pair_stems(paths)
    if not pairs:
        raise Suno2dawError("没有找到 MIDI 文件。请把同一首歌导出的 MIDI（和分轨音频）一起放进来。")
    first = _load_midi(pairs[0][1])
    if bpm is None:
        tm = TempoMap.from_midi(first)
        on = note_onsets(first, tm)
        bpm = float(round(tm.bpm_stats(until_sec=on[-1] if on else None)["median"]))
    stems = []
    for i, (k, m, a) in enumerate(pairs):
        if progress:
            progress(0.05 + 0.4 * i / len(pairs), f"对齐 {info_for(k)['label']} 的 MIDI 和音频…")
        stems.append(Stem(k, m, a, measure_offset(m, a) if a else 0.17))
    timbres = {}
    if timbre:
        from . import timbre as tb
        if tb.available():
            with_audio = [(k, a) for k, _, a in pairs if a and info_for(k)["label"] not in ("人声旋律", "和声")]
            for i, (k, a) in enumerate(with_audio):
                if progress:
                    progress(0.45 + 0.05 * i / max(1, len(with_audio)), f"识别 {info_for(k)['label']} 的音色…")
                try:
                    timbres[k] = tb.identify(a, k)
                except Exception:  # noqa: BLE001  timbre labels are a bonus
                    pass
    if progress:
        progress(0.5, "检查多余和漏掉的音、整理编曲…")
    title = title or song_title([m for _, m, _ in pairs])
    combined, results, (tonic, mode, scale) = arrange(stems, bpm, title, timbres)
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    stem_name = title
    combined_path = out / f"{stem_name}_完整编曲_{fmt_bpm(bpm)}bpm.mid"
    combined.save(combined_path)
    res = Result(bpm=bpm, path=str(combined_path))
    res.outputs.append(str(combined_path))
    say = res.lines.append
    say(f"整首歌统一成 {fmt_bpm(bpm)} BPM，全部对准网格。")
    say(f"调式：{tonic} {mode}（音阶 {' '.join(scale)}），补音只补这个音阶里的音。")
    say("")
    for k, r in results.items():
        info = info_for(k)
        t = timbres.get(k)
        sound = f"_听感{_safe_part(t.name.split(' / ')[0])}" if t and not t.silent and not t.uncertain else ""
        p = out / f"{stem_name}_{info['label']}{'' if '#' not in k else k.split('#')[1]}{sound}_{fmt_bpm(bpm)}bpm_整理版.mid"
        r.midi.save(p)
        res.outputs.append(str(p))
        if r.skipped_checks:
            say(f"{info['label']}：{r.notes_in} → {r.notes_out} 个音（没有分轨音频，只做了节拍和整理）")
        else:
            extra = f"，清掉调外碎音 {r.removed_out_of_key}" if r.removed_out_of_key else ""
            say(f"{info['label']}：{r.notes_in} → {r.notes_out} 个音（删掉多余 {r.removed_extra}，"
                f"补上漏掉 {r.added_missing}{extra}）")
    if timbres:
        from .timbre import describe
        say("")
        say("音色（听感像什么，导入 DAW 时在你的音源库里找同类音色；MIDI 轨道名和 GM 音色也已按此设置）：")
        for k, t in timbres.items():
            say(f"{info_for(k)['label']}：{describe(t)}")
        res.extra["timbres"] = {info_for(k)["label"] + ("" if "#" not in k else k.split("#")[1]): t
                                for k, t in timbres.items()}
    for n in notes:
        say(n)
    say("")
    say(f"在 DAW 里把工程速度设成 {fmt_bpm(bpm)}，导入完整编曲 MIDI，每条轨道挂上你的音源就行。")
    if preview:
        if progress:
            progress(0.9, "生成试听…")
        from .preview import render, save
        res.preview_before = save(render([_load_midi(m) for _, m, _ in pairs], click_bpm=bpm),
                                  str(out / "试听_整理前_原始MIDI_带节拍器.mp3"))
        res.preview_after = save(render([combined], click_bpm=bpm), str(out / "试听_整理后_完整编曲_带节拍器.mp3"))
    return res


def do_lock(audio_path: str, out_dir: Optional[str] = None, bpm: Optional[float] = None,
            click: bool = True, finer: bool = True, progress=None, half: bool = False,
            double: bool = False) -> Result:
    """Lock a whole song's audio to one constant BPM (no MIDI needed)."""
    from .audiolock import LockError, lock_audio
    out = out_dir or str(Path(audio_path).with_name(f"{Path(audio_path).stem}_锁定BPM"))
    try:
        r = lock_audio(audio_path, out, bpm=bpm, click=click, finer=finer, progress=progress,
                       half=half, double=double)
    except LockError as e:
        raise Suno2dawError(str(e)) from e
    import numpy as np
    yb = np.asarray(r.curve_before[1], float)
    if len(yb) >= 16:
        yb = np.convolve(yb, np.ones(16) / 16, mode="valid")
    lo, hi = (float(yb.min()), float(yb.max())) if len(yb) else r.before_range
    lines = [f"目标速度：{fmt_bpm(r.bpm)} BPM（原曲中位速度 {r.detected_bpm:.2f}）",
             f"原曲速度范围：{lo:.1f} – {hi:.1f} BPM（按约 16 拍平滑）",
             f"可靠的拍点：{r.trusted * 100:.0f}%"]
    if r.steady_dev_beats < 0.3:
        lines.append(f"诊断：这首歌本来就很稳（像是跟着节拍器录的，最大偏差只有 {r.steady_dev_beats:.2f} 拍），"
                     f"其实可以不处理：DAW 直接设 {r.steady_bpm:.2f} BPM 就行。下面的锁定版只做了很小的修正。")
    elif r.steady_dev_beats < 99:
        lines.append(f"诊断：速度有漂移（最大偏离固定速度 {r.steady_dev_beats:.2f} 拍），建议使用锁定版。")
    for a, b in r.free_sections:
        lines.append(f"不锁定 {a:.1f}–{b:.1f} 秒：节奏不清晰或明显变速，保留原样")
    lines += [f"锁定后拍点误差：中位 {r.error_ms_median:.1f} ms，95% 的拍子在 {r.error_ms_p95:.1f} ms 以内",
              f"开头补了 {r.pad:.3f} 秒静音，第一拍落在 {r.first_beat:.3f} 秒（网格整拍上）",
              f"在 DAW 里：工程速度设成 {fmt_bpm(r.bpm)} BPM，音频放在第 1 小节开头，不要再拉伸。"]
    if r.bar_aligned:
        lines.append("已识别小节：正歌的小节第一拍落在 DAW 的小节线上（节拍器重音 = 小节第一拍）。")
    else:
        lines.append("注意：工具只保证每一拍对上网格，第 1 小节第 1 拍可能要手动挪一两拍。")
    if r.compound_halved:
        lines.append("识别为三拍子：按每小节 3 拍计数，没有当成双倍速。"
                     "如果想要双倍速，把「速度」选成 2× 再锁一次。")
    if r.key:
        k = f"调性：{r.key}"
        if r.key_alt:
            k += f"（也可能是 {r.key_alt}，两者听感接近，以耳朵为准）"
        if r.key_changes:
            k += "；转调：" + "，".join(f"约 {int(t // 60)}:{int(t % 60):02d} 转 {n}" for t, n in r.key_changes)
            k += "（时间按锁定后的文件算）"
        k += "。锁 BPM 不改音高，锁定前后调不变。"
        lines.append(k)
    lines.append("找拍子用的是：" + ("Beat This（神经网络，能认小节，推荐）" if r.engine == "beatthis"
                                   else "librosa（Beat This 模型没装好时的备用方案，编曲稀疏的歌可能数错拍）"))
    lines.append("变速引擎：Signalsmith Stretch（音高不变）")
    res = Result(lines=lines, path=r.output, bpm=r.bpm, outputs=[r.output],
                 preview_before=r.click_before, preview_after=r.click_after)
    res.extra = {"key": r.key, "key_alt": r.key_alt, "key_conf": r.key_confidence,
                 "key_changes": r.key_changes, "time_map": r.time_map, "curve_before": r.curve_before, "curve_after": r.curve_after,
                 "first_beat": r.first_beat, "pad": r.pad, "free": r.free_sections,
                 "err_median": r.error_ms_median, "err_p95": r.error_ms_p95,
                 "bar_aligned": r.bar_aligned, "before_range": r.before_range,
                 "detected": r.detected_bpm, "engine": r.engine, "compound": r.compound_halved,
                 "steady_dev": r.steady_dev_beats}
    return res


def do_master(audio_path: str, out_dir: Optional[str] = None, presets=("stream", "loud"),
              custom_lufs: Optional[float] = None, drum="auto", pan_amount: float = 0.6,
              eq_strength: float = 0.5, lock_first: bool = False, progress=None) -> Result:
    """One-stop export: (optionally lock BPM + key first), then master to one or more loudness targets."""
    from .master import MasterError, PRESETS, master_audio
    say = progress or (lambda f, m: None)
    stem = Path(audio_path).stem
    out = Path(out_dir or Path(audio_path).with_name(f"{stem}_母带"))
    out.mkdir(parents=True, exist_ok=True)
    lines, extra = [], {}
    src = audio_path
    if lock_first:
        lr = do_lock(audio_path, str(out / "锁BPM"), click=False,
                     progress=lambda f, m: say(0.45 * f, "锁 BPM：" + m))
        src = lr.path
        extra.update(bpm=lr.bpm, key=lr.extra.get("key"), key_alt=lr.extra.get("key_alt"),
                     key_changes=lr.extra.get("key_changes"))
        lines.append(f"已锁 BPM：{fmt_bpm(lr.bpm)}，DAW 工程速度设成这个数，音频放在第 1 小节开头。")
        if lr.extra.get("key"):
            lines.append(f"调性：{lr.extra['key']}" + (f"（也可能是 {lr.extra['key_alt']}）" if lr.extra.get("key_alt") else ""))
    base = 0.45 if lock_first else 0.0
    try:
        r = master_audio(src, str(out), presets=presets, custom_lufs=custom_lufs, drum=drum,
                         pan_amount=pan_amount, eq_strength=eq_strength,
                         progress=lambda f, m: say(base + (1 - base) * f, m))
    except MasterError as e:
        raise Suno2dawError(str(e)) from e
    labels = {k: lab for k, lab, _, _ in PRESETS}
    labels["custom"] = f"自定义 {custom_lufs:g} LUFS" if custom_lufs is not None else "自定义"
    lines.append(f"原曲响度 {r.before_lufs:.1f} LUFS，真峰值 {r.before_tp:.1f} dBTP。")
    for k, (L, tp, plr) in r.after.items():
        lines.append(f"{labels.get(k, k)}：{L:.1f} LUFS，真峰值 {tp:.1f} dBTP，峰值与响度差 {plr:.1f} dB"
                     + ("（商业发行版一般 8–10 dB，再小就开始被压扁）" if plr < 8 else "") + "。")
    if r.drum_db < -0.05:
        lines.append(f"鼓：{'自动判断偏响，' if r.drum_auto else ''}中低频压 {-r.drum_db:.1f} dB，"
                     "每一下鼓击的高频起头保留，手机上不吵也不发闷。")
    else:
        lines.append("鼓：" + ("占比在商业发行曲的正常范围内，没有动。" if r.drum_auto else "没有调整。"))
    big = max((abs(v) for v in r.eq_db), default=0)
    lines.append("EQ：" + (f"向商业发行曲的平均频谱靠拢，最多调整 {big:.1f} dB（只修超出正常范围的部分）。"
                           if big > 0.3 else "频谱在商业发行曲的正常范围内，基本没动。"))
    if pan_amount > 0.01:
        lines.append("声像：长期偏在一边的乐器往中间收了一部分，戴一只耳机也能听到；本来平衡的歌不受影响。")
    lines.append("对比试听：A 是原曲调到同样响度，B 是母带后，响度一样，听到的区别都来自处理本身。")
    extra.update(r=r)
    return Result(lines=lines, path=next(iter(r.outputs.values())), outputs=list(r.outputs.values()),
                  preview_before=r.preview_before, preview_after=r.preview_after, extra=extra)
