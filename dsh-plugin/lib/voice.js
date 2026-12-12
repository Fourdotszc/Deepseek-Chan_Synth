// 鲸鲸叫声的 Node 接口：编一声（谱子）、把谱子唱成波形 / wav、用文字说出它听起来什么样。
// 不依赖 DSH，别的 Node 程序直接 import 这个文件就能用：
//   const voice = await loadVoice();
//   const {score} = await voice.compose({mood: "撒娇", edits: ["上扬"]});
//   await writeFile("call.wav", await voice.wav(score));
//
// 引擎和模型：发布的包里在 vendor/（scripts/vendor.mjs 拷进来）；在仓库里直接用 ../app 下的那份。
import {existsSync} from "node:fs";
import {readFile} from "node:fs/promises";
import {dirname, join} from "node:path";
import {fileURLToPath, pathToFileURL} from "node:url";

export const VOICE_VERSION = "2026-12-12a";

const HERE = dirname(fileURLToPath(import.meta.url));
const firstDir = (...dirs) => dirs.find(d => existsSync(d));
const ENGINE_DIR = firstDir(join(HERE, "..", "vendor", "engine"), join(HERE, "..", "..", "app", "src", "engine"));
const MODEL_DIR = firstDir(join(HERE, "..", "vendor", "models"), join(HERE, "..", "..", "app", "public", "models"));

/** 改法（跟合成器面板上的一键操作一样）。写法：「上扬」「拖长 头」「重读 2」「轻读 全部」；不写改哪个音就是最后一个 */
const EDITS = {
  拖长: "longer", 缩短: "shorter", 重读: "stress", 轻读: "soft", 上扬: "rise", 下降: "fall", 加个鲸: "addjin",
};
export const EDIT_NAMES = Object.keys(EDITS);
export const EDIT_HELP = `${EDIT_NAMES.join("、")}；后面可以跟改哪个音：头、尾（默认）、全部，或者第几个音的数字，例如「上扬」「拖长 尾」「重读 1」「轻读 全部」。「加个鲸」是末尾再来一个「鲸」`;

const num = (v, lo, hi, def) => { const n = Number(v); return v == null || v === "" || !Number.isFinite(n) ? def : Math.max(lo, Math.min(hi, n)); };

let loading = null;
/** 加载一次（模型约 3 MB，一两百毫秒），之后都用同一份 */
export function loadVoice(opts) {
  loading ||= createVoice(opts).catch(error => { loading = null; throw error; });
  return loading;
}

