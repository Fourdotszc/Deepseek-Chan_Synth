// 在 Node 里编一声、唱出来、存成 wav：node test/sing.mjs [情绪] [输出.wav]
// 同一份谱子唱两遍应该逐采样相同；谱子取整（packScore）、检查（cleanScore）之后也应该相同。
import {readFile, writeFile} from "node:fs/promises";
import {fileURLToPath} from "node:url";
import * as ort from "onnxruntime-web";
import {Engine} from "../src/engine/engine.js";
import {OPS, cleanScore, packScore, scoreSecs, wavBytes} from "../src/engine/score.js";

const here = p => fileURLToPath(new URL(p, import.meta.url));
ort.env.wasm.numThreads = 1;
const read = async p => new Uint8Array(await readFile(here("../public/models/" + p)));
const eng = await Engine.load(ort, "", read);
const mood = process.argv[2] || "开心", file = process.argv[3];

const t0 = performance.now();
const {units} = await eng.generate({mood, intensity: 3, text: "哦津津", seed: 12345});
OPS.rise(units, units.length - 1, eng.meta);
const score = packScore({units, seed: 7, vib: 0.3});
const a = await eng.sing(score);
const t1 = performance.now();

const sent = cleanScore(JSON.parse(JSON.stringify(score)), eng.meta);
const only = await Engine.load(ort, "", read, {perform: false});   // 像网页那样：只有发声器
const b = await only.sing(sent);
let diff = 0;
for (let i = 0; i < a.length; i++) diff = Math.max(diff, Math.abs(a[i] - b[i]));
const peak = a.reduce((m, v) => Math.max(m, Math.abs(v)), 0);
console.log(`${mood}：${units.map(u => u.ph).join(" ")}，${scoreSecs(score).toFixed(2)} 秒，谱子 ${JSON.stringify(score).length} 字节，合成 ${(t1 - t0).toFixed(0)} ms，峰值 ${peak.toFixed(2)}`);
console.log(`${diff === 0 && a.length === b.length ? "通过" : "不通过"}  发出去再唱一遍：最大误差 ${diff}`);
console.log(`${cleanScore({units: [{ph: "x", n: 5, f0: [0, 0, 0, 0], ld: [0, 0, 0]}]}, eng.meta) === null && cleanScore({units: Array(13).fill(units[0])}, eng.meta) === null ? "通过" : "不通过"}  不像谱子的被拒绝`);
if (file) { await writeFile(file, wavBytes(a, eng.meta.sr)); console.log("写了 " + file); }
process.exit(diff === 0 ? 0 : 1);
