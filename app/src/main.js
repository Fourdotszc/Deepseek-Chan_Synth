import * as ort from "onnxruntime-web/wasm";
import {Engine} from "./engine/engine.js";
import {dur, layout, FPS} from "./engine/curve.js";
import {Knob, Slider, Switch, button, latch, windowGlass, fit, brandPlate} from "./panel.js";
import "./style.css";

ort.env.wasm.numThreads = 1;

const $ = id => document.getElementById(id);
const PH_NAME = {o: "哦", j: "j", in: "in"};
/** 文本的显示名：模型训练时的条件值是“哦津津 / 津津”，界面上叫“哦鲸鲸 / 鲸鲸” */
const SHOW = t => ({"哦津津": "哦鲸鲸", "津津": "鲸鲸"})[t] || t;
const MOODS = ["开心", "撒娇", "享受", "委屈", "惊讶", "生气", "疑问", "困", "叫人", "其他"];
const sv = (d, fill) => `<svg viewBox="0 0 24 24" fill="${fill ? "currentColor" : "none"}" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round">${d}</svg>`;
const ICON = {
  play: sv('<path d="M8 5v14l11-7z"/>', true),
  dice: sv('<rect x="4" y="4" width="16" height="16" rx="3"/><circle cx="9" cy="9" r="1" fill="currentColor"/><circle cx="15" cy="15" r="1" fill="currentColor"/><circle cx="15" cy="9" r="1" fill="currentColor"/><circle cx="9" cy="15" r="1" fill="currentColor"/>'),
  undo: sv('<path d="M9 14 4 9l5-5"/><path d="M4 9h10.5a5.5 5.5 0 0 1 0 11H11"/>'),
  redo: sv('<path d="m15 14 5-5-5-5"/><path d="M20 9H9.5a5.5 5.5 0 0 0 0 11H13"/>'),
  vary: sv('<path d="M3 17h3.5L16 7h5"/><path d="M3 7h3.5l3 3"/><path d="M14 14l2 3h5"/><path d="m18 4 3 3-3 3"/><path d="m18 14 3 3-3 3"/>'),
  reset: sv('<path d="M4 12a8 8 0 1 0 2.5-5.8"/><path d="M4 4v4h4"/>'),
  save: sv('<path d="M12 4v11"/><path d="m7 11 5 5 5-5"/><path d="M5 20h14"/>'),
  breath: sv('<path d="M3 9c3-3 5 3 8 0s5 3 8 0"/><path d="M3 15c3-3 5 3 8 0s5 3 8 0"/>'),
  left: sv('<path d="M15 5 8 12l7 7z"/>', true),
  right: sv('<path d="m9 5 7 7-7 7z"/>', true),
  longer: sv('<path d="M3 12h18"/><path d="m7 8-4 4 4 4"/><path d="m17 8 4 4-4 4"/>'),
  shorter: sv('<path d="M3 12h5M16 12h5"/><path d="m5 9 3 3-3 3"/><path d="m19 9-3 3 3 3"/><path d="M12 6v12"/>'),
  stress: sv('<path d="M12 5l7 12H5z"/>', true),
  soft: sv('<path d="M12 19 5 7h14z"/>', true),
  rise: sv('<path d="M5 18 18 6"/><path d="M10 6h8v8"/>'),
  fall: sv('<path d="M5 6l13 12"/><path d="M18 10v8h-8"/>'),
  plus: sv('<path d="M12 5v14M5 12h14"/>'),
  oh: sv('<path d="M8 4h8"/><circle cx="12" cy="14" r="5"/>'),
  del: sv('<path d="M6 6l12 12M18 6 6 18"/>'),
  stop: sv('<rect x="6" y="6" width="12" height="12" rx="1.5"/>', true),
  loop: sv('<path d="M17 2l3 3-3 3"/><path d="M4 11V9a4 4 0 0 1 4-4h12"/><path d="M7 22l-3-3 3-3"/><path d="M20 13v2a4 4 0 0 1-4 4H4"/>'),
  restore: sv('<path d="M3 12a9 9 0 1 0 3-6.7"/><path d="M3 4v5h5"/><circle cx="12" cy="12" r="1.6" fill="currentColor"/>'),
  text: sv('<path d="M5 6h14M12 6v13"/>'),
  auto: sv('<path d="M8 5v14l11-7z"/><path d="M3 5v14"/>'),
};
const txt = s => `<b>${s}</b>`;

// ---------- 状态 ----------
let eng = null, META = null;
let units = [], base = [], hist = [], fut = [], sel = 0;   // hist：撤销栈；fut：重做栈
let shift = 0, speed = 1, volDb = 21, noiseSeed = 0;
let lastWav = null, audio = null, playing = null, flash = null;
let breath = 1, reverb = 1, vib = 0;          // 气声、混响、颤音（新加的三个声音参数）
let modelReady = false, level = 0;

