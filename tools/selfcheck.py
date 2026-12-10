"""TempoTamer 体检：一键检查整个项目有没有被改坏。

双击项目根目录的「体检.bat」运行。它会：
  1. 检查运行环境（Python、依赖、模型文件、电脑配置）
  2. 跑全部自动测试（包括"同一首歌换采样率 / 单声道 / 格式，结果必须一样"）
  3. 确认中文和英文界面都能正常搭起来
  4. 如果「验收歌曲」文件夹里放了真歌，就用它们实际跑一遍锁 BPM 和母带，
     生成一份试听清单，交给耳朵做最后验收

结果写在「体检结果/日期时间/体检报告.txt」。全部通过才算体检合格。
给 AI 编程助手：每次改完代码、汇报"做完了"之前，都必须跑这个并全部通过。
"""
from __future__ import annotations

import datetime
import importlib
import os
import subprocess
import sys
import time
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SONGS = ROOT / "验收歌曲"
AUDIO = {".wav", ".mp3", ".flac", ".ogg", ".aif", ".aiff"}
STAMP = datetime.datetime.now().strftime("%Y-%m-%d_%H%M")
OUT = ROOT / "体检结果" / STAMP

lines: list[str] = []
problems: list[str] = []


def say(text: str = "") -> None:
    print(text, flush=True)
    lines.append(text)


def ok(text: str) -> None:
    say("  [通过] " + text)


def bad(text: str, hint: str = "") -> None:
    say("  [没过] " + text)
    if hint:
        say("         " + hint)
    problems.append(text)


def warn(text: str) -> None:
    say("  [提醒] " + text)


def section(title: str) -> None:
    say()
    say("== " + title)


# ---------------------------------------------------------------- 1. environment
def check_env() -> None:
    section("1. 运行环境")
    v = sys.version_info
    (ok if v >= (3, 9) else bad)(f"Python {v.major}.{v.minor}.{v.micro}")
    for mod, why in [("numpy", "基础计算"), ("scipy", "滤波"), ("soundfile", "读写音频"),
                     ("librosa", "音频分析"), ("mido", "MIDI"), ("pyloudnorm", "响度测量"),
                     ("onnxruntime", "AI 模型"), ("gradio", "网页界面"), ("pytest", "自动测试"), ("ruff", "代码质量检查")]:
        try:
            m = importlib.import_module(mod)
            ok(f"{mod} {getattr(m, '__version__', '')}（{why}）")
        except Exception:
            bad(f"缺少 {mod}（{why}）", "重新双击「启动界面.bat」通常会自动补装。" if mod != "pytest"
                else "运行：.venv\\Scripts\\python.exe -m pip install pytest ruff")
    try:
        import soundfile as sf
        (ok if "MP3" in sf.available_formats() else warn)("能读写 MP3" if "MP3" in sf.available_formats()
                                                           else "这台电脑的音频库不支持 MP3，只能用 WAV / FLAC")
    except Exception:
        pass
    sys.path.insert(0, str(ROOT))
    try:
        from suno2daw import __version__, beat_onnx, timbre, hwcheck
        ok(f"TempoTamer 版本 {__version__}")
        (ok if beat_onnx.available() else warn)(
            "Beat This 拍子模型在" if beat_onnx.available()
            else "没有 Beat This 模型：会用备用方法找拍子，锁 BPM 和小节对齐会差一些。双击「启动界面.bat」会自动下载")
        (ok if timbre.available() else warn)(
            "CLAP 音色 / 曲风模型在" if timbre.available()
            else "没有 CLAP 模型：AI 选风格和音色识别不能用。双击「启动界面.bat」会自动下载")
        hw = hwcheck.detect()
        ok("电脑配置：" + "；".join(f"{a} {b}" for a, b in hwcheck.summary(hw)))
    except Exception as e:
        bad(f"程序本身导入失败：{e}", "这说明代码被改坏了，把这份报告发给 AI 修。")


