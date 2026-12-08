<div align="center">

# TempoTamer

**把 AI 生成的歌一键变成能直接拿来做的工程。**

锁 BPM · 识别调号 · 一站式母带 · MIDI 对齐 · 音色标注

方便，自动，快速。免费开源，不挑平台。

[下载](https://github.com/slackoff176/TempoTamer/releases) · [详细说明](docs/详细说明.md) · [更新日志](CHANGELOG.md) · [English](#english)

![TempoTamer](docs/screenshot_lock.png)

</div>

## 能做什么

Suno、Udio、MiniMax 生成的歌没有节拍器，速度一直在飘，拖进 DAW 越往后越对不上格子。TempoTamer 把这些事一次做完：

- **🎯 锁 BPM**：整首歌锁成一个固定速度，小节线对准网格，音高不变。前奏散板、结尾渐慢这类段落会自动识别，保留原样
- **🎼 识别调号**：整首歌的调，以及在第几秒转了调
- **🎚️ 一站式母带**：压鼓、收拢声像、平衡 EQ，按用途一次导出多个响度版本（流媒体 / Apple Music / 短视频）
- **🎹 MIDI 对齐**：Suno 导出的分轨 MIDI 一起拉回网格，拿分轨音频核对，删掉多余的音、补上漏掉的音，整理成一套完整编曲
- **🎸 音色标注**：每条分轨听感像什么（Rhodes、808、尼龙弦吉他、古筝……），直接写进 MIDI 轨道名，导入任何宿主都好找

每一步都有带节拍器的 A/B 试听和同步波形，改了哪里一眼就能看到。

| 母带导出 | 一键整理编曲 |
|---|---|
| ![母带导出](docs/screenshot_master.png) | ![一键整理编曲](docs/screenshot_arrange.png) |

## 为什么用它

| | DAW 自带功能 | Suno Studio | **TempoTamer** |
|---|---|---|---|
| 门槛 | 要买、要会用 DAW | 只有最高档订阅能用 | 免费，双击启动 |
| 适用 | 任何歌 | 只限 Suno 的歌 | 任何 AI 平台，真人录音也行 |
| 操作 | 逐段手动修 | 逐段手动修 | **全自动** |
| MIDI | 单个片段 | 只能在 Studio 里用 | 多分轨一起对齐、整理成编曲 |

## 快速开始

**Windows**：到 [Releases](https://github.com/slackoff176/TempoTamer/releases) 下载源码压缩包，解压后双击 `启动界面.bat`。第一次运行会自动安装组件、下载模型，然后浏览器自动打开界面。

**macOS / Linux**：在文件夹里运行 `./start.sh`。

需要 Python 3.9 或更高版本（Windows 安装时勾选 "Add python.exe to PATH"）。不需要显卡，处理时不联网。

命令行用法、原理和实测数据见 [详细说明](docs/详细说明.md)。

## 许可

MIT。用到的组件（Beat This!、Signalsmith Stretch、LAION-CLAP 等）都是可商用的宽松许可，见 [第三方许可](THIRD_PARTY_NOTICES.md)。

---

## English

**TempoTamer turns AI-generated songs (Suno, Udio, MiniMax, …) into DAW-ready projects in one click.**

- **Tempo lock**: the whole song to one constant BPM, bars on the grid, pitch unchanged; free intros and ritardandos are left as played
- **Key detection**, including modulations
- **One-stop mastering**: drum taming, stereo narrowing, EQ balance, loudness versions for streaming / Apple Music / short video
- **MIDI alignment**: Suno stem MIDIs regridded, checked against the stem audio, cleaned into a full arrangement
- **Timbre tags**: what each stem sounds like, written into the MIDI track names

Windows: download from [Releases](https://github.com/slackoff176/TempoTamer/releases) and double-click `启动界面.bat`. macOS / Linux: `./start.sh`. Python 3.9+, no GPU. MIT License.
