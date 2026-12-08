@echo off
chcp 65001 >nul
title TempoTamer
cd /d "%~dp0"

python --version >nul 2>&1
if errorlevel 1 (
    echo 没有找到 Python。请先安装 Python 3.9 或更新版本，安装时勾选 "Add python.exe to PATH"：
    echo https://www.python.org/downloads/
    pause
    exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
    echo 第一次运行，正在安装需要的组件，大约需要几分钟……
    python -m venv .venv
    ".venv\Scripts\python.exe" -m pip install --upgrade pip >nul 2>&1
    ".venv\Scripts\python.exe" -m pip install ".[gui]"
    if errorlevel 1 (
        echo 默认源安装失败，改用清华镜像重试……
        ".venv\Scripts\python.exe" -m pip install ".[gui]" -i https://pypi.tuna.tsinghua.edu.cn/simple
        if errorlevel 1 (
            echo 安装失败，请检查网络后重新运行。
            rmdir /s /q .venv
            pause
            exit /b 1
        )
    )
)

".venv\Scripts\python.exe" -c "import gradio, librosa, python_stretch, onnxruntime, soxr, pyloudnorm" >nul 2>&1
if errorlevel 1 (
    echo 检测到新版本需要的组件，正在补装（只需要一次）……
    ".venv\Scripts\python.exe" -m pip install ".[gui]"
    if errorlevel 1 (
        echo 默认源安装失败，改用清华镜像重试……
        ".venv\Scripts\python.exe" -m pip install ".[gui]" -i https://pypi.tuna.tsinghua.edu.cn/simple
    )
)

".venv\Scripts\python.exe" -m suno2daw.fetch_model

echo 正在启动，浏览器会自动打开。用完关掉这个窗口即可。
".venv\Scripts\python.exe" -m suno2daw.gui
pause
