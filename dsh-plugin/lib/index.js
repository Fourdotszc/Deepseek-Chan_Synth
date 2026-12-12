// dsh-jingjing —— 让 DSH 里的 agent 发出「哦鲸鲸」的叫声（独立插件，不依赖别的插件）
//
// 工具 `jingjing_call`：选情绪（加上可选的改法、音高、速度、颤音）→ 表演模型现编一声 → DDSP 发声器唱出来，
// 存成 wav，可以在这台电脑上直接播出来。全部在本机算，不联网；一声大约几十毫秒。
// 模型听不到声音，所以结果里用文字说这一声听起来什么样（多长、音高、尾音往哪走）。
//
// 合成本身在 lib/voice.js（不依赖 DSH），别的插件想自己用（比如把谱子发到别处去唱）直接 import 它：
//   import {loadVoice} from "dsh-jingjing/voice"
import {execFile} from "node:child_process";
import {mkdirSync, readdirSync, rmSync, statSync, writeFileSync} from "node:fs";
import {homedir} from "node:os";
import {join} from "node:path";
import z from "@deepseek-ai/schemastery";
import {EDIT_HELP, VOICE_VERSION, loadVoice} from "./voice.js";

export const name = "dsh-jingjing";
export const inject = ["tools"];

export const Config = z.object({
  enabled: z.boolean().default(true).description("总开关"),
  play: z.boolean().default(true).description("叫的时候在这台电脑上播出来（关掉就只存 wav）"),
  outDir: z.string().default("").description("wav 存在哪；留空 = ~/.dsh/jingjing"),
  keepDays: z.number().default(3).description("存下来的 wav 留几天"),
});

// 模型训练时就有的情绪（「其他」不给模型选）
const MOODS = ["开心", "撒娇", "享受", "委屈", "惊讶", "生气", "疑问", "困", "叫人"];

/** 在这台电脑上播一个 wav：不等它播完，播不了也不算错 */
function playFile(file) {
  const run = (cmd, args) => new Promise(resolve => {
    try { const p = execFile(cmd, args, {timeout: 15000}, error => resolve(!error)); p.on("error", () => resolve(false)); } catch { resolve(false); }
  });
  if (process.platform === "darwin") return run("afplay", [file]);
  if (process.platform === "win32") {
    // 路径用环境变量传进去，不拼进命令里
    return new Promise(resolve => {
      try {
        const p = execFile("powershell", ["-NoProfile", "-Command", "(New-Object Media.SoundPlayer $env:JINGJING_WAV).PlaySync()"],
          {timeout: 15000, env: {...process.env, JINGJING_WAV: file}}, error => resolve(!error));
        p.on("error", () => resolve(false));
      } catch { resolve(false); }
    });
  }
  return run("paplay", [file]).then(ok => ok || run("aplay", ["-q", file]));
}

export function apply(ctx, config) {
  const cfg = {enabled: true, play: true, outDir: "", keepDays: 3, ...(config || {})};
  const log = s => { try { ctx.logger?.info?.(`[jingjing] ${s}`); } catch {} };
  if (!cfg.enabled) { log("已关闭（enabled: false）"); return; }
  const dir = cfg.outDir || join(homedir(), ".dsh", "jingjing");
  let playingUntil = 0;   // 上一声在这台电脑上播到什么时候：没播完就等它播完再出下一声，别的不限

  // 先在后台把模型加载好，第一次叫的时候不用等
  loadVoice().then(v => log(`叫声模型加载好了（${v.version}）`), error => log(`叫声模型没加载成：${error?.message ?? error}`));

  ctx.tools.register({
    name: "jingjing_call",
    description:
      "发出一声「哦鲸鲸」的叫声（大肥鱼的声音，每一声都是现编的）。选一个情绪，可以再加改法、调音高和速度。" +
      "会存成一个 wav 文件，并在这台电脑上播出来。你自己听不到声音，结果里会用文字告诉你这一声听起来什么样。",
    parameters: {
      type: "object",
      properties: {
        mood: {type: "string", enum: MOODS, description: "这一声的情绪"},
        mood2: {type: "string", enum: MOODS, description: "可选：再混一点别的情绪"},
        strength: {type: "number", description: "情绪多强：1（淡淡的）~3（很强），默认 2"},
        oh: {type: "boolean", description: "带不带开头的「哦」：true 是「哦鲸鲸」（默认），false 是「鲸鲸」"},
        edits: {type: "array", items: {type: "string"}, description: `可选的改法：${EDIT_HELP}`},
        pitch: {type: "number", description: "整体音高，半音，-12~12，默认 0"},
        speed: {type: "number", description: "速度，0.5~2，默认 1"},
        vibrato: {type: "number", description: "颤音，0~1.2，默认 0（不颤）"},
        silent: {type: "boolean", description: "true：只存文件，不在电脑上播出来"},
      },
      required: ["mood"],
      additionalProperties: false,
    },
    output: {
      schema: {
        type: "object",
        properties: {
          ok: {type: "boolean", description: "叫成了没有"},
          message: {type: "string", description: "给模型看的结果：这一声听起来什么样、存在哪"},
          file: {type: "string", description: "wav 文件的路径"},
          secs: {type: "number", description: "这一声多长（秒）"},
        },
        required: ["ok", "message"],
        additionalProperties: false,
      },
      render: (_args, value) => [{type: "text", text: String(value?.message ?? "")}],
    },
    async execute(args) {
      let voice;
      try { voice = await loadVoice(); } catch (error) { return {ok: false, message: `叫声模型没加载成：${error?.message ?? error}`}; }
      const r = await voice.compose({
        mood: args?.mood, mood2: args?.mood2, strength: args?.strength, oh: args?.oh !== false,
        edits: args?.edits, pitch: args?.pitch, speed: args?.speed, vibrato: args?.vibrato,
      });
      if (!r.score) return {ok: false, message: `没叫成：${r.errors.join("；")}`};
      const d = voice.describe(r.score);
      let file = "";
      try {
        mkdirSync(dir, {recursive: true});
        for (const f of readdirSync(dir)) {
          const full = join(dir, f);
          if (/^call-\d+-\d+\.wav$/.test(f) && Date.now() - statSync(full).mtimeMs > cfg.keepDays * 86400_000) rmSync(full, {force: true});
        }
        const t = new Date(), p2 = n => String(n).padStart(2, "0");
        file = join(dir, `call-${t.getFullYear()}${p2(t.getMonth() + 1)}${p2(t.getDate())}-${p2(t.getHours())}${p2(t.getMinutes())}${p2(t.getSeconds())}.wav`);
        writeFileSync(file, await voice.wav(r.score));
      } catch (error) {
        return {ok: false, message: `编好了但 wav 没存成：${error?.message ?? error}`};
      }
      const played = cfg.play && args?.silent !== true;
      if (played) {
        const wait = playingUntil - Date.now();
        if (wait > 0) await new Promise(resolve => setTimeout(resolve, wait));
        playingUntil = Date.now() + d.secs * 1000 + 200;
        playFile(file).then(ok => { if (!ok) log("这台电脑上没播出来（没有能用的播放命令？）"); });
      }
      return {
        ok: true, file, secs: Number(d.secs.toFixed(2)),
        message: `叫了一声（${args.mood}）：${d.text}。${played ? "已经在这台电脑上播出来了。" : ""}你自己听不到声音，前面那句就是它听起来的样子。声音存在 ${file}`,
      };
    },
  });
  log(`工具 jingjing_call 注册好了（${VOICE_VERSION}），wav 存在 ${dir}`);
}
