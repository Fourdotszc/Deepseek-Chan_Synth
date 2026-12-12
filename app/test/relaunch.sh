#!/bin/sh
# 开发用：重新编译（不打安装包）并用远程调试端口启动，等页面就绪
cd "$(dirname "$0")/.."
taskkill //IM deepseek-chan-synth.exe //F >/dev/null 2>&1
npx tauri build --no-bundle 2>&1 | grep -E "error|warning: unused" | head -5
(cd src-tauri/target/release && WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS="--remote-debugging-port=9222" ./deepseek-chan-synth.exe > /dev/null 2>&1 &)
for i in $(seq 1 20); do curl -s http://127.0.0.1:9222/json >/dev/null && break; sleep 1; done
sleep 3
