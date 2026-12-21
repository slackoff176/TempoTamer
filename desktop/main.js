// TempoTamer desktop app: its own window (Electron's built-in Chromium), no browser needed.
// It starts the Python interface (python -m suno2daw.gui) in the background, shows it in this
// window, and stops it when the window is closed.
const { app, BrowserWindow, shell, Menu, dialog } = require('electron');
const { spawn, execFile } = require('child_process');
const path = require('path');
const fs = require('fs');
const http = require('http');
const net = require('net');

const RESTART_CODE = 3;          // the interface exits with this to switch language
let win = null, child = null, port = 0, quitting = false, logFile = null;

function log(...a) {
  const line = `[${new Date().toISOString()}] ${a.join(' ')}\n`;
  try { if (logFile) fs.appendFileSync(logFile, line, 'utf8'); } catch (e) { /* ignore */ }
}

// The TempoTamer folder. Setup.exe install: the "app" folder next to the exe, with its own Python.
// Otherwise the project folder (project_path.txt, or a folder above this app with suno2daw and .venv).
function bundledProject() {
  const d = path.join(path.dirname(app.getPath('exe')), 'app');
  return fs.existsSync(path.join(d, 'suno2daw')) && fs.existsSync(path.join(d, 'python', 'python.exe')) ? d : null;
}

function pythonFor(project) {
  const own = path.join(project, 'python', 'python.exe');
  return fs.existsSync(own) ? own : path.join(project, '.venv', 'Scripts', 'python.exe');
}

function findProject() {
  const b = bundledProject();
  if (b) return b;
  // installed outside the project (the normal case): project_path.txt next to the exe says where it is
  try {
    const f = path.join(path.dirname(app.getPath('exe')), 'project_path.txt');
    const p = fs.readFileSync(f, 'utf8').replace(/^\uFEFF/, '').trim();
    if (p && fs.existsSync(path.join(p, 'suno2daw'))) return p;
  } catch (e) { /* not installed that way */ }
  let d = path.dirname(app.getPath('exe'));
  for (let i = 0; i < 8; i++) {
    if (fs.existsSync(path.join(d, 'suno2daw')) && fs.existsSync(path.join(d, '.venv'))) return d;
    const up = path.dirname(d);
    if (up === d) break;
    d = up;
  }
  return null;
}

function freePort(start = 7860) {
  return new Promise((resolve) => {
    const tryPort = (p) => {
      const s = net.createServer();
      s.once('error', () => tryPort(p + 1));
      s.once('listening', () => s.close(() => resolve(p)));
      s.listen(p, '127.0.0.1');
    };
    tryPort(start);
  });
}

function startServer(project) {
  const py = pythonFor(project);
  const env = Object.assign({}, process.env, {
    TEMPOTAMER_CHILD: '1', TEMPOTAMER_PORT: String(port), TEMPOTAMER_NO_BROWSER: '1', PYTHONIOENCODING: 'utf-8',
    PYTHONNOUSERSITE: '1', GRADIO_ANALYTICS_ENABLED: 'False',
  });
  log('start server', py, 'port', port);
  child = spawn(py, ['-m', 'suno2daw.gui'], { cwd: project, env, windowsHide: true });
  child.stdout.on('data', (b) => log('[py]', b.toString().trim()));
  child.stderr.on('data', (b) => log('[py]', b.toString().trim()));
  child.on('exit', (code) => {
    log('server exit', code);
    child = null;
    if (quitting) return;
    if (code === RESTART_CODE) { startServer(project); waitAndLoad(); return; }   // language switch
    if (win) win.loadURL(page('TempoTamer 停止运行了。' + helpText()));
  });
}

function helpText() {
  if (bundledProject()) return '<br>请关掉窗口重新打开；还不行的话，把这个文件发给作者：<br>' + (logFile || '');
  return '<br>请双击「启动界面.bat」，黑色窗口里会显示原因。';
}

function page(text) {
  const html = `<html><body style="margin:0;height:100vh;display:flex;align-items:center;justify-content:center;
    background:#1A1918;color:#E8E6E3;font:16px 'Segoe UI','Microsoft YaHei',sans-serif">
    <div style="text-align:center;line-height:1.8">${text}</div></body></html>`;
  return 'data:text/html;charset=utf-8,' + encodeURIComponent(html);
}

function ready(cb, tries = 0) {
  http.get({ host: '127.0.0.1', port, path: '/', timeout: 2000 }, (res) => { res.resume(); cb(res.statusCode === 200); })
    .on('error', () => cb(false)).on('timeout', function () { this.destroy(); cb(false); });
}

function waitAndLoad() {
  const t0 = Date.now();
  const poll = () => ready((ok) => {
    if (!win) return;
    if (ok) { log('interface ready'); win.loadURL(`http://127.0.0.1:${port}/`); return; }
    if (Date.now() - t0 > 180000) { win.loadURL(page('TempoTamer 没能启动。' + helpText())); return; }
    setTimeout(poll, 400);
  });
  poll();
}

function stopServer() {
  quitting = true;
  if (child && child.pid) {
    log('stop server', child.pid);
    // end the whole Python process tree (the interface can start helper processes)
    try { execFile('taskkill', ['/PID', String(child.pid), '/T', '/F'], { windowsHide: true }); } catch (e) { child.kill(); }
  }
}

if (!app.requestSingleInstanceLock()) {
  app.quit();
} else {
  app.on('second-instance', () => { if (win) { if (win.isMinimized()) win.restore(); win.focus(); } });

  app.whenReady().then(async () => {
    Menu.setApplicationMenu(null);
    const project = findProject();
    if (project) {
      const logs = path.join(project, '_logs');
      try { fs.mkdirSync(logs, { recursive: true }); } catch (e) { /* ignore */ }
      logFile = path.join(logs, 'app.log');
    }
    log('==== TempoTamer app start', app.getVersion(), 'exe', app.getPath('exe'), 'project', project);
    const icon = project ? path.join(project, 'suno2daw', 'data', 'icon.ico') : undefined;
    win = new BrowserWindow({
      width: 1440, height: 920, minWidth: 1280, minHeight: 780, title: 'TempoTamer',
      backgroundColor: '#1A1918', icon, autoHideMenuBar: true, show: true,
      webPreferences: { contextIsolation: true, sandbox: true },
    });
    win.webContents.setWindowOpenHandler(({ url }) => { shell.openExternal(url); return { action: 'deny' }; });
    win.on('page-title-updated', (e) => { e.preventDefault(); win.setTitle('TempoTamer'); });
    win.on('closed', () => { win = null; });
    if (!project) {
      win.loadURL(page('没找到 TempoTamer 文件夹。<br>请把 TempoTamer 桌面版放在 TempoTamer 项目文件夹里面。'));
      return;
    }
    win.loadURL(page('TempoTamer 正在启动…<br><span style="opacity:.6">第一次打开要多等一会儿</span>'));
    port = await freePort();
    startServer(project);
    waitAndLoad();
  });

  app.on('window-all-closed', () => { stopServer(); app.quit(); });
  app.on('before-quit', stopServer);
}
