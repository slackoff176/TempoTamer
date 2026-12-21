"""Operations shared by the command line and the web UI.

Two goals, one place:
- MIDI alignment:  do_grid (beat correction), do_arrange (one-click arrangement
  of Suno MIDI stems, checked against their audio), do_inspect (what's in a MIDI)
- audio alignment: do_lock (lock a whole song's audio to one BPM)

Each returns a Result with human-readable report lines (Chinese) and the
files it wrote.
"""
from __future__ import annotations

from .i18n import tr as _tr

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


def _load_midi(path: str) -> mido.MidiFile:
    try:
        return mido.MidiFile(path)
    except Exception as e:  # mido raises several kinds of errors on bad files
        raise Suno2dawError(_tr("读不了这个 MIDI 文件：{0}", e)) from e


def _load_audio(path: str):
    try:
        return load_mono(path)
    except Exception as e:
        raise Suno2dawError(_tr("读不了这个音频文件（支持 WAV/FLAC/MP3/OGG）：{0}", e)) from e


def do_inspect(midi_path: str) -> Result:
    mid = _load_midi(midi_path)
    r = inspect(mid)
    t = r["tempo"]
    res = Result()
    say = res.lines.append
    say(_tr("文件：{0}", Path(midi_path).name))
    say(_tr("分辨率：{0} ticks/拍，音符 {1} 个", r['ticks_per_beat'], r['note_count']))
    if t["changes"] <= 1 or abs(t["max"] - t["min"]) < 0.01:
        say(_tr("速度：固定 {0} BPM", fmt_bpm(t['median'])))
    else:
        say(_tr("速度：变速，{0}–{1} BPM，共 {2} 个速度点，中位数 {3} BPM", fmt_bpm(t['min']), fmt_bpm(t['max']), t['changes'], fmt_bpm(t['median'])))
        say(_tr("  → FL Studio 等软件常常忽略 MIDI 里的变速信息，建议做一次「节拍校正」。"))
    if r["first_note_sec"] is not None:
        say(_tr("第一个音符：{0:.3f} 秒，最后一个：{1:.1f} 秒", r['first_note_sec'], r['last_note_sec']))
    for tr in r["tracks"]:
        say(_tr("  轨道 {0}: {1}（{2} 个音符）", tr['index'], tr['name'], tr['notes']))
    res.bpm = t["median"]
    return res


