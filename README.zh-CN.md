# 鲸鲸合成器 · Deepseek-Chan Synth

[English](README.md) | **简体中文**

一台专门合成“哦鲸鲸”叫声的拟物小合成器。拧情绪旋钮、点“生成”，**表演模型**决定这一声怎么叫，**DDSP 发声器**把它唱出来；不满意就直接在屏幕上拖曲线、拧旋钮改。全部在本地运行，不需要 Python、不联网。

![鲸鲸合成器](docs/screenshot.png)

## 能做什么

- **生成**：选情绪（开心、撒娇、享受、委屈、惊讶、生气、疑问、困、叫人……）、子情绪、强度、随机度，一键编出一声。
- **哦鲸鲸 / 鲸鲸**：左上角的开关切换带不带“哦”。
- **在屏幕上改**：拖音高 / 响度控制点、按住 Shift 拖整个音、空白处直接画曲线、拖色块右边缘改时长、点色块选中一个音。
- **一键操作**：拖长、缩短、重读、轻读、上扬、下降、加个鲸、加 / 去哦；随机微调（在当前这声的基础上变一点）；撤销、重做、全部还原。
- **整体参数**：音高、速度、音量（滑块），颤音、气声、混响（旋钮），换一种气声（噪声换一组随机数）。
- **播放**：循环、改完自动播；顶部长条屏显示波形和播放进度；导出 wav。

## 下载

到 [Releases](../../releases) 下载，模型已内置，离线可用。

- **Windows 10 / 11**：`…_x64-setup.exe`。安装包没有代码签名，如果提示“未知发布者”，点“更多信息 → 仍要运行”。
- **macOS 11 及以上**（Apple Silicon 和 Intel 都能用）：`…_universal.dmg`，把程序拖进“应用程序”。程序没有经过苹果公证，第一次打开会被拦下：到“系统设置 → 隐私与安全性”，拉到下面点“仍要打开”。也可以在终端里运行一次：

  ```bash
  xattr -dr com.apple.quarantine "/Applications/Deepseek-Chan Synth.app"
  ```

## 原理

```
情绪 / 强度 / 文本 + 随机数
        │  表演模型（条件 VAE，约 5.4 万参数）
        ▼
每个音（哦 / j / in）的时长 + 4 个音高点 + 3 个响度点   ← 屏幕上能拖的就是这些点
        │  PCHIP 插值成逐帧曲线
        ▼
逐帧（音素, 音素内位置, 音高, 响度）
        │  DDSP 发声器（约 81 万参数）：神经网络算每帧 80 个谐波的强弱和噪声滤波形状
        ▼  谐波振荡器 + 滤波噪声 + 短混响
24 kHz 波形
```

