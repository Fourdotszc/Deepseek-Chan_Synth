// 面板：底图 + 会动的零件。位置全部来自 layout.json（设计像素），几何规则与 blender/render_panel.py 一致。
import L from "./layout.json";

export const LAYOUT = L;
const SKIN = "/skin/";
const KNOB_D = 180, KNOB_FRAME = 340, KNOB_FRAMES = 64, KNOB_COLS = 8;
const DOME_RT = 28, DOME_RB = 48, DOME_FRAME = 2 * DOME_RB + 100;   // 圆键：顶面半径、底边半径、贴图边长
const PILL_RT = 50, PILL_RB = 74, PILL_PAD = 100, PILL_INSET = 16;
const SLOT_W = 22, THUMB_W = 148, THUMB_H = 118;          // 滑块帽贴图（横向小药丸鼓包）
const SW_INSET = 6, SW_FRAMES = 12, SW_KNOB_R = 32;           // 切换开关贴图：比格子每边缩进、帧数、圆钮半径
const SWEEP = 270;

for (const n of ["dome_down", "pill_down"]) new Image().src = `${SKIN}${n}.webp`;
new Image().src = `${SKIN}lamp_on.webp`;

export const item = id => L.items.find(i => i.id === id);
const isTop = it => it.y < 100;          // 顶排：字印在格子上方

function abs(parent, cls, x, y, w, h, tag = "div") {
  const el = document.createElement(tag);
  el.className = cls;
  Object.assign(el.style, {left: x + "px", top: y + "px", width: w + "px", height: h + "px"});
  parent.appendChild(el);
  return el;
}

/** 印在面板上的字 */
export function print(parent, text, x, y, cls = "", align = "center") {
  const el = abs(parent, "print " + cls, x, y, 0, 0);
  el.textContent = text;
  el.dataset.align = align;
  return el;
}

function labelFor(parent, it) {
  if (it.t === "button") print(parent, it.label, it.x + it.w / 2, it.y + it.h - 20, "small");   // 字印在格子底部
}

/** 圆键 / 长键。opts: {icon, ink, onPress, title}；返回按钮元素（带 ledEl 时有灯） */
export function button(parent, id, opts = {}) {
  const it = item(id), pill = it.t === "pill";
  let cx, cy, fw, fh;
  if (pill) {
    cx = it.x + it.w / 2; cy = it.y + it.h / 2; fw = 2 * PILL_RB + PILL_PAD; fh = it.h - 2 * PILL_INSET + PILL_PAD;
  } else {
    cx = it.x + it.w / 2; cy = it.y + it.h / 2 - 12; fw = fh = DOME_FRAME;
  }
  // 点击区域 = 整个格子
  const b = abs(parent, `btn ${pill ? "pill" : "dome"}`, it.x, it.y, it.w, it.h, "button");
  const sp = abs(b, "sprite", cx - it.x - fw / 2, cy - it.y - fh / 2, fw, fh, "span");
  const name = pill ? "pill" : "dome";
  sp.style.setProperty("--up", `url(${SKIN}${name}_up.webp)`);
  sp.style.setProperty("--down", `url(${SKIN}${name}_down.webp)`);
  // 印字 / 图标落在平顶上
  const tw = pill ? 2 * PILL_RT : 2 * DOME_RT, th = pill ? it.h - 2 * PILL_INSET - 2 * (PILL_RB - PILL_RT) : 2 * DOME_RT;
  const face = abs(b, "face", cx - it.x - tw / 2, cy - it.y - th / 2, tw, th, "span");
  face.innerHTML = (opts.icon ? `<span class="icon"${opts.ink ? ` style="color:${opts.ink}"` : ""}>${opts.icon}</span>` : "")
    + (pill ? `<span class="plab">${it.label}</span>` : "");
  b.setAttribute("aria-label", it.label);
  if (opts.title) b.title = opts.title;
  b.addEventListener("click", () => opts.onPress?.());
  labelFor(parent, it);
  return b;
}

/** 外框上的灯（灯孔和暗着的灯罩在底图里，这里只叠亮起来的样子）。加 / 去掉 class "on" */
export function lamp(parent, id) {
  const ld = L.leds.find(l => l.id === id), r = 12;
  return abs(parent, "lamp", ld.x - r, ld.y - r, 2 * r, 2 * r, "span");
}