def do_grid(midi_paths: list, out_dir: Optional[str] = None, bpm: Optional[float] = None,
            grid: str = "1/16", strength: float = 1.0, keep_strums: bool = True,
            cleanup: bool = True, preview: bool = False, palette: str = "simple") -> Result:
    """Beat-correct one or more MIDI files from the same song (same fixed BPM for all)."""
    if out_dir:
        Path(out_dir).mkdir(parents=True, exist_ok=True)
    from .quantize import GRIDS, regrid
    if not midi_paths:
        raise Suno2dawError(_tr("没有收到 MIDI 文件。"))
    if grid not in GRIDS:
        raise Suno2dawError(_tr("不认识的网格：{0}（可选：{1}）", grid, _tr("、").join(GRIDS)))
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
            say(_tr("跳过 {0}：里面没有音符。", Path(path).name))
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
            extra.append(_tr("保留了 {0} 处扫弦", rep.strum_groups))
        if rep.removed_short:
            extra.append(_tr("清掉 {0} 个碎音", rep.removed_short))
        if rep.merged_duplicates:
            extra.append(_tr("合并 {0} 个重复音", rep.merged_duplicates))
        say(_tr("✓ {0}：{1} 个音符，原来 {2}–{3} BPM", p.name, rep.notes_out, fmt_bpm(lo), fmt_bpm(hi))
            + (f"，{_tr('，').join(extra)}" if extra else ""))
    if not res.outputs:
        raise Suno2dawError(_tr("这些文件里都没有音符。"))
    lo_bar, hi_bar = first.bar_len_range
    std_bar = 240.0 / bpm
    res.lines[:0] = [
        _tr("整首歌统一成 {0} BPM，网格 {1}，量化力度 {2:.0f}%。", fmt_bpm(bpm), grid, strength * 100),
        _tr("原来每小节长 {0:.2f}–{1:.2f} 秒，现在全部是 {2:.2f} 秒。", lo_bar, hi_bar, std_bar),
        _tr("Suno 的音符整体{0}了约 {1:.0f} tick（{2:.0f} 毫秒），已一并修正。",
            _tr("提前") if first.bias_ticks < 0 else _tr("延后"), abs(first.bias_ticks),
            abs(first.bias_ticks) / mids[0][0].ticks_per_beat * 60000 / bpm),
        "",
    ]
    say("")
    say(_tr("在 DAW 里把工程速度设成 {0}，导入这些 MIDI，就都在网格上了。", fmt_bpm(bpm)))
    if preview:
        from .preview import SIMPLE_NAMES, VOICE_NAMES, render, save, track_voices
        label = SIMPLE_NAMES if palette == "simple" else VOICE_NAMES
        names = []
        for mid, path in mids:
            vs = sorted({label.get(v, v) for v in track_voices(mid, palette).values()})
            if vs:
                names.append(f"{Path(path).stem}：{_tr('、').join(vs)}")
        if names:
            say(_tr("试听音色（按 MIDI 里的乐器自动选择）：") + _tr("；").join(names))
        base = Path(res.outputs[0]).parent
        res.preview_before = save(render([m for m, _ in mids], click_bpm=bpm, palette=palette),
                                  str(base / _tr("试听_校正前_带节拍器.mp3")))
        res.preview_after = save(render([mido.MidiFile(p) for p in res.outputs], click_bpm=bpm,
                                        palette=palette),
                                 str(base / _tr("试听_校正后_带节拍器.mp3")))
    return res


# ---------------------------------------------------------------- one-click arrangement

MIDI_EXT = {".mid", ".midi"}
_NAME_HINTS = [
    (("backing", _tr("和声")), "backing"), (("vocal", _tr("人声"), _tr("主唱")), "vocal"),
    (("percussion", _tr("打击")), "perc"), (("drum", _tr("鼓")), "drums"),
    (("bass", _tr("贝斯"), _tr("低音")), "bass"), (("guitar", _tr("吉他")), "guitar"),
    (("keyboard", "keys", "piano", _tr("键盘"), _tr("钢琴")), "keys"),
    (("string", _tr("弦乐")), "strings"), (("brass", _tr("铜管")), "brass"),
    (("woodwind", _tr("木管")), "woodwind"), (("synth", _tr("合成")), "synth"), (("fx", _tr("音效")), "fx"),
]


def guess_instrument(path: str):
    """Instrument key from a Suno stem file name, e.g. '归墟 (Edit) (Bass) (1).wav' -> 'bass'."""
    import re
    # treat underscores, dots, brackets etc. as spaces: uploads often turn "Song (Edit) (Bass)" into
    # "Song__Edit___Bass_", and "_" counts as a word character for \b
    name = re.sub(r"[\W_]+", " ", Path(path).stem.lower())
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
                notes.append(_tr("认不出 {0} 是哪个乐器（文件名里没有乐器名），没有用到。", Path(p).name))
                continue
            audios.setdefault(key, p)
        else:
            notes.append(_tr("跳过 {0}：不是 MIDI 或音频文件。", Path(p).name))
    pairs = []
    for k, m in midis.items():
        pairs.append((k, m, audios.get(k.split("#")[0])))
    used = {k.split("#")[0] for k in midis}
    for k, a in audios.items():
        if k not in used:
            notes.append(_tr("{0} 没有对应的 MIDI（比如人声、FX 通常导不出 MIDI），只当参考用。", Path(a).name))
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
        t = re.sub(_tr("\\s*[\\(（].*$"), "", Path(p).stem).strip()
        if t:
            return t
    return "Song"


def _safe_part(s: str) -> str:
    import re
    return re.sub(r'[\\/:*?"<>|]+', "", s).replace(" ", "")


