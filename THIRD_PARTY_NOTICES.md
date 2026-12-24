# Third-party notices

TempoTamer's own code is under the license in `LICENSE`: free for noncommercial use and for individuals who work on their
own music; other commercial use needs the author's permission. (v1.2.2 and earlier were released under the MIT License.)
TempoTamer claims no rights in the songs you process with it.

The parts below were made by others and keep their own licenses, which all allow commercial use.

## Model files

The Windows installer contains both files. If you run TempoTamer from source, they are downloaded on the first start
(or you put them in `suno2daw/models/` by hand); they are not part of the source code.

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

### clap_music_audio_int8.onnx, timbre_text.b64 and genre_text.b64 — LAION-CLAP

The audio encoder of the LAION-CLAP music checkpoint `music_audioset_epoch_15_esc_90.14.pt`, exported to ONNX and
quantized to int8. The two `.b64` files in `suno2daw/data/` hold text embeddings of TempoTamer's own timbre and genre
descriptions, computed with the same checkpoint. The checkpoint is released under CC0-1.0 (public domain dedication).
Y. Wu, K. Chen, T. Zhang, Y. Hui, T. Berg-Kirkpatrick, S. Dubnov, "Large-scale Contrastive Language-Audio Pretraining
with Feature Fusion and Keyword-to-Caption Augmentation", ICASSP 2023. https://github.com/LAION-AI/CLAP

### What the models were trained on

The licenses above cover the model files. They say nothing about the recordings the models learned from. This is what the
authors have published about those:

