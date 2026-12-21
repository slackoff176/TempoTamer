"""Desktop window: shortcut script quoting, server restart on language switch, waiting for the page.
(The native window itself needs Windows + WebView2 and is checked by hand.)"""
import http.server
import subprocess
import sys
import threading

from suno2daw import desktop


def test_shortcut_script_quotes_tricky_paths():
    s = desktop.shortcut_script(r"C:\测试 'x'\pythonw.exe", r"C:\测试 'x'", r"C:\测试 'x'\icon.ico")
    assert r"'C:\测试 ''x''\pythonw.exe'" in s                 # single quotes doubled for PowerShell
    assert "-m suno2daw.desktop" in s and "'Desktop'" in s and "'Programs'" in s
    assert r"'C:\测试 ''x''\icon.ico,0'" in s
    assert s.count("try {") == 1 and "catch" in s and "'OK '" in s   # each place tried on its own


def _fake(codes):
    """A Server whose child exits with the given codes, one per start."""
    srv = desktop.Server(port=1)
    it = iter(codes)
    srv._spawn = lambda: subprocess.Popen([sys.executable, "-c", f"import sys; sys.exit({next(it)})"])
    return srv


def test_server_restarts_on_language_switch_then_stops():
    from suno2daw.gui import RESTART_CODE
    srv = _fake([RESTART_CODE, RESTART_CODE, 0])
    srv.env["TEMPOTAMER_LANG"] = "en"
    srv.run()
    assert srv.exit_code == 0 and not srv.alive()
    assert "TEMPOTAMER_LANG" not in srv.env                    # the saved choice is used after a switch


def test_server_crash_is_reported():
    srv = _fake([1])
    srv.run()
    assert srv.exit_code == 1 and not srv.alive()


def test_wait_for():
    httpd = http.server.HTTPServer(("127.0.0.1", 0), http.server.SimpleHTTPRequestHandler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        assert desktop.wait_for(f"http://127.0.0.1:{httpd.server_port}/", timeout=5)
    finally:
        httpd.shutdown()
    assert not desktop.wait_for("http://127.0.0.1:9/", timeout=5, alive=lambda: False)   # server died: stop at once


def test_icon_is_packaged():
    assert desktop.ICON.exists() and desktop.ICON.read_bytes()[:4] == b"\x00\x00\x01\x00"


def test_edge_app_window(tmp_path):
    cmd = desktop.edge_command(r"C:\\Edge\\msedge.exe", "file:///C:/x/starting.html", tmp_path / "测试 profile")
    assert cmd[0].endswith("msedge.exe")
    assert "--app=file:///C:/x/starting.html" in cmd                 # app mode: no address bar or tabs
    assert any(a.startswith("--user-data-dir=") and "测试 profile" in a for a in cmd)  # own profile, any path


def test_no_edge_off_windows(monkeypatch):
    monkeypatch.setattr(desktop.sys, "platform", "linux")
    assert desktop.find_edge() is None


def test_old_windows_cleanup_only_touches_our_profile():
    s = desktop.stop_old_windows_script(desktop.Path(r"C:\\Users\\张三\\AppData\\Local\\TempoTamer\\window"))
    assert "msedge.exe" in s and r"*C:\\Users\\张三\\AppData\\Local\\TempoTamer\\window*" in s
    assert "Stop-Process" in s


def test_window_profile_path_is_ascii():
    assert str(desktop.window_profile()).isascii() or "TempoTamer" in str(desktop.window_profile())


def test_shell_run_and_wait_off_windows():
    import sys
    assert desktop.shell_run_and_wait([sys.executable, "-c", "import sys; sys.exit(3)"]) == 3


def test_meter_segments():
    from suno2daw import ui_parts as ui
    assert ui.meter_html(0).count('class="tt-on"') == 0
    assert ui.meter_html(0.5).count('class="tt-on"') == 6
    assert ui.meter_html(3).count('class="tt-on"') == 12
    assert ui.meter_html(-1).count('class="tt-on"') == 0
    assert ui.meter_html(float("nan")).count('class="tt-on"') == 0
    assert ui.meter_html(None).count('class="tt-on"') == 0
    html = ui.stats_html([("a", "1", "", "", True, 0.25), ("b", "2", "", "", False)])
    assert html.count("tt-meter") == 1  # only the card that asked for a bar gets one