MONO_FROM_AUDIO = {"bass": ("Bass", 33, 1), "vocal": ("Vocal Melody", 53, 8)}


def _audio_transcriptions(pairs, audio_only, bpm, offsets, out: Path, progress=None):
    """For single-line parts with stem audio, transcribe the audio and keep whichever MIDI (Suno's
    or ours) matches the audio better. Returns (pairs, extra_offsets, report lines)."""
    from concurrent.futures import ThreadPoolExecutor
    import numpy as np
    from . import transcribe as TR
    jobs = [(i, k, m, a) for i, (k, m, a) in enumerate(pairs) if a and k.split("#")[0] in MONO_FROM_AUDIO]
    jobs += [(None, k, None, a) for k, a in audio_only.items() if k in MONO_FROM_AUDIO]
    if not jobs:
        return pairs, {}, []
    base_off = float(np.median(list(offsets.values()))) if offsets else 0.17
    (out / _tr("_从音频识别")).mkdir(parents=True, exist_ok=True)

    def work(job):
        i, k, m, a = job
        y, sr = _load_audio_any(a)
        ours = TR.mono_notes(y, sr, k.split("#")[0])
        off = offsets.get(k, base_off)
        ours_midi_time = [(s - off, e - off, p, v) for s, e, p, v in ours if e - off > 0]
        score_ours = TR.agreement([n[:3] for n in ours], y, sr)
        score_suno = TR.agreement(TR.midi_notes_seconds(m), y, sr, lags=np.arange(-2, 2.01, 0.05)) if m else 0.0
        return i, k, m, a, ours_midi_time, off, score_ours, score_suno

    with ThreadPoolExecutor(max_workers=3) as ex:
        results = list(ex.map(work, jobs))
    pairs = list(pairs)
    extra_off, lines = {}, []
    from .arrange import info_for
    for i, k, m, a, notes, off, so, ss in results:
        name, prog, ch = MONO_FROM_AUDIO[k.split("#")[0]]
        label = info_for(k)["label"]
        if not notes:
            continue
        if m is None or so >= ss + 0.05:
            path = out / _tr('_从音频识别') / f"{k.replace('#', '_')}_from_audio.mid"
            TR.to_midi(notes, bpm, name=name, program=prog, channel=ch).save(path)
            if m is None:
                pairs.append((k, str(path), a))
                lines.append(_tr("{0}：Suno 没导出 MIDI，直接从分轨音频识别（跟音频吻合度 {1:.2f}）。", label, so))
            else:
                pairs[i] = (k, str(path), a)
                lines.append(_tr("{0}：Suno 的 MIDI 跟音频吻合度只有 {1:.2f}，改用从分轨音频直接识别的音（吻合度 {2:.2f}）。", label, ss, so))
            extra_off[k] = off
        else:
            if ss >= so:
                lines.append(_tr("{0}：Suno 的 MIDI 跟音频吻合度 {1:.2f}，比从音频识别（{2:.2f}）还好，保留 Suno 的。", label, ss, so))
            else:
                lines.append(_tr("{0}：Suno 的 MIDI（吻合度 {1:.2f}）跟从音频识别（{2:.2f}）差不多，保留 Suno 的。", label, ss, so))
    return pairs, extra_off, lines


def _load_audio_any(path):
    import soundfile as sf
    try:
        y, sr = sf.read(path, dtype="float32")
        return y, sr
    except Exception:
        from .audio_tools import load_audio
        return load_audio(path)


def _song_bpm(midi_path: str) -> float:
    """The original's median tempo, rounded (the default fixed BPM)."""
    first = _load_midi(midi_path)
    tm = TempoMap.from_midi(first)
    on = note_onsets(first, tm)
    return float(round(tm.bpm_stats(until_sec=on[-1] if on else None)["median"]))


def _audio_only_stems(paths, pairs) -> dict:
    """Stem audio with no MIDI of its own (e.g. vocals), keyed by instrument."""
    used = {k.split("#")[0] for k, _, _ in pairs}
    found = {}
    for p in paths:
        kk = guess_instrument(p)
        if kk and Path(p).suffix.lower() in AUDIO_EXT and kk not in used:
            found.setdefault(kk, p)
    return found


