# TempoTamer installer (Windows)

Builds `TempoTamer-Setup.exe`: one file that installs TempoTamer with its own Python, every component
and both models, so users need nothing else. Per-user install (no admin), Desktop and Start-menu
shortcuts, uninstall from Settings → Apps.

## Build

1. Put the files to install in `installer/stage/`:
   - the packaged desktop window (`npx @electron/packager` in `desktop/`, see `desktop/README.md`),
     with `resources/app.asar` replaced by a `resources/app/` folder holding `desktop/main.js` and `desktop/package.json`
   - `app/`: `suno2daw/`, `LICENSE`, `THIRD_PARTY_NOTICES.md`, `README*.md`, `CHANGELOG.md`, `pyproject.toml`
   - `app/suno2daw/models/`: `beat_this_final0.onnx` and `clap_music_audio_int8.onnx` (from the v1.0.0 Release)
   - `app/python/`: Windows Python 3.11 from [python-build-standalone](https://github.com/astral-sh/python-build-standalone)
     (`cpython-3.11.*-x86_64-pc-windows-msvc-install_only`), with the `gui` dependencies installed into
     `app/python/Lib/site-packages`, e.g. on any OS:
     `pip install --target app/python/Lib/site-packages --platform win_amd64 --python-version 3.11 --only-binary=:all: ".[gui]"`
2. `python make_images.py` (draws `side.bmp` and `header.bmp` from the TT icon)
3. `makensis setup.nsi` (NSIS 3, works on Windows and Linux)

The desktop window uses `app/python/python.exe` when it is there and falls back to the project's `.venv` otherwise.
The installer tests that its folder really accepts files and falls back to another per-user folder if not,
and it only replaces TempoTamer's own files.

NSIS is zlib-licensed; the installer it produces carries no extra license terms.