const clone = us => JSON.parse(JSON.stringify(us));
const push = () => { hist.push(clone(units)); if (hist.length > 200) hist.shift(); fut.length = 0; };
const clampF = v => Math.max(-14, Math.min(22, v)), clampL = v => Math.max(-65, Math.min(0, v));
/** 旋钮的“音高 / 速度”不改动原始数据，只在显示和发声时叠加上去 */
const eff = () => units.map(u => ({ph: u.ph, n: u.n / speed, f0: u.f0.map(v => v + shift), ld: u.ld}));
const hzName = s => Math.round(440 * 2 ** (s / 12));

// ---------- 面板：底图 + 两块显示窗 ----------
const panelEl = $("panel");
fit(panelEl);
windowGlass(panelEl, "screen").innerHTML = '<canvas id="lcd"></canvas>';
const stripGlass = windowGlass(panelEl, "strip");
stripGlass.classList.add("strip");
stripGlass.innerHTML = '<canvas id="strip"></canvas>';

/** 颤音：在逐帧音高上叠一个 5.5 Hz 的正弦，开头 0.08 秒后渐入（屏幕上也看得到） */
function fxFrames(us) {
  const fr = eng.frames(us);
  if (vib > 0) {
    for (let i = 0; i < fr.T; i++) {
      const t = i / FPS, env = Math.max(0, Math.min(1, (t - 0.08) / 0.15));
      fr.semi[i] += vib * env * Math.sin(2 * Math.PI * 5.5 * t);
      fr.f0[i] = 440 * 2 ** (fr.semi[i] / 12);
    }
  }
  return fr;
}

// ---------- 液晶屏 ----------
const cv = $("lcd"), g = cv.getContext("2d");
const PL = 54, PR = 14;
const RP = {top: 0, bot: 0, lo: -10, hi: 16}, RL = {top: 0, bot: 0, lo: -58, hi: -4}, RB = {top: 0, bot: 0};
let W = 800, H = 340, view = 150;
const C = {bg: "#132017", grid: "#1d3324", grid2: "#182a1e", dim: "#5d8b55", text: "#a9e07e", hi: "#d4ff9a",
  pitch: "#c8f58c", loud: "#6fc2a4", sel: "rgba(200,245,140,0.07)"};
const FONT = '"Share Tech Mono", "Smiley Sans", "Microsoft YaHei", "PingFang SC", monospace';

/** 屏幕按固定的逻辑宽度（LOGIC_W）排版，再按实际大小整体缩放：窗口多大，字和刻度都按比例跟着变；
 *  画布像素按屏幕上的实际像素分配，所以放大了也不糊。 */
const LOGIC_W = 640;
let K = 1;                                    // 逻辑坐标 → 屏幕像素
function resize() {
  const dpr = window.devicePixelRatio || 1;
  const rect = cv.getBoundingClientRect();
  K = rect.width / LOGIC_W;
  W = LOGIC_W; H = rect.height / K;
  cv.width = Math.round(rect.width * dpr); cv.height = Math.round(rect.height * dpr);
  g.setTransform(dpr * K, 0, 0, dpr * K, 0, 0);
  RB.bot = H - 40; RB.top = RB.bot - 26;
  RL.bot = RB.top - 12; RL.top = RL.bot - Math.round((RL.bot - 34) * 0.27);
  RP.top = 34; RP.bot = RL.top - 10;
  draw();
}
const pxf = () => (W - PL - PR) / view;
const X = f => PL + f * pxf();
const Fx = x => (x - PL) / pxf();
const yOf = (R, v) => R.top + (R.hi - Math.max(R.lo, Math.min(R.hi, v))) / (R.hi - R.lo) * (R.bot - R.top);
const vOf = (R, y) => R.hi - (y - R.top) / (R.bot - R.top) * (R.hi - R.lo);
function refit() { view = Math.max(150, layout(eff()).T + 25); }

function points() {
  const us = eff(), {starts} = layout(us), out = [];
  us.forEach((u, k) => {
    const n = dur(u);
    META.f0_pts.forEach((q, j) => out.push({kind: "f0", k, j, t: starts[k] + q * n, v: u.f0[j]}));
    META.ld_pts.forEach((q, j) => out.push({kind: "ld", k, j, t: starts[k] + q * n, v: u.ld[j]}));
  });
  return out;
}