def _identify_timbres(pairs, progress) -> dict:
    """What each stem sounds like (CLAP); empty when the model is missing. Labels are a bonus."""
    from .arrange import info_for
    from . import timbre as tb
    if not tb.available():
        return {}
    timbres = {}
    skip = (_tr("人声旋律"), _tr("和声"))
    with_audio = [(k, a) for k, _, a in pairs if a and info_for(k)["label"] not in skip]
    for i, (k, a) in enumerate(with_audio):
        if progress:
            progress(0.45 + 0.05 * i / max(1, len(with_audio)), _tr("识别 {0} 的音色…", info_for(k)['label']))
        try:
            timbres[k] = tb.identify(a, k)
        except Exception:  # noqa: BLE001  timbre labels are a bonus
            pass
    return timbres


def _track_suffix(k: str) -> str:
    return "" if "#" not in k else k.split("#")[1]


def _stem_line(label, r) -> str:
    if r.skipped_checks:
        return _tr("{0}：{1} → {2} 个音（没有分轨音频，只做了节拍和整理）", label, r.notes_in, r.notes_out)
    extra = _tr("，清掉调外碎音 {0}", r.removed_out_of_key) if r.removed_out_of_key else ""
    if getattr(r, "stray_drums", 0):
        extra += _tr("，清掉串进来的鼓 {0}", r.stray_drums)
    return _tr("{0}：{1} → {2} 个音（删掉多余 {3}，补上漏掉 {4}{5}）", label, r.notes_in, r.notes_out,
               r.removed_extra, r.added_missing, extra)


def _write_stem_midis(out, title, bpm, results, timbres, res):
    from .arrange import info_for
    for k, r in results.items():
        info = info_for(k)
        t = timbres.get(k)
        sound = _tr("_听感{0}", _safe_part(t.name.split(' / ')[0])) if t and not t.silent and not t.uncertain else ""
        p = out / _tr("{0}_{1}{2}{3}_{4}bpm_整理版.mid", title, info['label'], _track_suffix(k), sound, fmt_bpm(bpm))
        r.midi.save(p)
        res.outputs.append(str(p))
        res.lines.append(_stem_line(info['label'], r))


def _timbre_lines(timbres, res):
    from .arrange import info_for
    from .timbre import describe
    say = res.lines.append
    say("")
    say(_tr("音色（听感像什么，导入 DAW 时在你的音源库里找同类音色；MIDI 轨道名和 GM 音色也已按此设置）："))
    for k, t in timbres.items():
        say(_tr("{0}：{1}", info_for(k)['label'], describe(t)))
    res.extra["timbres"] = {info_for(k)["label"] + _track_suffix(k): t for k, t in timbres.items()}


