# Deepseek-Chan Synth · 鲸鲸合成器

**English** | [简体中文](README.zh-CN.md)

A small skeuomorphic synth that makes exactly one sound: the “oh-jing-jing” (哦鲸鲸) call. Turn the mood knob and press **Generate** (生成). A **performance model** decides how this call should go, and a **DDSP vocoder** sings it. If you don't like the result, drag the curves on the screen or turn the knobs to change it. Everything runs locally: no Python and no network needed.

> Code is MIT. The bundled model weights and the sounds they produce are **non-commercial only**: they were trained on clips from AI-generated videos of an open, non-commercial community character. See [License & credits](#license--credits).

![Deepseek-Chan Synth](docs/screenshot.png)

The panel labels are in Chinese. The names in parentheses below are the labels you'll see on the panel.

## Features

- **Generate** (生成): pick a mood (情绪: happy, coaxing, content, hurt, surprised, angry, questioning, sleepy, calling out…), a sub-mood (子情绪), an intensity (强度) and a randomness amount (随机度), then build a call with one press.
- **哦鲸鲸 / 鲸鲸**: the slide switch in the top-left chooses whether the call starts with “oh”.
- **Edit on the screen**:
  - Drag the pitch and loudness control points. Hold Shift to drag a whole note.
  - Draw a curve directly on an empty area.
  - Drag the right edge of a coloured block to change that note's length.
  - Click a block to select that note.
- **One-press edits**:
  - Longer (拖长), shorter (缩短), stress (重读), soften (轻读), rise (上扬), fall (下降).
  - Add a “jing” (加个鲸), add or remove the “oh” (加/去哦).
  - Random tweak (随机微调): a small variation on the current call.
  - Undo (撤销), redo (重做), reset all (全部还原).
- **Global controls**:
  - Sliders for pitch, speed and volume.
  - Knobs for vibrato, breathiness and reverb.
  - New breath (换气声): re-rolls the noise seed.
- **Playback**: play (播放), loop (循环), auto-play after each edit (自动播), WAV export (导出), and a waveform and playhead on the top strip display.

## Download

The Windows installer is on the [Releases](../../releases) page. It is about 9 MB and has the models built in.

## How it works

```
mood / intensity / text + random noise
        │  performance model (conditional VAE, ~54k params)
        ▼
per note (oh / j / in): duration + 4 pitch points + 3 loudness points   ← the points you drag on screen
        │  PCHIP interpolation into per-frame curves
        ▼
per frame (phoneme, position within phoneme, pitch, loudness)
        │  DDSP vocoder (~810k params): the network predicts 80 harmonic amplitudes and a noise filter per frame
        ▼  harmonic oscillators + filtered noise + short reverb
24 kHz waveform
```

- **Models**: the neural-network parts of both models are exported to ONNX and run in the app with [onnxruntime-web](https://onnxruntime.ai/) (wasm).
- **DSP**: the DDSP signal processing (oscillators, STFT noise filtering, reverb) is rewritten in JavaScript; see `app/src/engine/`.
- **Accuracy and speed**: the JS output is checked sample by sample against the original PyTorch, at about 68 dB SNR (`npm run verify`). A call of about 1 second takes about 40 ms to synthesize.
- **Panel graphics**: the knobs, buttons, switch and sliders are pre-rendered in Blender (64 frames for a knob, 12 for the switch). At run time the app only swaps images, so there is no 3D work.

## Run from source

You need [Node.js](https://nodejs.org/) 20+ and [Rust](https://rustup.rs/), plus the [system dependencies for Tauri 2](https://v2.tauri.app/start/prerequisites/).

```bash
cd app
npm install
npm run tauri dev        # development mode (desktop window)
npm run tauri build      # build the installer → app/src-tauri/target/release/bundle/
npm run dev              # UI only, in a browser: http://localhost:5190
```

The trained models are already in the repo (`app/public/models/`), so it runs right away.

## Train on your own voice

Training data and intermediate files go in `voice_data/` at the repo root. Git ignores this folder.

```bash
pip install -r python/requirements.txt          # ffmpeg must also be on PATH

# 1. Label: put recordings in voice_data/raw/, open http://127.0.0.1:5182, cut out single calls and tag their mood
python python/labeler/server.py                 # → voice_data/dataset/

# 2. Extract features: per-frame pitch and loudness, with automatic o / j / in alignment
python python/train/features.py                 # → voice_data/model/perf/feats.pt

# 3. Train the vocoder (faster with a GPU)
python python/train/train_ddsp.py               # → voice_data/model/perf/renderer_12000.pt

# 4. Train the performance model and generate a listening page
python python/train/perform.py                  # → perform.pt, voice_data/model/samples/perform.html

# 5. Export for the desktop app and check it
python python/export_onnx.py --testcase         # → app/public/models/
cd app && npm run verify
```

The labeler's “remove background music” option needs [audio-separator](https://github.com/nomadkaraoke/python-audio-separator) (`pip install "audio-separator[gpu]"`). You can install it in its own environment at `python/labeler/.venv`.

## Change the panel's look

- **Layout**: the position, size and text of every part is in `app/src/layout.json`. The Blender script and the frontend both read this one file.
- **Re-render the graphics**: this needs [Blender](https://www.blender.org/) 4.x or 5.x.

  ```bash
  blender -b -P blender/render_panel.py           # panel background + knob / buttons / pills / slider caps / switch → blender/_frames/
  python blender/pack_skin.py                     # pack → app/public/skin/
  python blender/make_logo.py                     # mascot line art on the frame (blender/art/mascot_lineart.webp)
  ```

  Colours, materials and button profiles are constants at the top of `render_panel.py`.

- **Fonts**:
  - Chinese text uses [Smiley Sans (得意黑)](https://github.com/atelier-anchor/smiley-sans).
  - Numbers on the panel use [Orbitron](https://fonts.google.com/specimen/Orbitron).
  - The screens use [Share Tech Mono](https://fonts.google.com/specimen/Share+Tech+Mono).

  The app only ships the characters the UI uses (about 85 KB); the original files are in `fonts-src/`. After changing UI text, rebuild the subset:

  ```bash
  pip install fonttools brotli
  python python/subset_fonts.py                   # fonts-src/ → app/public/fonts/
  ```

## Layout of the repo

```
app/            desktop app (Tauri 2 + Vite + plain JS)
  src/engine/   synth engine: curve interpolation, DDSP signal processing, ONNX inference
  src/          panel (panel.js), screens and interaction (main.js)
  public/       models (models/) and panel graphics (skin/)
  test/         verify.mjs: checks JS against PyTorch
python/         labeling tool, training scripts, ONNX export
blender/        modelling and rendering scripts for the panel graphics
fonts-src/      original UI font files (OFL)
```

## License & credits

- **Code**: [MIT](LICENSE).
- **Training data**:
  - The call clips used for training were cut from Bilibili videos by several uploaders. The videos star “大肥鱼” (“Big Fat Fish”), a whale AI-girl character.
  - The videos are themselves AI-generated works. “大肥鱼” is an open community character, and **commercial use is not allowed**.
  - The training recordings are not in this repo and will not be published.
  - Thanks to these uploaders, whose works the clips came from (in no particular order):

    没有昵称的我1111、林兮焰、浩荡之海L、啊kdjd、黄昏晓雾\_立夏音悦、达瓦里希和兔子、BProtocol、一只粉色大白菲、小杂鱼本鱼、四酒乌撒撒、凡夫俗子张三、鲸小咪mi、Yukyra、玛骑狗、小陈的脚凑凑的、幻想的西西弗斯、晕碳水-\_-大肥鱼、一点点iv、鱼女仆小满
- **Model weights and the sounds they make**: this covers `app/public/models/` and any audio synthesized with them.
  - They were trained on the material above and follow the original character's terms: **non-commercial use only**, such as fan works, study and research.
  - All rights to the character and the voice belong to the original creators. If you have concerns, please open an issue; it will be handled or the material removed as soon as possible.
- **Mascot line art on the frame**: an AI-generated image of “大肥鱼” that circulates in the fan community. It is also non-commercial only.
- **Fonts**: Smiley Sans / 得意黑 (atelierAnchor), Orbitron (The League of Moveable Type) and Share Tech Mono (Carrois Type Design), all under the SIL Open Font License 1.1; see `fonts-src/OFL.txt`.
- **Built with**: [Tauri](https://tauri.app/), [Vite](https://vitejs.dev/) and [onnxruntime-web](https://onnxruntime.ai/). The DDSP approach comes from Engel et al., *DDSP: Differentiable Digital Signal Processing* (ICLR 2020).
