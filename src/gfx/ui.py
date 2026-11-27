"""基础界面控件：按钮、滑条、面板（设计坐标，按分辨率原生绘制）。"""
import pygame

from . import common as C
from . import dd
from .common import blit_text, mix, lighten, darken

_BTN_CACHE = {}
_PANEL_CACHE = {}


def _rounded_gradient(size_px, top, bot, alpha, radius_px):
    w, h = size_px
    surf = pygame.Surface((max(1, w), max(1, h)), pygame.SRCALPHA)
    for y in range(h):
        c = mix(top, bot, y / max(1, h - 1))
        pygame.draw.line(surf, (*c, alpha), (0, y), (w, y))
    mask = pygame.Surface((max(1, w), max(1, h)), pygame.SRCALPHA)
    pygame.draw.rect(mask, (255, 255, 255, 255), (0, 0, w, h), border_radius=radius_px)
    surf.blit(mask, (0, 0), special_flags=pygame.BLEND_RGBA_MIN)
    return surf


class Button:
    def __init__(self, rect, label, cb=None, color=(70, 90, 140), size=18, toggle=False, active=False,
                 tip=None, key=None, enabled=True):
        self.rect = pygame.Rect(rect)
        self.label = label
        self.cb = cb
        self.color = color
        self.size = size
        self.toggle = toggle
        self.active = active
        self.hover = False
        self.tip = tip
        self.key = key
        self.enabled = enabled

    def draw(self, s, t=0.0):
        pr = C.R(self.rect)
        key = (pr.size, self.color, self.hover, self.active, self.enabled, C.S)
        surf = _BTN_CACHE.get(key)
        if surf is None:
            base = self.color if self.enabled else (60, 60, 66)
            if self.active:
                base = lighten(base, 0.25)
            top = lighten(base, 0.18 if self.hover else 0.05)
            bot = darken(base, 0.35)
            rad = C.px(8)
            surf = _rounded_gradient(pr.size, top, bot, 235, rad)
            bc = lighten(base, 0.55) if (self.hover or self.active) else lighten(base, 0.25)
            pygame.draw.rect(surf, bc, (0, 0, pr.w, pr.h), C.lw(2 if (self.hover or self.active) else 1),
                             border_radius=rad)
            if len(_BTN_CACHE) > 400:
                _BTN_CACHE.clear()
            _BTN_CACHE[key] = surf
        s.blit(surf, pr.topleft)
        col = (255, 255, 255) if self.enabled else (150, 150, 150)
        blit_text(s, self.label, self.size, col, self.rect.center, "center", bold=True, shadow=True)

    def handle(self, ev):
        if not self.enabled:
            return False
        if ev.type == pygame.MOUSEMOTION:
            self.hover = self.rect.collidepoint(ev.pos)
        elif ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1 and self.rect.collidepoint(ev.pos):
            if self.toggle:
                self.active = not self.active
            if self.cb:
                self.cb()
            return True
        return False


class Slider:
    def __init__(self, rect, label, value, cb=None, color=(90, 150, 230), fmt="{:.0f}%", scale=100.0):
        self.rect = pygame.Rect(rect)
        self.label = label
        self.value = value
        self.cb = cb
        self.color = color
        self.drag = False
        self.fmt = fmt
        self.scale = scale
        self.hover = False
        r = self.rect
        self._track = pygame.Rect(r.x + 150, r.centery - 5, r.w - 230, 10)

    def draw(self, s, t=0.0):
        r = self.rect
        tr = self._track
        blit_text(s, self.label, 18, (225, 230, 240), (r.x, r.centery), "midleft", bold=True)
        dd.rect(s, (30, 34, 44), tr, border_radius=5)
        f = tr.copy()
        f.w = int(tr.w * self.value)
        if f.w > 0:
            dd.rect(s, self.color, f, border_radius=5)
        kx = tr.x + tr.w * self.value
        dd.circle(s, (255, 255, 255) if self.hover or self.drag else (220, 225, 235), (kx, tr.centery), 10)
        dd.circle(s, self.color, (kx, tr.centery), 6)
        blit_text(s, self.fmt.format(self.value * self.scale), 18, (255, 236, 180), (r.right, r.centery), "midright",
                  bold=True)

    def handle(self, ev):
        tr = self._track
        hit = tr.inflate(20, 24)
        if ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1 and hit.collidepoint(ev.pos):
            self.drag = True
            self._set(ev.pos[0])
            return True
        if ev.type == pygame.MOUSEBUTTONUP and ev.button == 1:
            if self.drag:
                self.drag = False
                return True
        if ev.type == pygame.MOUSEMOTION:
            self.hover = hit.collidepoint(ev.pos)
            if self.drag:
                self._set(ev.pos[0])
                return True
        if ev.type == pygame.MOUSEWHEEL and self.hover:
            self.value = max(0.0, min(1.0, self.value + ev.y * 0.05))
            if self.cb:
                self.cb(self.value)
            return True
        return False

    def _set(self, x):
        tr = self._track
        self.value = max(0.0, min(1.0, (x - tr.x) / tr.w))
        if self.cb:
            self.cb(self.value)


def draw_panel(s, rect, color=(20, 24, 34), border=(90, 104, 140), alpha=225, radius=12, glow_col=None):
    """设计坐标面板（渐变底 + 圆角描边），按分辨率缓存。"""
    pr = C.R(rect)
    key = (pr.size, color, border, alpha, radius, glow_col, C.S)
    surf = _PANEL_CACHE.get(key)
    if surf is None:
        rad = C.px(radius)
        surf = _rounded_gradient(pr.size, lighten(color, 0.08), darken(color, 0.25), alpha, rad)
        pygame.draw.rect(surf, border, (0, 0, pr.w, pr.h), C.lw(2), border_radius=rad)
        if glow_col:
            g = C.px(3)
            pygame.draw.rect(surf, glow_col, (g, g, pr.w - 2 * g, pr.h - 2 * g), C.lw(1),
                             border_radius=max(2, rad - g))
        if len(_PANEL_CACHE) > 200:
            _PANEL_CACHE.clear()
        _PANEL_CACHE[key] = surf
    s.blit(surf, pr.topleft)
