"""通用图形工具：分辨率缩放、字体、文字缓存、发光贴图、颜色运算。

坐标体系：
  * 设计坐标：界面布局统一以 1600x900 为基准（SW, SH, VIEW, TOP_H）。
  * 像素坐标：实际渲染分辨率 = 设计坐标 × S（例如 4K 时 S = 2.4）。
界面代码使用设计坐标，经 px()/pt()/R() 换算后原生绘制，任何分辨率下都清晰锐利。
世界渲染（renderer/fx）由镜头直接输出像素坐标。
"""
import math
import os
import colorsys

import numpy as _np
import pygame

SW, SH = 1600, 900
TOP_H = 268
VIEW = pygame.Rect(0, TOP_H, SW, SH - TOP_H)
S = 1.0

# 预设渲染分辨率：键 -> (宽, 高)
RES_PRESETS = {
    "720p": (1280, 720),
    "900p": (1600, 900),
    "1080p": (1920, 1080),
    "1440p": (2560, 1440),
    "4k": (3840, 2160),
}
RES_NAMES = {"auto": "自动", "720p": "720p", "900p": "900p", "1080p": "1080p", "1440p": "1440p", "4k": "4K"}


def set_scale(s):
    """切换渲染缩放，清空所有与像素尺寸相关的缓存。"""
    global S
    S = float(s)
    _text_cache.clear()
    _glow_cache.clear()
    _soft_cache.clear()
    _shadow_cache.clear()
    _MEM["glow"] = 0
    _MEM["soft"] = 0
    try:
        from . import ui
        ui._BTN_CACHE.clear()
        ui._PANEL_CACHE.clear()
    except Exception:
        pass


def scale_for(key):
    w, h = RES_PRESETS.get(key, (1600, 900))
    return h / SH


def px(v):
    return int(round(v * S))


def lw(v):
    """线宽：至少 1 像素。"""
    if not v:
        return 0
    return max(1, int(round(v * S)))


def pt(x, y):
    return (int(round(x * S)), int(round(y * S)))


def R(r):
    """设计坐标矩形（Rect 或 (x, y, w, h)，允许小数）-> 像素矩形。"""
    if isinstance(r, pygame.Rect):
        x, y, w, h = r.x, r.y, r.w, r.h
    elif len(r) == 2:
        (x, y), (w, h) = r
    else:
        x, y, w, h = r
    x0 = int(round(x * S))
    y0 = int(round(y * S))
    x1 = int(round((x + w) * S))
    y1 = int(round((y + h) * S))
    return pygame.Rect(x0, y0, max(0, x1 - x0), max(0, y1 - y0))


def to_design(x, y):
    return (x / S, y / S)


def screen_size():
    return (px(SW), px(SH))


def view_px():
    return R(VIEW)


def mouse_design():
    x, y = pygame.mouse.get_pos()
    return (x / S, y / S)


# ---------------------------------------------------------------- 字体与文字
_FONT_FILES = {
    False: ["msyh.ttc", "msyh.ttf", "simhei.ttf", "Deng.ttf", "simsun.ttc"],
    True: ["msyhbd.ttc", "msyhbd.ttf", "simhei.ttf", "Dengb.ttf", "msyh.ttc"],
}
_font_cache = {}
_text_cache = {}
_font_paths = {}


def _find_font(bold):
    if bold in _font_paths:
        return _font_paths[bold]
    windir = os.environ.get("WINDIR", "C:\\Windows")
    for name in _FONT_FILES[bold]:
        p = os.path.join(windir, "Fonts", name)
        if os.path.exists(p):
            _font_paths[bold] = p
            return p
    _font_paths[bold] = None
    return None


def font(size_px, bold=False):
    """按像素字号取字体。"""
    key = (size_px, bold)
    f = _font_cache.get(key)
    if f is None:
        path = _find_font(bold)
        try:
            f = pygame.font.Font(path, size_px) if path else pygame.font.SysFont("microsoftyahei,simhei", size_px, bold)
        except Exception:
            f = pygame.font.SysFont(None, size_px, bold)
        _font_cache[key] = f
    return f