# ---------------------------------------------------------------- 2. tests
def check_tests() -> None:
    section("2. 自动测试（全部测试，大约 3～5 分钟）")
    t = time.time()
    p = subprocess.run([sys.executable, "-m", "pytest", "tests", "-q", "-p", "no:cacheprovider"],
                       cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace")
    tail = [ln for ln in p.stdout.strip().splitlines() if ln.strip()][-1:] or ["（没有输出）"]
    if p.returncode == 0:
        ok(f"{tail[0]}（用时 {time.time() - t:.0f} 秒）")
    else:
        bad(f"有测试没通过：{tail[0]}", "详细输出已保存到 测试输出.txt，把它发给 AI。")
        OUT.mkdir(parents=True, exist_ok=True)
        (OUT / "测试输出.txt").write_text(p.stdout + "\n" + p.stderr, encoding="utf-8")


# ---------------------------------------------------------------- 3. interface
def check_gui() -> None:
    section("3. 网页界面（中文 / 英文）")
    code = ("from suno2daw.gui import build, PAGES; build(); print(len(PAGES))")
    for lang, name in (("zh", "中文"), ("en", "英文")):
        env = dict(os.environ, TEMPOTAMER_LANG=lang)
        p = subprocess.run([sys.executable, "-c", code], cwd=ROOT, env=env, capture_output=True,
                           text=True, encoding="utf-8", errors="replace")
        if p.returncode == 0:
            ok(f"{name}界面能搭起来（{p.stdout.strip()} 个页面）")
        else:
            bad(f"{name}界面搭不起来", (p.stderr.strip().splitlines() or [""])[-1][:200])


# ---------------------------------------------------------------- 4. real songs
LISTEN = """
听感检查清单（戴耳机，每首歌花两三分钟）：

【锁 BPM】打开「锁BPM」文件夹里"锁定后 + 节拍器"的试听 MP3
  □ 节拍器从头到尾都踩在鼓点上，没有越走越偏
  □ 人声和乐器没有怪声（金属声、颤抖、吞字）
  □ 开头散板 / 结尾渐慢这类段落，报告里写了"保留原样"的地方听起来自然

【母带】打开「母带」文件夹里的 WAV 和试听 MP3，和原曲对比着听
  □ 没有破音、炸麦（尤其是钢琴、人声的高音和重拍）
  □ 低音不轰、高音不刺耳；用手机外放听一遍也没问题
  □ 报告里 AI 推荐的风格说得通（比如抒情歌没被做成 EDM 的感觉）
  □ 响亮版（-10 LUFS）明显更响，但没有被压得透不过气

只要有一项不对，把歌名、文件名、哪一秒、听起来像什么，告诉 AI。
"""


def check_songs() -> None:
    section("4. 真歌实测（「验收歌曲」文件夹）")
    SONGS.mkdir(exist_ok=True)
    songs = sorted(p for p in SONGS.iterdir() if p.suffix.lower() in AUDIO)
    if not songs:
        warn("「验收歌曲」文件夹是空的，这一步跳过了。放 3～5 首不同风格的歌进去（快歌、慢歌、"
             "钢琴、有前奏散板的），以后每次体检都会自动用它们实测。")
        return
    from suno2daw import core, master
    from suno2daw.audio_tools import load_audio
    for song in songs:
        dest = OUT / song.stem
        t = time.time()
        try:
            r = core.do_lock(str(song), str(dest / "锁BPM"))
            z, zsr = load_audio(r.path)
            src, ssr = load_audio(str(song))
            if not (zsr == ssr and len(z) > 0.8 * len(src)):
                raise RuntimeError("锁定后的文件长度或采样率不对")
            m = core.do_master(str(song), str(dest / "母带"), presets=("stream", "loud"), style="auto")
            report = []
            for path, target in zip(m.outputs, (-14.0, -10.0)):
                y, ysr = load_audio(path)
                lu, tp = master.loudness(y, ysr), master.true_peak_db(y)
                good = abs(lu - target) < 0.6 and tp <= -0.9
                report.append(f"{target:g} LUFS 版实测 {lu:.1f}，峰值 {tp:.1f}" + ("" if good else " ←不对"))
                if not good:
                    raise RuntimeError("母带响度或峰值没达标：" + report[-1])
            (dest / "报告.txt").write_text("\n".join(["【锁 BPM】", *r.lines, "", "【母带】", *m.lines]),
                                          encoding="utf-8")
            ok(f"{song.name}：{r.bpm} BPM；" + "；".join(report) + f"（{time.time() - t:.0f} 秒）")
        except Exception as e:
            bad(f"{song.name} 处理失败：{e}", "详细错误在 错误详情.txt。")
            dest.mkdir(parents=True, exist_ok=True)
            (dest / "错误详情.txt").write_text(traceback.format_exc(), encoding="utf-8")
    (OUT / "听感检查清单.txt").write_text(LISTEN.strip() + "\n", encoding="utf-8")
    say("  试听文件和听感检查清单在：" + str(OUT))


def main() -> int:
    t0 = time.time()
    say(f"TempoTamer 体检  {STAMP}")
    check_env()
    if problems:
        say("\n运行环境有问题，先解决再体检。")
    else:
        check_tests()
        check_gui()
        check_songs()
    section("结论")
    if problems:
        say(f"  体检没通过，有 {len(problems)} 个问题：")
        for p in problems:
            say("   - " + p)
        say("  把这份报告整个发给 AI，让它修好以后再体检一次。不要发布这个版本。")
    else:
        say("  全部通过。" + ("别忘了按「听感检查清单」用耳朵听一遍，耳朵说没问题才算真的合格。"
                           if any(SONGS.glob("*")) else "可以放几首真歌进「验收歌曲」，让体检更可靠。"))
    say(f"  总用时 {time.time() - t0:.0f} 秒")
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "体检报告.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n报告已保存：" + str(OUT / "体检报告.txt"))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
