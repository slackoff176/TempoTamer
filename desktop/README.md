# TempoTamer desktop app (Electron)

This folder is the source of the Windows desktop window. The Python part is unchanged:
the window starts `python -m suno2daw.gui` and shows it: the installer's own `app\python\python.exe`
when it is there, otherwise the project folder's `.venv`.

## Use the ready-made build

The easiest way is `TempoTamer-Setup.exe` from the GitHub Release (see `installer/`). The steps below are for v1.2.0's zip:

1. Download `TempoTamer-desktop-win-x64.zip` from the GitHub Release.
2. Unzip it into the project folder (you get `_desktop\TempoTamer-win32-x64\`).
3. Double-click `★ 双击安装桌面版.bat`. It copies the app to `%LOCALAPPDATA%\Programs\TempoTamer`,
   adds Desktop and Start-menu shortcuts and opens TempoTamer.

## Build it yourself

```
cd desktop
npm install
npx @electron/packager . TempoTamer --platform=win32 --arch=x64 --out=../_desktop --overwrite
```

Electron is MIT licensed; Chromium's licenses ship inside the build (`LICENSES.chromium.html`).
