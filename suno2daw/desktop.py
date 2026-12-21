"""TempoTamer as a desktop app: its own window and taskbar icon, no browser.

The interface itself is the same local web page as before (``suno2daw.gui``); this file runs that
page's server in a hidden child process and shows it in a native window (pywebview, BSD licence,
which uses the Edge WebView2 engine built into Windows 10/11). Closing the window stops everything.

Start:  pythonw -m suno2daw.desktop             (what the shortcut does)
Make the desktop / Start-menu shortcuts:  python -m suno2daw.desktop --install   (安装到桌面.bat)
"""
from __future__ import annotations

import os
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path

from .i18n import tr as _tr

ICON = Path(__file__).resolve().parent / "data" / "icon.ico"
TITLE = "TempoTamer"


def _page(text: str) -> str:
    """A small dark page shown while the server starts (or if it fails)."""
    return ('<html><body style="margin:0;height:100vh;display:flex;align-items:center;justify-content:center;'
            'background:#0E0F12;color:#E8E6E3;font:16px Segoe UI,Microsoft YaHei,sans-serif">'
            f'<div style="text-align:center;line-height:1.8">{text}</div></body></html>')


def wait_for(url: str, timeout: float = 120.0, alive=lambda: True) -> bool:
    """True once the page answers; False on timeout or when ``alive()`` says the server died."""
    end = time.time() + timeout
    while time.time() < end and alive():
        try:
            with urllib.request.urlopen(url, timeout=2) as r:
                if r.status == 200:
                    return True
        except Exception:  # noqa: BLE001  not up yet
            pass
        time.sleep(0.3)
    return False


class Server:
    """The interface's server in a child process, restarted when the language is switched
    (the same restart code as ``gui.main`` uses)."""

    def __init__(self, port: int):
        self.port = port
        self.proc: subprocess.Popen | None = None
        self.exit_code: int | None = None
        self._stop = threading.Event()
        self.env = dict(os.environ, TEMPOTAMER_CHILD="1", TEMPOTAMER_PORT=str(port), TEMPOTAMER_NO_BROWSER="1")

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}/"

    def _spawn(self) -> subprocess.Popen:
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)        # no black console window on Windows
        out = sys.stdout if hasattr(sys.stdout, "fileno") and not sys.stdout.isatty() else None
        return subprocess.Popen([sys.executable, "-m", "suno2daw.gui"], env=self.env, creationflags=flags,
                                stdout=out, stderr=subprocess.STDOUT if out else None)

    def run(self) -> None:
        from .gui import RESTART_CODE
        while not self._stop.is_set():
            self.proc = self._spawn()
            code = self.proc.wait()
            if self._stop.is_set() or code != RESTART_CODE:
                self.exit_code = code
                return
            self.env.pop("TEMPOTAMER_LANG", None)

    def start(self) -> None:
        threading.Thread(target=self.run, daemon=True).start()

    def alive(self) -> bool:
        return self.exit_code is None

    def stop(self) -> None:
        self._stop.set()
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(5)
            except subprocess.TimeoutExpired:
                self.proc.kill()


def _set_window_icon(window) -> None:
    """Title-bar and taskbar icon on Windows (pywebview only sets icons itself on Linux)."""
    try:
        import clr  # noqa: F401  pythonnet, installed with pywebview on Windows
        from System.Drawing import Icon
        window.native.Icon = Icon(str(ICON))
    except Exception:  # noqa: BLE001  cosmetic only
        pass


def _load_when_ready(window, server: Server) -> None:
    if wait_for(server.url, alive=server.alive):
        window.load_url(server.url)
    else:
        window.load_html(_page(_tr("TempoTamer 没能启动。<br>请双击「启动界面.bat」，黑色窗口里会显示原因。")))