def text(s, size, color=(255, 255, 255), bold=False, shadow=False, outline=0, ocolor=(0, 0, 0)):
    """渲染文字（size 为设计字号，自动按当前缩放渲染为像素字号）。返回像素尺寸的 Surface。"""
    psize = max(6, int(round(size * S)))
    po = max(1, int(round(outline * S))) if outline else 0
    key = (s, psize, color, bold, shadow, po, ocolor)
    surf = _text_cache.get(key)
    if surf is not None:
        return surf
    f = font(psize, bold)
    base = f.render(s, True, color)
    if po:
        o = f.render(s, True, ocolor)
        w = base.get_width() + po * 2
        h = base.get_height() + po * 2
        surf = pygame.Surface((w, h), pygame.SRCALPHA)
        rr = po * po + 1
        for dx in range(-po, po + 1):
            for dy in range(-po, po + 1):
                if dx * dx + dy * dy <= rr:
                    surf.blit(o, (po + dx, po + dy))
        surf.blit(base, (po, po))
    elif shadow:
        off = max(1, int(round(2 * S)))
        sh = f.render(s, True, (0, 0, 0))
        sh.set_alpha(160)
        surf = pygame.Surface((base.get_width() + off, base.get_height() + off), pygame.SRCALPHA)
        surf.blit(sh, (off, off))
        surf.blit(base, (0, 0))
    else:
        surf = base
    if len(_text_cache) > 3000:
        _text_cache.clear()
    _text_cache[key] = surf
    return surf


def text_size(s, size, bold=False, outline=0):
    """文字尺寸（设计单位）。"""
    surf = text(s, size, (255, 255, 255), bold, False, outline)
    return surf.get_width() / S, surf.get_height() / S


def _design_rect(r):
    return pygame.Rect(int(math.floor(r.x / S)), int(math.floor(r.y / S)), int(math.ceil(r.w / S)),
                       int(math.ceil(r.h / S)))


def blit_text(dst, s, size, color, pos, anchor="topleft", bold=False, shadow=False, outline=0,
              ocolor=(0, 0, 0), alpha=255):
    """设计坐标绘制文字，返回设计坐标矩形。"""
    surf = text(s, size, color, bold, shadow, outline, ocolor)
    r = surf.get_rect(**{anchor: pt(*pos)})
    if alpha < 255:
        surf.set_alpha(alpha)
        dst.blit(surf, r)
        surf.set_alpha(255)
    else:
        dst.blit(surf, r)
    return _design_rect(r)


def blit_text_px(dst, s, size, color, pos, anchor="topleft", bold=False, shadow=False, outline=0,
                 ocolor=(0, 0, 0)):
    """像素坐标绘制文字（世界渲染用），返回像素矩形。"""
    surf = text(s, size, color, bold, shadow, outline, ocolor)
    r = surf.get_rect(**{anchor: (int(pos[0]), int(pos[1]))})
    dst.blit(surf, r)
    return r


# ---------------------------------------------------------------- 颜色
def clamp8(v):
    return 0 if v < 0 else 255 if v > 255 else int(v)


def lerp(a, b, t):
    return a + (b - a) * t


def mix(c1, c2, t):
    return (clamp8(c1[0] + (c2[0] - c1[0]) * t), clamp8(c1[1] + (c2[1] - c1[1]) * t),
            clamp8(c1[2] + (c2[2] - c1[2]) * t))


def mul(c, k):
    return (clamp8(c[0] * k), clamp8(c[1] * k), clamp8(c[2] * k))


def lighten(c, t):
    return mix(c, (255, 255, 255), t)


def darken(c, t):
    return mix(c, (0, 0, 0), t)


def hue_shift(c, deg):
    h, l, s = colorsys.rgb_to_hls(c[0] / 255, c[1] / 255, c[2] / 255)
    h = (h + deg / 360.0) % 1.0
    r, g, b = colorsys.hls_to_rgb(h, l, s)
    return (clamp8(r * 255), clamp8(g * 255), clamp8(b * 255))


# ---------------------------------------------------------------- 发光贴图（像素尺寸）
_glow_master = None
_glow_cache = {}
_soft_cache = {}
_shadow_cache = {}
_MEM = {"glow": 0, "soft": 0}
_MEM_LIMIT = 90_000_000      # 每类缓存的像素上限（约 360MB），超出即清空重建


def _make_glow_master(size=256):
    s = pygame.Surface((size, size))
    s.fill((0, 0, 0))
    c = size / 2
    steps = 96
    for i in range(steps):
        f = 1 - i / steps
        r = max(1, int(c * f))
        v = int(255 * (1 - f) ** 2.2)
        pygame.draw.circle(s, (v, v, v), (int(c), int(c)), r)
    return s


