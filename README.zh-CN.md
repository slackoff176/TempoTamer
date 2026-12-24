<div align="center">

[English](README.md) · **简体中文**

# TempoTamer

**把 AI 生成的歌一键变成能直接拿来做的工程。**

锁 BPM · 识别调号 · 一站式母带 · MIDI 对齐 · 音色标注

方便，自动，快速。个人免费，源码公开，不挑平台。

[下载](https://github.com/slackoff176/TempoTamer/releases) · [详细说明](docs/详细说明.md) · [更新日志](CHANGELOG.md)

![TempoTamer](docs/screenshot_lock.png)

</div>

## 能做什么

Suno、Udio、MiniMax 生成的歌没有节拍器，速度一直在飘，拖进 DAW 越往后越对不上格子。TempoTamer 把这些事一次做完：

- **🎯 锁 BPM**：整首歌锁成一个固定速度，小节线对准网格，音高不变。前奏散板、结尾渐慢这类段落会自动识别，保留原样
- **🎼 识别调号**：整首歌的调，以及在第几秒转了调
- **🎚️ 一站式母带**：7 种风格的效果器链，AI 听曲风自动挑选；压鼓、收拢声像、平衡 EQ，按用途一次导出多个响度版本（流媒体 / Apple Music / 短视频），还能免费匹配参考曲
- **🎛️ 分轨混音**：Suno 分轨的音量重新配平，鼓太响、人声被埋这类问题一键修好
- **🎹 MIDI 对齐**：Suno 导出的分轨 MIDI 一起拉回网格，拿分轨音频核对，删掉多余的音、补上漏掉的音，整理成一套完整编曲
- **🎸 音色标注**：每条分轨听感像什么（Rhodes、808、尼龙弦吉他、古筝……），直接写进 MIDI 轨道名，导入任何宿主都好找

每一步都有带节拍器的 A/B 试听和同步波形，改了哪里一眼就能看到。

| 母带导出 | 一键整理编曲 |
|---|---|
| ![母带导出](docs/screenshot_master.png) | ![一键整理编曲](docs/screenshot_arrange.png) |

## 为什么用它

| | DAW 自带功能 | Suno Studio | **TempoTamer** |
|---|---|---|---|
| 门槛 | 要买、要会用 DAW | 只有最高档订阅能用 | 个人免费，双击启动 |
| 适用 | 任何歌 | 只限 Suno 的歌 | 任何 AI 平台，真人录音也行 |
| 操作 | 逐段手动修 | 逐段手动修 | **全自动** |
| MIDI | 单个片段 | 只能在 Studio 里用 | 多分轨一起对齐、整理成编曲 |

## 快速开始

**Windows**：到 [Releases](https://github.com/slackoff176/TempoTamer/releases) 下载 `TempoTamer-Setup.exe`，双击安装就好。Python、所有组件和模型都在里面，不用另装 Python，也不用联网下载。装完点桌面上的 TT 图标打开。（安装包没有代码签名，Windows 可能提示「Windows 已保护你的电脑」，点「更多信息」→「仍要运行」。）

**从源码运行**（任何系统）：下载源码压缩包，Windows 双击 `启动界面.bat`，macOS / Linux 运行 `./start.sh`。第一次运行会自动安装组件、下载模型，然后浏览器自动打开界面。

从源码运行需要 Python 3.9 或更高版本（Windows 安装时勾选 "Add python.exe to PATH"）。不需要显卡，处理时不联网。界面有中文和英文，左下角切换。

命令行用法、原理和实测数据见 [详细说明](docs/详细说明.md)。

## 许可

| 你想做什么 | |
|---|---|
| 处理自己做的歌，歌拿去发行、赚钱 | 免费 |
| 学校、公益机构、政府机构使用 | 免费 |
| 不赚钱地修改、转给别人（要保留版权声明） | 免费 |
| 公司使用、卖这个软件、收钱帮别人处理歌、装进别的产品 | **必须先经作者同意**：[提一个 Issue](https://github.com/slackoff176/TempoTamer/issues) 联系。公司可以先试用 31 天 |

完整条款在 [LICENSE](LICENSE)（PolyForm Noncommercial 1.0.0，另加几条许可），以它为准。v1.2.2 和更早的版本是按 MIT 许可证发布的，那些版本仍按 MIT。你用它处理的歌，TempoTamer 不主张任何权利。

别人做的组件各有各的许可证，[第三方许可](THIRD_PARTY_NOTICES.md) 里全部列出来了，也写了两个 AI 模型是拿什么训练的。