def shortcut_script(target: str, workdir: str, icon: str, name: str = TITLE) -> str:
    """PowerShell that puts a shortcut on the desktop, in the Start menu and in the TempoTamer folder.
    Each place is tried on its own (Windows' ransomware protection can block the first two) and
    reported as "OK <folder>" or "FAIL <folder>"."""
    q = lambda s: "'" + s.replace("'", "''") + "'"                     # noqa: E731  PowerShell quoting
    return ("$sh = New-Object -ComObject WScript.Shell; "
            "foreach ($d in @([Environment]::GetFolderPath('Desktop'), [Environment]::GetFolderPath('Programs'), "
            f"{q(workdir)})) {{ try {{ "
            f"$l = $sh.CreateShortcut((Join-Path $d {q(name + '.lnk')})); "
            f"$l.TargetPath = {q(target)}; $l.Arguments = '-m suno2daw.desktop'; "
            f"$l.WorkingDirectory = {q(workdir)}; $l.IconLocation = {q(icon + ',0')}; "
            "$l.Description = 'TempoTamer'; $l.Save(); Write-Output ('OK ' + $d) } "
            "catch { Write-Output ('FAIL ' + $d) } }")


def install_shortcuts() -> int:
    """Desktop, Start-menu and in-folder shortcuts that open the app window with pythonw (no console)."""
    import base64
    exe = Path(sys.executable)
    pythonw = exe.with_name("pythonw.exe")
    target = str(pythonw if pythonw.exists() else exe)
    workdir = str(Path(__file__).resolve().parents[1])
    script = shortcut_script(target, workdir, str(ICON))
    encoded = base64.b64encode(script.encode("utf-16-le")).decode()    # keeps Chinese folder names intact
    r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-EncodedCommand", encoded],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    ok = [ln[3:] for ln in r.stdout.splitlines() if ln.startswith("OK ")]
    if not ok:
        print(r.stdout + r.stderr)
        return 1
    if len(ok) == 3:
        print(_tr("已在桌面和开始菜单放好 TempoTamer 图标。想放进任务栏：开始菜单里右键 TempoTamer →「固定到任务栏」。"))
    else:
        print(_tr("Windows 不让程序往桌面 / 开始菜单放图标（多半是安全中心的「勒索软件防护」）。"))
        print(_tr("图标已经放在 TempoTamer 文件夹里，名字叫 TempoTamer：右键它 →「显示更多选项」→「发送到」→「桌面快捷方式」，或者直接右键 →「固定到任务栏」。"))
        try:
            os.startfile(workdir)            # open the folder so the shortcut is easy to find
        except Exception:  # noqa: BLE001  can be blocked too; the message above is enough
            pass
    return 0


LOG = Path(__file__).resolve().parents[1] / "_logs" / "desktop.log"


def _log_to_file() -> None:
    """Started with pythonw (no console), errors would vanish: send all output to _logs/desktop.log."""
    try:
        LOG.parent.mkdir(exist_ok=True)
        f = open(LOG, "a", encoding="utf-8", buffering=1)
        f.write(f"\n==== {time.strftime('%Y-%m-%d %H:%M:%S')} start (python {sys.version.split()[0]}, {sys.executable})\n")
        sys.stdout = sys.stderr = f
    except Exception:  # noqa: BLE001  logging must never stop the app
        pass


def main() -> int:
    if "--install" in sys.argv[1:]:
        return install_shortcuts()
    if sys.stdout is None or "pythonw" in Path(sys.executable).name.lower():
        _log_to_file()
    try:
        return _run()
    except Exception:
        import traceback
        traceback.print_exc()
        return 1


def find_edge() -> str | None:
    """A Chromium browser for the app-mode window: Google Chrome if installed, else Microsoft Edge
    (built into Windows 10/11; on some PCs its app window never draws the page)."""
    if sys.platform != "win32":
        return None
    bases = [os.environ.get("ProgramFiles"), os.environ.get("ProgramFiles(x86)"), os.environ.get("LOCALAPPDATA")]
    for rel in (("Google", "Chrome", "Application", "chrome.exe"), ("Microsoft", "Edge", "Application", "msedge.exe")):
        for base in bases:
            if base and (Path(base).joinpath(*rel)).exists():
                return str(Path(base).joinpath(*rel))
    return None


def edge_command(edge: str, url: str, profile: Path) -> list:
    """Edge in app mode: no address bar or tabs, its own taskbar button with the page's icon, and its own
    profile so it neither joins nor clashes with the Edge the user already has open."""
    return [edge, f"--app={url}", f"--user-data-dir={profile}", "--window-size=1440,920",
            "--no-first-run", "--no-default-browser-check", "--disable-background-mode"]