| Model | Trained on | Limits on those recordings |
|---|---|---|
| Beat This! `final0` | 15 research datasets, [listed by the authors](https://github.com/CPJKU/beat_this_annotations): ASAP, Ballroom, Beatles, Candombe, Filosax, Groove MIDI, GuitarSet, Hainsworth, Harmonix, HJDB, JAAH, RWC, SIMAC, SMC, TapCorrect | [The authors point out](https://github.com/CPJKU/beat_this#license) that some of the recordings are copyrighted and some are under limited Creative Commons licenses, and leave it to each user to judge whether that matters. Non-commercial ones include [ASAP](https://github.com/fosfrancesco/asap-dataset) (CC BY-NC-SA 4.0) and [RWC](https://zenodo.org/records/17177919) (CC BY-NC 4.0) |
| LAION-CLAP `music_audioset_epoch_15_esc_90.14` | [According to the authors](https://github.com/LAION-AI/CLAP#pretrained-models): music (they don't say which recordings), AudioSet, and [LAION-Audio-630K](https://github.com/LAION-AI/audio-dataset/tree/main/laion-audio-630k) (Freesound, BBC Sound Effects, Epidemic Sound, Audiostock and four more sound libraries) | The authors did not release the full training set, for copyright reasons. LAION-Audio-630K is offered for research only, and some of its Freesound clips are under non-commercial licenses |

TempoTamer contains none of these recordings, and neither model produces sound: one gives the times of the beats, the
other scores how well a sound matches a description.

**If your company needs a guarantee that all training data was cleared for commercial use, TempoTamer can't give it.**
You can run TempoTamer without the models instead. They are in `app\suno2daw\models\` in the install folder:

- **Without the timbre model:** delete `clap_music_audio_int8.onnx`. You lose the timbre names, and the automatic mastering
  style is always "Balanced". Everything else works as before.
- **Without the beat model:** delete `beat_this_final0.onnx`. Beats are then found by librosa, which uses no trained model.
  Expect worse results: the BPM often comes out twice as fast, bar lines are not found, and more passages can't be locked.
  You can enter the right BPM by hand.

If you run TempoTamer from source, also delete the file's entry in `suno2daw/models/model_url.txt`, or it is downloaded again.

## Inside the Windows installer

`TempoTamer-Setup.exe` brings everything TempoTamer needs, so it contains these parts too. Their license texts are in the
install folder (by default `%LOCALAPPDATA%\Programs\TempoTamer`):

| Part | License | License text |
|---|---|---|
| Electron with Chromium, Node.js and FFmpeg (the desktop window) | MIT (Chromium: BSD-3-Clause and others; FFmpeg: LGPL-2.1-or-later) | `LICENSE`, `LICENSES.chromium.html` |
| Python 3.11 from [python-build-standalone](https://github.com/astral-sh/python-build-standalone) | PSF-2.0 (with OpenSSL: Apache-2.0, libffi: MIT, SQLite: public domain, and others) | `app\python\LICENSE.txt` |
| Python packages (listed below) | see below | `app\python\Lib\site-packages\`, in each package's `.dist-info` folder or in the package itself |
| Microsoft Visual C++ runtime | Microsoft's terms for redistributable files | |

NSIS (zlib license), which builds the installer, adds no license terms of its own.

### Python packages

If you run TempoTamer from source, pip installs these from PyPI on your computer. The ones TempoTamer uses directly:

| Package | Used for | License |
|---|---|---|
| python-stretch (Signalsmith Stretch) | time stretching | MIT |
| onnxruntime | running the ONNX models | MIT |
| librosa | onset / chroma analysis, fallback beat tracking | ISC |
| soxr | resampling | LGPL-2.1-or-later |
| pyloudnorm | loudness measurement (ITU-R BS.1770) | MIT |
| gradio | graphical interface | Apache-2.0 |
| mido | MIDI files | MIT |
| numpy, scipy | numerics | BSD-3-Clause |
| soundfile | audio files | BSD-3-Clause; contains libsndfile (LGPL-2.1-or-later) |
| pywebview (+ pythonnet, bottle, proxy_tools on Windows) | earlier desktop window (optional `[app]` extra, not in the installer) | BSD-3-Clause (pythonnet, bottle, proxy_tools: MIT) |

The ones these packages need:

- **MIT** (cffi: MIT-0, pillow: MIT-CMU): annotated-doc, annotated-types, anyio, audioread, brotli, cffi, charset-normalizer,
  fastapi, filelock, groovy, h11, hf-gradio, markdown-it-py, mdurl, narwhals, pillow, pip, platformdirs, pydantic,
  pydantic_core, pydub, pytz, PyYAML, rich, safehttpx, setuptools, tomlkit, truststore, typer, typing-inspection, urllib3
- **BSD**: click, cloudpickle, colorama, decorator, fsspec, httpcore, httpcore2, httpx, httpx2, idna, Jinja2, joblib,
  lazy-loader, llvmlite (contains LLVM: Apache-2.0 with the LLVM exception), MarkupSafe, numba, packaging, pandas, pooch,
  protobuf, pycparser, Pygments, python-dateutil, scikit-learn, semantic-version, starlette, threadpoolctl, uvicorn
- **Apache-2.0**: flatbuffers, gradio_client, hf-xet, huggingface_hub, msgpack, opentelemetry-api, python-multipart,
  requests, tzdata
- **ISC**: shellingham. **PSF-2.0**: typing_extensions
- **MPL-2.0**, used unmodified: certifi, orjson (parts of it Apache-2.0 or MIT), tqdm (parts of it MIT)

numpy and scipy contain OpenBLAS (BSD-3-Clause) and the GCC runtime library (GPL-3.0-or-later with the GCC Runtime Library
Exception, which allows it in programs under any license).

### LGPL parts

These are used unmodified. Each sits in a file of its own, which you can replace with your own build:

| Part | License | File | Source code |
|---|---|---|---|
| soxr | LGPL-2.1-or-later | `soxr\soxr_ext.cp311-win_amd64.pyd` | https://github.com/dofuuz/python-soxr |
| libsndfile 1.2.2, with LAME and mpg123 | LGPL-2.1-or-later (LAME: LGPL-2.0-or-later, mpg123: LGPL-2.1) | `_soundfile_data\libsndfile_x64.dll` | https://github.com/libsndfile/libsndfile, https://sourceforge.net/p/lame/svn/HEAD/tree/, https://www.mpg123.de/trunk/ |
| FFmpeg in Electron | LGPL-2.1-or-later | `ffmpeg.dll` | https://git.ffmpeg.org/ffmpeg.git |

### Left over in v1.2.1 and v1.2.2

The installers of these two versions also contain pylibrb 0.1.2 (Python bindings for the Rubber Band Library, GPL-2.0,
source: https://github.com/pawel-glomski/pylibrb). It was left over from an early test version; no released version of
TempoTamer uses it, and later installers don't contain it.
