// node scripts/test.mjs [输出目录]：每种情绪编一声，说出它听起来什么样；给了目录就把 wav 存进去
import {mkdirSync, writeFileSync} from "node:fs";
import {join} from "node:path";
import {loadVoice} from "../lib/voice.js";

const out = process.argv[2];
if (out) mkdirSync(out, {recursive: true});
const t0 = performance.now();
const voice = await loadVoice();
console.log(`加载 ${(performance.now() - t0).toFixed(0)} ms；情绪：${voice.moods.join("、")}`);
let ok = true;
for (const mood of voice.moods) {
  const t = performance.now();
  const {score, errors} = await voice.compose({mood, seed: 1});
  if (!score) { console.log(`不通过  ${mood}：${errors.join("；")}`); ok = false; continue; }
  const wav = await voice.wav(score);
  console.log(`${mood}：${voice.describe(score).text}（${(performance.now() - t).toFixed(0)} ms，谱子 ${JSON.stringify(score).length} 字节）`);
  if (out) writeFileSync(join(out, `${mood}.wav`), wav);
}
const check = (name, good) => { console.log(`${good ? "通过" : "不通过"}  ${name}`); ok &&= good; };
const a = await voice.compose({mood: "疑问", seed: 5, oh: false, edits: ["上扬", "拖长 尾", "加个鲸"], vibrato: 0.4});
check("改法：去哦、上扬、拖长、加个鲸 → " + (a.score ? voice.describe(a.score).text : a.errors), !!a.score && voice.words(a.score) === "鲸鲸鲸");
const b = await voice.compose({mood: "疑问", seed: 5, oh: false, edits: ["上扬", "拖长 尾", "加个鲸"], vibrato: 0.4});
check("同一个 seed 编出同一声", JSON.stringify(a.score) === JSON.stringify(b.score));
check("不认识的情绪被拒绝", !!(await voice.compose({mood: "饿"})).errors);
check("不认识的改法被拒绝", !!(await voice.compose({mood: "开心", edits: ["倒着唱"]})).errors);
check("太长的被拒绝", !!(await voice.compose({mood: "困", speed: 0.5, edits: Array(8).fill("拖长 全部")})).errors);
check("外面来的坏谱子被拒绝", voice.clean({units: [{ph: "o", n: 1e9, f0: [0, 0, 0, 0], ld: [0, 0, 0]}, ...Array(11).fill({ph: "in", n: 200, f0: [0, 0, 0, 0], ld: [0, 0, 0]})]}) === null);
process.exit(ok ? 0 : 1);