def stop_old_windows_script(profile: Path) -> str:
    """PowerShell that ends Edge processes left over from an earlier TempoTamer window (only those using
    TempoTamer's own profile folder; the user's normal Edge is never touched)."""
    pat = str(profile).replace("'", "''").replace("[", "`[").replace("]", "`]")
    return ("$ProgressPreference = 'SilentlyContinue'; "
            "Get-CimInstance Win32_Process -Filter \"Name='msedge.exe' OR Name='chrome.exe'\" | ForEach-Object { $c = [string]$_.CommandLine; "
            "if ($c -notmatch '--type=') { 'edge ' + $_.ProcessId + ' ' + $c.Substring(0, [Math]::Min(240, $c.Length)) } } | "
            "Select-Object -First 8; "
            "Get-CimInstance Win32_Process -Filter \"Name='msedge.exe' OR Name='chrome.exe'\" | "
            f"Where-Object {{ $_.CommandLine -like '*{pat}*' }} | "
            "ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue; "
            "Wait-Process -Id $_.ProcessId -Timeout 5 -ErrorAction SilentlyContinue; Write-Output ('stopped ' + $_.ProcessId) }")


def _stop_old_windows(profile: Path) -> None:
    import base64
    enc = base64.b64encode(stop_old_windows_script(profile).encode("utf-16-le")).decode()
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-EncodedCommand", enc],
                           timeout=30, capture_output=True, text=True, errors="replace",
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        print("old windows:\n" + ((r.stdout + r.stderr).strip() or "none"))
        time.sleep(1.0)                               # let Edge release the profile folder
    except Exception as e:  # noqa: BLE001  best effort
        print("old windows: cleanup failed:", e)


def _shown_window():
    """Started from pythonw, children inherit 'hidden window'; ask for a normal visible window instead."""
    if sys.platform != "win32":
        return None
    si = subprocess.STARTUPINFO()
    si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    si.wShowWindow = 1                                # SW_SHOWNORMAL
    return si


def window_profile() -> Path:
    """Folder for the window's Edge profile. It must be writable from here (AppData can be off-limits
    under some security tools) and its path plain ASCII (Edge's page renderer does not start from a
    profile folder with Chinese letters): the first ASCII folder at or above the app, else AppData."""
    app = Path(__file__).resolve().parents[1]
    for d in [app, *app.parents]:
        if str(d).isascii() and d != Path(d.anchor):
            return d / "_tt_runtime" / "window"
    return Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "TempoTamer" / "window"


def shell_run_and_wait(cmd: list) -> int:
    """Start a program the way Explorer does (ShellExecuteEx) and wait for it to exit.

    Edge started as a child of pythonw (no console) opens a window whose page never draws; started by
    the Windows shell it inherits nothing from us and works. Elsewhere: an ordinary child process."""
    if sys.platform != "win32":
        return subprocess.call(cmd)
    import ctypes
    from ctypes import wintypes

    class SHELLEXECUTEINFOW(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("fMask", ctypes.c_ulong), ("hwnd", wintypes.HWND),
                    ("lpVerb", wintypes.LPCWSTR), ("lpFile", wintypes.LPCWSTR), ("lpParameters", wintypes.LPCWSTR),
                    ("lpDirectory", wintypes.LPCWSTR), ("nShow", ctypes.c_int), ("hInstApp", wintypes.HINSTANCE),
                    ("lpIDList", ctypes.c_void_p), ("lpClass", wintypes.LPCWSTR), ("hkeyClass", wintypes.HKEY),
                    ("dwHotKey", wintypes.DWORD), ("hIconOrMonitor", wintypes.HANDLE), ("hProcess", wintypes.HANDLE)]

    info = SHELLEXECUTEINFOW()
    info.cbSize = ctypes.sizeof(info)
    info.fMask = 0x00000040                       # SEE_MASK_NOCLOSEPROCESS: give us the process handle
    info.lpVerb = "open"
    info.lpFile = cmd[0]
    info.lpParameters = subprocess.list2cmdline(cmd[1:])
    info.nShow = 1                                # SW_SHOWNORMAL
    if not ctypes.windll.shell32.ShellExecuteExW(ctypes.byref(info)) or not info.hProcess:
        raise OSError("ShellExecuteEx failed for " + cmd[0])
    k32 = ctypes.windll.kernel32
    k32.WaitForSingleObject(info.hProcess, 0xFFFFFFFF)
    code = wintypes.DWORD()
    k32.GetExitCodeProcess(info.hProcess, ctypes.byref(code))
    k32.CloseHandle(info.hProcess)
    return int(code.value)


