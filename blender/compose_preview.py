"""按布局把会动的零件叠到底图上，拼一张整机预览（检查对位和光影用）。"""
import json, sys
from pathlib import Path
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
F = ROOT / "blender" / "_frames" / "panel"
L = json.loads((ROOT / "app" / "src" / "layout.json").read_text(encoding="utf-8"))
bg = Image.open(F / "panel.png").convert("RGBA")
knob_frames = sorted((F / "knob").glob("*.png"))
KNOB_D, KNOB_FRAME, DOME_R, PILL_INSET = 180, 290, 40, 18


def put(img, cx, cy, scale=1.0):
    if scale != 1:
        img = img.resize((round(img.width * scale), round(img.height * scale)), Image.LANCZOS)
    bg.alpha_composite(img, (round(cx - img.width / 2), round(cy - img.height / 2)))


for it in L["items"]:
    t = it["t"]
    if t == "knob":
        cx, cy = (it["cx"], it["cy"]) if it.get("free") else (it["x"] + it["w"] / 2, it["y"] + it["h"] / 2 + (0 if it["y"] < 100 else 8))
        put(Image.open(knob_frames[len(knob_frames) // 2]).convert("RGBA"), cx, cy, it["d"] / KNOB_D)
    elif t == "button":
        top = it["y"] < 100
        put(Image.open(F / "dome_up.png").convert("RGBA"), it["x"] + it["w"] / 2, it["y"] + it["h"] / 2 - (0 if top else 12))
    elif t == "pill":
        put(Image.open(F / "pill_up.png").convert("RGBA"), it["x"] + it["w"] / 2, it["y"] + it["h"] / 2)
    elif t == "slider":
        put(Image.open(F / "thumb.png").convert("RGBA"), it["x"] + it["w"] / 2, it["y"] + it["h"] * 0.4)
bg.convert("RGB").save(sys.argv[1] if len(sys.argv) > 1 else ROOT / "app" / "test" / "shots" / "compose.png")