export async function createVoice({modelDir = MODEL_DIR, engineDir = ENGINE_DIR} = {}) {
  if (!engineDir || !modelDir) throw new Error("找不到合成引擎或模型（vendor/ 和 ../app 都没有）");
  const ort = await import("onnxruntime-web");
  ort.env.wasm.numThreads = 1;
  const {Engine} = await import(pathToFileURL(join(engineDir, "engine.js")).href);
  const S = await import(pathToFileURL(join(engineDir, "score.js")).href);
  const eng = await Engine.load(ort, "", async p => new Uint8Array(await readFile(join(modelDir, p))));
  const moods = eng.meta.moods.filter(m => m !== "其他");

  /** 把她写的一条改法用到 units 上；写得不对返回一句说明 */
  function applyEdit(units, raw) {
    const [name, where = "尾"] = String(raw ?? "").trim().split(/\s+/);
    const op = EDITS[name];
    if (!op) return `不认识的改法「${raw}」（能用的：${EDIT_NAMES.join("、")}）`;
    if (op === "addjin") {
      if (units.length + 2 > S.MAX_UNITS) return "「鲸」太多了，加不下了";
      S.OPS.addjin(units);
      return "";
    }
    let targets;
    if (where === "尾") targets = [units.length - 1];
    else if (where === "头") targets = [0];
    else if (where === "全部") targets = units.map((_, i) => i);
    else if (/^\d+$/.test(where) && +where >= 1 && +where <= units.length) targets = [+where - 1];
    else return `「${raw}」：改哪个音没看懂（头、尾、全部，或者 1~${units.length}）`;
    for (const k of targets) S.OPS[op](units, k, eng.meta);
    return "";
  }

  /** 这一声写成字：哦鲸鲸 */
  const words = score => (score.units[0]?.ph === "o" ? "哦" : "") + "鲸".repeat(score.units.filter(u => u.ph === "j").length || 1);

  const api = {
    version: VOICE_VERSION,
    moods,
    meta: eng.meta,
    words,
    secs: score => S.scoreSecs(score),
    /** 检查一份外面来的谱子（范围、长度）；不像谱子返回 null */
    clean: raw => S.cleanScore(raw, eng.meta),

    /**
     * 编一声。mood / mood2：情绪（voice.moods 里的）；strength 1~3：情绪多强；oh：带不带开头的「哦」；
     * temp：随机度（0 = 这个情绪最典型的叫法，1 = 平常，越大越怪）；seed：给了就能重现同一声；
     * edits：改法（EDIT_HELP）；pitch 半音、speed 倍速、vibrato 颤音（半音）、breath 气声、reverb 混响、volume 音量 dB。
     * 返回 {score, errors}：有 errors 就没有 score。
     */
    async compose({mood = "开心", mood2 = null, strength = 2, oh = true, temp = 1, seed, edits = [], pitch = 0, speed = 1, vibrato = 0, breath, reverb, volume} = {}) {
      const errors = [];
      if (!eng.meta.moods.includes(mood)) errors.push(`没有「${mood}」这个情绪（有：${moods.join("、")}）`);
      if (mood2 && !eng.meta.moods.includes(mood2)) errors.push(`没有「${mood2}」这个情绪（有：${moods.join("、")}）`);
      if (errors.length) return {errors};
      seed = Number.isFinite(Number(seed)) ? Number(seed) >>> 0 : (Math.random() * 2 ** 32) >>> 0;
      const {units} = await eng.generate({
        mood, mood2: mood2 && mood2 !== mood ? mood2 : null, intensity: num(strength, 1, 3, 2),
        text: oh === false ? "津津" : "哦津津", temp: num(temp, 0, 2, 1), seed,
      });
      for (const e of (Array.isArray(edits) ? edits : [edits]).filter(Boolean).slice(0, 12)) {
        const problem = applyEdit(units, e);
        if (problem) errors.push(problem);
      }
      if (errors.length) return {errors};
      const R = S.RANGE;
      const score = S.cleanScore(S.packScore({
        units, seed, shift: num(pitch, ...R.shift), speed: num(speed, ...R.speed), vib: num(vibrato, ...R.vib),
        breath: num(breath, ...R.breath), reverb: num(reverb, ...R.reverb), vol: num(volume, ...R.vol),
      }), eng.meta);
      if (!score) return {errors: [`这一声太长了（最多 ${S.MAX_SECS} 秒），少拖长一点或者调快速度`]};
      return {score: S.packScore(score)};
    },

    /** 谱子 → 24 kHz 单声道波形（Float32Array，已经调好音量） */
    sing: score => eng.sing(score),
    /** 谱子 → wav 文件的字节 */
    async wav(score) { return S.wavBytes(await eng.sing(score), eng.meta.sr); },

    /**
     * 用文字说这一声听起来什么样（给听不到声音的模型看）：叫的什么、多长、音高从哪到哪、尾音往哪走。
     * 返回 {words, secs, text}。
     */
    describe(score) {
      const fr = eng.scoreFrames(score);
      const hz = [];
      for (let i = 0; i < fr.T; i++) if (fr.phone[i] !== 0) hz.push(fr.f0[i]);
      const avg = a => a.reduce((s, v) => s + v, 0) / Math.max(1, a.length);
      const part = Math.max(1, Math.round(hz.length * 0.2));
      const head = avg(hz.slice(0, part)), tail = avg(hz.slice(-part));
      const semis = 12 * Math.log2(tail / head);
      const lastUnit = score.units.at(-1), lastMove = lastUnit.f0.at(-1) - lastUnit.f0[0];
      const sorted = [...hz].sort((a, b) => a - b);
      const lo = sorted[Math.floor(sorted.length * 0.05)], hi = sorted[Math.floor(sorted.length * 0.95)];
      const overall = semis > 2 ? "整体越叫越高" : semis < -2 ? "整体越叫越低" : "整体高低差不多";
      const ending = lastMove > 1.5 ? "尾音往上扬" : lastMove < -1.5 ? "尾音往下掉" : "尾音是平的";
      const secs = S.scoreSecs(score);
      const pace = secs < 0.7 ? "很短促" : secs < 1.1 ? "不长不短" : secs < 1.8 ? "拖得有点长" : "拖得很长";
      const extra = [score.vib > 0 ? "带颤音" : "", score.speed > 1.15 ? "叫得快" : score.speed < 0.87 ? "叫得慢" : ""].filter(Boolean);
      const text = `「${words(score)}」，${secs.toFixed(1)} 秒（${pace}），音高 ${Math.round(lo)}~${Math.round(hi)} Hz，${overall}，${ending}${extra.length ? "，" + extra.join("、") : ""}`;
      return {words: words(score), secs, text};
    },
  };
  return api;
}
