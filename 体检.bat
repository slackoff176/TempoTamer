@echo off
chcp 65001 >nul
title TempoTamer check
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo Please run the launcher once first / 请先双击「启动界面.bat」安装一次。
    pause
    exit /b 1
)
".venv\Scripts\python.exe" -c "import pytest, ruff" >nul 2>&1
if errorlevel 1 (
    ".venv\Scripts\python.exe" -m pip install pytest ruff >nul 2>&1 || ".venv\Scripts\python.exe" -m pip install pytest ruff -i https://pypi.tuna.tsinghua.edu.cn/simple
)
".venv\Scripts\python.exe" tools\selfcheck.py
pause
