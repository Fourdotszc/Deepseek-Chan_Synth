"""按 app/src/layout.json 用 Blender 建整块面板并渲染：
  底图 panel.png（机身 + 分区凸块 + 缝隙 + 凹坑 + 滑槽 + 喇叭孔），以及会动的零件：
  knob/000..063.png（脊形旋钮 64 帧）、dome_up/down（圆键）、pill_up/down（长键）、thumb（滑块帽）。
所有渲染共用同一个平行光，光影方向一致，零件叠到底图上严丝合缝。

"C:/Program Files/Blender Foundation/Blender 5.1/blender.exe" -b -P blender/render_panel.py -- [panel] [knob] [dome] [pill] [thumb] [--preview]
1 个 Blender 单位 = 设计图上 100 像素。
"""
import json, math, sys
from pathlib import Path

import bmesh
import bpy

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "blender" / "_frames" / "panel"
L = json.loads((ROOT / "app" / "src" / "layout.json").read_text(encoding="utf-8"))
ARGS = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
PREVIEW = "--preview" in ARGS
WHAT = [a for a in ARGS if not a.startswith("--")] or ["panel", "knob", "dome", "pill", "thumb", "switch"]
U = 100.0
TOP = 0.24          # 分区凸块顶面高度
REC = 0.12          # 圆键 / 长键凹坑深度

COL = {"body": "#3f7aab", "block": "#5fa3d3", "knob": "#4c93cb", "skirt": "#3c79ad", "line": "#f4e9f2",
       "dome": "#6bb1de", "thumb": "#e8eef5", "slot": "#0e1d31", "window": "#0b1724"}


def srgb(h):
    h = h.lstrip("#")
    c = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    return tuple(v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in c) + (1,)


def P(x, y):
    """设计像素 → Blender 坐标（原点在设计图中心，y 朝上）"""
    return (x - L["W"] / 2) / U, (L["H"] / 2 - y) / U


# ---------- 场景 ----------
def reset_scene(cx, cy, w, h, samples=128, origin=False):
    """相机正对设计图上的矩形 (cx, cy, w, h)（设计像素），1 像素对 1 像素渲染。"""
    for o in list(bpy.data.objects):
        bpy.data.objects.remove(o, do_unlink=True)
    sc = bpy.context.scene
    sc.render.engine = "CYCLES"
    prefs = bpy.context.preferences.addons["cycles"].preferences
    for t in ("OPTIX", "CUDA"):
        try:
            prefs.compute_device_type = t
            break
        except Exception:
            pass
    prefs.get_devices()
    for d in prefs.devices:
        d.use = d.type != "CPU"
    sc.cycles.device = "GPU"
    sc.cycles.samples = 24 if PREVIEW else samples
    sc.cycles.use_denoising = True
    sc.render.film_transparent = True
    sc.render.resolution_x, sc.render.resolution_y = round(w), round(h)
    sc.render.resolution_percentage = 100
    sc.render.image_settings.file_format = "PNG"
    sc.render.image_settings.color_mode = "RGBA"
    sc.view_settings.view_transform = "Standard"
    sc.view_settings.look = "None"
    sc.view_settings.exposure = -0.2

    wd = bpy.data.worlds.get("W") or bpy.data.worlds.new("W")
    sc.world = wd
    wd.use_nodes = True
    bg = wd.node_tree.nodes.get("Background")
    bg.inputs["Color"].default_value = srgb("#a9bccd")
    bg.inputs["Strength"].default_value = 0.7

    cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
    cam.data.type = "ORTHO"
    cam.data.ortho_scale = max(w, h) / U
    x, y = (0, 0) if origin else P(cx, cy)   # 零件放在世界原点渲染
    cam.location = (x, y, 20)
    sc.collection.objects.link(cam)
    sc.camera = cam

    # 平行光：从左上方照下来（方向与位置无关，所有渲染一致）
    sun = bpy.data.objects.new("sun", bpy.data.lights.new("sun", "SUN"))
    sun.data.energy, sun.data.angle = 3.0, math.radians(22)     # 角度大 = 阴影柔
    sun.rotation_euler = (math.radians(50), 0, math.radians(-140))   # 光线斜一些，起伏更明显
    sc.collection.objects.link(sun)
    return sc


