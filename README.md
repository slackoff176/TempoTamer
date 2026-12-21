<div align="center">

**English** · [简体中文](README.zh-CN.md)

# TempoTamer

**Turn AI-generated songs into DAW-ready projects in one click.**

Tempo lock · Key detection · One-stop mastering · MIDI alignment · Timbre tags

Easy, automatic, fast. Free, open source, works with any AI music platform.

[Download](https://github.com/slackoff176/TempoTamer/releases) · [Changelog](CHANGELOG.md) · [Full guide (Chinese)](docs/详细说明.md)

![TempoTamer](docs/screenshot_lock.png)

</div>

## What it does

Songs from Suno, Udio or MiniMax aren't made to a click track. The tempo drifts, so when you drag them into a DAW they slide further off the grid with every bar. TempoTamer fixes all of that in one pass:

- **🎯 Tempo lock**: locks the whole song to one constant BPM with bar lines on the grid and pitch unchanged. Free-time intros and slowing endings are detected and left as they were played
- **🎼 Key detection**: the song's key, plus the second where any key change happens
- **🎚️ One-stop mastering**: 7 effect-chain styles, with AI that listens to the genre and picks one for you. Tames harsh drums, tightens the stereo image and balances the EQ, then exports loudness versions for each use (streaming / Apple Music / short video). Free reference-track matching included
- **🎛️ Stem balancing**: rebalances Suno stem volumes, fixing drums that are too loud or vocals buried in the mix in one click
- **🎹 MIDI alignment**: pulls all of Suno's stem MIDIs back onto the grid together, checks them against the stem audio, removes extra notes, fills in missing ones and assembles a complete arrangement
- **🎸 Timbre tags**: names what each stem sounds like (Rhodes, 808, nylon guitar, guzheng…) and writes it into the MIDI track names, so it's easy to find in any DAW

Every step has A/B preview with a metronome and synced waveforms, so you can see exactly what changed.

| Mastering | One-click arrangement |
|---|---|
| ![Mastering](docs/screenshot_master.png) | ![Arrangement](docs/screenshot_arrange.png) |

## Why TempoTamer

| | DAW built-in tools | Suno Studio | **TempoTamer** |
|---|---|---|---|
| Cost | Buy a DAW and learn it | Top subscription tier only | Free, double-click to start |
| Works with | Any song | Suno songs only | Any AI platform, real recordings too |
| Workflow | Fix section by section by hand | Fix section by section by hand | **Fully automatic** |
| MIDI | One clip at a time | Only inside Studio | All stems aligned together into an arrangement |

## Quick start

**Windows**: download `TempoTamer-Setup.exe` from [Releases](https://github.com/slackoff176/TempoTamer/releases) and double-click it. Python, every component and the models are inside: no Python to install, nothing to download. TempoTamer then opens from the TT icon on your desktop. (Windows may say "Windows protected your PC" because the installer isn't code-signed: click "More info" → "Run anyway".)

**From source** (any OS): download the source zip, then double-click `启动界面.bat` on Windows or run `./start.sh` on macOS / Linux. The first run installs the components and downloads the models, then the interface opens in your browser.

Running from source needs Python 3.9 or later (on Windows, tick "Add python.exe to PATH" when installing). No GPU needed, and nothing is uploaded while processing. The interface is in English or Chinese (picked from your system language; switch anytime at the bottom left).

## License

MIT. All bundled components (Beat This!, Signalsmith Stretch, LAION-CLAP and others) use permissive licenses that allow commercial use. See [Third-party notices](THIRD_PARTY_NOTICES.md).
