"""把角色线稿（白底黑线，blender/art/mascot_lineart.webp）做成印在外框上的图案 → app/public/skin/mascot_line.webp
线条颜色由这里决定（深藏青），透明度按线条深浅，前端再整体调不透明度。"""
from pathlib import Path
import numpy as np
from PIL import Image

HERE = Path(__file__).resolve().parent
src = Image.open(HERE / "art" / "mascot_lineart.webp").convert("L")
W = 1200                                   # 界面上最大显示约 1100 设计像素，够用
src = src.resize((W, round(src.height * W / src.width)), Image.LANCZOS)
g = np.asarray(src).astype(np.float32) / 255
alpha = np.clip((0.92 - g) / 0.6, 0, 1)    # 白底全透明，黑线不透明，抗锯齿边缘保留
rgb = np.array([22, 42, 74], np.float32)   # 深藏青
out = np.dstack([np.broadcast_to(rgb, g.shape + (3,)), alpha * 255]).astype(np.uint8)
dst = HERE.parent / "app" / "public" / "skin"
dst.mkdir(parents=True, exist_ok=True)
Image.fromarray(out, "RGBA").save(dst / "mascot_line.webp", quality=90, method=6)
print(src.size)
