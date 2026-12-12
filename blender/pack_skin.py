"""把 blender/_frames 里的渲染结果打包成界面用的贴图 → app/public/skin/
  panel.webp              整块面板底图
  knob.webp               脊形旋钮 64 帧，拼成 8×8 一张图
  dome_* / pill_* / thumb 会动的零件
  switch                  切换开关 12 帧
  lamp_on                 外框上亮着的灯"""
from pathlib import Path
from PIL import Image

HERE = Path(__file__).resolve().parent
F, P, OUT = HERE / "_frames", HERE / "_frames" / "panel", HERE.parent / "app" / "public" / "skin"
OUT.mkdir(parents=True, exist_ok=True)
for old in [p for p in OUT.glob("*.webp") if p.name != "mascot_line.webp"]:   # 线稿由 make_logo.py 生成，保留
    old.unlink()
save = lambda im, name, q=92: im.save(OUT / name, quality=q, method=6)

save(Image.open(P / "panel.png").convert("RGBA"), "panel.webp", 93)
frames = sorted((P / "knob").glob("*.png"))
f0 = Image.open(frames[0])
sheet = Image.new("RGBA", (f0.width * 8, f0.height * 8))
for i, f in enumerate(frames):
    sheet.paste(Image.open(f).convert("RGBA"), ((i % 8) * f0.width, (i // 8) * f0.height))
save(sheet, "knob.webp", 90)
for n in ("dome_up", "dome_down", "pill_up", "pill_down", "thumb", "lamp_on"):
    save(Image.open(P / f"{n}.png").convert("RGBA"), f"{n}.webp")
print(sorted(p.name for p in OUT.iterdir()))
# 切换开关：12 帧竖排（圆钮从左滑到右）
sw = sorted((P / "switch").glob("*.png"))
if sw:
    f0 = Image.open(sw[0])
    strip = Image.new("RGBA", (f0.width, f0.height * len(sw)))
    for i, f in enumerate(sw):
        strip.paste(Image.open(f).convert("RGBA"), (0, i * f0.height))
    save(strip, "switch.webp", 92)
    print("开关", len(sw), "帧", f0.size)