/** 带灯的开关键：按一下切换，外框上对应的灯亮 = 开 */
export function latch(parent, id, opts = {}) {
  const lp = lamp(parent, id);
  const api = {value: opts.value || 0, set(v) { api.value = v; lp.classList.toggle("on", !!v); b.setAttribute("aria-pressed", String(!!v)); }};
  const b = button(parent, id, {...opts, onPress: () => { api.set(api.value ? 0 : 1); opts.onChange?.(api.value); }});
  api.set(api.value);
  return api;
}

/** 数值控件的公共部分：拖动 / 滚轮 / 方向键 / 双击复位 */
class Control {
  init(opts) {
    Object.assign(this, {min: 0, max: 1, step: 0.01, fmt: v => v.toFixed(1)}, opts);
    if (this.steps) { this.min = 0; this.max = this.steps.length - 1; this.step = 1; }
    this.def ??= this.value;
  }
  norm(v) { return this.log ? Math.log(v / this.min) / Math.log(this.max / this.min) : (v - this.min) / (this.max - this.min); }
  denorm(t) { return this.log ? this.min * (this.max / this.min) ** t : this.min + t * (this.max - this.min); }
  text(v) { return this.steps ? this.steps[v] : this.fmt(v); }
  set(v, emit = true) {
    v = Math.min(this.max, Math.max(this.min, Math.round(v / this.step) * this.step));
    const changed = v !== this.value;
    this.value = v;
    this.show(this.norm(v));
    const txt = this.text(v);
    if (this.valEl) this.valEl.textContent = txt;
    this.el.setAttribute("aria-valuenow", v);
    this.el.setAttribute("aria-valuetext", txt);
    if (emit && changed) this.onInput?.(v);
    return changed;
  }
  commit() { this.onChange?.(this.value); }
  nudge(d) {
    return this.steps ? this.set(this.value + d) : this.set(this.denorm(Math.min(1, Math.max(0, this.norm(this.value) + d * 0.025))));
  }
  bind(dragPx = 180) {
    const el = this.el;
    el.tabIndex = 0;
    el.setAttribute("role", "slider");
    el.setAttribute("aria-label", this.label);
    let y0 = null, t0 = 0, moved = false;
    el.addEventListener("pointerdown", e => {
      el.setPointerCapture(e.pointerId); el.focus();
      moved = this.jump ? this.jump(e) : false;      // 滑块：点在槽上别处，帽子直接跳过去
      y0 = e.clientY; t0 = this.norm(this.value);
    });
    el.addEventListener("pointermove", e => {
      if (y0 === null) return;
      const fine = e.shiftKey ? 0.25 : 1;
      if (this.set(this.denorm(Math.min(1, Math.max(0, t0 + (y0 - e.clientY) / (this.dragPx?.() ?? dragPx) * fine))))) moved = true;
    });
    const up = () => { if (y0 === null) return; y0 = null; if (moved) this.commit(); };
    el.addEventListener("pointerup", up);
    el.addEventListener("pointercancel", up);
    el.addEventListener("dblclick", () => { if (this.set(this.def)) this.commit(); });
    let wt = 0;
    el.addEventListener("wheel", e => {
      e.preventDefault();
      if (this.nudge(e.deltaY < 0 ? 1 : -1)) { clearTimeout(wt); wt = setTimeout(() => this.commit(), 250); }
    }, {passive: false});
    el.addEventListener("keydown", e => {
      const d = {ArrowUp: 1, ArrowRight: 1, ArrowDown: -1, ArrowLeft: -1}[e.key];
      if (!d) return;
      e.preventDefault(); e.stopPropagation();
      if (this.nudge(d)) this.commit();
    });
  }
}

