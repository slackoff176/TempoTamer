# Third-party notices

TempoTamer's own code is released under the MIT License (see `LICENSE`).

## Model files distributed with TempoTamer releases

These files are downloaded on first run (or placed in `suno2daw/models/` by hand). They are not part of the source code.

### beat_this_final0.onnx — Beat This!

Converted to ONNX from the "final0" checkpoint of Beat This! (code and weights under the MIT License).
F. Foscarin, J. Schlüter, G. Widmer, "Beat This! Accurate Beat Tracking Without DBN Postprocessing", ISMIR 2024.
https://github.com/CPJKU/beat_this

```
MIT License

Copyright (c) 2024 Institute of Computational Perception, JKU Linz, Austria

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

### clap_music_audio_int8.onnx and suno2daw/data/timbre_text.b64 — LAION-CLAP

The audio encoder of the LAION-CLAP music checkpoint `music_audioset_epoch_15_esc_90.14.pt`, exported to ONNX and
quantized to int8; `timbre_text.b64` holds text embeddings of TempoTamer's timbre descriptions computed with the same
checkpoint. The checkpoint is released under CC0-1.0 (public domain dedication).
Y. Wu, K. Chen, T. Zhang, Y. Hui, T. Berg-Kirkpatrick, S. Dubnov, "Large-scale Contrastive Language-Audio Pretraining
with Feature Fusion and Keyword-to-Caption Augmentation", ICASSP 2023. https://github.com/LAION-AI/CLAP

## Python packages (installed by pip, not bundled)

| Package | Used for | License |
|---|---|---|
| python-stretch (Signalsmith Stretch) | time stretching | MIT |
| onnxruntime | running the ONNX models | MIT |
| librosa | onset / chroma analysis, fallback beat tracking | ISC |
| soxr | resampling | LGPL-2.1-or-later (dynamically linked, unmodified) |
| pyloudnorm | loudness measurement (ITU-R BS.1770) | MIT |
| gradio | graphical interface | Apache-2.0 |
| pywebview (+ pythonnet, bottle, proxy_tools on Windows) | desktop window (optional, `[app]`) | BSD-3-Clause (pythonnet, bottle, proxy_tools: MIT) |
| Electron (bundles Chromium, Node.js) | desktop app window (`_desktop`) | MIT (Chromium: BSD-3-Clause and others, listed in `_desktop/TempoTamer-win32-x64/LICENSES.chromium.html`) |
| mido | MIDI files | MIT |
| numpy, scipy, soundfile | numerics, audio files | BSD-style |