- 两个模型的神经网络部分导出成 ONNX，在程序里用 [onnxruntime-web](https://onnxruntime.ai/)（wasm）运行；DDSP 的信号处理部分（振荡器、STFT 噪声滤波、混响）用 JS 重写，见 `app/src/engine/`。
- JS 版和 PyTorch 原版逐采样核对，信噪比约 68 dB（`npm run verify`）。1 秒左右的声音合成约 40 ms。
- 面板上的旋钮、按键、开关、滑块都是用 Blender 预先渲染好的贴图（旋钮 64 帧、开关 12 帧），运行时只是换图片，没有 3D 计算。

## 从源码运行

需要 [Node.js](https://nodejs.org/) 20+ 和 [Rust](https://rustup.rs/)（Tauri 2 的[系统依赖](https://v2.tauri.app/start/prerequisites/)）。

```bash
cd app
npm install
npm run tauri dev        # 开发模式（窗口程序）
npm run tauri build      # 打包安装程序 → app/src-tauri/target/release/bundle/
npm run dev              # 只在浏览器里跑界面：http://localhost:5190
```

仓库里已经带了训练好的模型（`app/public/models/`），直接就能运行。

## 在别的程序里用

一声叫声可以写成一份很小的「谱子」（`app/src/engine/score.js`）：每个音的时长、4 个音高点、3 个响度点，加上整体的音高、速度、颤音、气声、混响、音量和噪声的随机种子，一共几百字节。同一份谱子在哪台机器上唱出来都一样，所以可以只把谱子发出去，让对面用自己那份发声器合成。

- **Node**：`dsh-plugin/lib/voice.js` 不依赖别的东西，`compose()` 编一声，`wav()` 得到 wav 文件的字节，`describe()` 用文字说这一声听起来什么样（给听不到声音的语言模型看）。

  ```js
  import {loadVoice} from "./dsh-plugin/lib/voice.js";
  const voice = await loadVoice();
  const {score} = await voice.compose({mood: "撒娇", edits: ["上扬"]});
  await writeFile("call.wav", await voice.wav(score));
  ```

- **网页**：只播放别处编好的谱子时，用 `Engine.load(ort, base, null, {perform: false})` 只加载发声器（3 MB），再 `engine.sing(score)`；网络上收到的谱子先过一遍 `cleanScore()`。
- **DSH（DeepSeek Harness）插件**（[说明](dsh-plugin/README.md)）：`dsh-plugin/` 给 DSH 里的 agent 一个 `jingjing_call` 工具，选情绪就能叫一声。

```bash
cd app && node test/sing.mjs 撒娇 out.wav      # 在 Node 里编一声存成 wav，并核对谱子发出去再唱是否一样
cd dsh-plugin && npm install && npm test       # 每种情绪编一声
```

## 用自己的声音训练

训练数据和中间文件都放在仓库根目录的 `voice_data/`（不进 git）。

```bash
pip install -r python/requirements.txt          # 另外需要 ffmpeg 在 PATH 里

# 1. 标注：把录音放进 voice_data/raw/，打开 http://127.0.0.1:5182 切出一声声、标情绪
python python/labeler/server.py                 # → voice_data/dataset/

# 2. 提取特征：逐帧音高 / 响度，并自动对齐 o / j / in
python python/train/features.py                 # → voice_data/model/perf/feats.pt

# 3. 训练发声器（有 GPU 更快）
python python/train/train_ddsp.py               # → voice_data/model/perf/renderer_12000.pt

# 4. 训练表演模型，并生成一页试听
python python/train/perform.py                  # → perform.pt、voice_data/model/samples/perform.html

# 5. 导出给桌面程序用，再核对一遍
python python/export_onnx.py --testcase         # → app/public/models/
cd app && npm run verify
```

标注工具里的“去掉背景音乐”需要另装 [audio-separator](https://github.com/nomadkaraoke/python-audio-separator)（`pip install "audio-separator[gpu]"`），可以装在 `python/labeler/.venv` 里单独一个环境。

## 改面板外观

- 布局（每个零件的位置、大小、文字）在 `app/src/layout.json`，Blender 脚本和前端共用这一份。
- 重新渲染贴图（需要 [Blender](https://www.blender.org/) 4.x / 5.x）：

```bash
blender -b -P blender/render_panel.py           # 面板底图 + 旋钮 / 按键 / 长键 / 滑块帽 / 开关 → blender/_frames/
python blender/pack_skin.py                     # 打包 → app/public/skin/
python blender/make_logo.py                     # 外框上印的角色线稿（blender/art/mascot_lineart.webp）
```

颜色、材质、按键剖面都在 `render_panel.py` 开头的常量里。

- 字体：中文用[得意黑](https://github.com/atelier-anchor/smiley-sans)，面板上的数字用 [Orbitron](https://fonts.google.com/specimen/Orbitron)，屏幕用 [Share Tech Mono](https://fonts.google.com/specimen/Share+Tech+Mono)。程序里只放了界面用到的字（约 85 KB），原始文件在 `fonts-src/`。改了界面文字以后重新生成子集：

```bash
pip install fonttools brotli
python python/subset_fonts.py                   # fonts-src/ → app/public/fonts/
```

## 目录

```
app/            桌面程序（Tauri 2 + Vite + 原生 JS）
  src/engine/   合成引擎：曲线插值、DDSP 信号处理、ONNX 推理
  src/          面板（panel.js）、屏幕和交互（main.js）
  public/       模型（models/）和面板贴图（skin/）
  test/         verify.mjs：JS 与 PyTorch 的核对；sing.mjs：在 Node 里编一声
dsh-plugin/     Node 接口（lib/voice.js）和 DSH 插件（lib/index.js）
python/         标注工具、训练脚本、ONNX 导出
blender/        面板贴图的建模渲染脚本
fonts-src/      界面字体的原始文件（OFL）
```

## 版权与致谢

- **代码**：[MIT](LICENSE)。
- **训练数据来源**：训练用的叫声片段，截取自 B 站多位 UP 主以“大肥鱼”（鲸鱼 AI 娘）为主角发布的视频。这些视频本身是 AI 生成的作品；“大肥鱼”这一 AI 娘形象是社区开源形象，**禁止商用**。训练用的录音本身不在仓库里，也不会发布。素材来自以下 UP 主的作品（排名不分先后），在此致谢：

  没有昵称的我1111、林兮焰、浩荡之海L、啊kdjd、黄昏晓雾\_立夏音悦、达瓦里希和兔子、BProtocol、一只粉色大白菲、小杂鱼本鱼、四酒乌撒撒、凡夫俗子张三、鲸小咪mi、Yukyra、玛骑狗、小陈的脚凑凑的、幻想的西西弗斯、晕碳水-\_-大肥鱼、一点点iv、鱼女仆小满
- **模型权重和它生成的声音**（`app/public/models/` 及用它合成的任何音频）：由上述素材训练得到，沿用原形象的授权，**仅限非商业用途**（二次创作、学习研究）。形象和声音的相关权利归原作者所有；如有异议请提 issue，会尽快处理或删除。
- **外框上的角色线稿**：二创社区里流传的“大肥鱼”AI 生成图，同样仅限非商业使用。
- **字体**：得意黑（atelierAnchor）、Orbitron（The League of Moveable Type）、Share Tech Mono（Carrois Type Design），均为 SIL Open Font License 1.1，见 `fonts-src/OFL.txt`。
- 依赖：[Tauri](https://tauri.app/)、[Vite](https://vitejs.dev/)、[onnxruntime-web](https://onnxruntime.ai/)；DDSP 思路来自 Engel et al., *DDSP: Differentiable Digital Signal Processing* (ICLR 2020)。
