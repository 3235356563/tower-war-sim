"""程序化美术：兵种精灵、防御塔、阵营徽记与槽位图标（无需任何外部图片）。

所有图形先以 3 倍超采样绘制，再加描边并平滑缩小，得到抗锯齿的精灵。
"""
import math
import random

import pygame

from sim import defs
from .common import mix, lighten, darken, hue_shift, mul

SS = 3
MASTER_ZOOM = 2.3       # 兵种母版缩放（像素/世界单位），随渲染分辨率提高
STRUCT_ZOOM = 2.3       # 建筑母版缩放


def configure(scale):
    """根据渲染缩放设置母版精度：4K 时母版分辨率约为 1x 的 2.4 倍，避免放大发糊。"""
    global SS, MASTER_ZOOM, STRUCT_ZOOM
    s = max(1.0, min(float(scale), 2.4))
    MASTER_ZOOM = 2.3 * s
    STRUCT_ZOOM = 2.3 * min(s, 2.0)
    SS = 3 if s < 1.3 else 2

WHITE = (255, 255, 255)
DARK = (32, 28, 40)
STEEL = (150, 160, 176)
STEEL_D = (92, 100, 116)
STEEL_L = (206, 214, 226)
WOOD = (128, 86, 48)
WOOD_D = (84, 54, 30)
LEATHER = (112, 72, 42)
GOLD = (255, 204, 82)
GOLD_D = (188, 136, 40)
BONE = (232, 226, 200)
BONE_D = (172, 166, 140)
SKIN = (242, 204, 170)
ORC = (112, 164, 72)
ORC_D = (72, 118, 46)
TROLL = (92, 156, 176)
FUR = (150, 110, 70)
FUR_D = (104, 74, 46)
ICE = (176, 224, 255)
ICE_D = (100, 150, 206)
FLESH = (156, 176, 142)
FLESH_D = (112, 132, 104)
BARK = (110, 78, 50)
BARK_D = (74, 52, 34)
LEAF = (90, 190, 110)
LEAF_D = (50, 130, 74)
VOID = (150, 60, 190)
VOID_D = (80, 30, 110)
VOID_L = (230, 120, 255)


