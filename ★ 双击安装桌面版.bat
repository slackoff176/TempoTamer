@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo 正在安装 TempoTamer 桌面版……
if not exist _logs mkdir _logs
powershell -NoProfile -ExecutionPolicy Bypass -File desktop\install_desktop.ps1 > _logs\install.txt 2>&1
type _logs\install.txt
echo.
echo 完成。以后双击桌面上的 TempoTamer 图标就能打开。
timeout /t 8 >nul