def material(name, color, rough=0.66, metal=0.0, coat=0.0, grain=True):
    """哑光塑料：粗糙度高、镜面弱，加一层按世界坐标的细颗粒凹凸（底图和零件上的纹理是连续的）。"""
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    b = nt.nodes.get("Principled BSDF")
    for k, v in (("Base Color", srgb(color)), ("Roughness", rough), ("Metallic", metal), ("Coat Weight", coat),
                 ("Specular IOR Level", 0.32)):
        if k in b.inputs:
            b.inputs[k].default_value = v
    if grain:
        geo = nt.nodes.new("ShaderNodeNewGeometry")
        tex = nt.nodes.new("ShaderNodeTexNoise")
        tex.inputs["Scale"].default_value = 55.0
        tex.inputs["Detail"].default_value = 8.0
        bump = nt.nodes.new("ShaderNodeBump")
        bump.inputs["Strength"].default_value = 0.35
        bump.inputs["Distance"].default_value = 0.003
        nt.links.new(geo.outputs["Position"], tex.inputs["Vector"])
        # 颜色上也加一点细颗粒明暗（降噪会保留颜色细节，纹理才看得出来）
        tex2 = nt.nodes.new("ShaderNodeTexNoise")
        tex2.inputs["Scale"].default_value = 140.0
        tex2.inputs["Detail"].default_value = 4.0
        nt.links.new(geo.outputs["Position"], tex2.inputs["Vector"])
        ramp = nt.nodes.new("ShaderNodeMapRange")
        ramp.inputs["From Min"].default_value, ramp.inputs["From Max"].default_value = 0.3, 0.7
        ramp.inputs["To Min"].default_value, ramp.inputs["To Max"].default_value = 0.94, 1.04
        nt.links.new(tex2.outputs["Fac"], ramp.inputs["Value"])
        mix = nt.nodes.new("ShaderNodeVectorMath")
        mix.operation = "MULTIPLY"
        mix.inputs[0].default_value = srgb(color)[:3]
        nt.links.new(ramp.outputs["Result"], mix.inputs[1])
        nt.links.new(mix.outputs["Vector"], b.inputs["Base Color"])
        nt.links.new(tex.outputs["Fac"], bump.inputs["Height"])
        nt.links.new(bump.outputs["Normal"], b.inputs["Normal"])
    return m


def material_alu(name="alu"):
    """拉丝铝：金属、半哑光，横向拉长的细噪点做出拉丝纹。"""
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    b = nt.nodes.get("Principled BSDF")
    for k, v in (("Base Color", srgb("#4f86bd")), ("Metallic", 1.0), ("Roughness", 0.38)):   # 蓝色阳极氧化铝
        b.inputs[k].default_value = v
    if "Anisotropic" in b.inputs:
        b.inputs["Anisotropic"].default_value = 0.5
    geo = nt.nodes.new("ShaderNodeNewGeometry")
    sc = nt.nodes.new("ShaderNodeVectorMath")
    sc.operation = "MULTIPLY"
    sc.inputs[1].default_value = (0.03, 6.0, 1.0)          # x 方向拉长 = 横向拉丝
    nt.links.new(geo.outputs["Position"], sc.inputs[0])
    tex = nt.nodes.new("ShaderNodeTexNoise")
    tex.inputs["Scale"].default_value = 60.0
    tex.inputs["Detail"].default_value = 10.0
    nt.links.new(sc.outputs["Vector"], tex.inputs["Vector"])
    bump = nt.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.25
    bump.inputs["Distance"].default_value = 0.002
    nt.links.new(tex.outputs["Fac"], bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], b.inputs["Normal"])
    tint = nt.nodes.new("ShaderNodeMapRange")
    tint.inputs["To Min"].default_value, tint.inputs["To Max"].default_value = 0.93, 1.05
    nt.links.new(tex.outputs["Fac"], tint.inputs["Value"])
    mul = nt.nodes.new("ShaderNodeVectorMath")
    mul.operation = "MULTIPLY"
    mul.inputs[0].default_value = srgb("#4f86bd")[:3]
    nt.links.new(tint.outputs["Result"], mul.inputs[1])
    nt.links.new(mul.outputs["Vector"], b.inputs["Base Color"])
    rough = nt.nodes.new("ShaderNodeMapRange")
    rough.inputs["To Min"].default_value, rough.inputs["To Max"].default_value = 0.28, 0.42
    nt.links.new(tex.outputs["Fac"], rough.inputs["Value"])
    nt.links.new(rough.outputs["Result"], b.inputs["Roughness"])
    return m