function draw() {
  g.fillStyle = C.bg; g.fillRect(0, 0, W, H);
  g.textBaseline = "middle";
  if (!eng) {
    g.fillStyle = C.text; g.font = `14px ${FONT}`;
    g.fillText(loadMsg, 24, H / 2);
    return;
  }
  if (!units.length) return;
  const us = eff(), fr = fxFrames(us);
  // 顶部状态行
  g.font = `13px ${FONT}`;
  g.fillStyle = flash ? C.hi : C.text;
  g.fillText(flash ? flash.text : genStatus(), 14, 16);
  const right = `${(fr.T / FPS).toFixed(2)}s  音高${shift >= 0 ? "+" : ""}${shift.toFixed(1)}  速度${speed.toFixed(2)}x  +${volDb}dB`;
  g.fillStyle = C.dim; g.fillText(right, W - 14 - g.measureText(right).width, 16);
  g.strokeStyle = C.grid; g.beginPath(); g.moveTo(10, 28.5); g.lineTo(W - 10, 28.5); g.stroke();
  // 网格
  g.font = `11px ${FONT}`; g.lineWidth = 1;
  const every = (RP.bot - RP.top) / (RP.hi - RP.lo) * 3 >= 15 ? 3 : 6;   // 屏幕矮时刻度字隔一个写一个
  for (let s = RP.lo; s <= RP.hi; s += 3) {
    const y = Math.round(yOf(RP, s)) + 0.5;
    g.strokeStyle = C.grid; g.beginPath(); g.moveTo(PL, y); g.lineTo(W - PR, y); g.stroke();
    if ((s - RP.lo) % every === 0) { g.fillStyle = C.dim; g.fillText(String(hzName(s)), 12, y); }
  }
  for (let d = -50; d <= -10; d += 20) {
    const y = Math.round(yOf(RL, d)) + 0.5;
    g.strokeStyle = C.grid; g.beginPath(); g.moveTo(PL, y); g.lineTo(W - PR, y); g.stroke();
    g.fillStyle = C.dim; g.fillText(d + "dB", 12, y);
  }
  for (let f = 0; f <= view; f += 10) {
    const x = Math.round(X(f)) + 0.5;
    g.strokeStyle = f % 50 === 0 ? C.grid : C.grid2;
    g.beginPath(); g.moveTo(x, RP.top); g.lineTo(x, RP.bot); g.moveTo(x, RL.top); g.lineTo(x, RL.bot); g.stroke();
    if (f % 50 === 0 && x < W - PR - 30) { g.fillStyle = C.dim; g.fillText((f / FPS).toFixed(1) + "s", x + 3, RB.bot + 11); }
  }
  // 选中的音
  g.fillStyle = C.sel;
  g.fillRect(X(fr.starts[sel]), RP.top, dur(us[sel]) * pxf(), RL.bot - RP.top);
  // 曲线（带一点荧光）
  const line = (vals, R, col, w) => {
    g.save(); g.shadowColor = col; g.shadowBlur = 8;
    g.strokeStyle = col; g.lineWidth = w; g.lineJoin = "round"; g.beginPath();
    vals.forEach((v, i) => { const x = X(i + 0.5), y = yOf(R, v); i ? g.lineTo(x, y) : g.moveTo(x, y); });
    g.stroke(); g.restore();
  };
  line(fr.loud, RL, C.loud, 1.6);
  line(fr.semi, RP, C.pitch, 2.2);
  const tag = (s, x, y) => { g.font = `11px ${FONT}`; const w = g.measureText(s).width; g.fillStyle = C.bg; g.fillRect(x - 3, y - 8, w + 6, 16); g.fillStyle = C.dim; g.fillText(s, x, y); };
  tag("PITCH 音高 Hz", PL + 6, RP.top + 9); tag("LOUD 响度", PL + 6, RL.top + 8);
  // 控制点：小方块
  for (const p of points()) {
    const R = p.kind === "f0" ? RP : RL, on = p.k === sel, s = on ? 9 : 7;
    const x = X(p.t), y = yOf(R, p.v);
    g.fillStyle = C.bg; g.fillRect(x - s / 2 - 1, y - s / 2 - 1, s + 2, s + 2);
    g.fillStyle = p.kind === "f0" ? C.pitch : C.loud;
    if (on) g.fillRect(x - s / 2, y - s / 2, s, s);
    else { g.lineWidth = 1.5; g.strokeStyle = g.fillStyle; g.strokeRect(x - s / 2 + 0.75, y - s / 2 + 0.75, s - 1.5, s - 1.5); }
  }
  // 音素条
  g.font = `bold 12px ${FONT}`;
  us.forEach((u, k) => {
    const x = X(fr.starts[k]) + 1, w = dur(u) * pxf() - 2, h = RB.bot - RB.top, on = k === sel;
    if (on) { g.fillStyle = C.pitch; g.fillRect(x, RB.top, w, h); }
    else { g.strokeStyle = C.dim; g.lineWidth = 1.5; g.strokeRect(x + 0.75, RB.top + 0.75, w - 1.5, h - 1.5); }
    g.fillStyle = on ? C.bg : C.text;
    g.fillText(PH_NAME[u.ph], x + 7, RB.top + h / 2);
    if (w > 64) { const t = dur(u) * 10 + "ms"; g.font = `11px ${FONT}`; g.fillText(t, x + w - 8 - g.measureText(t).width, RB.top + h / 2); g.font = `bold 12px ${FONT}`; }
    g.fillStyle = on ? C.bg : C.dim; g.fillRect(x + w - 5, RB.top + 6, 2, h - 12);
  });
  // 播放头
  if (playing) {
    const f = (audio.currentTime - playing.t0) * FPS;
    if (f >= 0 && f <= fr.T) { g.fillStyle = C.hi; g.fillRect(Math.round(X(f)), RP.top, 2, RB.bot - RP.top); }
  }
  // 底部状态行：选中的音
  const u = us[sel], lo = Math.min(...u.f0), hi = Math.max(...u.f0);
  g.font = `13px ${FONT}`; g.fillStyle = C.text;
  g.fillText(`▸ ${sel + 1}/${us.length} 「${PH_NAME[u.ph]}」 ${dur(u) * 10}ms  ${hzName(lo)}–${hzName(hi)}Hz`, 14, H - 12);
  const hint = "拖点改值 · Shift 拖整个音 · 空白处画曲线 · 拖色块右缘改时长";
  g.fillStyle = C.dim; g.font = `11px ${FONT}`;
  if (W >= 600) g.fillText(hint, W - 14 - g.measureText(hint).width, H - 12);
}