/** 脊形旋钮（64 帧序列，8×8 拼图） */
export class Knob extends Control {
  constructor(parent, id, opts) {
    super();
    const it = item(id);
    this.init({label: it.label, ...opts});
    const cx = it.free ? it.cx : it.x + it.w / 2, cy = it.free ? it.cy : it.y + it.h / 2 + (isTop(it) ? 0 : 8);
    const f = it.d / KNOB_D * KNOB_FRAME;
    this.el = it.free ? abs(parent, "knob", cx - it.d / 2 - 10, cy - it.d / 2 - 10, it.d + 20, it.d + 20)
      : abs(parent, "knob", it.x, it.y, it.w, it.h);
    const ox = parseFloat(this.el.style.left), oy = parseFloat(this.el.style.top);
    const ring = it.d * (it.free ? 1.26 : 1.15);                             // 旋钮外圈一道细印刷圆环
    abs(this.el, "kring", cx - ox - ring / 2, cy - oy - ring / 2, ring, ring, "span");
    this.img = abs(this.el, "kimg", cx - ox - f / 2, cy - oy - f / 2, f, f, "span");
    if (it.free) {
      print(parent, it.label, it.readout.x, it.readout.y - 20, "rlab", "left");
      this.valEl = abs(parent, "readout", it.readout.x + 6, it.readout.y + 6, it.readout.w - 12, it.readout.h - 12);
    } else if (isTop(it)) {
      labelFor(parent, it);
    } else {
      print(parent, it.label, it.x + 18, it.y + 28, "klab", "left");
      this.valEl = abs(parent, "kval", it.x, it.y + it.h - 30, it.w, 24);
    }
    this.set(this.value, false);
    this.bind();
  }
  show(t) {
    const i = Math.round(t * (KNOB_FRAMES - 1)), c = i % KNOB_COLS, r = Math.floor(i / KNOB_COLS);
    this.img.style.backgroundPosition = `${c / (KNOB_COLS - 1) * 100}% ${r / (KNOB_COLS - 1) * 100}%`;
  }
}

/** 竖滑块：沿槽拖动，点槽直接跳到位置 */
export class Slider extends Control {
  constructor(parent, id, opts) {
    super();
    const it = item(id);
    this.init({label: it.label, ...opts});
    this.el = abs(parent, "slider", it.x, it.y, it.w, it.h);
    const sy = 56, sh = it.h - 96;
    this.y0 = sy + 10; this.y1 = sy + sh - 10;           // 帽子中心的上下极限（格子内坐标）
    this.thumb = abs(this.el, "thumb", it.w / 2 - THUMB_W / 2, 0, THUMB_W, THUMB_H, "span");
    print(parent, it.label, it.x + it.w / 2, it.y + 30, "slab");
    this.valEl = abs(parent, "sval", it.x, it.y + it.h - 32, it.w, 22);
    this.dragPx = () => (this.y1 - this.y0) * this.el.getBoundingClientRect().height / it.h;
    this.jump = e => {
      const r = this.el.getBoundingClientRect(), y = (e.clientY - r.top) * it.h / r.height;
      return Math.abs(y - this.pos) > 34 && this.set(this.denorm(1 - (y - this.y0) / (this.y1 - this.y0)));
    };
    this.set(this.value, false);
    this.bind();
  }
  show(t) {
    this.pos = this.y1 - t * (this.y1 - this.y0);
    this.thumb.style.top = this.pos - THUMB_H / 2 + "px";
  }
}