def catcher(z):
    bpy.ops.mesh.primitive_plane_add(size=80, location=(0, 0, z))
    bpy.context.active_object.is_shadow_catcher = True


def arc(cx, cz, r, a0, a1, n=8):
    return [(cx + r * math.cos(math.radians(a0 + (a1 - a0) * i / n)), cz + r * math.sin(math.radians(a0 + (a1 - a0) * i / n)))
            for i in range(n + 1)]


def face_up(bm):
    """开口网格（只有顶面）自动算法线时可能朝里：统一翻成朝上，否则光影会反，凸起看成凹坑。"""
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    if sum(f.normal.z * f.calc_area() for f in bm.faces) < 0:
        bmesh.ops.reverse_faces(bm, faces=bm.faces)


def lathe(name, prof, mat, segs=128, loc=(0, 0, 0), up=False):
    me = bpy.data.meshes.new(name)
    bm = bmesh.new()
    rings = []
    for r, z in prof:
        if r < 1e-6:
            rings.append([bm.verts.new((0, 0, z))])
        else:
            rings.append([bm.verts.new((r * math.cos(2 * math.pi * i / segs), r * math.sin(2 * math.pi * i / segs), z)) for i in range(segs)])
    for a, b in zip(rings, rings[1:]):
        for i in range(segs):
            j = (i + 1) % segs
            if len(a) == 1:
                bm.faces.new((a[0], b[i], b[j]))
            elif len(b) == 1:
                bm.faces.new((a[i], b[0], a[j]))
            else:
                bm.faces.new((a[i], b[i], b[j], a[j]))
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-6)
    face_up(bm) if up else bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(me)
    bm.free()
    me.polygons.foreach_set("use_smooth", [True] * len(me.polygons))
    o = bpy.data.objects.new(name, me)
    o.location = loc
    o.data.materials.append(mat)
    bpy.context.scene.collection.objects.link(o)
    return o


def rrect(name, w, h, rc, z0, H, bevel, mat, loc=(0, 0), segs=6, n=12):
    """圆角矩形挤出块（单位：Blender 单位），只把顶边倒圆。"""
    rc = min(rc, w / 2 - 1e-4, h / 2 - 1e-4)
    pts = []
    for cx, cy, a0 in ((w / 2 - rc, h / 2 - rc, 0), (-w / 2 + rc, h / 2 - rc, 90), (-w / 2 + rc, -h / 2 + rc, 180), (w / 2 - rc, -h / 2 + rc, 270)):
        for i in range(n + 1):
            a = math.radians(a0 + 90 * i / n)
            pts.append((cx + rc * math.cos(a), cy + rc * math.sin(a)))
    me = bpy.data.meshes.new(name)
    bm = bmesh.new()
    vs = [bm.verts.new((x, y, z0)) for x, y in pts]
    f = bm.faces.new(vs)
    ext = bmesh.ops.extrude_face_region(bm, geom=[f])
    for v in ext["geom"]:
        if isinstance(v, bmesh.types.BMVert):
            v.co.z += H
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-6)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(me)
    bm.free()
    o = bpy.data.objects.new(name, me)
    o.location = (loc[0], loc[1], 0)
    bpy.context.scene.collection.objects.link(o)
    if bevel:
        m = o.modifiers.new("bevel", "BEVEL")
        m.width, m.segments, m.limit_method, m.angle_limit = bevel, segs, "ANGLE", math.radians(40)
    me.polygons.foreach_set("use_smooth", [True] * len(me.polygons))
    if mat:
        o.data.materials.append(mat)
    return o


