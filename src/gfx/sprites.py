"""精灵缓存：按缩放档位缓存兵种/建筑贴图，以及翻转、受击闪白版本。

缩放档位按对数量化（约 2.5% 一档），母版精度随渲染分辨率提高（见 art.configure），
任何分辨率下都是由高精度母版缩小得到，不会放大发糊。
"""
import math

import pygame

from sim import defs
from . import art
from . import common as C
from .common import lighten

ZQ = 40.0                 # 对数量化精度
MEM_LIMIT = 70_000_000    # 缩放缓存像素上限（约 280MB）


def _bucket(zoom):
    zb = int(round(math.log(max(zoom, 0.05)) * ZQ))
    return zb, math.exp(zb / ZQ)


class SpriteBank:
    def __init__(self):
        self.pal = {}
        self.umaster = {}
        self.uscaled = {}
        self.smaster = {}
        self.sscaled = {}
        self.portraits = {}
        self.emblems = {}
        self.icons = {}
        self.umem = 0
        self.smem = 0
        # 每帧缩放预算：镜头快速缩放时，超出预算的贴图暂用最近一次的尺寸，下一帧再补，避免卡顿
        self.budget = 10
        self.sbudget = 2
        self.last = {}
        self.slast = {}

    def new_frame(self):
        self.budget = 10
        self.sbudget = 2

    def palette(self, fac, alt=False):
        k = (fac, alt)
        p = self.pal.get(k)
        if p is None:
            p = self.pal[k] = art.palette(fac, alt)
        return p

    # ------------------------------------------------------------ 兵种
    def _umaster(self, key, palk):
        k = (key, palk)
        m = self.umaster.get(k)
        if m is None:
            d = defs.UNITS[key]
            draw = d.get("draw")
            s, ax, ay = art.make_unit_master(d["art"], self.palette(*palk), d["r"], draw=draw)
            zeff = art.master_scale(d["art"], d["r"], draw=draw) / d["r"]
            m = self.umaster[k] = (s, ax, ay, zeff)
        return m

    def unit(self, key, palk, zoom, flip=False, flash=False):
        """zoom 为“像素/世界单位”。"""
        zb, zr = _bucket(zoom)
        k = (key, palk, zb, flip, flash)
        r = self.uscaled.get(k)
        lk = (key, palk, flip, flash)
        if r is not None:
            self.last[lk] = r
            return r
        if self.budget <= 0:
            prev = self.last.get(lk)
            if prev is not None:
                return prev
        self.budget -= 1
        s, ax, ay, zeff = self._umaster(key, palk)
        sc = zr / zeff
        w = max(2, int(s.get_width() * sc))
        h = max(2, int(s.get_height() * sc))
        img = pygame.transform.smoothscale(s, (w, h)) if abs(sc - 1.0) > 0.01 else s
        ax *= sc
        ay *= sc
        if flip:
            img = pygame.transform.flip(img, True, False)
            ax = w - ax
        if flash:
            img = img.copy()
            img.fill((95, 80, 70, 0), special_flags=pygame.BLEND_RGB_ADD)
        r = (img, ax, ay)
        self.umem += w * h
        if self.umem > MEM_LIMIT or len(self.uscaled) > 8000:
            self.uscaled.clear()
            self.umem = 0
        self.uscaled[k] = r
        self.last[lk] = r
        return r

    def portrait(self, key, palk, size):
        """size 为设计尺寸，返回像素贴图（最长边 = px(size)）。"""
        psize = max(4, C.px(size))
        k = (key, palk, psize)
        p = self.portraits.get(k)
        if p is None:
            s, ax, ay, _ = self._umaster(key, palk)
            rect = s.get_bounding_rect()
            sub = s.subsurface(rect)
            sc = min(psize / rect.width, psize / rect.height)
            p = pygame.transform.smoothscale(sub, (max(1, int(rect.width * sc)), max(1, int(rect.height * sc))))
            self.portraits[k] = p
        return p

    # ------------------------------------------------------------ 建筑
    def struct(self, style, kind, palk, dmg, zoom):
        zb, zr = _bucket(zoom)
        k = (style, kind, palk, dmg, zb)
        r = self.sscaled.get(k)
        lk = (style, kind, palk, dmg)
        if r is not None:
            self.slast[lk] = r
            return r
        if self.sbudget <= 0:
            prev = self.slast.get(lk)
            if prev is not None:
                return prev
        self.sbudget -= 1
        mk = (style, kind, palk, dmg)
        m = self.smaster.get(mk)
        if m is None:
            draw = defs.TOWER_DRAW.get(style) if kind in ("guard", "core") else None
            m = self.smaster[mk] = art.make_struct_master(style, kind, self.palette(*palk), dmg, draw=draw)
        s, ax, ay = m
        sc = zr / art.STRUCT_ZOOM
        w = max(2, int(s.get_width() * sc))
        h = max(2, int(s.get_height() * sc))
        img = pygame.transform.smoothscale(s, (w, h))
        r = (img, ax * sc, ay * sc, img.get_bounding_rect().top)
        self.smem += w * h
        if self.smem > MEM_LIMIT or len(self.sscaled) > 1200:
            self.sscaled.clear()
            self.smem = 0
        self.sscaled[k] = r
        self.slast[lk] = r
        return r

    def struct_flash(self, base):
        img = base.copy()
        img.fill((120, 120, 120, 0), special_flags=pygame.BLEND_RGB_ADD)
        return img

    # ------------------------------------------------------------ 徽记/图标（设计尺寸 -> 像素贴图）
    def emblem(self, fac, size, alt=False):
        psize = max(4, C.px(size))
        k = (fac, psize, alt)
        e = self.emblems.get(k)
        if e is None:
            e = self.emblems[k] = art.make_emblem(fac, psize, self.palette(fac, alt))
        return e

    def icon(self, kind, size, color):
        psize = max(4, C.px(size))
        k = (kind, psize, color)
        e = self.icons.get(k)
        if e is None:
            e = self.icons[k] = art.make_icon(kind, psize, color)
        return e


BANK = None


def bank():
    global BANK
    if BANK is None:
        BANK = SpriteBank()
    return BANK


def reset_bank():
    """分辨率改变后重建（母版精度随分辨率变化）。"""
    global BANK
    BANK = None


def team_color(world, team, alt_for_mirror=True):
    fac = world.teams[team].faction
    alt = alt_for_mirror and team == 1 and world.teams[0].faction == fac
    return bank().palette(fac, alt)["p"]


def palk_for(world, team):
    fac = world.teams[team].faction
    alt = team == 1 and world.teams[0].faction == fac
    return (fac, alt)


def bright(c):
    return lighten(c, 0.35)
