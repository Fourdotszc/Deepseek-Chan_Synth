import {defineConfig} from "vite";

export default defineConfig({
  base: "./",
  clearScreen: false,
  server: {port: 5190, strictPort: true},
  optimizeDeps: {exclude: ["onnxruntime-web"]},
  build: {target: "es2022", chunkSizeWarningLimit: 2000},
});