def stadium(name, R, Lh, base, H, mat, p=2.3, N=128, rings=40):
    """药丸形鼓包：两头半圆、中间直，顶面按超椭圆从中线一直平滑地弯到边缘。"""
    me = bpy.data.meshes.new(name)
    bm = bmesh.new()
    loops = []
    for k in range(rings + 1):
        t = 0.002 + (1 - 0.002) * k / rings
        r, z = t * R, base + H * max(0.0, 1 - t ** p) ** (1 / p)
        pts = [(r * math.cos(math.radians(180 * i / (N // 2))), Lh / 2 + r * math.sin(math.radians(180 * i / (N // 2)))) for i in range(N // 2 + 1)]
        pts += [(r * math.cos(math.radians(180 + 180 * i / (N // 2))), -Lh / 2 + r * math.sin(math.radians(180 + 180 * i / (N // 2)))) for i in range(N // 2 + 1)]
        loops.append([bm.verts.new((x, y, z)) for x, y in pts])
    n = len(loops[0])
    bm.faces.new(loops[0])
    for a, b in zip(loops, loops[1:]):
        for i in range(n):
            j = (i + 1) % n
            bm.faces.new((a[i], b[i], b[j], a[j]))
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-7)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(me)
    bm.free()
    me.polygons.foreach_set("use_smooth", [True] * len(me.polygons))
    o = bpy.data.objects.new(name, me)
    o.data.materials.append(mat)
    bpy.context.scene.collection.objects.link(o)
    return o


def cut(target, cutter):
    m = target.modifiers.new("cut", "BOOLEAN")
    m.object, m.operation, m.solver = cutter, "DIFFERENCE", "EXACT"
    cutter.hide_render = True
    cutter.hide_viewport = True


def finalize(o, angle=30):
    """应用修改器（倒角、挖坑），再按角度平滑：平面保持平，倒角保持圆，不会出现大片明暗瑕疵。"""
    bpy.ops.object.select_all(action="DESELECT")
    o.select_set(True)
    bpy.context.view_layer.objects.active = o
    for m in list(o.modifiers):
        bpy.ops.object.modifier_apply(modifier=m.name)
    try:
        bpy.ops.mesh.customdata_custom_splitnormals_clear()
    except Exception:
        pass
    bpy.ops.object.shade_smooth_by_angle(angle=math.radians(angle))


def render(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    bpy.context.scene.render.filepath = str(path)
    bpy.ops.render.render(write_still=True)


# ---------- 由布局推出的几何（前端 src/panel.js 用同样的规则） ----------
def dome_center(it):
    top = it["y"] < 100   # 顶排：字印在格子上方，圆键居中
    return it["x"] + it["w"] / 2, it["y"] + it["h"] / 2 - (0 if top else 12)


DOME_R = 40        # 圆键半径（像素），凹坑半径 = DOME_R + 5
PILL_INSET = 18    # 长键凹坑离格子边
SLOT_W = 22
SW_DEPTH = 0.08                                    # 切换开关轨道的凹陷深度
LAMP_R, LENS_R = 11, 8                             # 外框上灯孔半径、灯罩半径（像素）


def slot_rect(it):
    return it["x"] + it["w"] / 2 - SLOT_W / 2, it["y"] + 56, SLOT_W, it["h"] - 96


# ---------- 底图 ----------
def do_panel():
    reset_scene(L["W"] / 2, L["H"] / 2, L["W"], L["H"], samples=256)
    catcher(-0.55)
    mb, mk = material("body", COL["body"]), material("block", COL["block"])
    mslot, mwin = material("slot", COL["slot"], rough=0.8), material("win", COL["window"], rough=0.95)
    b = L["body"]
    bc = P(b["x"] + b["w"] / 2, b["y"] + b["h"] / 2)
    # 下层：深色底座（缝里看到的就是它）
    rrect("base", b["w"] / U, b["h"] / U, b["r"] / U, -0.5, 0.48, 0.03, material("base", "#16273a", grain=False), bc, segs=4)
    # 上层：拉丝铝外框，和各分区一样高；中间挖空，比按键区四周大一圈，留出 3 像素的缝
    frame = rrect("frame", b["w"] / U, b["h"] / U, b["r"] / U, 0, TOP, 0.03, material_alu(), bc, segs=4)
    xs = [i["x"] for i in L["items"] if not i.get("free")]; ys = [i["y"] for i in L["items"] if not i.get("free")]
    x2 = max(i["x"] + i["w"] for i in L["items"] if not i.get("free")); y2 = max(i["y"] + i["h"] for i in L["items"] if not i.get("free"))
    gx0, gy0, gx1, gy1 = min(xs) - 4.5, min(ys) - 4.5, x2 + 4.5, y2 + 4.5
    hole = rrect("hole", (gx1 - gx0) / U, (gy1 - gy0) / U, 0.11, -0.2, 1, 0, None, P((gx0 + gx1) / 2, (gy0 + gy1) / 2))
    cut(frame, hole)
    lens = material("lens_off", "#123018", rough=0.18, coat=0.8, grain=False)
    for ld in L.get("leds", []):
        c = rrect("c_" + ld["id"], 2 * LAMP_R / U, 2 * LAMP_R / U, LAMP_R / U - 0.001, TOP - 0.03, 1, 0.01, None, P(ld["x"], ld["y"]), segs=3, n=12)
        cut(frame, c)
        lathe("lens_" + ld["id"], [(r, TOP - 0.03 + 0.012 * (1 - (r / (LENS_R / U)) ** 2)) for r in [LENS_R / U * k / 8 for k in range(9)]],
              lens, segs=48, loc=(*P(ld["x"], ld["y"]), 0), up=True)
    finalize(frame)
    for it in L["items"]:
        if it.get("free"):
            continue
        x, y, w, h = it["x"], it["y"], it["w"], it["h"]
        blk = rrect(it["id"], (w + 3) / U, (h + 3) / U, 0.07, 0, TOP, 0.025, mk, P(x + w / 2, y + h / 2))
        t = it["t"]
        if t in ("button", "pill"):
            pass
        elif t == "slider":
            sx, sy, sw, sh = slot_rect(it)
            c = rrect("c_" + it["id"], sw / U, sh / U, sw / 2 / U, -0.2, 1, 0, None, P(sx + sw / 2, sy + sh / 2))
            cut(blk, c)
            rrect("f_" + it["id"], sw / U, sh / U, sw / 2 / U, -0.21, 0.02, 0, mslot, P(sx + sw / 2, sy + sh / 2))
        elif t == "switch":
            pass                                            # 开关整体是单独渲染的贴图（do_switch）
        elif t == "window":
            ins = 14
            c = rrect("c_" + it["id"], (w - 2 * ins) / U, (h - 2 * ins) / U, 0.08, TOP - 0.06, 1, 0, None, P(x + w / 2, y + h / 2))
            cut(blk, c)
            rrect("f_" + it["id"], (w - 2 * ins) / U, (h - 2 * ins) / U, 0.08, TOP - 0.07, 0.02, 0, mwin, P(x + w / 2, y + h / 2))
        elif t == "speaker":
            bpy.ops.object.select_all(action="DESELECT")
            holes = []
            ins, step = 30, 16
            nx, ny = int((w - 2 * ins) // step) + 1, int((h - 2 * ins) // step) + 1
            ox, oy = x + (w - (nx - 1) * step) / 2, y + (h - (ny - 1) * step) / 2
            for i in range(nx):
                for j in range(ny):
                    bpy.ops.mesh.primitive_cylinder_add(vertices=16, radius=5.5 / U, depth=1, location=(*P(ox + i * step, oy + j * step), TOP))
                    holes.append(bpy.context.active_object)
            for hobj in holes:
                hobj.select_set(True)
            bpy.context.view_layer.objects.active = holes[0]
            bpy.ops.object.join()
            cut(blk, holes[0])
            rrect("f_spk", (w - 40) / U, (h - 40) / U, 0.1, -0.3, 0.02, 0, mslot, P(x + w / 2, y + h / 2))
        for r in it.get("recess", []):
            c = rrect("c_r", r["w"] / U, r["h"] / U, 0.06, TOP - 0.05, 1, 0, None, P(r["x"] + r["w"] / 2, r["y"] + r["h"] / 2))
            cut(blk, c)
            rrect("f_r", r["w"] / U, r["h"] / U, 0.06, TOP - 0.06, 0.02, 0, mwin, P(r["x"] + r["w"] / 2, r["y"] + r["h"] / 2))
        finalize(blk)
    render(OUT / "panel.png")


# ---------- 旋钮（脊形，按设计图上直径 180 像素建模，其他尺寸由前端缩放） ----------
KNOB_D = 180
KNOB_FRAME = 340      # 帧边长（像素），四周留投影


def do_knob():
    reset_scene(0, 0, KNOB_FRAME, KNOB_FRAME, origin=True)
    s = KNOB_D / 2 / U / 1.10           # 原始剖面里底裙半径是 1.10
    catcher(0)
    plastic = material("knob", COL["knob"])
    skirt = material("skirt", COL["skirt"])
    paint = material("paint", COL["line"], grain=False)
    prof = [(0, 0.70), (0.40, 0.70)] + arc(0.80, 0.57, 0.13, 90, 0) + [(0.93, 0.24)] + arc(0.95, 0.22, 0.02, 180, 270, 4)
    body = lathe("body", [(r * s, z * s) for r, z in prof], plastic)
    sk = lathe("skirt", [(r * s, z * s) for r, z in [(0.93, 0.19)] + arc(1.06, 0.15, 0.04, 90, 0, 6) + [(1.10, 0.0)]], skirt)
    ridge = rrect("ridge", 0.60 * s, 1.72 * s, 0.13 * s, 0.58 * s, 0.40 * s, 0.12 * s, plastic, segs=6)
    finalize(ridge, 50)
    line = rrect("line", 0.075 * s, 0.58 * s, 0.03 * s, 0.97 * s, 0.015 * s, 0, paint, (0, 0.44 * s))
    pivot = bpy.data.objects.new("pivot", None)
    bpy.context.scene.collection.objects.link(pivot)
    for o in (body, sk, ridge, line):
        o.parent = pivot
    n = 64
    for i in ([0, 32, 63] if PREVIEW else range(n)):
        pivot.rotation_euler.z = math.radians(-(-135 + 270 * i / (n - 1)))
        render(OUT / "knob" / f"{i:03d}.png")


# ---------- 按键剖面：平顶 → 小圆角 → 陡侧面 → 内凹地铺开到面板（参考用户画的剖面） ----------
DOME_RT, DOME_RB, DOME_H = 28, 48, 22        # 圆键：顶面半径、底边半径、高度（像素）
PILL_RT, PILL_RB, PILL_H = 50, 74, 24        # 长键：同上（半宽）


def mound(rt, rb, h, n=5, k=48):
    """(距离, 高度) 剖面，单位 Blender。f(s)=(1-s)^n (1+ns)：s=0 处接平顶（切线水平），s=1 处与面板相切。"""
    rt, rb, h = rt / U, rb / U, h / U
    pts = [(0, h), (rt * 0.5, h)]
    for i in range(k + 1):
        t = i / k
        sx = t ** 1.6                             # 靠近顶部多采样
        pts.append((rt + sx * (rb - rt), h * (1 - sx) ** n * (1 + n * sx)))
    return [(d, TOP + 0.001 + z) for d, z in pts]


def do_dome():
    F = 2 * DOME_RB + 100
    reset_scene(0, 0, F, F, origin=True, samples=256)
    catcher(TOP)
    mat = material("dome", COL["dome"])
    for state, hh in (("up", DOME_H), ("down", DOME_H * 0.55)):
        o = lathe("dome_" + state, mound(DOME_RT, DOME_RB, hh), mat, up=True)
        render(OUT / f"dome_{state}.png")
        bpy.data.objects.remove(o, do_unlink=True)


def stadium_prof(name, Lh, prof, mat, N=128):
    """药丸形：沿中线段外扩的每一圈按剖面 (距离, 高度) 取高度。"""
    me = bpy.data.meshes.new(name)
    bm = bmesh.new()
    loops = []
    for d, z in prof:
        d = max(d, 0.002)
        pts = [(d * math.cos(math.radians(180 * i / (N // 2))), Lh / 2 + d * math.sin(math.radians(180 * i / (N // 2)))) for i in range(N // 2 + 1)]
        pts += [(d * math.cos(math.radians(180 + 180 * i / (N // 2))), -Lh / 2 + d * math.sin(math.radians(180 + 180 * i / (N // 2)))) for i in range(N // 2 + 1)]
        loops.append([bm.verts.new((x, y, z)) for x, y in pts])
    n = len(loops[0])
    bm.faces.new(loops[0])
    for a, b in zip(loops, loops[1:]):
        for i in range(n):
            j = (i + 1) % n
            bm.faces.new((a[i], b[i], b[j], a[j]))
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-7)
    face_up(bm)
    bm.to_mesh(me)
    bm.free()
    me.polygons.foreach_set("use_smooth", [True] * len(me.polygons))
    o = bpy.data.objects.new(name, me)
    o.data.materials.append(mat)
    bpy.context.scene.collection.objects.link(o)
    return o


def do_pill():
    it = next(i for i in L["items"] if i["t"] == "pill")
    Lh = (it["h"] - 2 * 16 - 2 * PILL_RB) / U
    reset_scene(0, 0, 2 * PILL_RB + 100, it["h"] - 32 + 100, origin=True, samples=256)
    catcher(TOP)
    mat = material("pill", COL["dome"])
    for state, hh in (("up", PILL_H), ("down", PILL_H * 0.55)):
        o = stadium_prof("pill_" + state, Lh, mound(PILL_RT, PILL_RB, hh), mat)
        render(OUT / f"pill_{state}.png")
        bpy.data.objects.remove(o, do_unlink=True)


# ---------- 滑块帽：和按键同样的平顶 + 内凹裙边 ----------
THUMB_LH, THUMB_RT, THUMB_RB, THUMB_H = 30, 12, 24, 16      # 滑块：横向小药丸（中段长、顶面半宽、底边半宽、高）


def do_thumb():
    mat = material("thumb", COL["dome"])
    reset_scene(0, 0, THUMB_LH + 2 * THUMB_RB + 70, 2 * THUMB_RB + 70, origin=True, samples=256)
    catcher(TOP)
    o = stadium_prof("thumb", THUMB_LH / U, mound(THUMB_RT, THUMB_RB, THUMB_H), mat)
    o.rotation_euler.z = math.radians(90)            # 横着放
    render(OUT / "thumb.png")
    # 亮着的灯罩（只有灯罩本身，叠在底图的灯孔上）
    reset_scene(0, 0, 2 * LENS_R + 8, 2 * LENS_R + 8, origin=True, samples=256)
    on = material("lens_on", "#9dff6a", rough=0.15, coat=0.8, grain=False)
    bsdf = on.node_tree.nodes.get("Principled BSDF")
    bsdf.inputs["Emission Color"].default_value = srgb("#9dff6a")
    bsdf.inputs["Emission Strength"].default_value = 1.4
    lathe("lens_on", [(r, TOP - 0.03 + 0.012 * (1 - (r / (LENS_R / U)) ** 2)) for r in [LENS_R / U * k / 8 for k in range(9)]], on, segs=48, up=True)
    render(OUT / "lamp_on.png")


# ---------- 切换开关：细口沿凹槽 + 饱满圆顶钮，整条槽随档位整体变色；在面板上的真实位置渲染 12 帧 ----------
SW_FRAMES = 12
SW_INSET = 6                    # 贴图比格子每边缩进的像素（只盖在凸块顶面上，不碰缝）
SW_TRACK_R, SW_KNOB_R, SW_DEPTH_PX = 37, 32, 12     # 槽半径、钮半径（四周留 5 像素）、槽深
SW_OFF, SW_ON = "#4b6e8e", "#f2f7fc"                # 哦鲸鲸：蓝灰；鲸鲸：亮白（微微发光）


def sw_profile():
    """剖面 (离中线距离, 相对面板顶面的高度)，像素：平槽底 → 大圆角上墙 → 细圆角口沿 → 面板。"""
    R, D = SW_TRACK_R, SW_DEPTH_PX
    pts = [(0, -D), (R - 11, -D)]
    pts += [(R - 11 + 9 * math.sin(math.radians(a)), -D + 9 - 9 * math.cos(math.radians(a))) for a in range(10, 91, 10)]   # 槽底到墙：凹圆角
    pts += [(R - 2, -2.5)]
    pts += [(R + 0.5 - 2.5 * math.cos(math.radians(a)), -2.5 + 2.5 * math.sin(math.radians(a))) for a in range(15, 91, 15)]  # 口沿：凸圆角
    pts += [(R + 6, 0), (R + 160, 0)]
    return pts


def track_material(name, t):
    """槽内（低于口沿的部分）整体着色：t=0 蓝灰，t=1 亮白并微微发光；口沿以上是面板的蓝。"""
    m = material(name, COL["block"])
    nt = m.node_tree
    b = nt.nodes.get("Principled BSDF")
    base_out = b.inputs["Base Color"].links[0].from_socket
    c0, c1 = srgb(SW_OFF), srgb(SW_ON)
    col = tuple(c0[i] + (c1[i] - c0[i]) * t for i in range(3)) + (1,)
    geo = nt.nodes.new("ShaderNodeNewGeometry")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(geo.outputs["Position"], sep.inputs[0])
    inside = nt.nodes.new("ShaderNodeMath"); inside.operation = "LESS_THAN"; inside.inputs[1].default_value = TOP - 0.015
    nt.links.new(sep.outputs["Z"], inside.inputs[0])
    mix = nt.nodes.new("ShaderNodeMix"); mix.data_type = "RGBA"
    nt.links.new(base_out, mix.inputs["A"]); mix.inputs["B"].default_value = col
    nt.links.new(inside.outputs[0], mix.inputs["Factor"])
    nt.links.new(mix.outputs["Result"], b.inputs["Base Color"])
    em = nt.nodes.new("ShaderNodeMath"); em.operation = "MULTIPLY"; em.inputs[1].default_value = 0.4 * t
    nt.links.new(inside.outputs[0], em.inputs[0])
    b.inputs["Emission Color"].default_value = srgb("#ffffff")
    nt.links.new(em.outputs[0], b.inputs["Emission Strength"])
    return m


def do_switch():
    it = next(i for i in L["items"] if i["t"] == "switch")
    tr = it["track"]
    cx, cy = it["x"] + it["w"] / 2, it["y"] + it["h"] / 2 + tr["dy"]
    fw, fh = it["w"] - 2 * SW_INSET, it["h"] - 2 * SW_INSET
    fcx, fcy = it["x"] + it["w"] / 2, it["y"] + it["h"] / 2
    Lh = tr["w"] - tr["h"]                       # 圆钮中心的行程
    ox, oy = P(cx, cy)
    # 圆钮：超椭圆圆顶，从槽底一直鼓到比面板高 3 像素
    base, H, p = TOP - SW_DEPTH_PX / U, (SW_DEPTH_PX + 3) / U, 2.4
    kprof = [(k / 40 * SW_KNOB_R / U, base + H * max(0.0, 1 - (k / 40) ** p) ** (1 / p)) for k in range(41)]
    for i in ([0, SW_FRAMES // 2, SW_FRAMES - 1] if PREVIEW else range(SW_FRAMES)):
        reset_scene(fcx, fcy, fw, fh, samples=256)
        t = i / (SW_FRAMES - 1)
        e = t * t * (3 - 2 * t)                  # 颜色渐变稍微缓入缓出
        kx = ox + (t - 0.5) * Lh / U
        prof = [(d / U, TOP + z / U) for d, z in sw_profile()]
        sw = stadium_prof("sw", Lh / U, prof, track_material("swtrack", e))
        sw.rotation_euler.z = math.radians(90)
        sw.location = (ox, oy, 0)
        lathe("knob", kprof, material("swknob", "#2a4e79", rough=0.42), up=True, loc=(kx, oy, 0))
        render(OUT / "switch" / f"{i:02d}.png")


for w in WHAT:
    {"panel": do_panel, "knob": do_knob, "dome": do_dome, "pill": do_pill, "thumb": do_thumb, "switch": do_switch}[w]()
print("RENDER DONE", WHAT)