function genStatus() {
  const m2 = mix.value ? "+" + MIX[mix.value] : "";
  return `${MOODS[mood.value]}${m2}  强度${inten.value.toFixed(1)}  随机${temp.value.toFixed(1)}  ${textSw.value ? "鲸鲸" : "哦鲸鲸"}`;
}
function showFlash(text) {
  flash = {text}; draw();
  clearTimeout(showFlash.t); showFlash.t = setTimeout(() => { flash = null; draw(); }, 1600);
}

// ---------- 屏幕上的编辑（与网页版试玩页相同的手势） ----------
let drag = null;
function hit(x, y) {
  let best = null, bd = 10;
  for (const p of points()) {
    const d = Math.hypot(X(p.t) - x, yOf(p.kind === "f0" ? RP : RL, p.v) - y);
    if (d < bd) { bd = d; best = p; }
  }
  return best;
}
function edgeAt(x, y) {
  if (y < RB.top - 4 || y > RB.bot + 4) return -1;
  const us = eff(), {starts} = layout(us);
  for (let k = 0; k < us.length; k++) if (Math.abs(X(starts[k] + dur(us[k])) - x) < 6) return k;
  return -1;
}
function unitAt(x) {
  const us = eff(), {starts} = layout(us), f = Fx(x);
  for (let k = 0; k < us.length; k++) if (f >= starts[k] && f < starts[k] + dur(us[k])) return k;
  return -1;
}
// 屏幕上看到的值 → 原始数据（减掉旋钮叠加的音高）
const writeF = (k, j, v) => units[k].f0[j] = clampF(v) - shift;
function paint(R, kind, x0, y0, x1, y1) {
  const lo = Math.min(x0, x1) - 5, hi = Math.max(x0, x1) + 5;
  for (const p of points()) {
    if (p.kind !== kind) continue;
    const x = X(p.t);
    if (x < lo || x > hi) continue;
    const a = x1 === x0 ? 1 : Math.max(0, Math.min(1, (x - x0) / (x1 - x0)));
    const v = vOf(R, y0 + (y1 - y0) * a);
    if (kind === "f0") writeF(p.k, p.j, v); else units[p.k].ld[p.j] = clampL(v);
  }
}
cv.addEventListener("pointerdown", e => {
  if (!units.length) return;
  const r = cv.getBoundingClientRect(), x = (e.clientX - r.left) / K, y = (e.clientY - r.top) / K;
  cv.setPointerCapture(e.pointerId);
  const ek = edgeAt(x, y);
  if (ek >= 0) { push(); sel = ek; drag = {type: "edge", k: ek, x0: x, n0: dur(eff()[ek])}; draw(); return; }
  const p = hit(x, y);
  if (p) { push(); sel = p.k; drag = {type: "pt", p, y0: y, shift: e.shiftKey, orig: clone(eff()[p.k])}; draw(); return; }
  if (y >= RB.top - 6) { const k = unitAt(x); if (k >= 0) { sel = k; draw(); } return; }
  if (y < RP.top) return;
  const R = y < (RP.bot + RL.top) / 2 ? RP : RL, kind = R === RP ? "f0" : "ld";
  push();
  const k = unitAt(x); if (k >= 0) sel = k;
  drag = {type: "paint", R, kind, x, y};
  paint(R, kind, x, y, x, y);
  draw();
});
cv.addEventListener("pointermove", e => {
  const r = cv.getBoundingClientRect(), x = (e.clientX - r.left) / K, y = (e.clientY - r.top) / K;
  if (!drag) {
    cv.style.cursor = !units.length ? "default" : edgeAt(x, y) >= 0 ? "ew-resize" : hit(x, y) ? "ns-resize" : y >= RB.top - 6 ? "pointer" : "crosshair";
    return;
  }
  if (drag.type === "edge") {
    const n = Math.max(2, Math.min(200, Math.round(drag.n0 + (x - drag.x0) / pxf())));
    units[drag.k].n = n * speed;
  } else if (drag.type === "pt") {
    const {p} = drag, R = p.kind === "f0" ? RP : RL, dv = vOf(R, y) - vOf(R, drag.y0), o = drag.orig[p.kind];
    const js = drag.shift ? o.map((_, j) => j) : [p.j];
    for (const j of js) {
      if (p.kind === "f0") writeF(p.k, j, o[j] + dv); else units[p.k].ld[j] = clampL(o[j] + dv);
    }
  } else {
    paint(drag.R, drag.kind, drag.x, drag.y, x, y);
    drag.x = x; drag.y = y;
  }
  draw();
});
const endDrag = () => { if (!drag) return; drag = null; refit(); draw(); changed(); };
cv.addEventListener("pointerup", endDrag);
cv.addEventListener("pointercancel", endDrag);

