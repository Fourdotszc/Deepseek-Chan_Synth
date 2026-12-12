# dsh-jingjing

让 DSH（DeepSeek Harness）里的 agent 发出「哦鲸鲸」的叫声。声音由[鲸鲸合成器](../README.zh-CN.md)的两个模型在本机合成（表演模型编一声，DDSP 发声器唱出来），不联网，一声大约几十毫秒。

## 工具：`jingjing_call`

| 参数 | 说明 |
|---|---|
| `mood`（必填） | 情绪：开心、撒娇、享受、委屈、惊讶、生气、疑问、困、叫人 |
| `mood2` | 再混一点别的情绪 |
| `strength` | 情绪多强，1~3，默认 2 |
| `oh` | 带不带开头的「哦」，默认带 |
| `edits` | 改法：拖长、缩短、重读、轻读、上扬、下降、加个鲸；后面可以跟改哪个音（头、尾、全部、第几个），例如 `["上扬"]`、`["拖长 尾", "加个鲸"]` |
| `pitch` / `speed` / `vibrato` | 整体音高（半音，-12~12）、速度（0.5~2）、颤音（0~1.2） |
| `silent` | 只存文件，不在电脑上播出来 |

每次调用都现编一声（不会重样），存成 wav，并在这台电脑上播出来；连着叫不限次数，上一声没播完会等它播完再出下一声（macOS 用 `afplay`，Windows 用 PowerShell，Linux 用 `paplay` / `aplay`）。模型听不到声音，所以结果里用文字说这一声听起来什么样，例如：

> 叫了一声（疑问）：「哦鲸鲸」，0.8 秒（不长不短），音高 335~665 Hz，整体越叫越高，尾音往上扬。

## 安装

```bash
cd dsh-plugin
npm install            # 装 onnxruntime-web
npm test               # 每种情绪编一声，看能不能跑
```

然后用 link 方式装进 DSH 的 profile（跟装别的本地插件一样），重启 DSH。发布成包之前先跑 `npm run vendor`，把引擎和模型拷进 `vendor/`（`npm pack` 时会自动跑）。

## 配置

| 项 | 默认 | 说明 |
|---|---|---|
| `enabled` | `true` | 总开关 |
| `play` | `true` | 叫的时候在这台电脑上播出来 |
| `outDir` | `~/.dsh/jingjing` | wav 存在哪 |
| `keepDays` | `3` | 存下来的 wav 留几天 |

## 在自己的插件里用

合成本身在 `lib/voice.js`，不依赖 DSH：

```js
import {loadVoice} from "dsh-jingjing/voice";
const voice = await loadVoice();
const {score, errors} = await voice.compose({mood: "撒娇", edits: ["上扬"]});
const wav = await voice.wav(score);          // wav 文件的字节
const {text} = voice.describe(score);        // 用文字说它听起来什么样
```

`score` 是一份几百字节的「谱子」，可以发到别的机器上，用同一个发声器唱出一模一样的一声（见仓库 README 的「在别的程序里用」）。

## 授权

代码 MIT。模型权重和它合成的声音沿用原形象的授权，**仅限非商业用途**，详见仓库 README 的「版权与致谢」。
