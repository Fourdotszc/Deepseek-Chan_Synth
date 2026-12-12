// 开发用：通过 WebView2 远程调试端口给桌面程序截图 / 执行脚本 / 读控制台
// 用法：node test/cdp.mjs shot out.png | eval "表达式"
import {writeFileSync} from "node:fs";
const [cmd, arg] = process.argv.slice(2);
const pages = await (await fetch("http://127.0.0.1:9222/json")).json();
const page = pages.find(p => p.type === "page");
const ws = new WebSocket(page.webSocketDebuggerUrl);
let id = 0; const wait = {}; const logs = [];
ws.onmessage = e => { const m = JSON.parse(e.data); if (m.id && wait[m.id]) { wait[m.id](m); delete wait[m.id]; }
  else if (m.method === "Runtime.consoleAPICalled" || m.method === "Runtime.exceptionThrown") logs.push(JSON.stringify(m.params).slice(0, 400)); };
await new Promise(r => ws.onopen = r);
const send = (method, params = {}) => new Promise(r => { wait[++id] = r; ws.send(JSON.stringify({id, method, params})); });
await send("Runtime.enable");
if (process.argv[4]) {  // 第三个参数 "宽x高"：模拟窗口尺寸
  const [w, h] = process.argv[4].split("x").map(Number);
  await send("Emulation.setDeviceMetricsOverride", {width: w, height: h, deviceScaleFactor: 1, mobile: false});
  await new Promise(r => setTimeout(r, 500));
}
if (cmd === "shot") {
  const r = await send("Page.captureScreenshot", {format: "png"});
  writeFileSync(arg, Buffer.from(r.result.data, "base64")); console.log("saved", arg);
} else if (cmd === "space") {  // 真实按键事件：空格按下 + 抬起
  for (const type of ["keyDown", "keyUp"]) await send("Input.dispatchKeyEvent", {type, key: " ", code: "Space", windowsVirtualKeyCode: 32, text: type === "keyDown" ? " " : undefined});
  console.log("space sent");
} else if (cmd === "eval") {
  const r = await send("Runtime.evaluate", {expression: arg, awaitPromise: true, returnByValue: true});
  console.log(JSON.stringify(r.result.result?.value ?? r.result));
}
await new Promise(r => setTimeout(r, 300));
if (logs.length) console.log("console:", logs.join("\n"));
ws.close();