def _report_window() -> None:
    """Debug aid: ask the window (DevTools port) which page it shows and log it, a few times."""
    import json
    for _ in range(4):
        time.sleep(6)
        try:
            with urllib.request.urlopen("http://127.0.0.1:9333/json", timeout=3) as r:
                pages = json.loads(r.read().decode("utf-8", "replace"))
            print("window pages:", [(p.get("type"), p.get("url"), p.get("title")) for p in pages])
        except Exception as e:  # noqa: BLE001
            print("window pages: no answer:", e)


def _run_in_edge(edge: str, server: Server) -> int:
    profile = window_profile() / Path(edge).stem    # one profile per browser: Chrome crashes on Edge's
    _stop_old_windows(profile)
    # open the window on the interface itself once it answers (a local "starting" page breaks on
    # folder names with Chinese letters, and needs file access Edge may not have)
    if not wait_for(server.url, timeout=180, alive=server.alive):
        print("the interface did not start; see the lines above")
        server.stop()
        return _run_classic()
    cmd = edge_command(edge, server.url, profile)
    print("window:", " ".join(cmd))
    if os.environ.get("TEMPOTAMER_DEBUG_WINDOW") or (LOG.parent / "debug_window").exists():
        cmd += ["--remote-debugging-port=9333", "--enable-logging", f"--log-file={profile.parent / 'edge.log'}", "--v=0"]
        threading.Thread(target=_report_window, daemon=True).start()
    t0 = time.time()
    code = shell_run_and_wait(cmd)                # returns when the window is closed
    print(f"window closed: exit code {code} at {time.strftime('%H:%M:%S')}")
    server.stop()
    if time.time() - t0 < 15:                     # gone at once: Edge could not open the window here
        return _run_classic()
    return 0


def _run_classic() -> int:
    """Last resort, the way 启动界面.bat works: a console window plus the normal browser; closing the
    console stops TempoTamer."""
    exe = Path(sys.executable)
    console = exe.with_name("python.exe") if exe.name.lower() == "pythonw.exe" else exe
    print("falling back to console + browser:", console)
    subprocess.Popen([str(console), "-m", "suno2daw.gui"], cwd=str(Path(__file__).resolve().parents[1]),
                     creationflags=getattr(subprocess, "CREATE_NEW_CONSOLE", 0), startupinfo=_shown_window())
    return 0


def _run() -> int:
    """The window. Windows: Edge in app mode (built in, no .NET needed; pywebview's .NET route fails on some
    PCs). Elsewhere: pywebview. Last resort everywhere: console window + normal browser."""
    if sys.platform != "win32" and _can_webview():
        return _run_webview()
    from .gui import _free_port
    edge = find_edge()
    server = Server(_free_port())
    if edge:
        server.start()
        return _run_in_edge(edge, server)
    server.stop()
    return _run_classic()


def _can_webview() -> bool:
    try:
        import webview  # noqa: F401
        return True
    except Exception:
        import traceback
        print("pywebview not usable, trying the next way:")
        traceback.print_exc()
        return False


def _run_webview() -> int:
    try:
        import webview
    except ImportError:
        print(_tr("桌面窗口需要额外安装 pywebview：pip install \"suno2daw[app]\""))
        return 1
    from .gui import _free_port
    webview.settings["ALLOW_DOWNLOADS"] = True     # off by default; every result here is a download
    server = Server(_free_port())
    server.start()
    window = webview.create_window(TITLE, html=_page(_tr("TempoTamer 正在启动…")), width=1400, height=900,
                                   min_size=(900, 600), background_color="#0E0F12",
                                   text_select=True)
    window.events.shown += lambda: _set_window_icon(window)
    window.events.closed += server.stop
    threading.Thread(target=_load_when_ready, args=(window, server), daemon=True).start()
    webview.start(icon=str(ICON))
    server.stop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