def do_arrange(paths: list, out_dir: str, bpm: Optional[float] = None, preview: bool = True,
               title: Optional[str] = None, progress=None, timbre: bool = True,
               from_audio: bool = True) -> Result:
    """One click: clean every stem and write one multi-track arrangement at a fixed BPM.
    Steps: pair MIDI with audio → measure each MIDI's offset → transcribe bass / vocal from audio when
    better → identify timbres → arrange (remove extra, add missing, regrid) → write files and report."""
    from .arrange import Stem, arrange, info_for
    pairs, notes = pair_stems(paths)
    if not pairs:
        raise Suno2dawError(_tr("没有找到 MIDI 文件。请把同一首歌导出的 MIDI（和分轨音频）一起放进来。"))
    if bpm is None:
        bpm = _song_bpm(pairs[0][1])
    offsets = {}
    for i, (k, m, a) in enumerate(pairs):
        if progress:
            progress(0.05 + 0.3 * i / len(pairs), _tr("对齐 {0} 的 MIDI 和音频…", info_for(k)['label']))
        offsets[k] = measure_offset(m, a) if a else 0.17
    audio_lines = []
    if from_audio:
        if progress:
            progress(0.36, _tr("从分轨音频识别贝斯 / 人声旋律的音（比 Suno 的 MIDI 准）…"))
        pairs, extra_off, audio_lines = _audio_transcriptions(pairs, _audio_only_stems(paths, pairs), bpm,
                                                              offsets, Path(out_dir), progress)
        offsets.update(extra_off)
        notes = [n for n in notes if not any(Path(a).name in n for k, _, a in pairs if a)]
    stems = [Stem(k, m, a, offsets.get(k, 0.17)) for k, m, a in pairs]
    timbres = _identify_timbres(pairs, progress) if timbre else {}
    if progress:
        progress(0.5, _tr("检查多余和漏掉的音、整理编曲…"))
    title = title or song_title([m for _, m, _ in pairs])
    combined, results, (tonic, mode, scale) = arrange(stems, bpm, title, timbres)

    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    combined_path = out / _tr("{0}_完整编曲_{1}bpm.mid", title, fmt_bpm(bpm))
    combined.save(combined_path)
    res = Result(bpm=bpm, path=str(combined_path))
    res.outputs.append(str(combined_path))
    say = res.lines.append
    say(_tr("整首歌统一成 {0} BPM，全部对准网格。", fmt_bpm(bpm)))
    say(_tr("调式：{0} {1}（音阶 {2}），补音只补这个音阶里的音。", tonic, mode, ' '.join(scale)))
    say("")
    _write_stem_midis(out, title, bpm, results, timbres, res)
    if timbres:
        _timbre_lines(timbres, res)
    if audio_lines:
        say("")
        say(_tr("从音频识别："))
        res.lines.extend(audio_lines)
    res.lines.extend(notes)
    say("")
    say(_tr("在 DAW 里把工程速度设成 {0}，导入完整编曲 MIDI，每条轨道挂上你的音源就行。", fmt_bpm(bpm)))
    if preview:
        if progress:
            progress(0.9, _tr("生成试听…"))
        from .preview import render, save
        res.preview_before = save(render([_load_midi(m) for _, m, _ in pairs], click_bpm=bpm),
                                  str(out / _tr("试听_整理前_原始MIDI_带节拍器.mp3")))
        res.preview_after = save(render([combined], click_bpm=bpm), str(out / _tr("试听_整理后_完整编曲_带节拍器.mp3")))
    return res