class Pen:
    def __init__(self, box_w, box_h, ox, oy, scale):
        """box/origin 以“单位”为度量，scale 为每单位像素数（未超采样）。"""
        self.k = scale * SS
        self.W = max(4, int(box_w * self.k))
        self.H = max(4, int(box_h * self.k))
        self.ox = ox * self.k
        self.oy = oy * self.k
        self.surf = pygame.Surface((self.W, self.H), pygame.SRCALPHA)
        self.anchor = (ox * scale, oy * scale)

    def p(self, x, y):
        return (self.ox + x * self.k, self.oy + y * self.k)

    def circle(self, c, x, y, r, a=255):
        pygame.draw.circle(self.surf, (*c[:3], a), self.p(x, y), max(1, r * self.k))

    def ring(self, c, x, y, r, w, a=255):
        pygame.draw.circle(self.surf, (*c[:3], a), self.p(x, y), max(1, r * self.k), max(1, int(w * self.k)))

    def ellipse(self, c, x, y, w, h, a=255, width=0):
        rect = pygame.Rect(0, 0, max(1, w * self.k), max(1, h * self.k))
        rect.center = self.p(x, y)
        pygame.draw.ellipse(self.surf, (*c[:3], a), rect, int(width * self.k) if width else 0)

    def poly(self, c, pts, a=255):
        pygame.draw.polygon(self.surf, (*c[:3], a), [self.p(*q) for q in pts])

    def rect(self, c, x, y, w, h, rad=0.0, a=255):
        r = pygame.Rect(0, 0, max(1, w * self.k), max(1, h * self.k))
        r.topleft = self.p(x, y)
        pygame.draw.rect(self.surf, (*c[:3], a), r, border_radius=int(rad * self.k))

    def line(self, c, x1, y1, x2, y2, w, a=255):
        pygame.draw.line(self.surf, (*c[:3], a), self.p(x1, y1), self.p(x2, y2), max(1, int(w * self.k)))

    def bar(self, c, x1, y1, x2, y2, w, a=255):
        """带圆头的粗线（肢体、武器杆）。"""
        dx = x2 - x1
        dy = y2 - y1
        L = math.hypot(dx, dy) or 1e-6
        nx = -dy / L * w / 2
        ny = dx / L * w / 2
        self.poly(c, [(x1 + nx, y1 + ny), (x2 + nx, y2 + ny), (x2 - nx, y2 - ny), (x1 - nx, y1 - ny)], a)
        self.circle(c, x1, y1, w / 2, a)
        self.circle(c, x2, y2, w / 2, a)

    def arc(self, c, x, y, rx, ry, a0, a1, w, a=255):
        rect = pygame.Rect(0, 0, max(2, 2 * rx * self.k), max(2, 2 * ry * self.k))
        rect.center = self.p(x, y)
        steps = 24
        pts = []
        for i in range(steps + 1):
            t = a0 + (a1 - a0) * i / steps
            pts.append((rect.centerx + math.cos(t) * rect.width / 2, rect.centery - math.sin(t) * rect.height / 2))
        pygame.draw.lines(self.surf, (*c[:3], a), False, pts, max(1, int(w * self.k)))

    def shade(self, base, x, y, r):
        self.circle(base, x, y, r)
        self.circle(lighten(base, 0.25), x - r * 0.25, y - r * 0.28, r * 0.55)

    def finish(self, outline=(16, 12, 22), ow=0.07, oscale=1.0):
        s = self.surf
        o = max(1, int(ow * self.k * oscale))
        sil = s.copy()
        sil.fill((0, 0, 0, 255), special_flags=pygame.BLEND_RGBA_MIN)
        sil.fill((*outline, 0), special_flags=pygame.BLEND_RGBA_ADD)
        out = pygame.Surface((self.W, self.H), pygame.SRCALPHA)
        d = int(o * 0.7)
        for dx, dy in ((-o, 0), (o, 0), (0, -o), (0, o), (-d, -d), (d, -d), (-d, d), (d, d)):
            out.blit(sil, (dx, dy))
        out.blit(s, (0, 0))
        return pygame.transform.smoothscale(out, (max(1, self.W // SS), max(1, self.H // SS)))


# ---------------------------------------------------------------- JSON 矢量绘制
# 导入阵营在 JSON 的 draw.shapes 里描述图元（圆、矩形、多边形、线段……）。
# 这里把它们逐条喂给和内置兵种完全相同的 Pen，再走同样的描边/缩放流程，
# 因此分辨率、描边、缓存与内置美术完全一致，只是造型由 JSON 决定。
_DRAW_CONST = {
    "white": WHITE, "dark": DARK, "steel": STEEL, "steel_d": STEEL_D, "steel_l": STEEL_L,
    "wood": WOOD, "wood_d": WOOD_D, "leather": LEATHER, "gold": GOLD, "gold_d": GOLD_D,
    "bone": BONE, "bone_d": BONE_D, "skin": SKIN, "orc": ORC, "orc_d": ORC_D, "troll": TROLL,
    "fur": FUR, "fur_d": FUR_D, "ice": ICE, "ice_d": ICE_D, "flesh": FLESH, "flesh_d": FLESH_D,
    "bark": BARK, "bark_d": BARK_D, "leaf": LEAF, "leaf_d": LEAF_D, "void": VOID, "void_d": VOID_D,
    "void_l": VOID_L,
}


def _dcol(c, pal):
    if isinstance(c, str):
        if c in pal:
            return tuple(pal[c][:3])
        if c in _DRAW_CONST:
            return _DRAW_CONST[c]
        if c.startswith("#") and len(c) == 7:
            try:
                return tuple(int(c[i:i + 2], 16) for i in (1, 3, 5))
            except ValueError:
                pass
    elif isinstance(c, (list, tuple)) and len(c) >= 3:
        return tuple(max(0, min(255, int(x))) for x in c[:3])
    return tuple(pal["p"][:3])


def _mirror_sh(sh):
    m = dict(sh)
    k = sh["kind"]
    if k in ("circle", "ring", "ellipse", "shade", "star"):
        m["x"] = -sh["x"]
    elif k == "rect":
        m["x"] = -sh["x"] - sh["w"]
    elif k == "poly":
        m["pts"] = [[-x, y] for x, y in sh["pts"]]
    elif k in ("line", "bar"):
        m["x1"], m["x2"] = -sh["x1"], -sh["x2"]
    elif k == "arc":
        m["x"] = -sh["x"]
        m["a0"], m["a1"] = 180.0 - sh["a1"], 180.0 - sh["a0"]
    return m


def _draw_one(P, pal, sh):
    c = _dcol(sh.get("color", "p"), pal)
    a = int(sh.get("alpha", 255))
    k = sh["kind"]
    if k == "circle":
        P.circle(c, sh["x"], sh["y"], sh["r"], a)
    elif k == "ring":
        P.ring(c, sh["x"], sh["y"], sh["r"], sh["w"], a)
    elif k == "ellipse":
        P.ellipse(c, sh["x"], sh["y"], sh["w"], sh["h"], a, sh.get("width", 0.0))
    elif k == "rect":
        P.rect(c, sh["x"], sh["y"], sh["w"], sh["h"], rad=sh.get("rad", 0.0), a=a)
    elif k == "poly":
        P.poly(c, [(p[0], p[1]) for p in sh["pts"]], a)
    elif k == "line":
        P.line(c, sh["x1"], sh["y1"], sh["x2"], sh["y2"], sh["w"], a)
    elif k == "bar":
        P.bar(c, sh["x1"], sh["y1"], sh["x2"], sh["y2"], sh["w"], a)
    elif k == "arc":
        P.arc(c, sh["x"], sh["y"], sh["rx"], sh["ry"], math.radians(sh["a0"]), math.radians(sh["a1"]),
              sh["w"], a)
    elif k == "shade":
        P.shade(c, sh["x"], sh["y"], sh["r"])
    elif k == "star":
        n = max(3, int(sh.get("points", 5)))
        inner = float(sh.get("inner", 0.45))
        pts = []
        for i in range(n * 2):
            ang = -math.pi / 2 + i * math.pi / n
            rr = sh["r"] if i % 2 == 0 else sh["r"] * inner
            pts.append((sh["x"] + math.cos(ang) * rr, sh["y"] + math.sin(ang) * rr))
        P.poly(c, pts, a)


def draw_custom(P, pal, spec):
    for sh in spec.get("shapes", ()):
        _draw_one(P, pal, sh)
        if sh.get("mirror"):
            _draw_one(P, pal, _mirror_sh(sh))


def _draw_outline(spec, pal):
    c = spec.get("outline")
    return _dcol(c, pal) if c is not None else (16, 12, 22)


# ---------------------------------------------------------------- 调色板
def palette(fac, alt=False):
    if fac in defs.FACTIONS:
        f = defs.FACTIONS[fac]
    else:
        f = defs.VOID
    p = dict(p=f["color"], s=f["color2"], a=f["accent"], d=f["dark"])
    if alt:
        p = {k: hue_shift(v, 165) for k, v in p.items()}
    p["l"] = lighten(p["p"], 0.45)
    p["pd"] = darken(p["p"], 0.35)
    return p


# ---------------------------------------------------------------- 通用部件
def legs(P, c, spread=0.24, w=0.24, top=0.4, bot=1.0, boots=None):
    for sx in (-spread, spread):
        P.rect(c, sx - w / 2, top, w, bot - top, rad=0.07)
        if boots:
            P.rect(boots, sx - w / 2 - 0.03, bot - 0.17, w + 0.1, 0.17, rad=0.06)


def humanoid_head(P, x, y, r, skin, helm=None):
    if helm:
        P.circle(helm, x, y, r)
        P.circle(lighten(helm, 0.3), x - r * 0.3, y - r * 0.35, r * 0.35)
    else:
        P.circle(skin, x, y, r)


# ---------------------------------------------------------------- 圣光王国
def a_footman(P, c):
    legs(P, STEEL_D, boots=DARK)
    P.bar(LEATHER, 0.62, 0.15, 0.62, -0.1, 0.11)
    P.bar(STEEL_L, 0.62, -0.12, 0.62, -1.2, 0.15)
    P.line(WHITE, 0.6, -0.2, 0.6, -1.12, 0.04)
    P.bar(GOLD, 0.44, -0.12, 0.8, -0.12, 0.09)
    P.rect(STEEL, -0.45, -0.38, 0.9, 0.9, rad=0.26)
    P.rect(c["p"], -0.26, -0.32, 0.52, 0.82, rad=0.1)
    P.rect(GOLD, -0.06, -0.28, 0.12, 0.72)
    P.circle(STEEL, -0.42, -0.3, 0.2)
    humanoid_head(P, 0, -0.78, 0.4, SKIN, helm=STEEL)
    P.rect(DARK, 0.02, -0.83, 0.38, 0.08)
    P.poly(c["p"], [(-0.12, -1.12), (0.12, -1.32), (0.12, -1.1)])
    P.poly(c["a"], [(0.12, -0.36), (0.66, -0.36), (0.66, 0.16), (0.39, 0.62), (0.12, 0.16)])
    P.poly(GOLD, [(0.12, -0.36), (0.66, -0.36), (0.66, 0.16), (0.39, 0.62), (0.12, 0.16)], 255)
    P.poly(c["a"], [(0.17, -0.31), (0.61, -0.31), (0.61, 0.14), (0.39, 0.53), (0.17, 0.14)])
    P.rect(GOLD, 0.35, -0.24, 0.08, 0.62)
    P.rect(GOLD, 0.22, -0.08, 0.34, 0.08)


def a_longbow(P, c):
    legs(P, LEATHER, boots=DARK)
    P.rect(WOOD, -0.66, -0.62, 0.24, 0.8, rad=0.08)
    for i in range(3):
        P.line(WHITE, -0.6 + i * 0.07, -0.62, -0.62 + i * 0.07, -0.86, 0.04)
    P.rect(c["a"], -0.4, -0.36, 0.8, 0.86, rad=0.24)
    P.rect(c["p"], -0.4, 0.1, 0.8, 0.1)
    P.circle(darken(c["a"], 0.35), 0, -0.78, 0.42)
    P.poly(darken(c["a"], 0.35), [(-0.38, -0.84), (-0.05, -1.32), (0.32, -0.96)])
    P.circle(SKIN, 0.1, -0.74, 0.26)
    P.arc(WOOD, 0.5, -0.2, 0.38, 1.0, -1.35, 1.35, 0.1)
    P.line(WHITE, 0.58, -1.17, 0.58, 0.77, 0.03)
    P.line(WOOD_D, 0.25, -0.2, 1.15, -0.2, 0.05)
    P.poly(STEEL_L, [(1.15, -0.28), (1.32, -0.2), (1.15, -0.12)])
    P.circle(SKIN, 0.32, -0.2, 0.1)


def a_paladin(P, c):
    P.poly(c["a"], [(-0.48, -0.42), (0.3, -0.45), (0.15, 1.0), (-0.78, 1.0)])
    legs(P, STEEL_D, spread=0.28, w=0.28, boots=STEEL)
    P.rect(STEEL_L, -0.52, -0.44, 1.04, 0.98, rad=0.3)
    P.rect(STEEL, -0.52, 0.1, 1.04, 0.12)
    P.circle(GOLD, 0, -0.02, 0.22)
    P.circle(c["s"], 0, -0.02, 0.13)
    P.circle(GOLD, -0.5, -0.32, 0.25)
    P.circle(GOLD, 0.5, -0.32, 0.25)
    P.ring(GOLD, 0, -0.9, 0.5, 0.06)
    humanoid_head(P, 0, -0.82, 0.4, SKIN, helm=STEEL_L)
    P.rect(DARK, 0.04, -0.86, 0.36, 0.07)
    P.poly(GOLD, [(-0.1, -1.18), (0.05, -1.36), (0.14, -1.16)])
    P.bar(WOOD, 0.62, 0.35, 0.95, -0.85, 0.11)
    P.rect(STEEL_L, 0.66, -1.12, 0.6, 0.36, rad=0.08)
    P.rect(GOLD, 0.66, -1.0, 0.6, 0.1)
    P.circle(c["p"], 0.96, -0.94, 0.11)


def a_cleric(P, c):
    P.poly(c["s"], [(-0.32, -0.42), (0.32, -0.42), (0.58, 1.0), (-0.58, 1.0)])
    P.poly(darken(c["s"], 0.12), [(0.0, -0.42), (0.32, -0.42), (0.58, 1.0), (0.1, 1.0)])
    P.poly(GOLD, [(-0.08, -0.38), (0.08, -0.38), (0.13, 1.0), (-0.13, 1.0)])
    P.rect(GOLD, -0.42, 0.08, 0.84, 0.09)
    P.circle(darken(c["s"], 0.08), 0, -0.76, 0.42)
    P.circle(SKIN, 0.1, -0.72, 0.26)
    P.bar(WOOD, 0.6, 0.98, 0.6, -0.98, 0.1)
    P.ring(GOLD, 0.6, -1.14, 0.24, 0.06)
    P.circle(c["a"], 0.6, -1.14, 0.17)
    P.circle(WHITE, 0.56, -1.19, 0.07)
    P.circle(SKIN, 0.5, -0.1, 0.1)


def a_gryphon(P, c):
    tawny = (206, 164, 92)
    tawny_d = (150, 112, 58)
    feather = (244, 242, 232)
    feather_d = (200, 196, 186)
    P.poly(feather_d, [(-0.4, -0.2), (0.2, -0.35), (-0.1, -1.75), (-0.9, -2.15), (-1.7, -1.6)])
    P.rect(tawny_d, -0.8, 0.3, 0.26, 0.7, rad=0.1)
    P.rect(tawny_d, -0.42, 0.38, 0.26, 0.62, rad=0.1)
    P.bar(tawny, -0.85, 0.0, -1.5, -0.45, 0.16)
    P.circle(FUR_D, -1.55, -0.5, 0.18)
    P.ellipse(tawny, 0, 0.12, 2.0, 1.05)
    P.ellipse(lighten(tawny, 0.2), 0.1, -0.05, 1.3, 0.5)
    P.rect(GOLD, 0.42, 0.35, 0.22, 0.65, rad=0.08)
    P.rect(GOLD, 0.76, 0.3, 0.22, 0.65, rad=0.08)
    P.circle(feather, 0.95, -0.42, 0.44)
    P.poly(GOLD, [(1.3, -0.56), (1.7, -0.38), (1.3, -0.24)])
    P.circle(DARK, 1.1, -0.52, 0.07)
    P.poly(feather, [(-0.3, -0.25), (0.45, -0.3), (0.1, -1.6), (-0.6, -2.05), (-1.5, -1.45)])
    for i in range(4):
        t = 0.2 + i * 0.2
        P.line(feather_d, 0.0, -0.4, -1.5 * t - 0.3 + 0.9 * t, -1.0 - 1.0 * t, 0.04)
    P.rect(STEEL, 0.02, -0.92, 0.42, 0.6, rad=0.14)
    P.circle(STEEL_L, 0.24, -1.12, 0.22)
    P.rect(DARK, 0.27, -1.15, 0.18, 0.05)
    P.bar(GOLD, -0.2, -0.5, 1.5, -1.3, 0.08)
    P.poly(c["a"], [(1.2, -1.16), (1.5, -1.3), (1.25, -0.98)])


def a_seraph(P, c):
    wb = darken(c["p"], 0.15)
    wf = lighten(c["p"], 0.35)
    for sgn, col in ((-1, wb), (1, wb)):
        P.poly(col, [(0.0, -0.4), (sgn * 0.9, -1.9), (sgn * 2.2, -2.5), (sgn * 1.9, -1.4),
                     (sgn * 2.4, -1.0), (sgn * 1.2, -0.3)])
    for sgn in (-1, 1):
        P.poly(wf, [(0.0, -0.2), (sgn * 0.8, -1.3), (sgn * 1.9, -1.6), (sgn * 1.6, -0.8),
                    (sgn * 2.0, -0.3), (sgn * 0.9, 0.2)])
        for i in range(3):
            P.line(WHITE, 0, -0.3, sgn * (1.0 + i * 0.4), -1.4 + i * 0.45, 0.04)
    P.poly(c["s"], [(-0.36, -0.46), (0.36, -0.46), (0.5, 1.0), (0.0, 0.84), (-0.5, 1.0)])
    P.poly(GOLD, [(-0.08, -0.4), (0.08, -0.4), (0.1, 0.9), (-0.1, 0.9)])
    P.circle(GOLD, -0.06, -0.9, 0.36)
    P.circle(SKIN, 0.07, -0.86, 0.29)
    P.ellipse(WHITE, 0, -1.42, 0.9, 0.3, width=0.07)
    P.ellipse(GOLD, 0, -1.42, 0.82, 0.24, width=0.05)
    P.bar((255, 250, 220), 0.55, -0.2, 1.3, -1.7, 0.18)
    P.line(WHITE, 0.6, -0.32, 1.25, -1.62, 0.05)
    P.bar(GOLD, 0.38, -0.3, 0.8, -0.04, 0.1)


# ---------------------------------------------------------------- 亡灵天灾
def skeleton_body(P, c, cloth=True):
    P.bar(BONE, -0.18, 0.35, -0.26, 1.0, 0.11)
    P.bar(BONE, 0.18, 0.35, 0.26, 1.0, 0.11)
    P.ellipse(BONE, 0, 0.36, 0.52, 0.2)
    P.bar(BONE, 0, 0.36, 0, -0.45, 0.11)
    for i in range(3):
        y = -0.36 + i * 0.19
        P.bar(BONE, -0.34 + i * 0.03, y, 0.34 - i * 0.03, y, 0.08)
    if cloth:
        P.poly(c["s"], [(-0.32, 0.22), (0.32, 0.22), (0.28, 0.62), (0.12, 0.46), (-0.04, 0.68), (-0.26, 0.5)])


def skull(P, c, x, y, r, crown=None):
    P.circle(BONE, x, y, r)
    P.rect(BONE, x - r * 0.48, y + r * 0.45, r * 0.96, r * 0.42, rad=r * 0.1)
    P.circle(DARK, x - r * 0.15, y - r * 0.02, r * 0.26)
    P.circle(DARK, x + r * 0.42, y - r * 0.02, r * 0.26)
    P.circle(c["p"], x - r * 0.15, y - r * 0.02, r * 0.11)
    P.circle(c["p"], x + r * 0.42, y - r * 0.02, r * 0.11)
    for i in range(3):
        P.line(DARK, x - r * 0.25 + i * r * 0.25, y + r * 0.55, x - r * 0.25 + i * r * 0.25, y + r * 0.85, 0.03)


def a_skeleton(P, c):
    P.circle(WOOD_D, -0.5, 0.0, 0.3)
    P.ring(STEEL_D, -0.5, 0.0, 0.3, 0.06)
    skeleton_body(P, c)
    P.bar(BONE, -0.3, -0.36, -0.45, 0.15, 0.08)
    P.bar(BONE, 0.3, -0.36, 0.56, -0.02, 0.08)
    P.bar((150, 112, 90), 0.58, -0.02, 1.0, -1.0, 0.13)
    P.bar(STEEL_D, 0.42, -0.1, 0.74, 0.06, 0.08)
    skull(P, c, 0.02, -0.8, 0.38)


def a_skelarcher(P, c):
    skeleton_body(P, c)
    P.bar(BONE, 0.3, -0.36, 0.52, -0.2, 0.08)
    P.poly(c["s"], [(-0.42, -0.6), (0.02, -1.32), (0.4, -0.86), (0.3, -0.5), (-0.45, -0.3)])
    skull(P, c, 0.06, -0.78, 0.34)
    P.arc(BONE_D, 0.48, -0.2, 0.34, 0.9, -1.35, 1.35, 0.09)
    P.line(WHITE, 0.55, -1.05, 0.55, 0.65, 0.03)
    P.line(BONE_D, 0.25, -0.2, 1.1, -0.2, 0.05)
    P.poly(c["p"], [(1.1, -0.28), (1.28, -0.2), (1.1, -0.12)])


def a_abomination(P, c):
    P.rect(FLESH_D, -0.5, 0.5, 0.32, 0.5, rad=0.12)
    P.rect(FLESH_D, 0.16, 0.5, 0.32, 0.5, rad=0.12)
    P.bar(FLESH_D, -0.6, -0.2, -1.0, 0.3, 0.24)
    P.ring(STEEL_D, -1.08, 0.48, 0.18, 0.07)
    P.ellipse(FLESH, 0, 0.0, 1.75, 1.5)
    P.ellipse(lighten(FLESH, 0.18), 0.12, 0.18, 1.15, 0.92)
    for i in range(4):
        y = -0.25 + i * 0.2
        P.line(DARK, -0.15, y, 0.35, y + 0.08, 0.04)
    P.line(DARK, 0.1, -0.35, 0.1, 0.5, 0.04)
    P.ellipse(c["p"], -0.3, 0.6, 0.22, 0.14)
    P.ellipse(c["p"], 0.35, 0.68, 0.16, 0.12)
    P.bar(FLESH_D, 0.62, -0.2, 1.02, 0.12, 0.24)
    P.poly(STEEL, [(0.9, 0.0), (1.48, -0.32), (1.62, 0.25), (1.08, 0.46)])
    P.poly(STEEL_L, [(1.0, 0.02), (1.44, -0.22), (1.5, -0.05), (1.06, 0.18)])
    P.circle(FLESH, 0.18, -0.78, 0.3)
    P.circle(c["p"], 0.3, -0.8, 0.07)
    P.circle(c["p"], 0.1, -0.8, 0.06)
    P.rect(DARK, 0.05, -0.66, 0.3, 0.06)


def a_necro(P, c):
    robe = (66, 40, 92)
    P.poly(robe, [(-0.34, -0.45), (0.34, -0.45), (0.6, 1.0), (-0.6, 1.0)])
    P.poly(darken(robe, 0.25), [(0.0, -0.45), (0.34, -0.45), (0.6, 1.0), (0.12, 1.0)])
    P.poly(c["p"], [(-0.07, -0.4), (0.07, -0.4), (0.1, 1.0), (-0.1, 1.0)], 200)
    P.rect(BONE_D, -0.4, 0.06, 0.8, 0.08)
    P.circle(robe, 0, -0.78, 0.44)
    P.poly(robe, [(-0.42, -0.82), (0.0, -1.38), (0.36, -0.9)])
    P.circle(DARK, 0.1, -0.74, 0.27)
    P.circle(c["p"], 0.03, -0.76, 0.06)
    P.circle(c["p"], 0.2, -0.76, 0.06)
    P.bar(WOOD_D, 0.62, 0.98, 0.62, -0.95, 0.09)
    P.circle(BONE, 0.62, -1.1, 0.2)
    P.circle(DARK, 0.56, -1.12, 0.06)
    P.circle(DARK, 0.7, -1.12, 0.06)
    P.circle(c["p"], 0.62, -1.42, 0.12, 200)


def a_wyrm(P, c):
    mem = (52, 70, 110)
    P.poly(mem, [(-0.2, -0.25), (-1.0, -2.0), (-2.2, -1.6), (-1.8, -0.8), (-2.4, -0.3), (-1.0, 0.1)], 230)
    P.line(ICE_D, -0.2, -0.25, -1.0, -2.0, 0.08)
    P.line(ICE_D, -0.6, -1.1, -2.2, -1.6, 0.06)
    P.line(ICE_D, -0.6, -1.1, -2.4, -0.3, 0.06)
    P.bar(ICE_D, -0.2, 0.15, -2.2, 0.55, 0.16)
    P.bar(ICE_D, -2.2, 0.55, -2.7, 0.2, 0.1)
    P.ellipse(ICE, 0.0, 0.05, 1.5, 0.8)
    for i in range(4):
        x = -0.45 + i * 0.3
        P.line(ICE_D, x, -0.3, x + 0.1, 0.42, 0.06)
    P.bar(ICE, -0.3, 0.3, -0.45, 0.95, 0.12)
    P.bar(ICE, 0.35, 0.3, 0.45, 0.95, 0.12)
    P.bar(ICE, 0.45, -0.15, 1.1, -0.85, 0.22)
    P.poly(ICE, [(0.9, -1.12), (1.8, -0.92), (1.75, -0.72), (1.0, -0.62)])
    P.poly(ICE_D, [(0.95, -0.72), (1.7, -0.7), (1.55, -0.55), (1.0, -0.56)])
    P.line(WHITE, 1.0, -1.08, 0.7, -1.45, 0.07)
    P.line(WHITE, 1.15, -1.1, 0.95, -1.5, 0.06)
    P.circle(c["a"] if False else (140, 230, 255), 1.22, -0.92, 0.08)
    P.poly(mem, [(0.0, -0.2), (0.3, -1.5), (-0.6, -2.3), (-0.9, -1.3), (-1.3, -0.9), (-0.5, 0.0)], 240)
    P.line(ICE, 0.0, -0.2, 0.3, -1.5, 0.08)
    P.line(ICE, 0.1, -0.8, -0.6, -2.3, 0.06)
    P.line(ICE, 0.0, -0.6, -1.3, -0.9, 0.06)


def a_lichking(P, c):
    armor = (78, 94, 126)
    armor_l = (120, 140, 176)
    P.poly((36, 44, 74), [(-0.5, -0.45), (0.25, -0.45), (0.1, 1.0), (-0.85, 1.0)])
    legs(P, darken(armor, 0.2), spread=0.26, w=0.28, boots=armor)
    P.rect(armor, -0.52, -0.46, 1.04, 1.0, rad=0.28)
    P.rect(armor_l, -0.3, -0.3, 0.6, 0.5, rad=0.12)
    P.circle(ICE, 0, -0.05, 0.1)
    P.poly(armor_l, [(-0.75, -0.55), (-0.3, -0.5), (-0.4, -0.15), (-0.85, -0.2)])
    P.poly(armor_l, [(0.75, -0.55), (0.3, -0.5), (0.4, -0.15), (0.85, -0.2)])
    P.poly(ICE, [(-0.85, -0.2), (-1.0, -0.62), (-0.75, -0.55)])
    P.poly(ICE, [(0.85, -0.2), (1.0, -0.62), (0.75, -0.55)])
    P.circle(armor, 0, -0.85, 0.4)
    P.poly(ICE, [(-0.36, -1.0), (-0.3, -1.45), (-0.14, -1.1), (0.0, -1.55), (0.14, -1.1), (0.3, -1.45),
                 (0.36, -1.0)])
    P.rect(DARK, -0.22, -0.92, 0.5, 0.2, rad=0.05)
    P.circle((120, 240, 255), -0.08, -0.82, 0.07)
    P.circle((120, 240, 255), 0.16, -0.82, 0.07)
    P.bar((180, 232, 255), 0.62, 0.1, 1.3, -1.55, 0.22)
    P.line(WHITE, 0.66, -0.02, 1.26, -1.45, 0.05)
    for i in range(3):
        t = 0.25 + i * 0.22
        P.circle((40, 120, 200), 0.62 + 0.68 * t, 0.1 - 1.65 * t, 0.04)
    P.bar(armor_l, 0.42, 0.0, 0.82, 0.2, 0.12)
    P.circle(BONE, 0.58, 0.28, 0.1)


# ---------------------------------------------------------------- 兽人部落
def a_grunt(P, c):
    legs(P, LEATHER, spread=0.26, w=0.27, boots=DARK)
    P.bar(WOOD, 0.62, 0.45, 0.72, -1.05, 0.11)
    P.poly(STEEL, [(0.62, -1.18), (1.22, -1.32), (1.32, -0.72), (0.72, -0.8)])
    P.poly(STEEL_L, [(1.1, -1.28), (1.3, -1.3), (1.32, -0.75), (1.18, -0.76)])
    P.rect(LEATHER, -0.5, -0.4, 1.0, 0.95, rad=0.28)
    P.rect(c["p"], -0.5, 0.05, 1.0, 0.16)
    P.poly(c["p"], [(-0.2, 0.2), (0.2, 0.2), (0.14, 0.62), (-0.14, 0.62)])
    P.circle(STEEL_D, -0.46, -0.32, 0.26)
    P.poly(STEEL_L, [(-0.58, -0.5), (-0.62, -0.78), (-0.4, -0.54)])
    P.circle(ORC, 0.05, -0.8, 0.4)
    P.circle(ORC_D, 0.2, -0.62, 0.2)
    P.poly(BONE, [(0.1, -0.6), (0.16, -0.82), (0.22, -0.6)])
    P.poly(BONE, [(0.3, -0.6), (0.36, -0.8), (0.42, -0.6)])
    P.rect(DARK, 0.1, -0.92, 0.34, 0.06)
    P.circle((200, 40, 30), 0.3, -0.86, 0.05)
    P.poly(DARK, [(-0.2, -1.12), (0.0, -1.38), (0.12, -1.12)])


def a_axethrower(P, c):
    legs(P, LEATHER, spread=0.2, w=0.2, bot=1.0, boots=None)
    P.rect(LEATHER, -0.4, -0.45, 0.8, 0.95, rad=0.25)
    P.rect(c["p"], -0.4, 0.08, 0.8, 0.12)
    P.poly(STEEL_D, [(-0.62, -0.35), (-0.4, -0.75), (-0.25, -0.4)])
    for i in range(3):
        P.circle(BONE, -0.25 + i * 0.25, -0.38, 0.06)
    P.circle(TROLL, 0.08, -0.85, 0.36)
    P.poly(TROLL, [(-0.25, -0.9), (-0.7, -1.05), (-0.3, -0.75)])
    P.poly(c["p"], [(-0.25, -1.05), (0.05, -1.5), (0.3, -1.08), (0.05, -1.12)])
    P.poly(BONE, [(0.3, -0.62), (0.42, -0.88), (0.46, -0.6)])
    P.circle(DARK, 0.25, -0.9, 0.05)
    P.bar(TROLL, 0.3, -0.35, 0.65, -0.9, 0.13)
    P.bar(WOOD, 0.6, -0.8, 0.85, -1.25, 0.08)
    P.poly(STEEL_L, [(0.78, -1.32), (1.1, -1.12), (0.88, -1.0)])


def a_wolfrider(P, c):
    wolf = (128, 124, 120)
    wolf_d = (88, 84, 82)
    P.rect(wolf_d, -0.85, 0.15, 0.24, 0.85, rad=0.1)
    P.rect(wolf_d, 0.55, 0.15, 0.24, 0.85, rad=0.1)
    P.bar(wolf, -0.95, -0.05, -1.55, -0.45, 0.2)
    P.ellipse(wolf, -0.05, 0.05, 2.0, 0.85)
    P.ellipse(lighten(wolf, 0.25), 0.0, 0.25, 1.4, 0.4)
    P.rect(wolf, -0.6, 0.2, 0.24, 0.8, rad=0.1)
    P.rect(wolf, 0.82, 0.15, 0.24, 0.85, rad=0.1)
    P.circle(wolf, 1.0, -0.38, 0.36)
    P.poly(wolf, [(1.2, -0.5), (1.72, -0.3), (1.65, -0.12), (1.2, -0.18)])
    P.poly(wolf_d, [(0.85, -0.65), (0.9, -1.0), (1.08, -0.68)])
    P.circle((255, 210, 60), 1.15, -0.45, 0.06)
    P.poly(WHITE, [(1.45, -0.18), (1.5, -0.05), (1.55, -0.18)])
    P.rect(LEATHER, -0.2, -0.95, 0.5, 0.6, rad=0.14)
    P.rect(c["p"], -0.2, -0.55, 0.5, 0.1)
    P.circle(ORC, 0.08, -1.18, 0.27)
    P.poly(BONE, [(0.18, -1.02), (0.22, -1.18), (0.27, -1.02)])
    P.bar(WOOD, -0.3, -0.5, 1.4, -1.45, 0.07)
    P.poly(STEEL_L, [(1.32, -1.55), (1.62, -1.6), (1.42, -1.35)])


def a_shaman(P, c):
    legs(P, LEATHER, boots=DARK)
    P.poly(FUR, [(-0.55, -0.45), (0.45, -0.45), (0.55, 0.65), (-0.62, 0.7)])
    P.poly(FUR_D, [(0.0, -0.45), (0.45, -0.45), (0.55, 0.65), (0.1, 0.68)])
    P.rect(c["p"], -0.45, 0.05, 0.9, 0.1)
    P.circle(BONE, -0.45, -0.38, 0.2)
    P.circle(DARK, -0.5, -0.4, 0.05)
    P.circle(ORC, 0.06, -0.8, 0.37)
    P.poly(BONE, [(0.16, -0.62), (0.2, -0.8), (0.26, -0.62)])
    P.poly((60, 160, 230), [(-0.3, -1.05), (-0.2, -1.5), (-0.08, -1.08)])
    P.poly(c["p"], [(-0.08, -1.12), (0.05, -1.55), (0.15, -1.1)])
    P.poly(WHITE, [(0.12, -1.1), (0.32, -1.45), (0.35, -1.05)])
    P.bar(WOOD, 0.62, 0.98, 0.62, -0.95, 0.1)
    P.circle((80, 170, 255), 0.62, -1.12, 0.19)
    P.circle(WHITE, 0.58, -1.17, 0.07)
    P.line(c["p"], 0.5, -0.9, 0.38, -0.6, 0.05)
    P.line((80, 170, 255), 0.74, -0.9, 0.86, -0.62, 0.05)


def a_tauren(P, c):
    hide = (138, 92, 56)
    hide_d = (100, 64, 38)
    P.rect(hide_d, -0.5, 0.42, 0.34, 0.58, rad=0.12)
    P.rect(hide_d, 0.16, 0.42, 0.34, 0.58, rad=0.12)
    P.rect(DARK, -0.53, 0.86, 0.4, 0.14, rad=0.05)
    P.rect(DARK, 0.13, 0.86, 0.4, 0.14, rad=0.05)
    P.ellipse(hide, 0, -0.05, 1.5, 1.25)
    P.ellipse(lighten(hide, 0.15), 0.1, 0.05, 0.9, 0.85)
    P.rect(c["p"], -0.6, 0.3, 1.2, 0.18)
    P.poly(c["p"], [(-0.25, 0.45), (0.25, 0.45), (0.2, 0.85), (-0.2, 0.85)])
    P.circle(hide, 0.18, -0.72, 0.38)
    P.ellipse(lighten(hide, 0.25), 0.42, -0.6, 0.4, 0.3)
    P.ring(GOLD, 0.55, -0.52, 0.09, 0.04)
    P.poly(BONE, [(-0.1, -0.95), (-0.5, -1.1), (-0.6, -1.45), (-0.3, -1.12)])
    P.poly(BONE, [(0.4, -0.95), (0.75, -1.1), (0.95, -1.42), (0.6, -1.12)])
    P.circle(DARK, 0.3, -0.8, 0.05)
    P.bar(WOOD_D, 0.75, 0.6, 0.95, -1.15, 0.16)
    P.rect(WOOD, 0.68, -1.4, 0.55, 0.5, rad=0.1)
    P.rect(c["p"], 0.68, -1.2, 0.55, 0.08)
    P.circle(hide, 0.72, 0.0, 0.18)


def a_warchief(P, c):
    armor = (52, 46, 50)
    P.poly(c["p"], [(-0.5, -0.5), (-0.95, -0.7), (-0.95, 0.4), (-0.55, 0.2)])
    legs(P, armor, spread=0.28, w=0.3, boots=DARK)
    P.rect(armor, -0.55, -0.48, 1.1, 1.02, rad=0.3)
    P.rect(c["p"], -0.55, 0.08, 1.1, 0.14)
    P.poly(c["p"], [(-0.22, 0.2), (0.22, 0.2), (0.18, 0.7), (-0.18, 0.7)])
    for sx in (-0.55, 0.55):
        P.circle(STEEL_D, sx, -0.36, 0.3)
        P.poly(STEEL_L, [(sx - 0.1, -0.55), (sx, -0.95), (sx + 0.1, -0.55)])
    P.circle(ORC, 0.06, -0.9, 0.42)
    P.poly(DARK, [(-0.35, -0.95), (-0.65, -0.2), (-0.3, -0.5)])
    P.poly(DARK, [(-0.3, -1.2), (0.25, -1.3), (-0.4, -0.8)])
    P.line(c["p"], 0.1, -1.05, 0.4, -0.9, 0.07)
    P.poly(BONE, [(0.2, -0.66), (0.25, -0.92), (0.31, -0.66)])
    P.poly(BONE, [(0.38, -0.66), (0.43, -0.88), (0.48, -0.66)])
    P.circle((255, 60, 40), 0.33, -0.96, 0.06)
    P.bar(WOOD_D, 0.55, 0.65, 0.85, -1.35, 0.13)
    P.poly((150, 30, 30), [(0.7, -1.5), (1.55, -1.75), (1.65, -0.9), (0.85, -0.98)])
    P.poly((230, 70, 50), [(1.3, -1.68), (1.55, -1.72), (1.62, -0.95), (1.4, -0.98)])
    P.poly(STEEL, [(0.75, -1.45), (0.25, -1.65), (0.3, -1.05), (0.8, -1.0)])


# ---------------------------------------------------------------- 机械联邦
def a_droid(P, c):
    P.rect(STEEL_D, -0.38, 0.45, 0.24, 0.55, rad=0.06)
    P.rect(STEEL_D, 0.14, 0.45, 0.24, 0.55, rad=0.06)
    P.rect(STEEL, -0.48, -0.45, 0.96, 0.95, rad=0.15)
    P.rect(STEEL_L, -0.42, -0.4, 0.4, 0.4, rad=0.08)
    P.rect(c["p"], -0.48, 0.12, 0.96, 0.08)
    P.rect(STEEL, -0.32, -1.05, 0.64, 0.55, rad=0.18)
    P.rect(DARK, -0.15, -0.88, 0.45, 0.18, rad=0.06)
    P.circle(c["p"], 0.15, -0.79, 0.08)
    P.line(STEEL_D, -0.1, -1.05, -0.2, -1.32, 0.05)
    P.circle(c["a"], -0.2, -1.34, 0.06)
    P.bar(STEEL_D, 0.45, -0.1, 0.62, 0.2, 0.12)
    P.bar(c["a"], 0.6, 0.2, 1.05, -0.7, 0.1)
    P.ellipse(c["p"], 0.7, -0.05, 0.42, 1.25, a=120)
    P.ellipse(lighten(c["p"], 0.5), 0.7, -0.05, 0.42, 1.25, a=230, width=0.05)


def a_rifleman(P, c):
    suit = (70, 88, 112)
    legs(P, darken(suit, 0.2), boots=DARK)
    P.rect(STEEL_D, -0.65, -0.45, 0.3, 0.7, rad=0.08)
    P.rect(suit, -0.42, -0.42, 0.84, 0.92, rad=0.22)
    P.rect(STEEL, -0.32, -0.36, 0.64, 0.4, rad=0.1)
    P.rect(c["p"], -0.42, 0.1, 0.84, 0.08)
    P.circle(STEEL, 0.02, -0.82, 0.38)
    P.rect(c["p"], 0.0, -0.9, 0.42, 0.16, rad=0.06)
    P.rect(DARK, 0.1, -0.2, 1.1, 0.16, rad=0.04)
    P.rect(STEEL_D, 0.3, -0.1, 0.16, 0.3, rad=0.04)
    P.rect(STEEL_L, 0.25, -0.32, 0.4, 0.1, rad=0.03)
    P.circle(c["p"], 1.18, -0.12, 0.05)


def a_flamewalker(P, c):
    P.bar(STEEL_D, -0.3, 0.1, -0.5, 0.55, 0.16)
    P.bar(STEEL_D, -0.5, 0.55, -0.3, 1.0, 0.14)
    P.bar(STEEL_D, 0.3, 0.1, 0.5, 0.55, 0.16)
    P.bar(STEEL_D, 0.5, 0.55, 0.3, 1.0, 0.14)
    P.rect(DARK, -0.55, 0.9, 0.4, 0.12, rad=0.04)
    P.rect(DARK, 0.15, 0.9, 0.4, 0.12, rad=0.04)
    P.ellipse((200, 80, 50), -0.75, -0.25, 0.4, 0.75)
    P.ellipse((230, 120, 70), -0.78, -0.32, 0.18, 0.4)
    P.rect(STEEL, -0.6, -0.65, 1.2, 0.85, rad=0.25)
    for i in range(4):
        P.poly(c["a"], [(-0.55 + i * 0.28, 0.2), (-0.42 + i * 0.28, 0.2), (-0.32 + i * 0.28, 0.0),
                        (-0.45 + i * 0.28, 0.0)])
    P.ellipse(c["p"], 0.15, -0.48, 0.6, 0.35, a=200)
    P.ellipse(WHITE, 0.08, -0.54, 0.22, 0.1, a=200)
    P.rect(STEEL_D, 0.45, -0.25, 0.75, 0.22, rad=0.06)
    P.rect(DARK, 1.1, -0.29, 0.14, 0.3, rad=0.03)
    P.circle((255, 140, 40), 1.25, -0.14, 0.07)


def a_rocketeer(P, c):
    suit = (82, 96, 118)
    legs(P, darken(suit, 0.2), boots=DARK)
    P.rect(STEEL_D, -0.66, -0.5, 0.32, 0.75, rad=0.08)
    for i in range(3):
        P.poly(c["a"], [(-0.62 + i * 0.1, -0.5), (-0.57 + i * 0.1, -0.68), (-0.52 + i * 0.1, -0.5)])
    P.rect(suit, -0.42, -0.42, 0.84, 0.92, rad=0.22)
    P.rect(c["p"], -0.42, 0.1, 0.84, 0.08)
    P.circle(STEEL, 0.0, -0.8, 0.36)
    P.rect(c["p"], 0.0, -0.88, 0.38, 0.14, rad=0.05)
    P.rect(STEEL_D, -0.5, -0.62, 1.55, 0.3, rad=0.12)
    P.rect(STEEL, -0.5, -0.62, 1.55, 0.1, rad=0.05)
    P.rect(c["a"], -0.2, -0.62, 0.14, 0.3)
    P.circle(DARK, 1.05, -0.47, 0.15)
    P.poly((255, 120, 60), [(1.05, -0.55), (1.22, -0.47), (1.05, -0.39)])


def a_tank(P, c):
    hull = (96, 110, 128)
    P.rect(DARK, -1.25, 0.25, 2.5, 0.65, rad=0.3)
    for i in range(6):
        P.circle(STEEL_D, -1.0 + i * 0.4, 0.58, 0.17)
        P.circle(STEEL, -1.0 + i * 0.4, 0.58, 0.08)
    P.poly(hull, [(-1.35, 0.3), (1.35, 0.3), (1.15, -0.25), (-1.2, -0.25)])
    P.poly(lighten(hull, 0.2), [(-1.2, -0.25), (1.15, -0.25), (1.2, -0.12), (-1.25, -0.12)])
    P.rect(c["p"], -1.25, 0.05, 2.5, 0.09)
    P.ellipse(hull, -0.1, -0.5, 1.3, 0.75)
    P.ellipse(lighten(hull, 0.18), -0.2, -0.62, 0.8, 0.35)
    P.rect(STEEL_D, 0.4, -0.66, 1.4, 0.22, rad=0.06)
    P.rect(DARK, 1.72, -0.72, 0.2, 0.34, rad=0.04)
    P.rect(c["a"], -0.55, -0.88, 0.12, 0.22)
    P.circle(c["p"], -0.3, -0.55, 0.07)


def a_titan(P, c):
    frame = (110, 124, 146)
    frame_l = (170, 184, 204)
    P.rect(darken(frame, 0.25), -0.55, 0.3, 0.38, 0.7, rad=0.1)
    P.rect(darken(frame, 0.25), 0.17, 0.3, 0.38, 0.7, rad=0.1)
    P.rect(DARK, -0.62, 0.86, 0.5, 0.16, rad=0.05)
    P.rect(DARK, 0.12, 0.86, 0.5, 0.16, rad=0.05)
    P.rect(STEEL_D, -1.25, -0.3, 0.5, 0.9, rad=0.14)
    P.rect(DARK, -1.5, 0.35, 0.75, 0.22, rad=0.06)
    P.rect(frame, -0.7, -0.75, 1.4, 1.15, rad=0.3)
    P.rect(frame_l, -0.55, -0.65, 1.1, 0.35, rad=0.12)
    P.circle(c["p"], 0.0, -0.15, 0.24)
    P.circle(WHITE, -0.05, -0.2, 0.09)
    for sx in (-0.8, 0.8):
        P.rect(frame_l, sx - 0.32, -0.95, 0.64, 0.42, rad=0.12)
        for i in range(3):
            P.poly(c["a"], [(sx - 0.28 + i * 0.2, -0.53), (sx - 0.2 + i * 0.2, -0.53),
                            (sx - 0.1 + i * 0.2, -0.75), (sx - 0.18 + i * 0.2, -0.75)])
    P.rect(frame, -0.25, -1.25, 0.5, 0.42, rad=0.12)
    P.rect(DARK, -0.12, -1.12, 0.36, 0.14, rad=0.04)
    P.rect(c["p"], -0.05, -1.1, 0.25, 0.08)
    P.line(STEEL_D, 0.15, -1.25, 0.25, -1.6, 0.05)
    P.circle((255, 80, 60), 0.25, -1.62, 0.06)
    P.rect(STEEL_D, 0.75, -0.35, 0.5, 0.95, rad=0.14)
    P.rect(DARK, 0.95, 0.12, 0.95, 0.3, rad=0.08)
    P.rect(STEEL, 0.95, 0.12, 0.95, 0.1, rad=0.04)
    P.circle(c["p"], 1.88, 0.27, 0.08)


# ---------------------------------------------------------------- 精灵森林
def elf_head(P, c, x, y, hair):
    P.circle(hair, x - 0.06, y - 0.03, 0.36)
    P.circle(SKIN, x + 0.06, y + 0.02, 0.29)
    P.poly(SKIN, [(x + 0.18, y - 0.05), (x + 0.5, y - 0.3), (x + 0.26, y + 0.06)])
    P.poly(hair, [(x - 0.4, y - 0.1), (x - 0.55, y + 0.5), (x - 0.15, y + 0.15)])


def a_bladedancer(P, c):
    legs(P, darken(c["d"], -0.1) if False else LEAF_D, spread=0.2, w=0.2, boots=BARK_D)
    P.poly(c["d"], [(-0.4, -0.4), (-0.75, 0.6), (-0.2, 0.4)])
    P.rect(LEAF, -0.36, -0.42, 0.72, 0.86, rad=0.22)
    P.rect(c["s"], -0.36, 0.05, 0.72, 0.08)
    elf_head(P, c, 0.02, -0.8, (225, 232, 240))
    P.arc(STEEL_L, 0.55, -0.35, 0.55, 0.55, 0.3, 2.4, 0.08)
    P.bar(BARK_D, 0.42, -0.1, 0.62, 0.05, 0.08)
    P.arc(STEEL_L, -0.35, 0.05, 0.5, 0.5, 2.0, 3.9, 0.08)
    P.circle(c["p"], 0.9, -0.62, 0.06)


def a_ranger(P, c):
    legs(P, BARK, boots=BARK_D)
    P.rect(BARK, -0.64, -0.62, 0.22, 0.76, rad=0.08)
    P.poly(LEAF_D, [(-0.42, -0.5), (-0.7, 0.75), (0.1, 0.6)])
    P.rect(LEAF, -0.38, -0.4, 0.76, 0.86, rad=0.22)
    P.rect(c["s"], -0.38, 0.06, 0.76, 0.08)
    P.circle(LEAF_D, 0, -0.8, 0.42)
    P.poly(LEAF_D, [(-0.4, -0.85), (-0.1, -1.35), (0.34, -0.95)])
    P.circle(SKIN, 0.1, -0.76, 0.26)
    P.poly(SKIN, [(0.25, -0.82), (0.52, -1.0), (0.3, -0.7)])
    P.arc((235, 230, 200), 0.5, -0.2, 0.4, 1.05, -1.4, 1.4, 0.09)
    P.line(WHITE, 0.57, -1.22, 0.57, 0.82, 0.03)
    P.line(BARK_D, 0.22, -0.2, 1.2, -0.2, 0.05)
    P.poly(c["p"], [(1.2, -0.28), (1.38, -0.2), (1.2, -0.12)])
    P.circle(SKIN, 0.3, -0.2, 0.1)


def a_bear(P, c):
    fur = (122, 84, 52)
    fur_d = (88, 58, 36)
    P.rect(fur_d, -0.95, 0.15, 0.36, 0.85, rad=0.14)
    P.rect(fur_d, 0.45, 0.15, 0.36, 0.85, rad=0.14)
    P.ellipse(fur, -0.1, -0.05, 2.0, 1.3)
    P.ellipse(lighten(fur, 0.15), -0.1, -0.25, 1.4, 0.6)
    P.rect(fur, -0.6, 0.2, 0.36, 0.8, rad=0.14)
    P.rect(fur, 0.75, 0.2, 0.36, 0.8, rad=0.14)
    P.circle(fur, 1.0, -0.5, 0.48)
    P.ellipse(lighten(fur, 0.3), 1.3, -0.38, 0.45, 0.32)
    P.circle(DARK, 1.48, -0.42, 0.08)
    P.circle(fur_d, 0.82, -0.92, 0.15)
    P.circle(c["p"], 1.08, -0.62, 0.06)
    for i in range(3):
        P.line(c["p"], -0.6 + i * 0.35, -0.55, -0.45 + i * 0.35, -0.2, 0.06)


def a_druid(P, c):
    P.poly(LEAF_D, [(-0.36, -0.42), (0.36, -0.42), (0.6, 1.0), (-0.6, 1.0)])
    P.poly(LEAF, [(-0.2, -0.4), (0.2, -0.4), (0.32, 1.0), (-0.32, 1.0)])
    for i in range(4):
        y = -0.1 + i * 0.28
        P.poly(lighten(LEAF, 0.2), [(-0.35 - i * 0.05, y), (-0.1, y - 0.1), (-0.05, y + 0.08)])
    P.rect(BARK, -0.4, 0.05, 0.8, 0.08)
    elf_head(P, c, 0.02, -0.8, (120, 90, 60))
    P.line(BARK_D, -0.1, -1.05, -0.35, -1.5, 0.06)
    P.line(BARK_D, -0.25, -1.3, -0.5, -1.35, 0.05)
    P.line(BARK_D, 0.12, -1.05, 0.3, -1.52, 0.06)
    P.line(BARK_D, 0.24, -1.35, 0.48, -1.42, 0.05)
    P.bar(BARK, 0.62, 0.98, 0.66, -0.95, 0.1)
    P.ellipse(LEAF, 0.85, -1.05, 0.4, 0.2)
    P.ellipse(LEAF, 0.45, -1.15, 0.36, 0.18)
    P.circle(c["p"], 0.66, -1.12, 0.15)


def a_treant(P, c):
    P.bar(BARK_D, -0.35, 0.3, -0.55, 1.0, 0.3)
    P.bar(BARK_D, 0.35, 0.3, 0.55, 1.0, 0.3)
    P.poly(BARK, [(-0.6, 0.45), (0.6, 0.45), (0.45, -0.9), (-0.45, -0.9)])
    P.poly(BARK_D, [(0.1, 0.45), (0.6, 0.45), (0.45, -0.9), (0.15, -0.9)])
    for i in range(4):
        P.line(BARK_D, -0.35 + i * 0.2, 0.4, -0.3 + i * 0.18, -0.8, 0.05)
    P.circle(DARK, 0.0, -0.45, 0.1)
    P.circle(DARK, 0.3, -0.45, 0.1)
    P.circle((220, 255, 120), 0.0, -0.45, 0.05)
    P.circle((220, 255, 120), 0.3, -0.45, 0.05)
    P.bar(BARK, 0.45, -0.5, 1.05, -0.05, 0.22)
    P.bar(BARK, 1.05, -0.05, 1.25, 0.35, 0.16)
    P.bar(BARK, -0.45, -0.5, -0.95, 0.1, 0.22)
    for (x, y, r) in ((-0.5, -1.15, 0.5), (0.4, -1.2, 0.55), (0.0, -1.55, 0.55), (-0.85, -0.85, 0.35),
                      (0.85, -0.9, 0.35)):
        P.circle(LEAF_D, x, y, r)
        P.circle(LEAF, x - r * 0.2, y - r * 0.25, r * 0.6)
    P.circle(c["p"], 0.2, -1.6, 0.08)
    P.circle(c["p"], -0.55, -1.2, 0.07)


def a_priestess(P, c):
    tiger = (238, 236, 242)
    stripe = (90, 90, 110)
    P.rect((200, 198, 210), -0.95, 0.2, 0.28, 0.8, rad=0.1)
    P.rect((200, 198, 210), 0.6, 0.2, 0.28, 0.8, rad=0.1)
    P.bar(tiger, -1.0, -0.05, -1.55, -0.55, 0.16)
    P.ellipse(tiger, -0.05, 0.08, 2.05, 0.85)
    for i in range(4):
        x = -0.6 + i * 0.3
        P.line(stripe, x, -0.25, x + 0.1, 0.2, 0.07)
    P.rect(tiger, -0.65, 0.25, 0.28, 0.75, rad=0.1)
    P.rect(tiger, 0.85, 0.2, 0.28, 0.8, rad=0.1)
    P.circle(tiger, 1.05, -0.35, 0.4)
    P.ellipse(tiger, 1.35, -0.25, 0.4, 0.3)
    P.circle((80, 180, 255), 1.15, -0.45, 0.07)
    P.poly(tiger, [(0.85, -0.6), (0.92, -0.9), (1.1, -0.65)])
    P.line(stripe, 0.95, -0.15, 1.1, -0.05, 0.05)
    P.rect((200, 210, 230), -0.25, -0.95, 0.52, 0.65, rad=0.15)
    P.rect(c["p"], -0.25, -0.55, 0.52, 0.08)
    elf_head(P, c, 0.06, -1.22, (220, 226, 245))
    P.arc((200, 230, 255), 0.45, -0.85, 0.35, 0.85, -1.35, 1.35, 0.09)
    P.line(WHITE, 0.52, -1.67, 0.52, -0.03, 0.03)
    P.circle((255, 250, 210), -0.35, -1.6, 0.18)
    P.circle((200, 210, 230), -0.27, -1.66, 0.15)


# ---------------------------------------------------------------- 虚空天灾
def a_larva(P, c):
    for i, (x, r) in enumerate(((-0.75, 0.38), (-0.3, 0.5), (0.2, 0.58))):
        P.circle(VOID_D if i % 2 else VOID, x, 0.45, r)
        P.circle(lighten(VOID, 0.2), x - r * 0.2, 0.45 - r * 0.3, r * 0.4)
    P.circle(VOID, 0.75, 0.3, 0.5)
    P.circle(DARK, 1.0, 0.35, 0.22)
    P.circle(c["a"], 1.0, 0.35, 0.1)
    P.circle(VOID_L, 0.62, 0.05, 0.08)
    for i in range(3):
        P.line(VOID_D, -0.5 + i * 0.45, 0.9, -0.55 + i * 0.45, 1.0, 0.08)


def a_spitter(P, c):
    P.ellipse(VOID_D, -0.4, 0.75, 1.3, 0.45)
    P.bar(VOID, -0.6, 0.7, 0.0, 0.4, 0.4)
    P.bar(VOID, 0.0, 0.4, 0.2, -0.4, 0.34)
    P.bar(VOID, 0.2, -0.4, 0.55, -0.85, 0.3)
    P.poly(VOID_D, [(0.25, -1.2), (0.0, -0.7), (0.45, -0.8)])
    P.poly(VOID_D, [(0.6, -1.25), (0.85, -0.75), (0.5, -0.8)])
    P.circle(VOID, 0.62, -0.85, 0.32)
    P.circle(c["a"], 0.85, -0.82, 0.13)
    P.circle(VOID_L, 0.6, -0.98, 0.06)
    for i in range(3):
        P.poly(VOID_L, [(-0.2 + i * 0.18, -0.2 - i * 0.25), (-0.35 + i * 0.18, -0.35 - i * 0.25),
                        (-0.1 + i * 0.18, -0.3 - i * 0.25)])


def a_carapace(P, c):
    for i in range(3):
        x = -0.75 + i * 0.6
        P.bar(VOID_D, x, 0.2, x - 0.15, 1.0, 0.14)
    P.ellipse(VOID_D, 0, 0.1, 2.1, 1.3)
    P.ellipse(VOID, -0.05, -0.05, 1.9, 1.05)
    for i in range(3):
        P.arc(VOID_D, -0.55 + i * 0.5, -0.05, 0.35, 0.5, 0.0, 3.14, 0.06)
    P.line(c["a"], -0.6, 0.0, -0.2, -0.25, 0.04)
    P.line(c["a"], 0.2, 0.1, 0.5, -0.2, 0.04)
    P.circle(VOID_D, 1.0, 0.1, 0.42)
    P.poly(BONE_D, [(1.2, -0.05), (1.75, -0.4), (1.35, 0.15)])
    P.poly(BONE_D, [(1.0, -0.2), (1.25, -0.85), (1.2, -0.1)])
    P.circle(c["a"], 1.18, 0.12, 0.08)


def a_flyer(P, c):
    mem = (120, 40, 150)
    P.poly(mem, [(-0.1, -0.1), (-0.8, -1.2), (-1.7, -0.9), (-1.3, -0.3), (-1.8, 0.1), (-0.6, 0.2)], 235)
    P.poly(mem, [(0.1, -0.1), (0.6, -1.3), (1.6, -1.0), (1.2, -0.35), (1.7, 0.05), (0.6, 0.2)], 235)
    P.line(VOID_L, 0, -0.1, -0.8, -1.2, 0.05)
    P.line(VOID_L, 0, -0.1, 0.6, -1.3, 0.05)
    P.ellipse(VOID, 0, 0.1, 0.6, 0.85)
    P.circle(VOID, 0.12, -0.4, 0.3)
    P.poly(VOID, [(-0.05, -0.6), (-0.1, -0.88), (0.08, -0.65)])
    P.poly(VOID, [(0.22, -0.62), (0.32, -0.9), (0.35, -0.6)])
    P.circle(c["a"], 0.25, -0.42, 0.07)
    P.circle(c["a"], 0.05, -0.42, 0.06)
    P.bar(VOID_D, -0.1, 0.5, -0.15, 0.95, 0.07)
    P.bar(VOID_D, 0.15, 0.5, 0.2, 0.95, 0.07)


def a_brood(P, c):
    for i in range(5):
        a = math.pi * (0.1 + i * 0.2)
        P.bar(VOID_D, math.cos(a) * 0.6, 0.4, math.cos(a) * 1.25, 1.0, 0.13)
    P.ellipse(VOID_D, 0, -0.05, 2.1, 1.75)
    P.ellipse(VOID, -0.05, -0.15, 1.85, 1.45)
    for (x, y, r) in ((-0.45, -0.3, 0.22), (0.2, -0.5, 0.25), (0.4, 0.1, 0.2), (-0.15, 0.25, 0.2)):
        P.circle(VOID_D, x, y, r + 0.06)
        P.circle(c["a"], x, y, r, 210)
        P.circle(WHITE, x - r * 0.3, y - r * 0.3, r * 0.25, 200)
    for i in range(4):
        P.line(VOID_D, -0.8 + i * 0.5, -0.7, -0.6 + i * 0.4, 0.5, 0.04)


def a_behemoth(P, c):
    rock = (70, 40, 92)
    P.rect(darken(rock, 0.2), -0.75, 0.35, 0.45, 0.65, rad=0.15)
    P.rect(darken(rock, 0.2), 0.25, 0.35, 0.45, 0.65, rad=0.15)
    P.ellipse(rock, 0, -0.1, 2.0, 1.6)
    P.ellipse(lighten(rock, 0.15), -0.1, -0.3, 1.4, 0.8)
    for (x, y, h) in ((-0.6, -0.8, 0.75), (-0.1, -0.95, 0.95), (0.4, -0.85, 0.7)):
        P.poly(VOID_L, [(x - 0.15, y + 0.15), (x, y - h), (x + 0.15, y + 0.15)])
        P.poly(WHITE, [(x - 0.03, y), (x, y - h * 0.8), (x + 0.04, y)], 180)
    P.line(c["a"], -0.5, 0.1, -0.1, -0.2, 0.06)
    P.line(c["a"], -0.1, -0.2, 0.25, 0.25, 0.06)
    P.bar(rock, 0.75, -0.1, 1.25, 0.45, 0.4)
    P.circle(darken(rock, 0.1), 1.3, 0.55, 0.3)
    P.circle(rock, 0.95, -0.6, 0.4)
    P.circle(c["a"], 1.12, -0.62, 0.1)
    P.poly(BONE_D, [(0.8, -0.95), (0.65, -1.35), (1.0, -0.98)])


def a_voidlord(P, c):
    for i in range(6):
        a = math.pi * (0.15 + i * 0.14)
        x0 = math.cos(a) * 0.5
        P.bar(VOID_D, x0, 0.4, x0 * 2.6, 1.0 + (i % 2) * 0.2, 0.12)
        P.circle(c["a"], x0 * 2.6, 1.0 + (i % 2) * 0.2, 0.07)
    for i in range(7):
        a = math.pi * (1.1 + i * 0.13)
        P.poly(VOID_L, [(math.cos(a - 0.08) * 0.85, math.sin(a - 0.08) * 0.85 - 0.1),
                        (math.cos(a) * 1.7, math.sin(a) * 1.7 - 0.1),
                        (math.cos(a + 0.08) * 0.85, math.sin(a + 0.08) * 0.85 - 0.1)])
    P.circle(VOID_D, 0, -0.1, 1.0)
    P.circle(VOID, -0.05, -0.15, 0.85)
    P.ellipse(WHITE, 0.1, -0.1, 1.05, 0.7)
    P.circle(c["p"], 0.18, -0.1, 0.32)
    P.circle(DARK, 0.22, -0.1, 0.14)
    P.circle(WHITE, 0.1, -0.2, 0.06)


# ---------------------------------------------------------------- 神话单位（危机大招召唤）
def a_archangel(P, c):
    """大天使·圣裁者：三对羽翼、金甲白袍、光环与高举的圣剑。"""
    wb = darken(c["p"], 0.18)
    wm = lighten(c["p"], 0.2)
    wf = (255, 252, 236)
    for sgn in (-1, 1):
        P.poly(wb, [(sgn * 0.2, -1.0), (sgn * 1.0, -3.1), (sgn * 2.0, -4.0), (sgn * 2.6, -3.6), (sgn * 2.2, -2.6),
                    (sgn * 3.0, -2.4), (sgn * 2.4, -1.4), (sgn * 1.0, -0.6)])
        P.poly(wm, [(sgn * 0.2, -0.8), (sgn * 1.4, -2.2), (sgn * 2.8, -2.6), (sgn * 3.4, -1.9), (sgn * 2.8, -1.4),
                    (sgn * 3.3, -0.8), (sgn * 2.2, -0.4), (sgn * 0.9, -0.1)])
        for i in range(5):
            t = i / 4
            P.line(lighten(wm, 0.55), sgn * 0.3, -0.8, sgn * (1.2 + t * 1.9), -2.4 + t * 1.6, 0.04)
        P.poly(wf, [(sgn * 0.2, -0.5), (sgn * 1.2, -1.0), (sgn * 2.4, -0.8), (sgn * 2.6, -0.1), (sgn * 1.9, 0.3),
                    (sgn * 2.0, 0.9), (sgn * 1.0, 0.5)])
        for i in range(3):
            P.line(darken(wf, 0.12), sgn * 0.4, -0.5, sgn * (1.4 + i * 0.4), -0.6 + i * 0.45, 0.035)
    P.poly(c["s"], [(-0.5, -0.5), (0.5, -0.5), (0.78, 1.0), (0.0, 0.86), (-0.78, 1.0)])
    P.poly(darken(c["s"], 0.12), [(0.1, -0.5), (0.5, -0.5), (0.78, 1.0), (0.3, 0.93)])
    P.poly(GOLD, [(-0.1, -0.45), (0.1, -0.45), (0.14, 0.95), (-0.14, 0.95)])
    P.rect(GOLD, -0.5, -0.78, 1.0, 0.62, rad=0.22)
    P.rect(lighten(GOLD, 0.35), -0.32, -0.68, 0.64, 0.24, rad=0.1)
    P.circle(c["a"], 0, -0.48, 0.09)
    for sx in (-0.56, 0.56):
        P.ellipse(GOLD_D, sx, -0.72, 0.52, 0.38)
        P.ellipse(GOLD, sx, -0.76, 0.42, 0.28)
    P.circle(GOLD, -0.02, -1.1, 0.34)
    P.circle(SKIN, 0.08, -1.06, 0.24)
    P.poly(GOLD, [(-0.34, -1.12), (-0.66, -1.46), (-0.3, -1.32)])
    P.poly(GOLD, [(0.26, -1.32), (0.48, -1.54), (0.34, -1.16)])
    P.rect(WHITE, 0.12, -1.12, 0.16, 0.05)
    P.ellipse(WHITE, 0, -1.66, 1.04, 0.34, width=0.08)
    P.ellipse(GOLD, 0, -1.66, 0.92, 0.26, width=0.05)
    P.bar((255, 250, 225), 0.66, -0.72, 1.55, -3.05, 0.26)
    P.line(WHITE, 0.71, -0.8, 1.5, -2.95, 0.07)
    P.bar(GOLD, 0.42, -0.82, 0.94, -0.62, 0.13)
    P.bar(GOLD_D, 0.5, -0.5, 0.66, -0.72, 0.13)
    P.circle(c["a"], 0.68, -0.72, 0.08)


def a_bonedragon(P, c):
    """骸骨巨龙：骨翼残膜、肋骨胸腔、幽绿魂火。"""
    bone = BONE
    bd = BONE_D
    mem = (78, 104, 92)
    fire = lighten(c["p"], 0.15)
    # 远侧翼
    P.poly(darken(mem, 0.25), [(-0.2, -0.5), (-0.6, -2.3), (-1.6, -3.0), (-2.6, -2.7), (-2.2, -2.1), (-3.0, -1.6),
                               (-2.3, -1.2), (-2.6, -0.6), (-1.2, -0.1)], 210)
    # 尾巴
    pts = [(-0.6 - i * 0.36, 0.05 + 0.05 * i * i * 0.18) for i in range(9)]
    for i, (x, y) in enumerate(pts):
        P.circle(bd, x, y, 0.17 - i * 0.012)
        P.circle(bone, x - 0.02, y - 0.03, 0.13 - i * 0.011)
    tx, ty = pts[-1]
    P.poly(bone, [(tx, ty - 0.12), (tx - 0.55, ty + 0.05), (tx, ty + 0.12)])
    # 后腿
    P.bar(bd, -0.45, 0.15, -0.7, 0.62, 0.12)
    P.bar(bd, -0.7, 0.62, -0.5, 0.92, 0.1)
    for k in range(3):
        P.line(bone, -0.5, 0.92, -0.38 + k * 0.08, 1.0, 0.05)
    # 魂火（胸腔内）
    P.ellipse(darken(fire, 0.35), 0.0, 0.0, 1.5, 0.95, 150)
    P.ellipse(fire, 0.05, 0.02, 0.9, 0.55, 150)
    # 脊柱与肋骨
    P.bar(bd, -0.8, -0.35, 0.7, -0.5, 0.16)
    for i in range(6):
        x = -0.65 + i * 0.25
        P.arc(bone, x + 0.1, 0.0, 0.2, 0.48, math.pi * 0.55, math.pi * 1.45, 0.07)
    for i in range(7):
        x = -0.75 + i * 0.24
        P.circle(bone, x, -0.42 - i * 0.012, 0.09)
    # 前腿
    P.bar(bone, 0.45, 0.1, 0.62, 0.58, 0.13)
    P.bar(bone, 0.62, 0.58, 0.9, 0.86, 0.1)
    for k in range(3):
        P.line(bone, 0.9, 0.86, 1.02 + k * 0.06, 0.98, 0.05)
    # 颈椎
    for i in range(6):
        t = i / 5
        x = 0.65 + t * 1.0
        y = -0.55 - math.sin(t * 2.6) * 0.62
        P.circle(bd, x, y, 0.14 - t * 0.02)
        P.circle(bone, x - 0.02, y - 0.03, 0.1 - t * 0.015)
    # 头骨
    P.poly(bone, [(1.45, -1.32), (1.8, -1.52), (2.4, -1.36), (2.8, -1.12), (2.62, -0.98), (1.98, -0.98), (1.5, -1.0)])
    P.poly(bd, [(1.6, -0.95), (2.5, -0.92), (2.62, -0.66), (2.2, -0.62), (1.7, -0.78)])
    for k in range(5):
        x = 2.0 + k * 0.14
        P.poly(WHITE, [(x, -0.98), (x + 0.04, -0.86), (x + 0.08, -0.98)])
    P.poly(bone, [(1.55, -1.38), (0.95, -1.95), (1.15, -1.62), (1.4, -1.25)])
    P.poly(bd, [(1.75, -1.48), (1.35, -2.05), (1.5, -1.62)])
    P.circle(DARK, 1.92, -1.2, 0.13)
    P.circle(fire, 1.94, -1.2, 0.08)
    P.circle(WHITE, 1.96, -1.22, 0.03)
    # 近侧翼：翼骨 + 破碎翼膜
    wrist = (-0.5, -2.6)
    tips = [(-2.3, -3.4), (-3.0, -2.5), (-3.3, -1.5), (-2.6, -0.5)]
    P.poly(mem, [(0.2, -0.55), wrist, tips[0], (-2.4, -3.0), tips[1], (-2.75, -2.1), tips[2], (-2.8, -1.1),
                 tips[3], (-1.0, -0.2)], 185)
    P.bar(bone, 0.2, -0.55, -0.15, -1.6, 0.14)
    P.bar(bone, -0.15, -1.6, wrist[0], wrist[1], 0.12)
    for tx, ty in tips:
        P.bar(bd, wrist[0], wrist[1], tx, ty, 0.07)
        P.circle(bone, tx, ty, 0.06)
    P.circle(bone, wrist[0], wrist[1], 0.11)
    P.poly(bone, [(wrist[0], wrist[1] - 0.05), (wrist[0] + 0.15, wrist[1] - 0.45), (wrist[0] + 0.1, wrist[1] + 0.05)])


def a_ancestor(P, c):
    """先祖蛮王：英灵之躯（渲染时半透明并带魂火光晕）、兽角头骨盔、巨型双刃战斧。"""
    spirit = (156, 236, 214)
    spirit_d = (92, 170, 160)
    armor = darken(c["p"], 0.45)
    P.poly(darken(c["p"], 0.2), [(-0.55, -0.6), (-1.15, -0.8), (-1.25, 0.75), (-0.75, 0.55), (-0.5, 0.2)])
    P.poly(darken(c["p"], 0.45), [(-0.95, 0.75), (-1.25, 0.75), (-1.15, -0.8), (-1.0, -0.72)])
    for sx in (-0.3, 0.3):
        P.rect(spirit_d, sx - 0.17, 0.3, 0.34, 0.6, rad=0.1)
        P.rect(armor, sx - 0.21, 0.78, 0.42, 0.22, rad=0.06)
    P.rect(armor, -0.68, -0.62, 1.36, 1.0, rad=0.32)
    P.rect(spirit, -0.42, -0.58, 0.84, 0.62, rad=0.24)
    for i in range(3):
        P.line(spirit_d, -0.28 + i * 0.28, -0.45, -0.24 + i * 0.28, -0.1, 0.05)
    P.rect(c["p"], -0.68, 0.06, 1.36, 0.17)
    P.circle(BONE, 0.0, 0.14, 0.13)
    P.circle(DARK, -0.04, 0.12, 0.03)
    P.circle(DARK, 0.04, 0.12, 0.03)
    for sx in (-0.66, 0.66):
        P.circle(STEEL_D, sx, -0.5, 0.36)
        P.circle(STEEL, sx - 0.06, -0.56, 0.24)
        for k in range(3):
            a = -1.8 + k * 0.55 + (0.3 if sx > 0 else -0.3)
            P.poly(BONE, [(sx + math.cos(a - 0.15) * 0.3, -0.5 + math.sin(a - 0.15) * 0.3),
                          (sx + math.cos(a) * 0.7, -0.5 + math.sin(a) * 0.7),
                          (sx + math.cos(a + 0.15) * 0.3, -0.5 + math.sin(a + 0.15) * 0.3)])
    P.circle(spirit, 0.08, -1.0, 0.44)
    P.poly(spirit_d, [(-0.3, -0.75), (0.5, -0.72), (0.4, -0.6), (-0.2, -0.62)])
    P.poly(BONE, [(0.22, -0.74), (0.28, -1.04), (0.34, -0.74)])
    P.poly(BONE, [(0.44, -0.74), (0.5, -1.0), (0.56, -0.74)])
    P.line(c["p"], -0.18, -1.02, 0.24, -0.92, 0.07)
    P.poly(spirit_d, [(-0.12, -1.2), (0.52, -1.16), (0.5, -1.07), (-0.1, -1.1)])
    P.circle(WHITE, 0.3, -1.04, 0.075)
    P.circle(WHITE, 0.06, -1.06, 0.065)
    P.poly(BONE, [(-0.36, -1.18), (0.5, -1.36), (0.56, -1.12), (-0.3, -1.0)])
    P.poly(BONE, [(-0.3, -1.22), (-0.9, -1.7), (-0.6, -2.2), (-0.62, -1.68), (-0.18, -1.3)])
    P.poly(BONE, [(0.4, -1.32), (0.7, -1.9), (1.15, -2.15), (0.86, -1.7), (0.55, -1.22)])
    P.bar(spirit, 0.6, -0.42, 0.98, 0.15, 0.32)
    P.bar(spirit, -0.6, -0.42, -0.8, 0.2, 0.32)
    P.rect(armor, 0.74, -0.08, 0.36, 0.18, rad=0.05)
    P.rect(armor, -0.96, -0.02, 0.36, 0.18, rad=0.05)
    P.bar(WOOD_D, 1.1, 0.95, 0.6, -2.2, 0.15)
    for side in (1, -1):
        cx, cy = 0.66, -1.9
        P.poly(STEEL, [(cx, cy - 0.32), (cx + side * 0.95, cy - 0.85), (cx + side * 1.15, cy + 0.05),
                       (cx + side * 0.85, cy + 0.6), (cx, cy + 0.2)])
        P.poly(STEEL_L, [(cx + side * 0.95, cy - 0.85), (cx + side * 1.15, cy + 0.05), (cx + side * 0.85, cy + 0.6),
                         (cx + side * 1.0, cy + 0.05)])
        P.line(c["p"], cx + side * 0.2, cy - 0.2, cx + side * 0.75, cy + 0.0, 0.07)
    P.circle(c["p"], 0.68, -1.88, 0.12)
    P.circle(spirit, 0.92, 0.18, 0.15)


def a_frigate(P, c):
    """星际护卫舰·雷霆号：侧视舰体、舰桥、双联主炮、尾部推进器与着陆支架。"""
    hull = (150, 164, 186)
    hull_l = (198, 210, 226)
    hull_d = (92, 104, 124)
    for x in (-1.8, 0.0, 1.5):
        P.bar(hull_d, x, 0.35, x + 0.12, 0.92, 0.12)
        P.rect(DARK, x - 0.16, 0.9, 0.44, 0.1, rad=0.04)
    P.poly(hull_d, [(-2.6, 0.1), (2.1, 0.1), (1.7, 0.48), (-2.3, 0.48)])
    P.poly(hull, [(-2.7, -0.95), (-2.2, -1.32), (1.2, -1.32), (2.2, -0.95), (3.1, -0.5), (3.0, -0.22), (2.1, 0.12),
                  (-2.65, 0.12)])
    P.poly(hull_l, [(-2.2, -1.32), (1.2, -1.32), (2.2, -0.95), (3.1, -0.5), (2.2, -0.7), (1.1, -1.05),
                    (-2.15, -1.05)])
    P.rect(c["p"], -2.6, -0.62, 4.9, 0.12)
    P.poly(c["p"], [(2.3, -0.62), (3.05, -0.4), (3.0, -0.3), (2.3, -0.5)])
    for i in range(9):
        x = -2.3 + i * 0.5
        P.line(hull_d, x, -1.0, x, 0.08, 0.025)
    for i in range(10):
        P.circle(lighten(c["a"], 0.35), -2.1 + i * 0.42, -0.25, 0.045)
    for i in range(3):
        P.rect(DARK, 0.2 + i * 0.32, 0.18, 0.24, 0.16, rad=0.03)
        P.circle((255, 80, 60), 0.32 + i * 0.32, 0.26, 0.04)
    P.poly(hull, [(-0.5, -1.3), (-0.3, -2.0), (0.55, -2.0), (0.85, -1.3)])
    P.poly(hull_l, [(-0.3, -2.0), (0.55, -2.0), (0.62, -1.85), (-0.34, -1.85)])
    P.rect(DARK, -0.22, -1.8, 0.9, 0.18, rad=0.05)
    for i in range(5):
        P.rect(lighten(c["a"], 0.4), -0.16 + i * 0.17, -1.76, 0.1, 0.1, rad=0.02)
    P.line(hull_d, 0.1, -2.0, 0.1, -2.45, 0.04)
    P.ellipse(hull_l, 0.1, -2.48, 0.36, 0.1)
    P.circle((255, 80, 60), 0.1, -2.45, 0.04)
    for tx in (-1.5, 1.05):
        P.rect(DARK, tx + 0.1, -1.6, 0.95, 0.09, rad=0.03)
        P.rect(DARK, tx + 0.1, -1.47, 0.95, 0.09, rad=0.03)
        P.ellipse(hull_d, tx, -1.36, 0.7, 0.3)
        P.ellipse(hull, tx - 0.02, -1.42, 0.56, 0.42)
        P.circle(c["p"], tx, -1.45, 0.06)
    P.rect(hull_d, -3.15, -1.15, 0.6, 1.2, rad=0.12)
    for ey in (-0.85, -0.35):
        P.circle(lighten(c["p"], 0.2), -3.2, ey, 0.27, 120)
        P.circle(DARK, -3.15, ey, 0.2)
        P.circle(c["p"], -3.17, ey, 0.13)
        P.circle(WHITE, -3.18, ey, 0.06)
    # 尾翼与机首座舱
    P.poly(hull_d, [(-2.55, -1.3), (-1.75, -1.3), (-2.55, -2.25), (-2.8, -2.25)])
    P.poly(hull, [(-2.45, -1.3), (-1.9, -1.3), (-2.5, -2.05), (-2.65, -2.05)])
    P.line(c["p"], -2.55, -1.45, -2.6, -2.0, 0.07)
    P.poly(DARK, [(2.15, -0.95), (2.95, -0.6), (2.3, -0.72)])
    P.poly(lighten(c["a"], 0.3), [(2.3, -0.9), (2.8, -0.64), (2.36, -0.76)])
    P.poly(hull_d, [(-1.2, 0.12), (0.9, 0.12), (-0.2, 0.62), (-1.6, 0.62)])
    P.line(c["p"], -1.4, 0.55, -0.25, 0.55, 0.06)


def a_sacredtree(P, c):
    """远古圣木：根足、带面孔的巨干、枝臂与发光树冠。"""
    glowc = lighten(c["a"], 0.15)
    for (x0, x1, w) in ((-0.5, -1.2, 0.34), (-0.25, -0.55, 0.36), (0.25, 0.55, 0.36), (0.5, 1.25, 0.34)):
        P.bar(BARK_D, x0, 0.25, x1, 0.95, w)
        P.bar(BARK, x0 - 0.04, 0.25, x1 - 0.04, 0.9, w * 0.55)
    P.poly(BARK, [(-0.72, 0.4), (0.72, 0.4), (0.5, -2.5), (-0.5, -2.5)])
    P.poly(BARK_D, [(0.12, 0.4), (0.72, 0.4), (0.5, -2.5), (0.16, -2.5)])
    for i in range(6):
        x = -0.55 + i * 0.2
        P.line(BARK_D, x, 0.3, x * 0.7 + 0.02, -2.3, 0.05)
    P.ellipse((70, 120, 60), -0.35, -0.2, 0.3, 0.5, 200)
    P.ellipse((70, 120, 60), 0.4, -1.6, 0.24, 0.4, 200)
    P.ellipse(DARK, -0.12, -1.25, 0.26, 0.15)
    P.ellipse(DARK, 0.32, -1.25, 0.26, 0.15)
    P.circle(glowc, -0.1, -1.25, 0.07)
    P.circle(glowc, 0.34, -1.25, 0.07)
    P.arc(DARK, 0.1, -0.85, 0.22, 0.1, math.pi * 1.1, math.pi * 1.9, 0.06)
    P.circle(c["p"], 0.1, -0.3, 0.13)
    P.circle(WHITE, 0.1, -0.3, 0.05)
    P.bar(BARK, 0.45, -1.7, 1.5, -1.0, 0.3)
    P.bar(BARK, 1.5, -1.0, 1.85, -0.3, 0.2)
    for k in range(3):
        P.line(BARK_D, 1.85, -0.3, 1.75 + k * 0.15, 0.0, 0.07)
    P.bar(BARK, -0.45, -1.7, -1.55, -1.25, 0.3)
    P.bar(BARK, -1.55, -1.25, -2.0, -0.55, 0.2)
    clusters = ((-1.9, -2.7, 0.85), (1.9, -2.75, 0.85), (-1.1, -3.6, 1.0), (1.1, -3.65, 1.0), (0.0, -4.3, 1.05),
                (-2.5, -2.0, 0.55), (2.5, -2.05, 0.55), (0.0, -3.2, 0.95))
    for (x, y, r) in clusters:
        P.circle(LEAF_D, x, y, r)
    for (x, y, r) in clusters:
        P.circle(LEAF, x - r * 0.18, y - r * 0.22, r * 0.66)
        P.circle(lighten(LEAF, 0.25), x - r * 0.35, y - r * 0.4, r * 0.3)
    for (x, y) in ((-2.2, -1.6), (-1.4, -1.9), (1.3, -1.95), (2.1, -1.65), (0.6, -2.1)):
        P.line(LEAF_D, x, y - 0.5, x + 0.05, y + 0.45, 0.05)
        P.circle(LEAF, x + 0.05, y + 0.45, 0.07)
    for (x, y) in ((-1.5, -3.2), (0.9, -4.1), (1.8, -2.6), (-0.5, -2.8), (-2.2, -2.4), (0.3, -3.6), (2.3, -2.0),
                   (-0.9, -4.2)):
        P.circle(glowc, x, y, 0.1)
        P.circle(WHITE, x, y, 0.04)


ART = {
    "footman": a_footman, "longbow": a_longbow, "paladin": a_paladin, "cleric": a_cleric,
    "gryphon": a_gryphon, "seraph": a_seraph,
    "skeleton": a_skeleton, "skelarcher": a_skelarcher, "abomination": a_abomination, "necro": a_necro,
    "wyrm": a_wyrm, "lichking": a_lichking,
    "grunt": a_grunt, "axethrower": a_axethrower, "wolfrider": a_wolfrider, "shaman": a_shaman,
    "tauren": a_tauren, "warchief": a_warchief,
    "droid": a_droid, "rifleman": a_rifleman, "flamewalker": a_flamewalker, "rocketeer": a_rocketeer,
    "tank": a_tank, "titan": a_titan,
    "bladedancer": a_bladedancer, "ranger": a_ranger, "bear": a_bear, "druid": a_druid,
    "treant": a_treant, "priestess": a_priestess,
    "larva": a_larva, "spitter": a_spitter, "carapace": a_carapace, "flyer": a_flyer, "brood": a_brood,
    "behemoth": a_behemoth, "voidlord": a_voidlord,
    "archangel": a_archangel, "bonedragon": a_bonedragon, "ancestor": a_ancestor, "frigate": a_frigate,
    "sacredtree": a_sacredtree,
}
# 画布 (宽, 高, 原点x, 原点y)，单位 = 兵种半径
BOX = {
    "gryphon": (6.0, 5.4, 2.9, 3.0), "seraph": (6.2, 6.0, 3.1, 3.4), "wyrm": (6.8, 5.4, 3.6, 3.0),
    "wolfrider": (5.0, 4.6, 2.4, 2.6), "tauren": (4.8, 4.8, 2.3, 2.8), "warchief": (5.0, 4.8, 2.3, 2.8),
    "tank": (5.0, 4.0, 2.4, 2.4), "titan": (5.4, 4.6, 2.6, 2.6), "treant": (5.0, 5.0, 2.5, 3.0),
    "priestess": (5.6, 5.0, 2.7, 2.8), "bear": (4.8, 4.2, 2.4, 2.4), "abomination": (4.8, 4.2, 2.3, 2.3),
    "lichking": (4.8, 4.8, 2.3, 2.8), "voidlord": (6.0, 5.6, 3.0, 3.0), "behemoth": (5.0, 4.6, 2.5, 2.6),
    "brood": (5.0, 4.4, 2.5, 2.4), "carapace": (5.0, 4.0, 2.4, 2.2), "flyer": (5.0, 4.4, 2.5, 2.4),
    "larva": (4.4, 3.4, 2.2, 1.6), "spitter": (4.4, 4.2, 2.2, 2.4), "paladin": (4.8, 4.6, 2.3, 2.6),
    "archangel": (7.2, 5.6, 3.6, 4.3), "bonedragon": (8.0, 5.4, 4.2, 3.6), "ancestor": (6.2, 4.8, 2.9, 3.6),
    "frigate": (6.8, 3.8, 3.4, 2.6), "sacredtree": (7.0, 6.6, 3.5, 5.4),
}
DEFAULT_BOX = (4.4, 4.4, 2.2, 2.4)


MAX_MASTER_PX = 1100     # 母版最长边上限（神话巨型单位在 4K 下也不会生成超大贴图）


def unit_box(art, draw=None):
    """兵种画布 (宽, 高, 原点x, 原点y)，单位 = 兵种半径。"""
    if draw and draw.get("box"):
        return tuple(draw["box"])
    return BOX.get(art, DEFAULT_BOX)


def master_scale(art, r_world, zoom=None, draw=None):
    """母版每“单位半径”的像素数（超大单位按上限截断）。有效缩放 = 返回值 / r_world。"""
    if zoom is None:
        zoom = MASTER_ZOOM
    bw, bh, ox, oy = unit_box(art, draw)
    return min(r_world * zoom, MAX_MASTER_PX / max(bw, bh))


def make_unit_master(art, pal, r_world, zoom=None, draw=None):
    """返回 (surface, anchor_x, anchor_y)；anchor 为脚底点（单位坐标 y=+1）。"""
    bw, bh, ox, oy = unit_box(art, draw)
    scale = master_scale(art, r_world, zoom, draw)
    P = Pen(bw, bh, ox, oy, scale)
    if draw:
        draw_custom(P, pal, draw)
        surf = P.finish(outline=_draw_outline(draw, pal), ow=draw.get("outline_w", 0.07))
    else:
        ART.get(art, a_footman)(P, pal)
        surf = P.finish()
    return surf, ox * scale, (oy + 1.0) * scale


# ---------------------------------------------------------------- 防御塔
STRUCT_BOX = {"guard": (170, 250, 85, 210), "core": (260, 330, 130, 280), "turret": (90, 100, 45, 80),
              "ruin": (180, 120, 90, 80)}


def _crack(P, rng, x, y, n, length, col=(20, 16, 20)):
    for _ in range(n):
        px, py = x + rng.uniform(-20, 20), y + rng.uniform(-30, 30)
        a = rng.uniform(0, math.tau)
        pts = [(px, py)]
        for _ in range(4):
            a += rng.uniform(-0.8, 0.8)
            px += math.cos(a) * length / 4
            py += math.sin(a) * length / 4
            pts.append((px, py))
        for i in range(len(pts) - 1):
            P.line(col, *pts[i], *pts[i + 1], 1.6)


def s_holy(P, c, kind):
    marble = (236, 232, 220)
    marble_d = (196, 190, 176)
    roof = c["a"]
    if kind == "core":
        P.ellipse((170, 164, 150), 0, 0, 210, 64)
        P.ellipse((205, 200, 186), 0, -6, 190, 50)
        for sx in (-70, 70):
            P.poly(marble, [(sx - 20, -4), (sx + 20, -4), (sx + 15, -150), (sx - 15, -150)])
            P.poly(marble_d, [(sx + 2, -4), (sx + 20, -4), (sx + 15, -150), (sx + 2, -150)])
            P.poly(roof, [(sx - 20, -150), (sx + 20, -150), (sx, -200)])
            P.rect(GOLD, sx - 18, -100, 36, 6)
            P.circle(GOLD, sx, -202, 4)
        P.rect(marble, -55, -110, 110, 106, rad=6)
        P.rect(marble_d, 0, -110, 55, 106, rad=6)
        for i in range(3):
            x = -38 + i * 30
            P.rect((60, 80, 140), x, -60, 16, 40, rad=8)
        P.poly(marble, [(-30, -108), (30, -108), (18, -210), (-18, -210)])
        P.poly(marble_d, [(0, -108), (30, -108), (18, -210), (0, -210)])
        P.poly(GOLD, [(-20, -210), (20, -210), (0, -265)])
        P.circle(c["a"], 0, -150, 17)
        P.ring(GOLD, 0, -150, 17, 4)
        P.rect(GOLD, -58, -112, 116, 6)
        P.rect((120, 90, 40), -14, -36, 28, 32, rad=12)
    elif kind == "guard":
        P.ellipse((170, 164, 150), 0, 0, 100, 34)
        P.poly(marble, [(-32, -2), (32, -2), (22, -120), (-22, -120)])
        P.poly(marble_d, [(3, -2), (32, -2), (22, -120), (3, -120)])
        P.rect(GOLD, -30, -40, 60, 6)
        P.rect(GOLD, -26, -86, 52, 6)
        P.rect((60, 80, 140), -6, -74, 12, 22, rad=6)
        P.rect(marble, -32, -132, 64, 14, rad=3)
        P.rect(GOLD, -32, -132, 64, 4)
        P.poly(roof, [(-28, -132), (28, -132), (0, -172)])
        P.circle(GOLD, 0, -174, 4)


def s_shadow(P, c, kind):
    stone = (64, 58, 74)
    stone_l = (90, 82, 102)
    glowc = c["p"]
    tiers = 4 if kind == "core" else 3
    w0 = 200 if kind == "core" else 104
    hstep = 42 if kind == "core" else 36
    P.ellipse((40, 36, 48), 0, 0, w0 + 30, 50 if kind == "core" else 34)
    for i in range(tiers):
        w = w0 * (1 - i * 0.2)
        y = -i * hstep
        P.rect(stone, -w / 2, y - hstep, w, hstep + 2, rad=3)
        P.rect(stone_l, -w / 2, y - hstep, w, 7)
        P.rect(darken(stone, 0.25), 0, y - hstep + 7, w / 2, hstep - 5)
        P.rect(glowc, -w / 2 + 8, y - hstep / 2, w - 16, 3, a=200)
    top = -tiers * hstep
    if kind == "core":
        for sx in (-90, -55, 55, 90):
            P.poly(BONE, [(sx - 7, -20), (sx, -95), (sx + 7, -20)])
        P.circle(BONE, 0, -60, 22)
        P.circle(DARK, -8, -62, 6)
        P.circle(DARK, 9, -62, 6)
        P.circle(glowc, -8, -62, 3)
        P.circle(glowc, 9, -62, 3)
        P.rect(stone_l, -30, top - 22, 60, 22, rad=4)
        P.rect(darken(stone, 0.3), -22, top - 30, 44, 10, rad=3)
    else:
        P.rect(stone_l, -18, top - 16, 36, 16, rad=3)
        for sx in (-14, 14):
            P.poly(BONE, [(sx - 4, top - 14), (sx, top - 40), (sx + 4, top - 14)])


def s_boulder(P, c, kind):
    wood = WOOD
    wood_d = WOOD_D
    if kind == "core":
        P.ellipse((70, 52, 36), 0, 0, 230, 60)
        P.rect(wood_d, -95, -90, 190, 90, rad=8)
        for i in range(9):
            P.rect(wood if i % 2 else lighten(wood, 0.1), -95 + i * 21, -90, 20, 90)
        P.poly((150, 100, 60), [(-115, -80), (115, -80), (60, -175), (-60, -175)])
        P.poly((120, 78, 46), [(0, -80), (115, -80), (60, -175), (0, -175)])
        for i in range(5):
            P.line((90, 60, 36), -100 + i * 50, -82, -50 + i * 25, -172, 3)
        P.poly(BONE, [(-40, -150), (-110, -230), (-60, -150)])
        P.poly(BONE, [(40, -150), (110, -230), (60, -150)])
        P.rect(DARK, -24, -60, 48, 60, rad=20)
        P.rect(c["p"], -100, -120, 30, 60)
        P.rect(c["p"], 70, -120, 30, 60)
        P.poly(c["p"], [(-100, -60), (-85, -45), (-70, -60)])
        P.poly(c["p"], [(70, -60), (85, -45), (100, -60)])
        P.ellipse((150, 90, 50), 0, -105, 50, 34)
        P.ellipse((220, 190, 140), 0, -110, 44, 22)
    elif kind == "guard":
        P.ellipse((70, 52, 36), 0, 0, 110, 34)
        for sx in (-30, 30):
            P.bar(wood_d, sx, 0, sx * 0.6, -110, 9)
        P.line(wood, -30, -20, 18, -90, 6)
        P.line(wood, 30, -20, -18, -90, 6)
        P.rect(wood, -42, -122, 84, 16, rad=3)
        for i in range(7):
            x = -40 + i * 13
            P.poly(wood_d, [(x, -120), (x + 5, -150), (x + 10, -120)])
        P.rect(c["p"], 26, -160, 22, 34)
        P.poly(c["p"], [(26, -126), (37, -116), (48, -126)])
        P.line(wood_d, 26, -162, 26, -100, 3)
        P.bar(wood, -10, -140, 30, -185, 6)
        P.circle((110, 104, 96), 32, -190, 10)


def s_tesla(P, c, kind):
    if kind == "core":
        P.ellipse((50, 58, 70), 0, 0, 230, 64)
        P.rect((80, 90, 108), -100, -70, 200, 70, rad=10)
        P.rect(c["p"], -100, -40, 200, 8)
        for sx in (-80, 80):
            P.rect(STEEL_D, sx - 12, -150, 24, 90, rad=4)
            P.rect(DARK, sx - 14, -154, 28, 8, rad=2)
        P.ellipse((120, 132, 150), 0, -90, 160, 140)
        P.ellipse((150, 162, 182), -14, -110, 90, 70)
        P.rect((80, 90, 108), -84, -92, 168, 28)
        P.ellipse(DARK, 0, -105, 70, 70)
        P.ellipse(c["p"], 0, -105, 54, 54, a=230)
        P.ellipse(WHITE, -8, -112, 18, 18, a=220)
        for i in range(6):
            P.rect(c["a"], -95 + i * 34, -12, 18, 8)
        P.line(STEEL_D, 0, -160, 0, -200, 4)
        P.circle((255, 80, 60), 0, -202, 5)
    elif kind == "guard":
        P.ellipse((50, 58, 70), 0, 0, 104, 34)
        P.poly((80, 90, 108), [(-36, -2), (36, -2), (26, -40), (-26, -40)])
        P.rect(c["a"], -30, -16, 60, 6)
        P.rect((120, 132, 150), -14, -125, 28, 88, rad=4)
        P.rect((160, 172, 190), -14, -125, 10, 88)
        for i in range(4):
            y = -55 - i * 22
            P.ellipse(STEEL_L, 0, y, 46 - i * 6, 10)
            P.ellipse(STEEL_D, 0, y + 2, 46 - i * 6, 6)
        P.circle((150, 162, 182), 0, -140, 17)
        P.circle(c["p"], 0, -140, 11)


def s_volley(P, c, kind):
    if kind == "core":
        for i in range(5):
            a = math.pi * (0.1 + i * 0.2)
            P.bar(BARK_D, 0, -20, math.cos(a) * 120, 8 + (i % 2) * 6, 14)
        P.poly(BARK, [(-46, 0), (46, 0), (30, -150), (-30, -150)])
        P.poly(BARK_D, [(5, 0), (46, 0), (30, -150), (5, -150)])
        for i in range(5):
            P.line(BARK_D, -30 + i * 14, -4, -22 + i * 10, -140, 3)
        P.ellipse((40, 60, 80), 0, -40, 36, 50)
        P.ellipse(c["p"], 0, -40, 26, 40, a=220)
        for (x, y, r) in ((-80, -170, 55), (75, -175, 58), (0, -215, 70), (-40, -250, 48), (45, -250, 48),
                          (-115, -135, 38), (115, -140, 38), (0, -160, 55)):
            P.circle(LEAF_D, x, y, r)
            P.circle(LEAF, x - r * 0.18, y - r * 0.22, r * 0.66)
        for i in range(8):
            a = i * 0.8
            P.circle(c["s"], math.cos(a) * 80, -190 + math.sin(a) * 50, 4)
    elif kind == "guard":
        for i in range(3):
            a = math.pi * (0.2 + i * 0.3)
            P.bar(BARK_D, 0, -10, math.cos(a) * 52, 6, 9)
        P.poly(BARK, [(-24, 0), (24, 0), (16, -112), (-16, -112)])
        P.poly(BARK_D, [(3, 0), (24, 0), (16, -112), (3, -112)])
        P.rect(BARK_D, -40, -118, 80, 10, rad=3)
        P.rect(c["s"], -40, -118, 80, 3)
        for (x, y, r) in ((-28, -140, 30), (26, -142, 30), (0, -165, 34)):
            P.circle(LEAF_D, x, y, r)
            P.circle(LEAF, x - r * 0.18, y - r * 0.22, r * 0.64)
        P.circle(c["p"], 0, -60, 6)


def s_void(P, c, kind):
    P.ellipse((30, 10, 40), 0, 0, 150, 60)
    for (x, h) in ((-60, 60), (-35, 95), (40, 85), (65, 55), (0, 40)):
        P.poly(VOID_D, [(x - 12, 0), (x, -h), (x + 12, 0)])
        P.poly(VOID_L, [(x - 3, -4), (x, -h * 0.8), (x + 4, -4)], 200)


def s_turret(P, c, kind):
    P.ellipse((50, 58, 70), 0, 0, 60, 22)
    P.rect((96, 108, 126), -18, -40, 36, 40, rad=6)
    P.rect(c["p"], -18, -18, 36, 5)
    P.ellipse((130, 142, 160), 0, -44, 40, 26)
    P.rect(DARK, 0, -50, 34, 9, rad=3)


STRUCT_ART = {"holy": s_holy, "shadow": s_shadow, "boulder": s_boulder, "tesla": s_tesla, "volley": s_volley,
              "void": s_void}


def make_struct_master(style, kind, pal, damage=0, zoom=None, draw=None):
    """damage: 0 完好, 1 受损, 2 重创, 3 废墟。返回 (surface, ax, ay)。

    draw 存在时（导入阵营的 JSON tower.draw），guard/core 的塔身由 JSON 图元绘制，
    走与内置塔相同的 Pen/描边/裂纹/废墟流程；template 塔型只用于行为与顶部光效。
    """
    if zoom is None:
        zoom = STRUCT_ZOOM
    # 自绘塔：完好/受损/重创使用 JSON 塔身；废墟使用通用碎石（与内置一致）
    if draw and kind in ("guard", "core") and damage < 3:
        spec = draw.get(kind) or draw.get("guard") or draw.get("core")
        if spec:
            bw, bh, ox, oy = spec["box"]
            P = Pen(bw, bh, ox, oy, zoom)
            rng = random.Random(hash((style, kind)) & 0xffff)
            draw_custom(P, pal, spec)
            if damage >= 1:
                _crack(P, rng, 0, -bh * 0.45, 3 * damage, 30 + 10 * damage)
                if damage >= 2:
                    for i in range(4):
                        P.circle((30, 26, 30), rng.uniform(-bw * 0.3, bw * 0.3),
                                 -rng.uniform(bh * 0.1, bh * 0.7), rng.uniform(3, 7) * (bw / 170))
            surf = P.finish(outline=_draw_outline(spec, pal), ow=spec.get("outline_w", 0.26))
            return surf, ox * zoom, oy * zoom
    if kind == "turret":
        bw, bh, ox, oy = STRUCT_BOX["turret"]
    elif damage >= 3:
        bw, bh, ox, oy = STRUCT_BOX["ruin"]
    else:
        bw, bh, ox, oy = STRUCT_BOX[kind if kind in STRUCT_BOX else "guard"]
    if kind == "core" and damage >= 3:
        bw, bh, ox, oy = 260, 140, 130, 100
    P = Pen(bw, bh, ox, oy, zoom)
    rng = random.Random(hash((style, kind)) & 0xffff)
    if damage >= 3:
        base_style = defs.TOWER_ART.get(style, style)
        stone = {"holy": (190, 184, 170), "shadow": (70, 62, 80), "boulder": (110, 76, 44),
                 "tesla": (100, 110, 126), "volley": (100, 72, 46), "void": (70, 30, 90)}.get(base_style,
                                                                                               (100, 100, 100))
        size = 1.6 if kind == "core" else 1.0
        P.ellipse(darken(stone, 0.6), 0, 0, 120 * size, 36 * size)
        for i in range(int(16 * size)):
            x = rng.uniform(-50, 50) * size
            y = rng.uniform(-14, 8) * size
            r = rng.uniform(6, 16) * size
            col = mix(stone, (40, 36, 40), rng.uniform(0, 0.5))
            pts = [(x + math.cos(a) * r * rng.uniform(0.6, 1.0), y + math.sin(a) * r * 0.7 - r * 0.4)
                   for a in [k * math.tau / 6 for k in range(6)]]
            P.poly(col, pts)
        P.poly(stone, [(-18 * size, 0), (-10 * size, -50 * size), (6 * size, -38 * size), (14 * size, 0)])
        P.poly(darken(stone, 0.3), [(0, 0), (6 * size, -38 * size), (14 * size, 0)])
        return P.finish(ow=0.0, oscale=0) if False else P.finish(), ox * zoom, oy * zoom
    if kind == "turret":
        s_turret(P, pal, kind)
    else:
        STRUCT_ART.get(defs.TOWER_ART.get(style, style), s_holy)(P, pal, kind)
    if damage >= 1:
        h = 220 if kind == "core" else 130
        _crack(P, rng, 0, -h * 0.45, 3 * damage, 30 + 10 * damage)
        if damage >= 2:
            for i in range(4):
                P.circle((30, 26, 30), rng.uniform(-40, 40), -rng.uniform(20, h * 0.8), rng.uniform(3, 7))
    surf = P.finish(ow=0.26)
    return surf, ox * zoom, oy * zoom


# ---------------------------------------------------------------- 徽记与图标
def make_emblem(fac, size, pal=None, alt=False):
    pal = pal or palette(fac, alt)
    P = Pen(2.4, 2.4, 1.2, 1.2, size / 2.4)
    P.circle(darken(pal["p"], 0.7), 0, 0, 1.12)
    P.ring(pal["p"], 0, 0, 1.12, 0.09)
    P.ring(darken(pal["p"], 0.2), 0, 0, 0.95, 0.04)
    c = pal["p"]
    info = defs.FACTIONS.get(fac)
    # 内置阵营用各自徽记；导入阵营可用 JSON 的 emblem 字段借用一种纹样，默认符文
    glyph = fac
    if info is not None and not info.get("builtin", False):
        glyph = info.get("emblem") or "rune"
    ed = (info or {}).get("emblem_draw")
    if ed:
        # 导入阵营可以在 JSON 里用 emblem_draw 自绘徽记（坐标以中心为原点，半径约 1.0）
        draw_custom(P, pal, ed)
    elif glyph == "light":
        for i in range(12):
            a = i * math.tau / 12
            r1 = 0.78 if i % 2 == 0 else 0.6
            P.poly(c, [(math.cos(a - 0.12) * 0.35, math.sin(a - 0.12) * 0.35), (math.cos(a) * r1, math.sin(a) * r1),
                       (math.cos(a + 0.12) * 0.35, math.sin(a + 0.12) * 0.35)])
        P.circle(c, 0, 0, 0.38)
        P.circle(lighten(c, 0.6), -0.08, -0.08, 0.2)
    elif glyph == "undead":
        P.circle(BONE, 0, -0.12, 0.5)
        P.rect(BONE, -0.26, 0.15, 0.52, 0.32, rad=0.06)
        P.circle(DARK, -0.2, -0.12, 0.15)
        P.circle(DARK, 0.2, -0.12, 0.15)
        P.circle(c, -0.2, -0.12, 0.07)
        P.circle(c, 0.2, -0.12, 0.07)
        for i in range(3):
            P.line(DARK, -0.14 + i * 0.14, 0.25, -0.14 + i * 0.14, 0.45, 0.04)
    elif glyph == "orc":
        for sgn in (-1, 1):
            P.bar(WOOD, -0.55 * sgn, 0.6, 0.45 * sgn, -0.5, 0.12)
            P.poly(c, [(0.3 * sgn, -0.7), (0.75 * sgn, -0.55), (0.65 * sgn, -0.1), (0.35 * sgn, -0.35)])
        P.circle(ORC, 0, 0.1, 0.25)
        P.poly(BONE, [(-0.12, 0.2), (-0.08, -0.02), (-0.03, 0.2)])
        P.poly(BONE, [(0.12, 0.2), (0.08, -0.02), (0.03, 0.2)])
    elif glyph == "mech":
        n = 10
        pts = []
        for i in range(n * 2):
            a = i * math.pi / n
            r = 0.78 if i % 2 == 0 else 0.6
            pts.append((math.cos(a) * r, math.sin(a) * r))
        P.poly(STEEL, pts)
        P.circle(STEEL_D, 0, 0, 0.42)
        P.circle(c, 0, 0, 0.27)
        P.circle(WHITE, -0.07, -0.07, 0.1)
    elif glyph == "elf":
        P.poly(c, [(0, -0.8), (0.42, -0.3), (0.36, 0.3), (0, 0.75), (-0.36, 0.3), (-0.42, -0.3)])
        P.line(darken(c, 0.4), 0, -0.7, 0, 0.7, 0.06)
        for i in range(3):
            y = -0.35 + i * 0.3
            P.line(darken(c, 0.4), 0, y + 0.1, 0.28, y - 0.1, 0.04)
            P.line(darken(c, 0.4), 0, y + 0.1, -0.28, y - 0.1, 0.04)
        P.arc(lighten(c, 0.6), 0.0, 0.0, 0.88, 0.88, 3.6, 5.8, 0.06)
    elif glyph == "rune":
        # 导入阵营的通用符文徽记：六芒星 + 中心宝石
        for i in range(2):
            a0 = i * math.pi / 6
            P.poly(c, [(math.cos(a0 + k * math.tau / 3) * 0.88, math.sin(a0 + k * math.tau / 3) * 0.88)
                       for k in range(3)], 210)
        P.circle(darken(c, 0.45), 0, 0, 0.36)
        P.circle(lighten(c, 0.25), 0, 0, 0.24)
        P.circle(pal["a"], 0, 0, 0.12)
        for i in range(6):
            a = i * math.tau / 6 + math.pi / 6
            P.circle(pal["a"], math.cos(a) * 0.72, math.sin(a) * 0.72, 0.055)
    else:
        P.ellipse(WHITE, 0, 0, 1.4, 0.8)
        P.circle(c, 0, 0, 0.36)
        P.circle(DARK, 0, 0, 0.16)
        for i in range(8):
            a = i * math.tau / 8
            P.poly(VOID_L, [(math.cos(a - 0.15) * 0.8, math.sin(a - 0.15) * 0.8),
                            (math.cos(a) * 1.05, math.sin(a) * 1.05),
                            (math.cos(a + 0.15) * 0.8, math.sin(a + 0.15) * 0.8)])
    return P.finish(ow=0.04)


def make_icon(kind, size, color):
    """槽位特殊图标：spell / upgrade / multi / lock / 各类灾厄。"""
    P = Pen(2.4, 2.4, 1.2, 1.2, size / 2.4)
    c = color
    if kind == "spell":
        for i in range(8):
            a = i * math.tau / 8
            r = 1.0 if i % 2 == 0 else 0.62
            P.poly(c, [(math.cos(a - 0.2) * 0.3, math.sin(a - 0.2) * 0.3), (math.cos(a) * r, math.sin(a) * r),
                       (math.cos(a + 0.2) * 0.3, math.sin(a + 0.2) * 0.3)])
        P.circle(WHITE, 0, 0, 0.3)
    elif kind == "upgrade":
        for i in range(2):
            y = 0.35 - i * 0.6
            P.poly(c, [(-0.7, y + 0.25), (0, y - 0.45), (0.7, y + 0.25), (0.45, y + 0.45), (0, y - 0.05),
                       (-0.45, y + 0.45)])
    elif kind == "multi":
        P.circle(c, -0.45, 0.35, 0.36)
        P.circle(c, 0.45, 0.35, 0.36)
        P.circle(lighten(c, 0.5), 0, -0.45, 0.42)
        P.line(WHITE, -0.2, -0.15, -0.38, 0.05, 0.08)
        P.line(WHITE, 0.2, -0.15, 0.38, 0.05, 0.08)
    elif kind == "lock":
        P.ring((170, 170, 180), 0, -0.25, 0.45, 0.16)
        P.rect((150, 150, 160), -0.62, -0.15, 1.24, 0.95, rad=0.15)
        P.rect((110, 110, 120), -0.62, 0.35, 1.24, 0.45, rad=0.12)
        P.circle(DARK, 0, 0.18, 0.13)
        P.rect(DARK, -0.05, 0.18, 0.1, 0.3)
    elif kind == "boss":
        P.circle(c, 0, 0.1, 0.62)
        P.poly(c, [(-0.55, -0.2), (-0.95, -0.95), (-0.25, -0.5)])
        P.poly(c, [(0.55, -0.2), (0.95, -0.95), (0.25, -0.5)])
        P.circle(DARK, -0.22, 0.05, 0.14)
        P.circle(DARK, 0.22, 0.05, 0.14)
        P.rect(DARK, -0.25, 0.4, 0.5, 0.1)
    elif kind == "meteor":
        P.poly((255, 140, 60), [(-0.9, -0.9), (0.2, -0.15), (-0.15, 0.2)])
        P.circle((255, 120, 40), 0.25, 0.25, 0.5)
        P.circle((255, 220, 140), 0.15, 0.15, 0.25)
    elif kind == "frenzy":
        for i in range(3):
            x = -0.5 + i * 0.5
            P.bar(c, x - 0.25, -0.75, x + 0.25, 0.75, 0.16)
    elif kind == "swift":
        for i in range(3):
            y = -0.5 + i * 0.5
            P.bar(c, -0.8 + i * 0.15, y, 0.6, y, 0.14)
        P.poly(c, [(0.5, -0.8), (1.0, 0), (0.5, 0.8)])
    elif kind == "calm":
        P.ring(c, 0, 0, 0.7, 0.14)
        P.circle(c, 0, 0, 0.2)
    elif kind == "armor":
        P.poly(c, [(-0.7, -0.8), (0.7, -0.8), (0.7, 0.1), (0, 0.9), (-0.7, 0.1)])
        P.poly(lighten(c, 0.4), [(-0.5, -0.6), (0, -0.6), (0, 0.6), (-0.5, 0.05)])
    elif kind == "swarm":
        for (x, y) in ((-0.5, -0.4), (0.3, -0.5), (-0.1, 0.1), (0.55, 0.25), (-0.55, 0.5), (0.1, 0.65)):
            P.circle(c, x, y, 0.22)
    elif kind == "corrode":
        P.poly(c, [(0, -0.95), (0.6, 0.15), (0, 0.85), (-0.6, 0.15)])
        P.circle(c, 0, 0.25, 0.6)
        P.circle(WHITE, -0.2, 0.1, 0.14)
    elif kind == "elite":
        pts = []
        for i in range(10):
            a = -math.pi / 2 + i * math.pi / 5
            r = 0.95 if i % 2 == 0 else 0.42
            pts.append((math.cos(a) * r, math.sin(a) * r))
        P.poly(c, pts)
    return P.finish(ow=0.06)