/** 切换开关：凹进去的药丸轨道 + 深色圆钮，左 = a（value 0），右 = b（value 1）。外框上两盏灯指示当前档位 */
export class Switch {
  constructor(parent, id, opts = {}) {
    const it = item(id), tr = it.track;
    Object.assign(this, {value: 0}, opts);
    this.el = abs(parent, "switch", it.x, it.y, it.w, it.h);
    this.el.tabIndex = 0;
    this.el.setAttribute("role", "switch");
    this.el.setAttribute("aria-label", `${it.label}：${it.a} / ${it.b}`);
    const cx = it.w / 2, k = (tr.w - tr.h) / 2;
    this.cy = it.h / 2 + tr.dy;
    // 整个开关（边沿、凹槽、分色槽底、圆钮）是 12 帧渲染图，圆钮从左滑到右
    this.img = abs(this.el, "swimg", SW_INSET, SW_INSET, it.w - 2 * SW_INSET, it.h - 2 * SW_INSET, "span");
    // 当前档位的名字印在槽里圆钮没占的那一段
    const left = cx - k - tr.h / 2, right = cx + k + tr.h / 2;
    this.spots = [[cx - k + SW_KNOB_R, right], [left, cx + k - SW_KNOB_R]];
    this.names = [it.a, it.b];
    this.txt = abs(this.el, "swtext", 0, this.cy - 16, 0, 32, "span");
    this.frame = 0;
    this.lampA = lamp(parent, "sw_a"); this.lampB = lamp(parent, "sw_b");
    let x0 = null;
    this.el.addEventListener("pointerdown", e => { this.el.setPointerCapture(e.pointerId); x0 = e.clientX; });
    this.el.addEventListener("pointerup", e => {
      if (x0 === null) return;
      const dx = e.clientX - x0; x0 = null;
      this.toggle(Math.abs(dx) > 6 ? (dx > 0 ? 1 : 0) : 1 - this.value);
    });
    this.el.addEventListener("keydown", e => {
      const v = {ArrowLeft: 0, ArrowRight: 1, " ": 1 - this.value, Enter: 1 - this.value}[e.key];
      if (v === undefined) return;
      e.preventDefault(); e.stopPropagation(); this.toggle(v);
    });
    this.set(this.value);
  }
  toggle(v) { if (v !== this.value) { this.set(v, true); this.onChange?.(v); } }
  show(f) { this.frame = f; this.img.style.backgroundPosition = `0 ${f / (SW_FRAMES - 1) * 100}%`; }
  set(v, animate = false) {
    this.value = v;
    const to = v ? SW_FRAMES - 1 : 0;
    cancelAnimationFrame(this.raf);
    if (animate) {                                          // 逐帧滑过去，约 0.18 秒
      const from = this.frame, t0 = performance.now();
      const step = now => {
        const t = Math.min(1, (now - t0) / 180), e = t < .5 ? 2 * t * t : 1 - (-2 * t + 2) ** 2 / 2;
        this.show(Math.round(from + (to - from) * e));
        if (t < 1) this.raf = requestAnimationFrame(step);
      };
      this.raf = requestAnimationFrame(step);
    } else this.show(to);
    const [a, b] = this.spots[v];
    Object.assign(this.txt.style, {left: a + "px", width: b - a + "px"});
    this.txt.textContent = this.names[v];
    this.txt.classList.toggle("b", !!v);
    this.lampA.classList.toggle("on", !v); this.lampB.classList.toggle("on", !!v);
    this.el.setAttribute("aria-checked", String(!!v));
  }
}

/** 角色线稿印在外框上：只露在铝框上，按键区和机身外面的部分裁掉（裁剪路径 = 外框外形 − 按键区） */
export function brandPlate(parent) {
  const b = L.body, a = L.art, r = b.r;
  const its = L.items.filter(i => !i.free);
  const hx0 = Math.min(...its.map(i => i.x)) - 4.5 - b.x, hy0 = Math.min(...its.map(i => i.y)) - 4.5 - b.y;
  const hx1 = Math.max(...its.map(i => i.x + i.w)) + 4.5 - b.x, hy1 = Math.max(...its.map(i => i.y + i.h)) + 4.5 - b.y;
  const w = b.w, h = b.h;
  const outer = `M${r},0 H${w - r} A${r},${r} 0 0 1 ${w},${r} V${h - r} A${r},${r} 0 0 1 ${w - r},${h} H${r} A${r},${r} 0 0 1 0,${h - r} V${r} A${r},${r} 0 0 1 ${r},0 Z`;
  const hole = `M${hx0},${hy0} H${hx1} V${hy1} H${hx0} Z`;
  const box = abs(parent, "artprint", b.x, b.y, w, h);
  box.style.clipPath = `path(evenodd, "${outer} ${hole}")`;
  const img = abs(box, "", a.x - b.x, a.y - b.y, a.w, a.w * 1241 / 1200, "img");
  img.src = "/skin/mascot_line.webp";
  img.alt = "";
  img.draggable = false;
  return box;
}

/** 面板上嵌着的显示窗（主屏 / 长条屏）：返回放画布的玻璃层 */
export function windowGlass(parent, id) {
  const it = item(id), ins = 22;
  const g = abs(parent, "glass", it.x + ins, it.y + ins, it.w - 2 * ins, it.h - 2 * ins);
  return g;
}

/** 按窗口大小整体等比缩放面板 */
export function fit(panel) {
  const s = Math.min((innerWidth - 16) / L.W, (innerHeight - 16) / L.H);
  panel.style.transform = `scale(${s})`;
  panel.style.width = L.W + "px"; panel.style.height = L.H + "px";
  panel.parentElement.style.width = L.W * s + "px";
  panel.parentElement.style.height = L.H * s + "px";
  return s;
}