def _quant_radius(radius):
    radius = max(2, int(radius))
    if radius > 48:
        # 大半径按约 4% 的相对精度量化，避免高分辨率下缓存爆炸
        step = max(2, int(radius * 0.04))
        radius = (radius // step) * step
    return radius


def glow(color, radius):
    """加色混合用的径向发光贴图（黑底），radius 为像素。"""
    global _glow_master
    radius = _quant_radius(radius)
    key = (color, radius)
    g = _glow_cache.get(key)
    if g is None:
        if _glow_master is None:
            _glow_master = _make_glow_master()
        g = pygame.transform.smoothscale(_glow_master, (radius * 2, radius * 2))
        if radius > 48:
            # 大光斑：纯色画布 + 乘法贴图着色（比带混合模式的 fill 快约 8 倍）
            tint = pygame.Surface(g.get_size())
            tint.fill(color)
            g.blit(tint, (0, 0), special_flags=pygame.BLEND_RGB_MULT)
        else:
            g.fill(color, special_flags=pygame.BLEND_RGB_MULT)
        _MEM["glow"] += radius * radius * 4
        if _MEM["glow"] > _MEM_LIMIT or len(_glow_cache) > 4000:
            _glow_cache.clear()
            _MEM["glow"] = 0
        _glow_cache[key] = g
    return g


_soft_masks = {}


def _soft_mask(falloff):
    """白色柔和圆遮罩母版（alpha 渐变），按需缩放着色，避免每次逐圈绘制大图。"""
    m = _soft_masks.get(falloff)
    if m is None:
        size = 256
        c = size // 2
        m = pygame.Surface((size, size), pygame.SRCALPHA)
        steps = 64
        for i in range(steps):
            f = 1 - i / steps
            a = max(0, min(255, int(255 * ((i + 1) / steps) ** falloff)))
            pygame.draw.circle(m, (255, 255, 255, a), (c, c), max(1, int(c * f)))
        _soft_masks[falloff] = m
    return m


def soft_circle(color, radius, alpha=255, falloff=1.6):
    """普通 alpha 混合的柔和圆（烟雾、阴影），radius 为像素。"""
    radius = _quant_radius(radius)
    key = (color, radius, alpha, falloff)
    s = _soft_cache.get(key)
    if s is None:
        if radius > 24:
            # 缩放遮罩母版取 alpha，颜色用纯色填充（带混合模式的 fill 在大图上很慢）
            m = pygame.transform.smoothscale(_soft_mask(falloff), (radius * 2, radius * 2))
            s = pygame.Surface((radius * 2, radius * 2), pygame.SRCALPHA)
            s.fill((*color, 0))
            dst = pygame.surfarray.pixels_alpha(s)
            src = pygame.surfarray.pixels_alpha(m)
            if alpha >= 255:
                dst[...] = src
            else:
                dst[...] = (src.astype(_np.uint16) * alpha) >> 8
            del dst, src
        else:
            s = pygame.Surface((radius * 2, radius * 2), pygame.SRCALPHA)
            steps = min(40, radius)
            for i in range(steps):
                f = 1 - i / steps
                r = max(1, int(radius * f))
                a = max(0, min(255, int(alpha * ((i + 1) / steps) ** falloff)))
                pygame.draw.circle(s, (*color, a), (radius, radius), r)
        _MEM["soft"] += radius * radius * 4
        if _MEM["soft"] > _MEM_LIMIT or len(_soft_cache) > 2000:
            _soft_cache.clear()
            _MEM["soft"] = 0
        _soft_cache[key] = s
    return s


def shadow(w, h, alpha=110):
    w = max(4, int(w))
    h = max(2, int(h))
    if w > 48:
        w = w // 2 * 2
        h = max(2, h // 2 * 2)
    key = (w, h, alpha)
    s = _shadow_cache.get(key)
    if s is None:
        s = pygame.Surface((w, h), pygame.SRCALPHA)
        steps = 10
        for i in range(steps):
            f = 1 - i / steps
            rect = pygame.Rect(0, 0, max(1, int(w * f)), max(1, int(h * f)))
            rect.center = (w // 2, h // 2)
            pygame.draw.ellipse(s, (0, 0, 0, int(alpha * (i + 1) / steps * 0.35)), rect)
        if len(_shadow_cache) > 900:
            _shadow_cache.clear()
        _shadow_cache[key] = s
    return s


def vgradient(w, h, top, bottom):
    """竖直渐变（像素尺寸）。"""
    w = max(1, int(w))
    h = max(1, int(h))
    s = pygame.Surface((w, h))
    for y in range(h):
        pygame.draw.line(s, mix(top, bottom, y / max(1, h - 1)), (0, y), (w, y))
    return s


def screen_gradient(top, bottom):
    """整屏竖直渐变背景（按当前分辨率）。"""
    return vgradient(px(SW), px(SH), top, bottom)


def fmt_time(t):
    t = max(0, int(t))
    return f"{t // 60:02d}:{t % 60:02d}"


def ease_out(t):
    return 1 - (1 - t) ** 3


def ease_in_out(t):
    return 3 * t * t - 2 * t * t * t


def ease_back(t):
    c1 = 1.70158
    c3 = c1 + 1
    return 1 + c3 * (t - 1) ** 3 + c1 * (t - 1) ** 2


def angle_lerp(a, b, t):
    d = (b - a + math.pi) % (2 * math.pi) - math.pi
    return a + d * t