// ---------- 单个音 / 整体的操作 ----------
const ramp = (u, amt) => META.f0_pts.forEach((q, j) => u.f0[j] = clampF(u.f0[j] + amt * (q - META.f0_pts[0]) / (META.f0_pts.at(-1) - META.f0_pts[0])));
const OPS = {
  longer: () => units[sel].n = Math.min(200, Math.round(dur(units[sel]) * 1.4)),
  shorter: () => units[sel].n = Math.max(2, Math.round(dur(units[sel]) * 0.7)),
  stress: () => { const u = units[sel]; u.f0 = u.f0.map(v => clampF(v + 2)); u.ld = u.ld.map(v => clampL(v + 4)); },
  soft: () => { const u = units[sel]; u.f0 = u.f0.map(v => clampF(v - 1.5)); u.ld = u.ld.map(v => clampL(v - 4)); },
  rise: () => ramp(units[sel], 5),
  fall: () => ramp(units[sel], -5),
  del: () => { if (units.length > 1) { units.splice(sel, 1); sel = Math.min(sel, units.length - 1); } },
  restore: () => { if (base[sel] && base[sel].ph === units[sel].ph) units[sel] = clone(base[sel]); },
  addjin: () => {
    let j = -1;
    for (let k = units.length - 2; k >= 0; k--) if (units[k].ph === "j" && units[k + 1].ph === "in") { j = k; break; }
    const pair = j >= 0 ? clone(units.slice(j, j + 2)) : [
      {ph: "j", n: 15, f0: [6, 6, 6, 6], ld: [-35, -30, -20]}, {ph: "in", n: 16, f0: [6, 6, 6, 5], ld: [-20, -22, -26]}];
    units.push(...pair); sel = units.length - 1;
  },
  toggleo: () => {
    if (units[0].ph === "o") { if (units.length > 1) { units.shift(); sel = Math.max(0, sel - 1); } }
    else { const f = units[0].f0[0]; units.unshift({ph: "o", n: 23, f0: [f - 2, f - 1, f, f], ld: [-24, -18, -20]}); sel = 0; }
  },
};
function op(name) {
  if (!units.length) return;
  push(); OPS[name](); refit(); draw(); changed();
}
function undo() { if (hist.length) { fut.push(clone(units)); units = hist.pop(); sel = Math.min(sel, units.length - 1); refit(); draw(); changed(); } }
function redo() { if (fut.length) { hist.push(clone(units)); units = fut.pop(); sel = Math.min(sel, units.length - 1); refit(); draw(); changed(); } }
/** 随机微调：每个音的音高、响度、时长都加一点随机变化，形状不变，得到同一声的一个变体 */
function vary() {
  if (!units.length) return;
  const gauss = () => { let a = 0; for (let i = 0; i < 4; i++) a += Math.random(); return (a - 2) / 0.58; };
  hist.push(clone(units)); fut.length = 0;
  for (const u of units) {
    const df = gauss() * 0.45;
    u.f0 = u.f0.map(v => clampF(v + df + gauss() * 0.25));
    u.ld = u.ld.map(v => clampL(v + gauss() * 1.5));
    u.n = Math.max(2, Math.min(200, u.n * (1 + gauss() * 0.1)));
  }
  refit(); draw(); changed(); showFlash("随机微调了一下");
}
function reset() { if (base.length) { push(); units = clone(base); sel = 0; refit(); draw(); changed(); } }
function moveSel(d) { if (units.length) { sel = Math.max(0, Math.min(units.length - 1, sel + d)); draw(); } }

