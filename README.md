# TempoTamer

**AI 音乐对齐：把 AI 生成的歌锁成一个固定 BPM、全部对准网格。** 不管手上是整首歌的音频，还是 Suno 导出的分轨 MIDI，拖进 FL Studio / Ableton / Logic 都能直接接着做。

- **音频对齐**：只有刚下载的整首歌（Suno、Udio、MiniMax……）？一键锁成固定速度，跟着网格加乐器、剪辑、混音。
- **MIDI 对齐**：有 Suno 导出的分轨 MIDI？把忽快忽慢的节奏拉回网格，还能拿分轨音频核对，删掉多余的音、补上漏掉的音，整理成一套正常的编曲，并标出每条分轨听感像什么音色。
- **母带导出**：压鼓、平衡 EQ 和声像，按用途（流媒体 / Apple Music / 短视频）一次导出多个响度版本。

**快速开始（Windows）**：到 [Releases](../../releases) 下载最新版源码压缩包，解压后双击 `启动界面.bat`。第一次运行会自动安装组件、下载模型（约 160 MB），之后浏览器会自动打开界面。需要先装 Python 3.9+（安装时勾选 "Add python.exe to PATH"）。

![锁 BPM](docs/screenshot_lock.png)

[English](#english) · MIT License · [更新日志](CHANGELOG.md) · [第三方许可](THIRD_PARTY_NOTICES.md)

---

## 和现有工具有什么不同

**TempoTamer 的定位是「方便、自动、快速」**：一首刚从 AI 平台下载的歌拖进来，点一下，一两分钟后就是锁好固定 BPM、对上小节线的音频或 MIDI。不用订阅，不用会 DAW，也不挑平台，Suno、Udio、MiniMax 生成的都行。

| | BPM 检测网站 | Suno Studio | DAW 自带功能（如 Logic Pro Smart Tempo） | **TempoTamer** |
|---|---|---|---|---|
| 门槛 | 免费 | 只有 Suno 最高档 Premier 订阅能用 | 要买 DAW、会用 DAW，Logic 只能在 Mac 上用 | 免费开源，Windows / Mac / Linux 都能用，双击启动 |
| 适用歌曲 | 任何 | 只能处理 Suno 里的歌 | 任何 | 任何 AI 平台生成的歌，也能处理真人录音 |
| 能做什么 | 只告诉你 BPM 和调 | 设好速度后，用 Warp 标记逐段手动修 | 分析速度后，在编辑器里逐段手动修正 | **全自动**：找拍、识别不该拉的段落、逐拍变速、对齐小节线 |
| MIDI | 不支持 | 导出 MIDI 也要在 Studio 里 | 支持 MIDI 片段 | Suno 多分轨 MIDI 一起校正，对齐原音频，一键整理成整套编曲 |
| 怎么检查结果 | — | 自己听 | 自己听 | 自带节拍器 A/B 对比 + 同步波形，哪里改过一眼看到 |

**什么时候不需要 TempoTamer：** 如果你本来就是 Suno Premier 用户、习惯在 Studio 里一段段精修，或者想在 Logic 里保留真人演奏的速度起伏，用它们自带的功能就够了。TempoTamer 解决的是大多数人的情况：没有高级订阅，不想学 DAW，只想把一首 AI 歌**整首**锁准，拖进任何软件直接用。

## 为什么需要它

AI 生成的歌没有节拍器，速度会悄悄地飘：慢慢变快、慢慢变慢，或者小节长短不一。拖进 DAW 以后，越往后越对不上格子。

1. **问题在源头**：Suno 生成的歌速度一直在微微变化。比如一首"65 BPM"的歌，其实在 61.8–65.1 BPM 之间来回晃，每个小节长短不一（3.69 秒到 3.88 秒）。导出的 MIDI 也跟着忽快忽慢，里面塞了两百多个速度点，导进 DAW 以后音符对不上格子。
2. **传统做法太费时间**：想用这些 MIDI，只能一个小节一个小节地手动扣节奏、挪音符，一首歌几十个小节，费时费力还容易漏。
3. **这个工具的做法**：像用节拍器把整首歌过一遍，一次性把每个快了或慢了的小节拉回标准长度，所有节奏都卡准在网格上。
4. **卡准以后编辑就轻松了**：量化、复制粘贴段落、改编曲、换音色，都能像操作自己写的 MIDI 一样，不用再跟乱掉的节奏较劲。
5. **音质由自己掌控**：目的不是还原 Suno 的原音频，而是拿到干净可控的 MIDI，挂上自己的高质量音源。最终声音全部来自你的音源，没有 AI 音频的瑕疵。
6. **顺带去掉一个"AI 味"**：速度飘是 AI 音乐容易被听出来的原因之一，统一成稳定的节拍后，这一点就没了。

一句话：**不用再一个个小节地扣节奏，一键把所有节奏卡准，让 AI 的 MIDI 编辑起来跟自己写的一样轻松。**

7. **Suno 的扒谱本身也不干净**：它的 MIDI 是从音频"扒"出来的，会多出音频里没有的音（比如串进别的乐器的音），也会漏掉一些音。这个工具会拿每个乐器自己的分轨音频去核对，自动删掉多余的、补上有把握的。


## 一、音频对齐：锁 BPM（不用 MIDI）

手上**只有刚从 Suno（或 Udio、MiniMax 等任何平台）下载的整首歌**，没有 MIDI，也能用：把整首歌锁成**一个固定 BPM**，拖进 DAW 设好速度，每一拍都落在网格上，方便跟着加乐器、剪辑、混音。

1. **找拍子、认小节**：测出每一拍和每小节第一拍（Beat This 神经网络），修正漏检和多检，只保留真实的速度漂移
2. **识别不该拉的段落**：前奏随意弹、间奏散板、结尾渐慢这类段落**保留原样**，不硬拉
3. **逐拍变速**：用 Signalsmith 变速引擎一拍一拍拉回标准长度，**音高不变**，拍与拍之间平滑衔接
   三拍子 / 复拍子的歌会自动按真实的拍子数，不会被当成双倍速
4. **对齐网格**：开头补一小段静音，让小节第一拍落在 DAW 的小节线上
5. **节拍器对比**：原曲和锁定后各叠一轨固定速度的节拍器，一听就知道哪里跑了、修好没有
6. **调性**：识别整首歌的调，以及中途有没有转调、在第几秒转到什么调（变速不改音高，锁定前后调不变）

界面上方的波形图会跟着 A / B 试听同步显示播放位置，点波形可以直接跳到那里。

实测：

| 歌曲 | 原曲速度漂移 | 锁定后拍点误差（中位） |
|---|---|---|
| 合成测试曲 | 117.7 – 124.0 BPM | 2.5 ms |
| 一首有鼓的流行歌（速度一路往上爬） | 157.7 – 165.5 BPM，最多慢了约 1.3 拍 | 1.8 ms |
| 一首 Suno 钢琴曲（前 50 秒自由弹奏） | 自由段自动识别并保留 | — |
| 6 首真人歌曲（跟节拍器录制） | 本来就稳，最大偏差 0.07–0.52 拍；工具会提示「可以不处理」 | 6.5–14.6 ms |

10 首歌（含 AI 和真人）用两个独立的神经网络找拍器（Beat This、madmom）复查：都没有出现半拍错位，锁定后拍点误差中位 4–18 ms；三拍子的歌（如《薛定谔的雨》）会按 69 BPM、每小节 3 拍锁定，不会被当成双倍速 138。

限制见下面的「已知限制」。

### 音色识别（听感像什么）

Suno 导出的分轨名字很笼统，「Guitar」轨可能其实是尼龙弦吉他、合成器 Pluck 或者竖琴。「一键整理编曲」会听每条分轨音频，标出**听感最像的音色**（约 60 种常见音色，含 Rhodes、808、Pad、古筝、二胡、响指等），并且：

- MIDI 轨道名写成「Keyboard: Rhodes EP」，单轨 MIDI 文件名写成「歌名_键盘_听感Rhodes电钢琴_95bpm_整理版.mid」，导入 DAW 时一眼就能筛
- 写入对应的 GM 音色号，没挂音源时默认播放也接近原曲音色
- 一条轨中途换了音色（比如后半段变成 808 贝斯）会标出时间
- 两个候选很接近时写成「808 鼓组 / 电子鼓机」，拿不准时标「不确定」，不硬报

用的是 LAION-CLAP 音乐模型（权重 CC0-1.0），音频部分转成 ONNX 并量化（约 75 MB，`clap_music_audio_int8.onnx`，放进 `suno2daw/models/`）。这是可选组件：没有模型时其他功能照常，只是不标音色。命令行：`suno2daw timbre 分轨1.wav 分轨2.wav …`

## 三、母带导出（一站式）

AI 生成的歌直接上传往往吃亏：实测两首 AI 歌只有 −16 LUFS 左右，商业发行版一般在 −9 到 −13.5 LUFS；AI 歌的鼓在手机外放时也常常偏吵。「母带导出」一键处理：

1. **（可选）先锁 BPM、识别调性**：和「锁 BPM」完全一样
2. **压鼓**：只压鼓的中低频，每一下鼓击的高频起头保留，手机上不吵也不发闷；默认自动判断，鼓的占比比商业发行曲中位水平高才压
3. **声像收拢**：长期偏在一边的乐器往中间收一部分，戴一只耳机也能听到；本来平衡的歌不受影响
4. **EQ 平衡**：向 6 首商业发行曲的平均频谱靠拢，只修超出它们正常差异范围的部分，最多 ±4 dB
5. **按用途做响度，一次导出多个版本**：流媒体 −14 LUFS（Spotify / YouTube 等）、Apple Music −16 LUFS、短视频 / 外放 −10 LUFS（接近商业发行版）、自定义；真峰值控制在 −1 dBTP（响的版本 −1.5 dBTP）以下

**诚实对比**：A/B 试听时原曲会先调到同样响度，听到的区别都来自处理本身，不会因为「更响」而显得更好；还有手机外放模拟，在电脑上就能听手机上的效果。

> 国内平台（抖音、QQ 音乐、汽水音乐、网易云等）没有找到公开的响度标准，所以预设按用途分，不写平台名。这里做的是母带（处理整首立体声文件），不是分轨混音。

## 二、MIDI 对齐

### 一键整理编曲（推荐）

把 Suno Studio 导出的**所有分轨 MIDI 和分轨音频**一起放进来，文件名保持 Suno 导出的样子即可（比如 `归墟 (Edit) (Bass).mid` 和 `归墟 (Edit) (Bass).wav`），程序靠文件名认乐器、自动配对，然后：

1. **对齐**：自动测出每个 MIDI 比音频早多少（实测 Suno 统一早 0.16–0.18 秒）
2. **删掉多余的音**：在这个乐器自己的音频里找不到的音
3. **补上漏掉的音**：鼓的漏拍直接补；有音高的乐器只补"音频里明显在响、而且在这首歌音阶里"的音
4. **节拍校正**：整首歌一个固定 BPM，全部对准网格（见下面「节拍校正」）
5. **按编曲习惯整理**：每个乐器合并成一条轨道（Suno 会按段落拆成好几条），设好乐器音色，力度调到正常范围，贝斯变成连贯的单音线，吉他同时最多 6 个音、扫下一个和弦时上一个和弦停掉

输出**一个完整编曲 MIDI**（每个乐器一条轨道）、每个乐器单独的 MIDI，以及整理前后的试听。

调式是从这首歌实际用到的音判断的，能认出调式音乐（比如用 Eb 不用 E 的 F 混合利底亚），不会把调内的音当错音删掉。

**准确度**（一首真实 Suno 歌曲，故意往 MIDI 里塞假音、删真音来测）：

| 乐器 | 塞进去的假音被删掉 | 真音被误删 | 删掉的真音被补回 |
|---|---|---|---|
| 鼓组 | 29/30 | 很少 | 26/30（单独的鼓点） |
| 吉他 | 35/40 | 0.4% | 约 16/40 |
| 键盘 | 33/40 | 0.8% | 约 9/40 |
| 贝斯 | 25/40 | 约 4% | 19/30 |

删音比较可靠；补音偏保守，宁可少补不乱加，所以有些漏掉的音补不回来，尤其是和弦里八度、五度关系的音（和泛音分不开）。没有分轨音频的乐器只做节拍校正和整理。


### 只做节拍校正

像用节拍器把整首歌过一遍：**每个快了或慢了的小节都拉回标准长度**，整首歌统一成一个 BPM，然后：

- 修正 Suno 音符整体提前的小偏差（实测约 5–7 tick，十几毫秒）
- 把音符量化到网格（1/8、1/16、1/32 或三连音，可以调量化力度，保留一点人味）
- **保留吉他扫弦的自然错落**，不会把扫弦变成死板的柱式和弦
- 清理 AI 转录留下的碎音、重复音、重叠音

同一首歌的鼓、贝斯、吉他、钢琴可以一起处理，它们会用同一个速度，导进 DAW 就是整齐的一套。

用一首真实的 Suno 歌曲实测：校正后鼓组 100%、吉他 93% 的音符精确落在 1/16 网格上，吉他剩下的是有意保留的扫弦音（每个都在 1/32 拍以内）。对着固定节拍器听，原始节奏到第 60 小节已经慢了 1.2 秒，校正后从头到尾都踩在拍子上。

还会生成**带节拍器的试听**（校正前、校正后各一段），不用打开 DAW 就能听出区别。试听默认用三种声音：吉他一种、其他有音高的乐器（键盘、钢琴、弦乐……）一种、鼓用鼓组，听起来干净不打架。勾选"按乐器细分音色"（命令行加 `--full-voices`）则按 MIDI 里记录的乐器分别选音色，覆盖 Suno 的各种分轨：人声、和声、鼓、贝斯、吉他（钢弦/尼龙）、键盘、弦乐、铜管、木管、打击乐、合成器、音效。这些都是程序合成的简易音色，用来听节奏和和声，正式制作请换成你自己的音源。


## 图形界面（推荐）

不会用命令行也没关系：

- **Windows**：下载源码，双击 `启动界面.bat`。第一次运行会自动安装需要的组件（几分钟），之后浏览器会自动打开界面。
- **macOS / Linux**：在文件夹里运行 `./start.sh`。

深色界面，左边侧边栏分成「**音频对齐**」（锁 BPM、母带导出）和「**MIDI 对齐**」（一键整理编曲、节拍校正）。锁 BPM 页会显示 DAW 该设的速度、原曲漂移范围、锁定后的误差、带拍子网格的波形、A/B 节拍器对比和前后速度曲线；节拍校正页上传 MIDI 后会显示原始 MIDI 里的速度曲线。侧边栏底部能看到各个引擎（Beat This、Signalsmith、CLAP 音色识别）是否就绪。

| 母带导出 | 一键整理编曲 + 音色识别 |
|---|---|
| ![母带导出](docs/screenshot_master.png) | ![一键整理编曲](docs/screenshot_arrange.png) |

需要提前装好 Python 3.9 或更高版本（Windows 安装时记得勾选 "Add python.exe to PATH"）。

## 安装

需要 Python 3.9 或更高版本。

```bash
pip install git+https://github.com/slackoff176/TempoTamer
```

或者下载源码后在文件夹里运行：

```bash
pip install .          # 只装命令行（MIDI 对齐）
pip install ".[audio]" # 加上「音频锁 BPM」
pip install ".[gui]"   # 全部功能 + 图形界面，然后运行 suno2daw-gui
```

## 用法（命令行）

一共 4 个命令：`lock`（音频对齐），`arrange`、`grid`、`inspect`（MIDI 对齐）。

### lock：音频锁 BPM

```bash
suno2daw lock 我的歌.mp3              # 自动检测目标 BPM
suno2daw lock 我的歌.mp3 --bpm 81     # 指定目标 BPM
suno2daw lock 我的歌.mp3 --half       # 按半速数拍子（比如 163 当成 81.5），慢歌常用
suno2daw lock 我的歌.mp3 --double     # 按双倍速数拍子（比如三拍子 69 当成 138）
suno2daw master 我的歌.mp3 --lock     # 一站式：锁 BPM + 母带，默认导出 -14 和 -10 LUFS 两个版本
suno2daw master 我的歌.mp3 --preset apple --lufs -12 --drum -4   # 指定响度、手动压鼓
suno2daw lock *.wav --no-click        # 批量处理，不生成节拍器对比
```

输出在原文件旁边的「<歌名>_锁定BPM」文件夹：锁定后的 WAV（24 bit）、`试听_原曲_带节拍器.mp3`、`试听_锁定后_带节拍器.mp3`。
这个功能需要额外组件：`pip install ".[audio]"`（装图形界面时会一起装上）。所有组件都有现成安装包，不需要 git，也不需要 C++ 编译器。

找拍子用的 Beat This 模型文件 `beat_this_final0.onnx`（约 83 MB）要放在 `suno2daw/models/` 文件夹里。
在 `suno2daw/models/model_url.txt` 里填上下载地址后，「启动界面.bat」第一次运行时会自动下载（也可以手动运行 `python -m suno2daw.fetch_model`）。
没有模型时会自动用 librosa 备用方案，报告最后会写明用的是哪种；librosa 认不出小节第一拍，编曲稀疏的歌也可能数错拍。

### arrange：一键整理编曲

```bash
suno2daw arrange "归墟 (Edit) (Bass).mid" "归墟 (Edit) (Bass).wav" "归墟 (Edit) (Drums).mid" ...
# 或者直接：suno2daw arrange 导出文件夹/*
```

```
整首歌统一成 65 BPM，全部对准网格。
调式：F Mixolydian（音阶 A Bb C D Eb F G），补音只补这个音阶里的音。

贝斯：162 → 153 个音（删掉多余 6，补上漏掉 18）
鼓组：517 → 508 个音（删掉多余 11，补上漏掉 2）
吉他：517 → 537 个音（删掉多余 2，补上漏掉 24）
键盘：509 → 515 个音（删掉多余 4，补上漏掉 11）
打击乐：93 → 116 个音（删掉多余 19，补上漏掉 43）
```

### grid：节拍校正

```bash
suno2daw grid 鼓.mid 贝斯.mid 吉他.mid --preview
```

```
整首歌统一成 65 BPM，网格 1/16，量化力度 100%。
原来每小节长 3.69–3.88 秒，现在全部是 3.69 秒。
Suno 的音符整体提前了约 7 tick（13 毫秒），已一并修正。

✓ 吉他.mid：517 个音符，原来 61.75–65.13 BPM，保留了 16 处扫弦，清掉 7 个碎音
✓ 鼓.mid：517 个音符，原来 61.75–65.13 BPM
```

常用参数：`--bpm 65`（指定速度）、`--grid 1/32`（更细的网格）、`--strength 80`（只量化 80%，保留人味）、`--no-strums`（扫弦也对齐成柱式和弦）。

### inspect：看看 MIDI 的速度飘得多厉害

```bash
suno2daw inspect 鼓.mid
```

会列出 MIDI 里有多少个速度点、速度范围和每条轨道的音符数。速度点很多、范围很宽，就该做一次节拍校正。

## 已知限制

- **音频对齐**：只保证每一拍对上网格；没有 Beat This 模型时（librosa 备用方案），第 1 小节第 1 拍可能要手动挪一两拍，编曲稀疏的歌也可能数错拍。三拍子的歌按每小节 3 拍计数，想要双倍速请手动填目标 BPM。故意的渐慢、明显变速的段落会保留原样，不会锁进网格。没有明显节奏的歌测拍容易出错。
- **一键整理编曲**：补音偏保守，和弦里八度、五度关系的音补不回来；没有分轨音频的乐器只做节拍校正和整理。
- Suno 导出 MIDI 时会把中文歌名弄成乱码（每个字只保留了一个字节，无法恢复），这不影响音符和对齐。想让 DAW 里显示正常的轨道名，导出前先把歌名改成英文或拼音。
- 欢迎提 Issue，附上出问题的音频或 MIDI。

## 第三方组件说明

本项目代码是 MIT 许可证。用到的组件全部是宽松许可证，可以商用：

| 组件 | 用途 | 许可证 |
|---|---|---|
| [Beat This!](https://github.com/CPJKU/beat_this)（JKU Linz，ISMIR 2024）代码和模型权重 | 找拍子、认小节（模型转成 ONNX 运行） | MIT |
| [onnxruntime](https://onnxruntime.ai) | 运行 Beat This 模型 | MIT |
| [Signalsmith Stretch](https://signalsmith-audio.co.uk/code/stretch/) / [python-stretch](https://github.com/gregogiudici/python-stretch) | 变速不变调 | MIT |
| [librosa](https://librosa.org) | 起音检测、备用找拍子、调性检测用的色度特征 | ISC |
| [soxr](https://github.com/dofuuz/python-soxr) | 重采样 | LGPL-2.1（动态链接，未修改） |
| [pyloudnorm](https://github.com/csteinmetz1/pyloudnorm) | 母带响度测量（ITU-R BS.1770） | MIT |
| [LAION-CLAP](https://github.com/LAION-AI/CLAP) 音乐模型权重（music_audioset_epoch_15_esc_90.14） | 音色识别（音频编码器转 ONNX，文字向量预先算好） | CC0-1.0 |
| gradio、mido、numpy、scipy、soundfile | 界面、MIDI、计算、读写音频 | Apache-2.0 / MIT / BSD |

Beat This 模型引用：F. Foscarin, J. Schlüter, G. Widmer, "Beat This! Accurate Beat Tracking Without DBN Postprocessing", ISMIR 2024。

## 原理简述

**音频锁 BPM**：先找出每一拍（用 Beat This 神经网络检测拍子和小节，没有模型时用 librosa），只信任和附近速度一致的拍点；节奏不清、自由演奏或明显变速的段落保留原样。然后把每一拍映射到固定速度的网格上，用 Signalsmith 逐拍变速（音高不变，每拍单独处理、相邻拍交叉淡化并对齐波形），最后补开头静音让小节第一拍落在小节线上。

**节拍校正**：Suno 的 MIDI 里，音符按"拍"记录（tick），速度点负责把拍子拉快拉慢。把所有速度点换成一个固定 BPM，每个小节就自动变成一样长；再按大多数音符的整体偏差做一次修正，然后量化。扫弦识别：同一轨里，相邻间隔不超过 1/48 拍、总跨度不超过 1/8 拍的一串音符被当作一次扫弦，整体对齐第一个音，内部间隔保持不变。

**一键整理编曲**：先测出每个 MIDI 比它的分轨音频早多少（第一个起音对第一个音，再用整首歌的起音精确校准），然后用音高显著度（有音高的乐器）和分频段起音（鼓）逐个核对音符，删掉音频里没有的、补上音频里明显在响而且在调内的，最后做节拍校正和轨道整理。

依赖：MIDI 对齐只需要 `mido`、`numpy`、`scipy`、`soundfile`；音频对齐另外需要 `librosa`、`python-stretch`、`onnxruntime`、`soxr` 和 Beat This 模型文件。不需要 GPU，不需要 PyTorch，处理时不联网。

---

## English

**suno2daw aligns AI-generated music to one fixed tempo and the DAW grid, for audio and for MIDI.**

**Audio:** `suno2daw lock song.mp3` locks a whole downloaded song (Suno, Udio, ...) to a constant BPM. It tracks beats and bars (Beat This! on onnxruntime, librosa as fallback; 3/4 and compound meters are counted at the real beat), keeps free / rubato / ritardando passages as played, stretches beat by beat with Signalsmith Stretch (pitch unchanged); every dependency is MIT/BSD/ISC-style and installs from wheels, puts the first steady downbeat on a bar line, and writes metronome A/B previews. On 10 test songs (AI and human) no half-beat slips were found and the median beat error after locking was 2-15 ms.

**MIDI:** `suno2daw arrange <all stem MIDIs and audios>` pairs files by their Suno names, measures each MIDI-to-audio offset, checks every note against its own stem audio (pitch salience for pitched parts, band-aware onsets for drums), drops notes the audio does not contain, adds clearly-sounding in-scale notes (scale detected from the notes actually used, so modal songs work), regrids, merges Suno's section-split tracks, sets GM programs, evens velocities, makes the bass a mono line and caps guitar polyphony at six. On a real song, 85-97% of planted fake notes were removed with under 1% of real notes lost (bass: ~60% / ~4%); recovery of deleted notes is partial.

Suno songs drift in tempo (e.g. 61.8–65.1 BPM, bars from 3.69 s to 3.88 s), and the exported MIDI carries a tempo map with hundreds of points, so in a DAW the notes never sit on the grid.

`suno2daw grid` acts like a metronome pass: every fast or slow bar is stretched back to the standard length, Suno's small systematic lead is removed, notes are quantized (adjustable grid and strength), strummed guitar chords keep their natural spread, and transcription crumbs are cleaned up. All MIDI files of one song share the same BPM. It can also render before/after previews against a click.

```bash
suno2daw lock song.mp3                                   # audio: lock a whole song to one BPM
suno2daw arrange <all stem MIDIs and audios>             # MIDI: one-click arrangement
suno2daw grid drums.mid bass.mid guitar.mid --preview   # MIDI: beat correction only
suno2daw inspect song.mid                                # show tempo map / BPM range
pip install ".[gui]" && suno2daw-gui                     # web UI (or double-click 启动界面.bat on Windows)
```

License: MIT
