"""界面字体做子集：只保留界面上用得到的字，打包进程序后很小。

python python/subset_fonts.py <字体源文件夹>      （需要 fonttools 和 brotli：pip install fonttools brotli）

字体源文件夹里放（都是 SIL OFL 1.1 开源字体）：
  SmileySans-Oblique.woff2   得意黑     https://github.com/atelier-anchor/smiley-sans （npm @fontsource/smiley-sans）
  Orbitron-var.woff2         Orbitron   https://fonts.google.com/specimen/Orbitron
  ShareTechMono.woff2        Share Tech Mono  https://fonts.google.com/specimen/Share+Tech+Mono
输出到 app/public/fonts/。界面文字改了以后重新运行一次（没收进子集的字会退回系统字体显示）。
"""
import re
import sys
from pathlib import Path

from fontTools import subset

ROOT = Path(__file__).resolve().parents[1]
SRC = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "fonts-src"
OUT = ROOT / "app" / "public" / "fonts"

# 界面上出现的所有字：源码里的字符串 + 布局文件 + 页面
text = ""
for p in list((ROOT / "app" / "src").rglob("*.js")) + [ROOT / "app" / "src" / "layout.json", ROOT / "app" / "index.html", ROOT / "app" / "src" / "style.css"]:
    text += p.read_text(encoding="utf-8")
cjk = set(re.findall(r"[^\x00-\x7f]", text))
ascii_ = {chr(c) for c in range(0x20, 0x7f)}
extra = set("×÷±–—·…‥：，。、；！？（）《》“”‘’「」【】▸▶■●○%°")
chars = "".join(sorted(cjk | ascii_ | extra))
print(f"子集字符 {len(chars)} 个")


def make(src, dst, text):
    opts = subset.Options()
    opts.flavor = "woff2"
    opts.layout_features = ["*"]
    opts.name_IDs = ["*"]
    opts.notdef_outline = True
    f = subset.load_font(str(src), opts)
    s = subset.Subsetter(opts)
    s.populate(text=text)
    s.subset(f)
    subset.save_font(f, str(dst), opts)
    print(f"{dst.name}: {dst.stat().st_size / 1024:.0f} KB")


OUT.mkdir(parents=True, exist_ok=True)
make(SRC / "SmileySans-Oblique.woff2", OUT / "smiley-sans.woff2", chars)
make(SRC / "Orbitron-var.woff2", OUT / "orbitron.woff2", "".join(sorted(ascii_ | extra)))
make(SRC / "ShareTechMono.woff2", OUT / "share-tech-mono.woff2", "".join(sorted(ascii_ | extra)))
