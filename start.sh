#!/usr/bin/env bash
# macOS / Linux: double-click (macOS: rename to .command) or run ./start.sh
cd "$(dirname "$0")"
if [ ! -x .venv/bin/python ]; then
  echo "第一次运行，正在安装需要的组件……"
  python3 -m venv .venv || exit 1
  .venv/bin/pip install -q --upgrade pip
  .venv/bin/pip install ".[gui]" || .venv/bin/pip install ".[gui]" -i https://pypi.tuna.tsinghua.edu.cn/simple || exit 1
fi
if ! .venv/bin/python -c "import gradio, librosa, python_stretch, onnxruntime, soxr, pyloudnorm" 2>/dev/null; then
  echo "正在补装新版本需要的组件（只需要一次）……"
  .venv/bin/pip install ".[gui]" || .venv/bin/pip install ".[gui]" -i https://pypi.tuna.tsinghua.edu.cn/simple || exit 1
fi
.venv/bin/python -m suno2daw.fetch_model
exec .venv/bin/python -m suno2daw.gui