// ---------- 发声 & 播放 ----------
let ver = 0;
async function render() {
  const my = ++ver, fr = fxFrames(eff());
  const wav = await eng.render(fr, {seed: noiseSeed, breath, reverb});
  if (my !== ver) return null;
  lastWav = wav;
  return wav;
}
async function changed(force) {
  const w = await render();
  if (w && (autoSw.value || force === "play")) play(w);
}
function out(w) {
  const k = 10 ** (volDb / 20), y = new Float32Array(w.length);
  for (let i = 0; i < w.length; i++) {
    const v = w[i] * k, a = Math.abs(v);
    y[i] = a <= 0.8 ? v : Math.sign(v) * (0.8 + 0.2 * Math.tanh((a - 0.8) / 0.2));
  }
  return y;
}
let analyser = null, vuBuf = null;
function play(raw) {
  if (!raw) return;
  const w = out(raw);
  if (!audio) {
    audio = new AudioContext();
    analyser = audio.createAnalyser(); analyser.fftSize = 1024; analyser.connect(audio.destination);
    vuBuf = new Float32Array(analyser.fftSize);
  }
  if (playing) { const old = playing.src; playing = null; try { old.stop(); } catch (e) {} }
  const b = audio.createBuffer(1, w.length, META.sr);
  b.copyToChannel(w, 0);
  const src = audio.createBufferSource(); src.buffer = b; src.connect(analyser);
  const t0 = audio.currentTime + 0.02;
  src.start(t0);
  playing = {src, t0};
  src.onended = () => {
    if (!playing || playing.src !== src) return;
    if (loopSw.value) return play(raw);           // 循环：接着再放一遍
    playing = null; level = 0; draw(); drawStrip();
  };
  const tick = () => {
    if (!playing || playing.src !== src) return;
    analyser.getFloatTimeDomainData(vuBuf);
    let s = 0; for (const v of vuBuf) s += v * v;
    level = Math.sqrt(s / vuBuf.length);
    draw(); drawStrip(); requestAnimationFrame(tick);
  };
  requestAnimationFrame(tick);
}
function stopPlay() {
  if (!playing) return;
  const s = playing.src; playing = null;
  try { s.stop(); } catch (e) {}
  level = 0; draw(); drawStrip();
}
function wavBytes(w) {
  const lw = out(w), n = lw.length, buf = new ArrayBuffer(44 + n * 2), v = new DataView(buf), SR = META.sr;
  const s = (o, str) => [...str].forEach((c, i) => v.setUint8(o + i, c.charCodeAt(0)));
  s(0, "RIFF"); v.setUint32(4, 36 + n * 2, true); s(8, "WAVEfmt "); v.setUint32(16, 16, true);
  v.setUint16(20, 1, true); v.setUint16(22, 1, true); v.setUint32(24, SR, true); v.setUint32(28, SR * 2, true);
  v.setUint16(32, 2, true); v.setUint16(34, 16, true); s(36, "data"); v.setUint32(40, n * 2, true);
  for (let i = 0; i < n; i++) v.setInt16(44 + i * 2, Math.max(-1, Math.min(1, lw[i])) * 32767, true);
  return new Uint8Array(buf);
}
async function exportWav() {
  if (!lastWav) return;
  const bytes = wavBytes(lastWav), name = `jinjin_${Date.now()}.wav`;
  if (window.__TAURI_INTERNALS__) {
    const {save} = await import("@tauri-apps/plugin-dialog");
    const {invoke} = await import("@tauri-apps/api/core");
    const path = await save({defaultPath: name, filters: [{name: "WAV 音频", extensions: ["wav"]}]});
    if (!path) return;
    await invoke("save_file", {path, bytes: Array.from(bytes)});
    showFlash("已保存 " + path.split(/[\\/]/).pop());
  } else {
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob([bytes], {type: "audio/wav"}));
    a.download = name; a.click();
  }
}