def do_lock(audio_path: str, out_dir: Optional[str] = None, bpm: Optional[float] = None,
            click: bool = True, finer: bool = True, progress=None, half: bool = False,
            double: bool = False, partial=None) -> Result:
    """Lock a whole song's audio to one constant BPM (no MIDI needed).
    partial: see audiolock.lock_audio (results handed over step by step)."""
    from .audiolock import LockError, lock_audio
    out = out_dir or str(Path(audio_path).with_name(_tr("{0}_锁定BPM", Path(audio_path).stem)))
    try:
        r = lock_audio(audio_path, out, bpm=bpm, click=click, finer=finer, progress=progress,
                       half=half, double=double, partial=partial)
    except LockError as e:
        raise Suno2dawError(str(e)) from e
    import numpy as np
    yb = np.asarray(r.curve_before[1], float)
    if len(yb) >= 16:
        yb = np.convolve(yb, np.ones(16) / 16, mode="valid")
    lo, hi = (float(yb.min()), float(yb.max())) if len(yb) else r.before_range
    lines = [_tr("目标速度：{0} BPM（原曲中位速度 {1:.2f}）", fmt_bpm(r.bpm), r.detected_bpm),
             _tr("原曲速度范围：{0:.1f} – {1:.1f} BPM（按约 16 拍平滑）", lo, hi),
             _tr("可靠的拍点：{0:.0f}%", r.trusted * 100)]
    if r.steady_dev_beats < 0.3:
        lines.append(_tr("诊断：这首歌本来就很稳（像是跟着节拍器录的，最大偏差只有 {0:.2f} 拍），其实可以不处理：DAW 直接设 {1:.2f} BPM 就行。下面的锁定版只做了很小的修正。", r.steady_dev_beats, r.steady_bpm))
    elif r.steady_dev_beats < 99:
        lines.append(_tr("诊断：速度有漂移（最大偏离固定速度 {0:.2f} 拍），建议使用锁定版。", r.steady_dev_beats))
    for a, b in r.free_sections:
        lines.append(_tr("不锁定 {0:.1f}–{1:.1f} 秒：节奏不清晰或明显变速，保留原样", a, b))
    lines += [_tr("锁定后拍点误差：中位 {0:.1f} ms，95% 的拍子在 {1:.1f} ms 以内", r.error_ms_median, r.error_ms_p95),
              _tr("开头补了 {0:.3f} 秒静音，第一拍落在 {1:.3f} 秒（网格整拍上）", r.pad, r.first_beat),
              _tr("在 DAW 里：工程速度设成 {0} BPM，音频放在第 1 小节开头，不要再拉伸。", fmt_bpm(r.bpm))]
    if r.bar_aligned:
        lines.append(_tr("已识别小节：正歌的小节第一拍落在 DAW 的小节线上（节拍器重音 = 小节第一拍）。"))
    else:
        lines.append(_tr("注意：工具只保证每一拍对上网格，第 1 小节第 1 拍可能要手动挪一两拍。"))
    if r.compound_halved:
        lines.append(_tr("识别为三拍子：按每小节 3 拍计数，没有当成双倍速。如果想要双倍速，把「速度」选成 2× 再锁一次。"))
    if r.key:
        k = _tr("调性：{0}", r.key)
        if r.key_alt:
            k += _tr("（也可能是 {0}，两者听感接近，以耳朵为准）", r.key_alt)
        if r.key_changes:
            k += _tr("；转调：") + _tr("，").join(_tr("约 {0}:{1:02d} 转 {2}", int(t // 60), int(t % 60), n) for t, n in r.key_changes)
            k += _tr("（时间按锁定后的文件算）")
        k += _tr("。锁 BPM 不改音高，锁定前后调不变。")
        lines.append(k)
    lines.append(_tr("找拍子用的是：") + (_tr("Beat This（神经网络，能认小节，推荐）") if r.engine == "beatthis"
                                   else _tr("librosa（Beat This 模型没装好时的备用方案，编曲稀疏的歌可能数错拍）")))
    lines.append(_tr("变速引擎：Signalsmith Stretch（音高不变）"))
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
              eq_strength: float = 0.5, lock_first: bool = False, progress=None, style: str = "balanced",
              strength: float = 1.0, user_eq=(0.0, 0.0, 0.0), reference: Optional[str] = None,
              match_ref_loudness: bool = True, partial=None) -> Result:
    """One-stop export: (optionally lock BPM + key first), then master to one or more loudness targets.
    partial(stage, data) gets results step by step: "tempo" and "key" from the lock (if lock_first),
    then "style" and "outputs" from master.master_audio."""
    from .master import MasterError, PRESETS, STYLES, master_audio
    say = progress or (lambda f, m: None)
    stem = Path(audio_path).stem
    out = Path(out_dir or Path(audio_path).with_name(_tr("{0}_母带", stem)))
    out.mkdir(parents=True, exist_ok=True)
    lines, extra = [], {}
    src = audio_path
    if lock_first:
        tell = partial or (lambda stage, data: None)
        lr = do_lock(audio_path, str(out / _tr("锁BPM")), click=False,
                     progress=lambda f, m: say(0.45 * f, _tr("锁 BPM：") + m),
                     partial=lambda stage, data: stage in ("tempo", "key") and tell(stage, data))
        src = lr.path
        extra.update(bpm=lr.bpm, key=lr.extra.get("key"), key_alt=lr.extra.get("key_alt"),
                     key_changes=lr.extra.get("key_changes"))
        lines.append(_tr("已锁 BPM：{0}，DAW 工程速度设成这个数，音频放在第 1 小节开头。", fmt_bpm(lr.bpm)))
        if lr.extra.get("key"):
            lines.append(_tr("调性：{0}", lr.extra['key']) + (_tr("（也可能是 {0}）", lr.extra['key_alt']) if lr.extra.get("key_alt") else ""))
    base = 0.45 if lock_first else 0.0
    try:
        r = master_audio(src, str(out), presets=presets, custom_lufs=custom_lufs, drum=drum,
                         pan_amount=pan_amount, eq_strength=eq_strength, style=style, strength=strength,
                         user_eq=tuple(user_eq), reference=reference, match_ref_loudness=match_ref_loudness,
                         progress=lambda f, m: say(base + (1 - base) * f, m), partial=partial)
    except MasterError as e:
        raise Suno2dawError(str(e)) from e
    labels = {k: lab for k, lab, _, _ in PRESETS}
    if r.reference_lufs is not None:
        labels["ref"] = _tr("和参考曲一样响")
    labels["custom"] = _tr("自定义 {0:g} LUFS", custom_lufs) if custom_lufs is not None else _tr("自定义")
    lines.append(_tr("原曲响度 {0:.1f} LUFS，真峰值 {1:.1f} dBTP。", r.before_lufs, r.before_tp))
    for k, (L, tp, plr) in r.after.items():
        lines.append(_tr("{0}：{1:.1f} LUFS，真峰值 {2:.1f} dBTP，峰值与响度差 {3:.1f} dB", labels.get(k, k), L, tp, plr)
                     + (_tr("（商业发行版一般 8–10 dB，再小就开始被压扁）") if plr < 8 else "") + _tr("。"))
    if r.drum_db < -0.05:
        lines.append(_tr("鼓：{0}中低频压 {1:.1f} dB，每一下鼓击的高频起头保留，手机上不吵也不发闷。",
                         _tr("自动判断偏响，") if r.drum_auto else '', -r.drum_db))
    else:
        lines.append(_tr("鼓：") + (_tr("占比在商业发行曲的正常范围内，没有动。") if r.drum_auto else _tr("没有调整。")))
    big = max((abs(v) for v in r.eq_db), default=0)
    st = STYLES.get(r.style, STYLES["balanced"])
    strength_word = _tr("关") if r.strength < 0.05 else _tr("轻") if r.strength < 0.75 else _tr("正常") if r.strength <= 1.3 else _tr("重")
    if r.reference:
        lines.append(_tr("参考曲：{0}（{1:.1f} LUFS）。EQ 向它的频谱靠拢，最多调整 {2:.1f} dB；风格预设的 EQ 不叠加，压缩和立体声按「{3}」。", Path(r.reference).stem, r.reference_lufs, big, st['label']))
    else:
        if r.advice:
            lines.append(_tr("AI 推荐：") + r.advice)
        lines.append(_tr("风格：{0}（强度{1}）——{2}。", st['label'], strength_word, st['desc']))
        lines.append(_tr("EQ：") + (_tr("按商业发行曲的平均音色和所选风格调整，最多 {0:.1f} dB。", big)
                               if big > 0.3 else _tr("频谱在商业发行曲的正常范围内，基本没动。")))
    for w in r.warnings:
        lines.append(_tr("⚠ 自动检查：{0}。可以换个风格或把强度调低再试。", w))
    if any(abs(v) > 0.05 for v in user_eq):
        lo, mi, hi = user_eq
        lines.append(_tr("手动微调：低频 {0:+g} dB，中频 {1:+g} dB，高频 {2:+g} dB。", lo, mi, hi))
    if pan_amount > 0.01:
        lines.append(_tr("声像：长期偏在一边的乐器往中间收了一部分，戴一只耳机也能听到；本来平衡的歌不受影响。"))
    lines.append(_tr("对比试听：A 是原曲调到同样响度，B 是母带后，响度一样，听到的区别都来自处理本身。"))
    extra.update(r=r)
    return Result(lines=lines, path=next(iter(r.outputs.values())), outputs=list(r.outputs.values()),
                  preview_before=r.preview_before, preview_after=r.preview_after, extra=extra)
