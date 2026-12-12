// 核对：JS 引擎（ONNX + dsp.js）和 PyTorch 原版对同一条输入的输出是否一致。
// 先运行 python/export_onnx.py --testcase 生成 test/testcase.json / testcase.bin。
import {readFile} from "node:fs/promises";
import {fileURLToPath} from "node:url";
import * as ort from "onnxruntime-web";
import {Engine} from "../src/engine/engine.js";
import {synth, frameInputs} from "../src/engine/dsp.js";

const here = p => fileURLToPath(new URL(p, import.meta.url));
ort.env.wasm.numThreads = 1;
const eng = await Engine.load(ort, "", async p => new Uint8Array(await readFile(here("../public/models/" + p))));
const tc = JSON.parse(await readFile(here("testcase.json"), "utf8"));
const bin = new Float32Array((await readFile(here("testcase.bin"))).buffer.slice(0));
const wn = bin.subarray(0, tc.N), yRef = bin.subarray(tc.N, 2 * tc.N), fxRef = bin.subarray(2 * tc.N);

const maxDiff = (a, b) => { let m = 0; for (let i = 0; i < a.length; i++) m = Math.max(m, Math.abs(a[i] - b[i])); return m; };
const snr = (ref, y) => { let s = 0, e = 0; for (let i = 0; i < ref.length; i++) { s += ref[i] ** 2; e += (ref[i] - y[i]) ** 2; } return 10 * Math.log10(s / e); };
let ok = true;
const check = (name, good, msg) => { console.log(`${good ? "通过" : "不通过"}  ${name}：${msg}`); ok &&= good; };

// 1) 表演模型：同样的 z 和条件 → 同样的 40 维向量
const g = await eng.generate({mood: "开心", intensity: 3, text: tc.text, z: tc.z});
check("表演模型解码", maxDiff(g.x, tc.x) < 1e-4, `最大误差 ${maxDiff(g.x, tc.x).toExponential(2)}`);

// 2) 控制点 → 逐帧曲线（JS 的 PCHIP vs scipy）
const fr = eng.frames(g.units);
check("逐帧帧数", fr.T === tc.T, `${fr.T} vs ${tc.T}`);
check("音素序列", fr.phone.every((v, i) => v === tc.phone[i]), "");
check("音高曲线", maxDiff(fr.f0, tc.f0) < 0.05, `最大误差 ${maxDiff(fr.f0, tc.f0).toFixed(4)} Hz`);
check("响度曲线", maxDiff(fr.loud, tc.loud) < 0.01, `最大误差 ${maxDiff(fr.loud, tc.loud).toFixed(4)} dB`);

// 3) 发声器：用 PyTorch 的同一组输入（不受上一步取整影响），以及它当时的随机数
const frRef = {T: tc.T, phone: tc.phone, pos: tc.pos, f0: tc.f0, loud: tc.loud};
check("网络输入特征", maxDiff(frameInputs(frRef), fxRef) < 1e-5, `最大误差 ${maxDiff(frameInputs(frRef), fxRef).toExponential(2)}`);
const t0 = performance.now();
const c = await eng.controls(frRef);
const t1 = performance.now();
const {out} = synth(eng.meta, Float64Array.from(tc.f0), c.amp, c.harm, c.noise, {phase0: tc.phase0, wn});
const t2 = performance.now();
const s = snr(yRef, out);
check("完整波形", s > 30, `信噪比 ${s.toFixed(1)} dB，最大误差 ${maxDiff(yRef, out).toExponential(2)}`);
console.log(`用时：神经网络 ${(t1 - t0).toFixed(0)} ms，信号处理 ${(t2 - t1).toFixed(0)} ms，声音 ${(tc.N / eng.meta.sr).toFixed(2)} 秒`);
process.exit(ok ? 0 : 1);