// ---------- 编一声 + 记忆槽 ----------
function setUnits(us) { push(); units = us; base = clone(us); sel = 0; refit(); draw(); changed(true); }
async function generate() {
  const body = {mood: MOODS[mood.value], mood2: mix.value ? MIX[mix.value] : null, intensity: inten.value,
    text: textSw.value ? "津津" : "哦津津", temp: temp.value, seed: (Math.random() * 1e9) | 0};
  const {units: us} = await eng.generate(body);
  const label = `${body.mood}${body.mood2 ? "+" + body.mood2 : ""} · ${body.intensity.toFixed(1)} · ${SHOW(body.text)}`;
  showFlash("生成好了：" + label);
  setUnits(us);
}
// ---------- 面板上的控件（位置见 layout.json） ----------
const MIX = ["不混", ...MOODS];
const ink = {red: "#d8432c", orange: "#e8692a"};
const P = panelEl;

new Slider(P, "volume", {min: 0, max: 32, step: 1, value: 21, def: 21, fmt: v => "+" + v + "dB",
  onInput: v => { volDb = v; draw(); }, onChange: () => { if (autoSw.value) play(lastWav); }});
new Slider(P, "speed", {min: 0.5, max: 2, step: 0.01, value: 1, def: 1, log: true, fmt: v => v.toFixed(2) + "×",
  onInput: v => { speed = v; refit(); draw(); }, onChange: () => changed()});

new Knob(P, "breath", {min: 0, max: 2.5, step: 0.05, value: 1, def: 1, fmt: v => "×" + v.toFixed(2),
  onInput: v => { breath = v; showFlash("气声 ×" + v.toFixed(2)); }, onChange: () => changed()});
new Knob(P, "reverb", {min: 0, max: 3, step: 0.05, value: 1, def: 1, fmt: v => "×" + v.toFixed(2),
  onInput: v => { reverb = v; showFlash("混响 ×" + v.toFixed(2)); }, onChange: () => changed()});
const mood = new Knob(P, "mood", {steps: MOODS, value: 0, onInput: () => draw()});
const mix = new Knob(P, "mood2", {steps: MIX, value: 0, onInput: () => draw()});
const inten = new Knob(P, "inten", {min: 1, max: 3, step: 0.1, value: 3, onInput: () => draw()});
const temp = new Knob(P, "temp", {min: 0, max: 1.6, step: 0.1, value: 1, onInput: () => draw()});
new Slider(P, "pitch", {min: -12, max: 12, step: 0.1, value: 0, def: 0, fmt: v => (v >= 0 ? "+" : "") + v.toFixed(1),
  onInput: v => { shift = v; draw(); }, onChange: () => changed()});
new Knob(P, "vibrato", {min: 0, max: 1.2, step: 0.05, value: 0, def: 0, fmt: v => v ? v.toFixed(2) + " 半音" : "关",
  onInput: v => { vib = v; draw(); }, onChange: () => changed()});

button(P, "undo", {icon: ICON.undo, onPress: undo, title: "Ctrl+Z"});
button(P, "redo", {icon: ICON.redo, onPress: redo, title: "Ctrl+Y"});
button(P, "vary", {icon: ICON.vary, onPress: vary, title: "在当前这一声的基础上随机变一点"});
button(P, "reset", {icon: ICON.reset, onPress: reset, title: "回到刚编出来时的样子"});
button(P, "export", {icon: ICON.save, onPress: exportWav, title: "保存成 wav"});
button(P, "reseed", {icon: ICON.breath, onPress: () => { noiseSeed = (Math.random() * 1e6) | 0; changed(true); }, title: "噪声部分（气声、j 的摩擦）换一组随机数"});
const textSw = new Switch(P, "textsw", {value: 0, onChange: () => draw()});   // 0 = 哦鲸鲸，1 = 鲸鲸
brandPlate(P);

for (const [k, ic] of [["longer", "longer"], ["shorter", "shorter"], ["stress", "stress"], ["soft", "soft"],
  ["rise", "rise"], ["fall", "fall"], ["addjin", "plus"], ["toggleo", "oh"]])
  button(P, k, {icon: ICON[ic], onPress: () => op(k)});

button(P, "gen", {icon: ICON.dice, ink: ink.orange, onPress: () => generate(), title: "Enter"});
button(P, "play", {icon: ICON.play, ink: ink.red, onPress: async () => playing ? stopPlay() : play(lastWav || await render()),
  title: "空格；播放中再按一下停止"});
const loopSw = latch(P, "loop", {icon: ICON.loop, value: 0});
const autoSw = latch(P, "auto", {icon: ICON.auto, value: 1, title: "改完自动播放"});

