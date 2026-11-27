"""设计坐标绘图：参数均为 1600x900 设计坐标，内部按当前分辨率换算后原生绘制。"""
import pygame

from . import common as C


def rect(s, color, r, width=0, border_radius=0):
    pygame.draw.rect(s, color, C.R(r), C.lw(width) if width else 0,
                     border_radius=C.px(border_radius) if border_radius else 0)


def line(s, color, a, b, width=1):
    pygame.draw.line(s, color, C.pt(*a), C.pt(*b), C.lw(width))


def lines(s, color, closed, pts, width=1):
    pygame.draw.lines(s, color, closed, [C.pt(*p) for p in pts], C.lw(width))


def circle(s, color, c, r, width=0):
    pygame.draw.circle(s, color, C.pt(*c), max(1, C.px(r)), C.lw(width) if width else 0)


def polygon(s, color, pts, width=0):
    pygame.draw.polygon(s, color, [C.pt(*p) for p in pts], C.lw(width) if width else 0)


def ellipse(s, color, r, width=0):
    pygame.draw.ellipse(s, color, C.R(r), C.lw(width) if width else 0)


def fill(s, color, r=None, special_flags=0):
    s.fill(color, C.R(r) if r is not None else None, special_flags)


def blit(dst, src, pos, special_flags=0):
    """把像素尺寸的贴图贴到设计坐标位置（左上角）。"""
    dst.blit(src, C.pt(*pos), None, special_flags)


def blit_center(dst, src, center, special_flags=0):
    x, y = C.pt(*center)
    dst.blit(src, (x - src.get_width() // 2, y - src.get_height() // 2), None, special_flags)


def blit_anchor(dst, src, pos, anchor="topleft", special_flags=0):
    r = src.get_rect(**{anchor: C.pt(*pos)})
    dst.blit(src, r, None, special_flags)
    return r


def surface(w, h, flags=0):
    """按设计尺寸创建像素 Surface。"""
    return pygame.Surface((max(1, C.px(w)), max(1, C.px(h))), flags)


def dsize(surf):
    """像素贴图的设计尺寸。"""
    return surf.get_width() / C.S, surf.get_height() / C.S