// ---------- 长条屏：波形 + 播放进度 + 电平 ----------
const sc = $("strip"), sg = sc.getContext("2d");
let SW = 600, SH = 80;
function resizeStrip() {                      // 同主屏：固定逻辑宽度 470，整体缩放
  const r = sc.getBoundingClientRect(), dpr = window.devicePixelRatio || 1, k = r.width / 470;
  SW = 470; SH = r.height / k;
  sc.width = Math.round(r.width * dpr); sc.height = Math.round(r.height * dpr);
  sg.setTransform(dpr * k, 0, 0, dpr * k, 0, 0);
  drawStrip();
}
function drawStrip() {
  const ink = "#1f3f63", dim = "rgba(31,63,99,.35)", f = Math.max(10, SH * 0.2);
  sg.clearRect(0, 0, SW, SH);
  sg.font = `600 ${f * 0.9}px Orbitron, "Share Tech Mono", monospace`;
  sg.textBaseline = "middle";
  // 左边：状态灯
  const dot = (x, y, on, col) => { sg.beginPath(); sg.arc(x, y, f * 0.32, 0, 7); sg.fillStyle = on ? col : dim; sg.fill(); };
  dot(f * 0.8, SH * 0.32, modelReady, "#2f9a3a"); sg.fillStyle = ink; sg.fillText("MODEL", f * 1.4, SH * 0.32);
  dot(f * 0.8, SH * 0.68, !!playing, "#d8432c"); sg.fillText("PLAY", f * 1.4, SH * 0.68);
  // 中间：波形（每列取最大振幅）
  const x0 = f * 6.2, x1 = SW - f * 2.2, mid = SH / 2;
  sg.strokeStyle = dim; sg.beginPath(); sg.moveTo(x0, mid); sg.lineTo(x1, mid); sg.stroke();
  if (lastWav) {
    const n = Math.max(1, Math.floor(x1 - x0)), k = lastWav.length / n, gain = 10 ** (volDb / 20);
    sg.fillStyle = ink;
    for (let i = 0; i < n; i++) {
      let m = 0;
      for (let j = Math.floor(i * k), e = Math.floor((i + 1) * k); j < e; j += 4) m = Math.max(m, Math.abs(lastWav[j]));
      const h = Math.min(1, m * gain) * SH * 0.42;
      sg.fillRect(x0 + i, mid - h, 1, Math.max(1, 2 * h));
    }
    if (playing) {
      const t = (audio.currentTime - playing.t0) / (lastWav.length / META.sr);
      if (t >= 0 && t <= 1) { sg.fillStyle = "#d8432c"; sg.fillRect(x0 + t * (x1 - x0) - 1, SH * 0.08, 2, SH * 0.84); }
    }
  }
  // 右边：电平条
  const db = 20 * Math.log10(Math.max(level, 1e-6)), lv = Math.max(0, Math.min(1, (db + 42) / 42));
  const bx = SW - f * 1.4, bw = f * 0.7, by = SH * 0.12, bh = SH * 0.76;
  sg.fillStyle = dim; sg.fillRect(bx, by, bw, bh);
  sg.fillStyle = lv > 0.85 ? "#d8432c" : ink; sg.fillRect(bx, by + bh * (1 - lv), bw, bh * lv);
}

document.addEventListener("keydown", e => {
  if (e.target.closest?.(".knob, .slider")) return;
  if (e.code === "Space") { e.preventDefault(); playing ? stopPlay() : play(lastWav); }
  else if ((e.ctrlKey || e.metaKey) && (e.code === "KeyY" || e.shiftKey && e.code === "KeyZ")) { e.preventDefault(); redo(); }
  else if ((e.ctrlKey || e.metaKey) && e.code === "KeyZ") { e.preventDefault(); undo(); }
  else if (e.code === "ArrowLeft") moveSel(-1);
  else if (e.code === "ArrowRight") moveSel(1);
  else if (e.code === "Enter" && e.target.tagName !== "BUTTON") generate();
});
document.addEventListener("keyup", e => { if (e.code === "Space" && !e.target.closest?.(".knob, .slider")) e.preventDefault(); });
window.addEventListener("resize", () => { fit(panelEl); resize(); resizeStrip(); });

// ---------- 启动 ----------
let loadMsg = "LOADING MODEL ...";
resize(); resizeStrip();
document.fonts.ready.then(() => { draw(); drawStrip(); });     // 画布上的字要等字体载入后重画
(async () => {
  try {
    eng = await Engine.load(ort, "./models/");
    META = eng.meta;
    modelReady = true;
    const {units: us} = await eng.generate({mood: "开心", intensity: 3, text: "哦津津", temp: 1, seed: 7});
    units = us; base = clone(us); refit(); draw(); await render(); drawStrip();
  } catch (err) {
    console.error(err);
    loadMsg = "模型没有加载成功：" + (err.message || err) + "（models/ 里需要 meta.json、perform_dec.onnx、renderer.onnx）";
    draw();
  }
})();
