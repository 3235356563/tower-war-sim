"""战场渲染：背景、单位、建筑、投射物、特效与事件演出（音效/镜头联动）。"""
import math
import random

import pygame

from sim import defs
from sim.defs import WORLD_W, WORLD_H, WALK_Y0, WALK_Y1, MID_Y, UNITS
from . import common as C
from .common import (glow, soft_circle, shadow, mix, mul, lighten, darken, text, blit_text_px, clamp8)
from .fx import FX
from .sprites import bank, palk_for
from .ultfx import UltFX

# 由危机大招演出模块处理的事件
ULT_EVENTS = {"ultimate", "ult_fx", "landing", "fade", "risen_mark", "risen", "knockup", "judgment", "freeze_nova",
              "warcry", "salvo", "deploy", "rootwave", "grove", "bless"}

_uni = random.uniform
_rand = random.random

PROJ_COLORS = {
    "arrow": (230, 220, 190), "bone": (190, 255, 190), "axe": (200, 200, 210), "holy": (255, 220, 120),
    "shadow": (190, 110, 255), "thorn": (140, 255, 150), "moon": (190, 220, 255), "rocket": (255, 170, 80),
    "cannon": (255, 190, 90), "shell": (255, 160, 70), "boulder": (180, 150, 120), "acid": (120, 255, 200),
    "frost": (160, 220, 255), "flame": (255, 140, 50), "bullet": (255, 240, 170), "lightning": (140, 190, 255),
    "tesla": (120, 230, 255), "holybeam": (255, 230, 140), "voidbeam": (230, 90, 255),
}
SHOOT_SFX = {"arrow": "bow", "bone": "bow", "axe": "whoosh", "holy": "holy", "shadow": "shadow", "thorn": "whoosh",
             "moon": "magic", "rocket": "rocket", "cannon": "cannon", "shell": "cannon", "boulder": "whoosh",
             "acid": "shadow"}
BLUNT = {"paladin", "abomination", "tauren", "bear", "treant", "wolfrider", "gryphon", "droid", "carapace",
         "behemoth", "larva", "flyer", "brood", "titan"}
VIS = 1.3     # 单位视觉放大（不影响碰撞体积）


class Renderer:
    def __init__(self, view, audio=None, quality="high"):
        self.view = pygame.Rect(view)
        self.fx = FX()
        self.audio = audio
        self.quality = quality
        self.show_numbers = True
        self.layer = pygame.Surface(self.view.size).convert()
        self.small = pygame.Surface((max(1, self.view.w // 4), max(1, self.view.h // 4))).convert()
        # 缩放目标缓冲：pygame 的 scale/smoothscale 传入同尺寸目标表面时可直接写入，
        # 省掉每帧新建整屏表面的分配与填充（输出像素与“返回新表面”完全一致）
        self._bloom_big = pygame.Surface(self.view.size).convert()
        self._bg_buf = pygame.Surface((self.view.w + 16, self.view.h + 16)).convert()
        self._bg_key = None
        self._addbox = None
        self.bg_full = None
        self.bg_half = None
        self.time = 0.0
        self.selected = None
        self.match = None
        self.cam = None
        self.intensity = 0.0
        self.crisis_flash = [0.0, 0.0]
        self.vignette = self._make_vignette()
        self.smoke_t = 0.0
        self.announce = []        # HUD 读取的横幅请求
        self.feed = []            # 击杀/事件播报
        self.ring_cache = {}
        self.struct_tops = {}
        self.force_bloom = False
        self.ultfx = UltFX(self)
        self._scratch = None
        self.legend_cam_seen = set()   # 每场每阵营的传奇出场拉镜头只触发一次

    # ------------------------------------------------------------ 初始化
    def setup(self, match):
        self.match = match
        self.fx.clear()
        self.selected = None
        self.announce.clear()
        self.feed.clear()
        self.legend_cam_seen.clear()
        self.ultfx = UltFX(self)
        self._build_bg()

    def rescale(self, view):
        """渲染分辨率改变：重建所有与像素尺寸相关的缓冲（战局与特效状态保持不变）。"""
        self.view = pygame.Rect(view)
        self.layer = pygame.Surface(self.view.size).convert()
        self.small = pygame.Surface((max(1, self.view.w // 4), max(1, self.view.h // 4))).convert()
        self._bloom_big = pygame.Surface(self.view.size).convert()
        self._bg_buf = pygame.Surface((self.view.w + 16, self.view.h + 16)).convert()
        self._bg_key = None
        self._addbox = None
        self.vignette = self._make_vignette()
        self.ring_cache.clear()
        self.struct_tops.clear()
        self._scratch = None
        if self.match is not None:
            self._build_bg()

    def scratch(self):
        """视口大小的临时画布：整屏调色/闪光先纯色填充，再用带混合模式的贴图完成（比混合 fill 快约 8 倍）。"""
        if self._scratch is None or self._scratch.get_size() != self.view.size:
            self._scratch = pygame.Surface(self.view.size).convert()
        return self._scratch

    # ------------------------------------------------------------ 加色层范围
    # 加色层每帧先填黑再绘制，层外为纯黑；把整屏「加色合成」与「泛光」限制到真实内容范围，
    # 区域外加上 0、乘 0 都不改变任何像素，因此输出完全不变，只是省掉大面积无效运算。
    def _add_box(self, x, y, r):
        b = self._addbox
        x0 = x - r
        y0 = y - r
        x1 = x + r
        y1 = y + r
        if b is None:
            self._addbox = [x0, y0, x1, y1]
        else:
            if x0 < b[0]:
                b[0] = x0
            if y0 < b[1]:
                b[1] = y0
            if x1 > b[2]:
                b[2] = x1
            if y1 > b[3]:
                b[3] = y1

    def _add_rect(self, x0, y0, x1, y1):
        b = self._addbox
        if b is None:
            self._addbox = [x0, y0, x1, y1]
        else:
            if x0 < b[0]:
                b[0] = x0
            if y0 < b[1]:
                b[1] = y0
            if x1 > b[2]:
                b[2] = x1
            if y1 > b[3]:
                b[3] = y1

    def _add_union(self, box):
        if box is not None:
            self._add_rect(box[0], box[1], box[2], box[3])

    def _build_bg(self):
        self._bg_key = None
        w = self.match.world
        cols = [bank().palette(*palk_for(w, 0))["p"], bank().palette(*palk_for(w, 1))["p"]]
        if w.mode == "crisis":
            cols[1] = defs.VOID["color"]
        match = self.match
        # 背景细节精度随分辨率提高（4K 时为世界坐标的 2 倍），保证地面纹理清晰
        self.bg_k = 1.0 if C.S <= 1.25 else 1.5 if C.S <= 1.75 else 2.0
        self.bg_full = make_background(cols, seed=match.seed, scale=self.bg_k)
        self.bg_half = pygame.transform.smoothscale(
            self.bg_full, (int(WORLD_W * self.bg_k / 2), int(WORLD_H * self.bg_k / 2)))
        self.minimap_bg = pygame.transform.smoothscale(self.bg_half, (WORLD_W // 2, WORLD_H // 2))
        self.edge_strip = self._make_edge_strip()

    def _make_vignette(self):
        """暗角：乘法混合的四条边带（比逐像素 alpha 快得多，中心区域完全不参与混合）。"""
        w, h = self.view.size
        s = pygame.Surface((w, h))
        s.fill((255, 255, 255))
        steps = 24
        for i in range(steps):
            f = i / steps
            a = int(120 * (1 - f) ** 2.4)
            v = 255 - a
            pygame.draw.rect(s, (v, v, v), (int(f * w * 0.12), int(f * h * 0.16), w - int(f * w * 0.24),
                                            h - int(f * h * 0.32)), max(1, int(w * 0.12 / steps) + 1))
        bx = int(w * 0.125) + 2
        by = int(h * 0.165) + 2
        parts = [((0, 0), s.subsurface((0, 0, w, by))), ((0, h - by), s.subsurface((0, h - by, w, by))),
                 ((0, by), s.subsurface((0, by, bx, h - 2 * by))),
                 ((w - bx, by), s.subsurface((w - bx, by, bx, h - 2 * by)))]
        return [(p, sub.copy()) for p, sub in parts]

    def _make_edge_strip(self):
        ew = max(8, C.px(90))
        h = self.view.h
        strip = pygame.Surface((ew, h), pygame.SRCALPHA)
        for i in range(ew):
            strip.fill((255, 30, 20, int(255 * (1 - i / ew) ** 2)), (i, 0, 1, h))
        return [strip, pygame.transform.flip(strip, True, False)]

    def team_col(self, team):
        w = self.match.world
        if w.mode == "crisis" and team == 1:
            return defs.VOID["color"]
        return bank().palette(*palk_for(w, team))["p"]

    # ------------------------------------------------------------ 声音定位
    def sfx(self, key, x, y, vol=1.0):
        if self.audio is None:
            return
        cam = self.cam
        sx, sy = cam.w2s(x, y)
        v = self.view
        dx = (sx - v.centerx) / (v.w * 0.5)
        dy = (sy - v.centery) / (v.h * 0.5)
        d = max(abs(dx), abs(dy))
        att = 1.0 if d <= 1.0 else max(0.0, 1.0 - (d - 1.0) * 0.8)
        att *= 0.55 + 0.45 * min(1.0, cam.zoom / C.S)
        self.audio.play(key, vol * att, max(-0.8, min(0.8, dx * 0.8)))

    def ui_sfx(self, key, vol=1.0):
        if self.audio is not None:
            self.audio.play(key, vol, 0.0)

    def add_feed(self, s, color):
        self.feed.append([s, color, 0.0])
        if len(self.feed) > 6:
            del self.feed[0]

    # ------------------------------------------------------------ 事件
    def handle_events(self, events, cam):
        self.cam = cam
        fx = self.fx
        director = cam.director
        world = self.match.world
        nums = self.show_numbers
        ufx = self.ultfx
        for ev in events:
            k = ev[0]
            if k in ULT_EVENTS:
                ufx.event(ev)
                continue
            if k == "dmg":
                t, amt, dtype, sh = ev[1], ev[2], ev[3], ev[4]
                if nums and amt >= 18:
                    col = (255, 236, 200) if dtype == "phys" else (210, 160, 255) if dtype == "magic" else (170, 255, 160)
                    fx.number(t.x, t.y, t.z + t.r * 2.4, str(int(amt)), col, 14 if amt < 60 else 18 if amt < 150 else 22)
                if sh:
                    fx.ring(t.x, t.y, t.z + t.r, t.r * 0.9, t.r * 1.5, (90, 200, 255), 0.25, 2, ground=False)
            elif k == "melee":
                a, t = ev[1], ev[2]
                mx = a.x + (t.x - a.x) * 0.6
                my = a.y + (t.y - a.y) * 0.6
                art = a.d["art"] if not a.is_struct else ""
                col = self.team_col(a.team)
                fx.glow_part(mx, my, t.z + 14, 0, 0, 0, 0.12, 9, 4, lighten(col, 0.4))
                fx.spark_burst(mx, my, t.z + 14, 3 if a.tier < 3 else 6, (255, 230, 170), 180, 0.25)
                self.sfx("hit" if art in BLUNT else "sword", mx, my, 0.55 if a.tier < 3 else 0.8)
            elif k == "cleave":
                a, t, r = ev[1], ev[2], ev[3]
                fx.ring(t.x, t.y, 6, r * 0.4, r * 1.1, lighten(self.team_col(a.team), 0.3), 0.22, 3)
            elif k == "pounce":
                a, t = ev[1], ev[2]
                fx.smoke_puff(a.x, a.y, 0, 3, (90, 80, 70), 10, 0.7)
                self.sfx("whoosh", a.x, a.y, 0.6)
            elif k == "shoot":
                a, kind = ev[1], ev[2]
                if kind in ("rocket", "cannon", "shell"):
                    hx = a.x + a.facing * (a.r if not a.is_struct else 0)
                    hz = (a.z + a.r) if not a.is_struct else 60
                    fx.glow_part(hx, a.y, hz, 0, 0, 0, 0.12, 16, 6, (255, 200, 120))
                    fx.smoke_puff(hx, a.y, hz, 2, (90, 90, 96), 8, 0.8)
                key = SHOOT_SFX.get(kind)
                if key:
                    self.sfx(key, a.x, a.y, 0.35 if kind in ("arrow", "bone", "thorn", "holy", "shadow") else 0.6)
            elif k == "tracer":
                a, t, kind = ev[1], ev[2], ev[3]
                hz = (a.z + a.r * 0.9) if not a.is_struct else 40
                hx = a.x + a.facing * (a.r * 1.4 if not a.is_struct else 0)
                fx.beam(hx, a.y, hz, t.x + _uni(-4, 4), t.y, t.z + t.r * 0.6, (255, 220, 140), 1.6, 0.07)
                fx.glow_part(hx, a.y, hz, 0, 0, 0, 0.06, 7, 3, (255, 230, 150))
                fx.glow_part(t.x, t.y, t.z + t.r * 0.6, 0, 0, 0, 0.08, 5, 2, (255, 220, 160))
                self.sfx("gun", a.x, a.y, 0.4)
            elif k == "beam":
                a, t, kind = ev[1], ev[2], ev[3]
                col = PROJ_COLORS.get(kind, (255, 255, 255))
                hz = (a.z + a.r * 1.2) if not a.is_struct else 70
                fx.beam(a.x + a.facing * a.r * 0.6, a.y, hz, t.x, t.y, t.z + t.r * 0.6, col, 3.5, 0.18)
                fx.glow_part(t.x, t.y, t.z + t.r * 0.6, 0, 0, 0, 0.25, 26, 10, col)
                fx.burst(t.x, t.y, t.z + t.r * 0.6, 5, col, 90, 0.4, 5)
                self.sfx("holy" if kind == "holybeam" else "zap", t.x, t.y, 0.45)
            elif k == "chain":
                pts, kind, team = ev[1], ev[2], ev[3]
                col = PROJ_COLORS.get(kind, (150, 200, 255))
                # pts 已包含高度（y - z），直接作为地面坐标绘制
                fx.bolt([(x, y, 0.0) for (x, y) in pts], col, 0.26, 2)
                for (x, y) in pts[1:]:
                    fx.glow_part(x, y, 0, 0, 0, 0, 0.25, 22, 6, col)
                self.sfx("zap", pts[-1][0], pts[-1][1], 0.55)
            elif k == "cone":
                a, ang, rng_, kind = ev[1], ev[2], ev[3], ev[4]
                hz = a.z + a.r * 0.8
                hx = a.x + math.cos(ang) * a.r
                hy = a.y + math.sin(ang) * a.r * 0.6
                if kind == "flame":
                    for _ in range(int(7 * fx.quality) + 1):
                        aa = ang + _uni(-0.3, 0.3)
                        sp = _uni(180, 300)
                        fx.glow_part(hx, hy, hz, math.cos(aa) * sp, math.sin(aa) * sp * 0.7, _uni(-10, 25), 0.35,
                                     6, 16, (255, _uni(90, 170), 40), 0, 1.5)
                    if _rand() < 0.3:
                        fx.smoke_puff(hx + math.cos(ang) * rng_ * 0.7, hy + math.sin(ang) * rng_ * 0.4, hz, 1,
                                      (50, 46, 46), 10, 1.0)
                    self.sfx("flame", a.x, a.y, 0.35)
                else:
                    for _ in range(int(16 * fx.quality) + 1):
                        aa = ang + _uni(-0.32, 0.32)
                        sp = _uni(150, 320)
                        fx.glow_part(hx, hy, hz, math.cos(aa) * sp, math.sin(aa) * sp * 0.7, _uni(-40, 0), 0.5,
                                     5, 13, (150, 210, 255), 0, 1.5)
                    fx.spark_burst(hx + math.cos(ang) * rng_ * 0.6, hy, hz * 0.5, 4, (220, 240, 255), 160)
                    self.sfx("frost", a.x, a.y, 0.6)
            elif k == "impact":
                kind, x, y, sp, team = ev[1], ev[2], ev[3], ev[4], ev[5]
                self._impact(kind, x, y, sp, team)
            elif k == "sdmg":
                s, amt = ev[1], ev[2]
                if nums and amt >= 15:
                    fx.number(s.x + _uni(-20, 20), s.y, 80 + _uni(0, 40), str(int(amt)), (255, 190, 120), 15)
                if _rand() < 0.5:
                    fx.debris_burst(s.x + _uni(-s.r, s.r) * 0.6, s.y + 4, 2, (110, 100, 96), 90, 3)
                self.sfx("struct_hit", s.x, s.y, 0.5)
            elif k == "heal":
                t, amt = ev[1], ev[2]
                fx.heal_fx(t.x, t.y, t.z + t.r)
                if nums and amt >= 25:
                    fx.number(t.x, t.y, t.z + t.r * 2.4, "+" + str(int(amt)), (130, 255, 150), 14)
            elif k == "healbeam":
                u, t = ev[1], ev[2]
                fx.beam(u.x + u.facing * 6, u.y, u.z + u.r * 2.1, t.x, t.y, t.z + t.r, (255, 230, 150), 2.5, 0.3)
                fx.heal_fx(t.x, t.y, t.z + t.r, (255, 240, 160))
                self.sfx("heal", t.x, t.y, 0.35)
            elif k == "rejuv":
                u, t = ev[1], ev[2]
                fx.burst(t.x, t.y, t.z + t.r, 8, (120, 255, 150), 60, 0.9, 5, up=40)
                self.sfx("heal", t.x, t.y, 0.3)
            elif k == "death":
                self._death(ev[1])
            elif k == "bones":
                u = ev[1]
                fx.debris_burst(u.x, u.y, 6, (225, 220, 195), 120, 2.5)
                self.sfx("bones", u.x, u.y, 0.5)
            elif k == "reassembled":
                u = ev[1]
                fx.burst(u.x, u.y, 10, 10, (130, 255, 150), 60, 0.7, 6, up=50)
                fx.ring(u.x, u.y, 0, 4, 30, (130, 255, 150), 0.5, 2)
                self.sfx("bones", u.x, u.y, 0.6)
            elif k == "spawn":
                u = ev[1]
                if u.spawn_fx:
                    col = self.team_col(u.team)
                    fx.summon(u.x, u.y, col, big=u.tier >= 3)
                    if u.tier >= 2:
                        self.sfx("spawn", u.x, u.y, 0.5 if u.tier < 3 else 0.8)
            elif k == "convert_pulse":
                team, x, y, rr = ev[1], ev[2], ev[3], ev[4]
                col = self.team_col(team)
                fx.ring(x, y, 0, rr * 1.2, rr * 0.12, lighten(col, 0.4), 0.7, 5)
                fx.ring(x, y, 0, rr * 0.6, rr * 1.4, (180, 255, 230), 0.8, 3)
                fx.burst(x, y, 10, 30, lighten(col, 0.5), 170, 0.8, 6)
                fx.flash(lighten(col, 0.5), 45, 0.5)
                self.sfx("zap", x, y, 0.8)
            elif k == "convert":
                old, new, old_team, new_team = ev[1], ev[2], ev[3], ev[4]
                col = self.team_col(new_team)
                fx.beam(old.x, old.y, old.z + old.r * 1.4, new.x, new.y, new.z + new.r * 1.4,
                        lighten(col, 0.35), 5.0, 0.22)
                fx.ring(old.x, old.y, 0, 6, old.r * 4.0, (170, 255, 230), 0.55, 4)
                fx.burst(new.x, new.y, new.z + new.r, 22, lighten(col, 0.4), 140, 0.8, 7, up=80)
                fx.pillar(new.x, new.y, lighten(col, 0.3), new.r * 2.2, 600, 0.8)
                self.sfx("zap", new.x, new.y, 0.7)
                self.add_feed(f"↯ {self._fname(new_team)} 重铸了 {old.name} → {new.name}", col)
            elif k == "legend":
                u = ev[1]
                col = self.team_col(u.team)
                fx.pillar(u.x, u.y, lighten(col, 0.3), 90, 900, 1.8)
                fx.ring(u.x, u.y, 0, 20, 220, lighten(col, 0.4), 1.0, 5)
                fx.ring(u.x, u.y, 0, 10, 140, (255, 255, 255), 0.7, 3)
                fx.burst(u.x, u.y, 30, 40, col, 260, 1.2, 9, up=120)
                cam.add_shake(6)
                self.sfx("legend", u.x, u.y, 1.0)
                if u.team not in self.legend_cam_seen:
                    self.legend_cam_seen.add(u.team)
                    director.notify("legend", u.x, u.y, 80, 4.0, 1.5, ref=u, slow=0.6)
                self.announce.append(("legend", u.team, f"传奇降临 · {u.name}", col))
                self.add_feed(f"★ {self._fname(u.team)} 召唤了传奇 {u.name}", col)
            elif k == "boss":
                u = ev[1]
                fx.pillar(u.x, u.y, (230, 80, 255), 100, 900, 2.0)
                fx.ring(u.x, u.y, 0, 20, 260, (230, 90, 255), 1.0, 5)
                cam.add_shake(8)
                self.sfx("legend", u.x, u.y, 1.0)
                director.notify("boss", u.x, u.y, 85, 4.0, 1.25, ref=u, slow=0.5)
                self.announce.append(("boss", 1, f"首领来袭 · {u.name}", (230, 90, 255)))
            elif k == "destroyed":
                self._destroyed(ev[1])
            elif k == "immune":
                s = ev[1]
                if _rand() < 0.3:
                    fx.ring(s.x, s.y, 50, s.r, s.r * 1.8, (255, 230, 140), 0.35, 3, ground=False)
            elif k == "stunned":
                pass
            elif k == "thorns":
                t = ev[1]
                fx.glow_part(t.x, t.y, t.z + t.r, 0, 0, 0, 0.15, 10, 3, (150, 255, 120))
            elif k == "nova":
                x, y, r, kind, team = ev[1], ev[2], ev[3], ev[4], ev[5]
                big = kind == "holy_big"
                col = (255, 225, 130) if kind.startswith("holy") else (200, 120, 255)
                fx.ring(x, y, 0, 10, r, col, 0.8 if big else 0.55, 6 if big else 4)
                fx.ring(x, y, 0, 5, r * 0.7, (255, 255, 255), 0.5, 2)
                fx.glow_part(x, y, 30, 0, 0, 0, 0.5, r * 0.6, r * 0.9, col)
                fx.burst(x, y, 20, 30 if big else 16, col, r * 1.4, 0.8, 7, up=60)
                if big:
                    fx.pillar(x, y, col, 160, 1000, 1.6)
                    fx.flash((255, 240, 200), 70, 0.5)
                    cam.add_shake(6)
                self.sfx("nova", x, y, 0.9)
            elif k == "raise":
                u, s = ev[1], ev[2]
                fx.pillar(s.x, s.y, (110, 255, 140), 30, 140, 0.8)
                fx.smoke_puff(s.x, s.y, 0, 3, (60, 120, 70), 12, 1.2, alpha=110)
                fx.beam(u.x, u.y, u.z + u.r * 2.4, s.x, s.y, 10, (120, 255, 150), 1.5, 0.35)
                self.sfx("raise", s.x, s.y, 0.5)
            elif k == "army":
                u = ev[1]
                fx.ring(u.x, u.y, 0, 20, 120, (120, 255, 160), 0.8, 4)
                fx.smoke_puff(u.x, u.y, 0, 8, (50, 110, 70), 18, 1.6, speed=60, alpha=120)
                fx.burst(u.x, u.y, 10, 24, (140, 255, 170), 140, 1.0, 6, up=80)
                self.sfx("raise", u.x, u.y, 0.9)
                director.notify("ability", u.x, u.y, 55, 2.5, 1.35, ref=u)
            elif k == "bloodlust":
                t = ev[2]
                fx.burst(t.x, t.y, t.z + t.r, 10, (255, 60, 40), 80, 0.6, 6, up=50)
                self.sfx("roar", t.x, t.y, 0.25)
            elif k == "stomp":
                u, r = ev[1], ev[2]
                fx.ring(u.x, u.y, 0, 10, r * 1.2, (230, 200, 160), 0.5, 6)
                fx.ring(u.x, u.y, 0, 5, r * 0.8, (255, 240, 200), 0.4, 3)
                fx.smoke_puff(u.x, u.y, 0, 8, (110, 96, 80), 16, 1.2, speed=90, rise=10)
                fx.debris_burst(u.x, u.y, 10, (100, 86, 70), 200, 3)
                fx.decal(u.x, u.y, r * 0.9, (30, 22, 16), 90, 6, 1)
                cam.add_shake(5 if u.tier < 4 else 9)
                self.sfx("stomp", u.x, u.y, 0.9)
            elif k == "bladestorm":
                u = ev[1]
                self.sfx("bladestorm", u.x, u.y, 0.9)
                director.notify("ability", u.x, u.y, 60, 3.0, 1.4, ref=u)
            elif k == "spin":
                u = ev[1]
                fx.ring(u.x, u.y, 6, 30, 95, (255, 110, 70), 0.3, 3)
                fx.spark_burst(u.x, u.y, 20, 6, (255, 180, 120), 300)
                self.sfx("bladestorm", u.x, u.y, 0.6)
            elif k == "laser":
                u = ev[1]
                self.sfx("laser", u.x, u.y, 1.0)
                director.notify("ability", u.x, u.y, 60, 2.6, 1.05, ref=u)
            elif k == "entangle":
                u, t, dur = ev[1], ev[2], ev[3]
                r = ev[4] if len(ev) > 4 else 30
                fx.ring(t.x, t.y, 0, 6, max(30, r), (110, 255, 130), 0.6, 4)
                fx.burst(t.x, t.y, 6, 10, (110, 255, 130), 70, 0.8, 5)
                self.sfx("nature", t.x, t.y, 0.5)
            elif k == "starfall":
                u = ev[1]
                self.sfx("starfall", u.x, u.y, 0.9)
                director.notify("ability", u.x, u.y, 58, 3.0, 1.1, ref=u)
            elif k == "strike":
                self._strike(ev[1], ev[2], ev[3], ev[4], ev[5])
            elif k == "charge":
                u, t = ev[1], ev[2]
                self.sfx("whoosh", u.x, u.y, 0.8)
            elif k == "brood":
                u = ev[1]
                fx.burst(u.x, u.y, 15, 12, (220, 90, 255), 90, 0.7, 6)
                fx.decal(u.x, u.y, 30, (120, 40, 140), 80, 5)
            elif k == "poison_burst":
                x, y, r = ev[1], ev[2], ev[3]
                fx.smoke_puff(x, y, 0, 10, (90, 170, 80), 22, 2.5, speed=50, rise=8, alpha=120)
                fx.ring(x, y, 0, 10, r, (140, 255, 120), 0.6, 3)
                self.sfx("shadow", x, y, 0.6)
            elif k == "tower_pulse":
                s = ev[1]
                fx.ring(s.x, s.y, 0, 20, 210, (255, 230, 150), 0.9, 3)
            elif k == "spell_turret":
                team, x, y, rr, n = ev[1], ev[2], ev[3], ev[4], ev[5]
                c = world.teams[team].core
                if c is not None:
                    for i in range(max(1, int(n))):
                        a = i / max(1, int(n)) * math.tau
                        tx = x + math.cos(a) * rr * 0.45
                        ty = y + math.sin(a) * rr * 0.45
                        fx.beam(c.x, c.y, 80, tx, ty, 0, (255, 190, 100), 3.5, 0.16)
                        fx.glow_part(c.x, c.y, 80, 0, 0, 0, 0.12, 24, 6, (255, 220, 150))
                fx.ring(x, y, 0, rr * 1.4, rr * 0.12, (255, 196, 120), 0.7, 5)
                self.sfx("cannon", x, y, 0.8)
            elif k == "spell_switch":
                team, old, new = ev[1], ev[2], ev[3]
                c = world.teams[team].core
                col = self.team_col(team)
                if c is not None:
                    fx.ring(c.x, c.y, 40, 30, 560, lighten(col, 0.4), 0.9, 6)
                    fx.pillar(c.x, c.y, lighten(col, 0.35), 160, 700, 1.0)
                fx.flash(lighten(col, 0.5), 40, 0.45)
                self.add_feed(f"↻ {self._fname(team)} 法术切换：{old} → {new}", col)
                self.announce.append(("spell", team, f"法术切换 · {new}", col))
                self.ui_sfx("upgrade", 0.8)
            elif k == "spell":
                self._spell(ev[1], ev[2])
            elif k == "crisis":
                team = ev[1]
                self.crisis_flash[team] = 3.0
                self.ui_sfx("crisis", 0.8)
            elif k == "upgrade":
                # 兵力满员折算的强化很频繁，不播放提示音
                if not (len(ev) > 3 and ev[3]):
                    self.ui_sfx("upgrade", 0.35)
            elif k == "slot":
                team, si, locked = ev[1], ev[2], ev[3]
                if locked:
                    self.ui_sfx("locked", 0.35)
                elif si in (0, 1, 7):
                    self.ui_sfx("land_rare", 0.5)
                else:
                    self.ui_sfx("land", 0.3)
            elif k == "multi":
                self.ui_sfx("multi", 0.5)
            elif k == "stage":
                n = ev[1]
                info = defs.STAGES[n - 1] if self.match.mode == "versus" else (0, f"第{'一二三四五'[n - 1]}阶段", "", 0)
                sub = info[2] if self.match.mode == "versus" else ["", "精英兵种解锁", "重装兵种解锁", "传奇英雄解锁",
                                                                   "终焉之力"][n - 1]
                self.announce.append(("stage", -1, f"{info[1]}", (255, 220, 140), sub))
                self.ui_sfx("stage", 0.9)
                director.notify("overview", WORLD_W / 2, MID_Y, 40, 2.5, cam.fit_zoom() * 1.05 / C.S)
            elif k == "start":
                self.announce.append(("start", -1, "开 战 ！", (255, 230, 160), ""))
                self.ui_sfx("horn", 0.9)
            elif k == "victory":
                w = ev[1]
                self.ui_sfx("collapse", 0.6)
                if self.audio:
                    self.audio.jingle("victory")
            elif k == "defeat":
                if self.audio:
                    self.audio.jingle("defeat")
            elif k == "wave":
                n = ev[1]
                boss = n % 5 == 0
                self.announce.append(("wave", 1, f"第 {n} 波", (230, 120, 255),
                                      "首领波次！" if boss else "虚空天灾来袭"))
                self.ui_sfx("horn", 0.8)
            elif k == "calamity":
                si, kind = ev[1], ev[2]
                self.ui_sfx("land_rare" if kind != "calm" else "land", 0.45)
            elif k == "meteor_warn":
                x, y = ev[1], ev[2]
                fx.ring(x, y, 0, 70, 20, (255, 80, 40), 1.2, 3)
            elif k == "turret":
                s = ev[1]
                fx.summon(s.x, s.y, (90, 220, 255), big=True)
            elif k == "expire":
                s = ev[1]
                fx.explosion(s.x, s.y, 20, (120, 220, 255), debris=False)
            elif k == "sudden":
                self.announce.append(("sudden", -1, "终焉降临", (255, 90, 70), "双方核心开始崩解"))
                self.ui_sfx("crisis", 0.8)
            elif k == "surge":
                self.announce.append(("sudden", -1, "虚空狂潮", (230, 90, 255), "此后每一波敌人都将急剧强化"))
                self.ui_sfx("crisis", 0.8)
            elif k == "dodge":
                t = ev[1]
                if nums and _rand() < 0.5:
                    fx.number(t.x, t.y, t.z + t.r * 2.2, "闪避", (180, 255, 200), 12, 0.6)

    def _fname(self, team):
        fac = self.match.world.teams[team].faction
        return defs.FACTIONS[fac]["short"] if fac in defs.FACTIONS else defs.VOID["short"]

    def _impact(self, kind, x, y, sp, team):
        fx = self.fx
        col = PROJ_COLORS.get(kind, (255, 255, 255))
        if kind in ("arrow", "bone", "thorn", "axe"):
            fx.glow_part(x, y, 14, 0, 0, 0, 0.1, 6, 2, col)
            if kind == "thorn":
                fx.burst(x, y, 12, 3, col, 60, 0.3, 4)
        elif kind in ("holy", "shadow", "moon", "acid"):
            fx.magic_hit(x, y, 14, col, 14)
            if kind == "acid":
                fx.decal(x, y, 16, (60, 160, 120), 70, 3)
        elif kind == "rocket":
            fx.explosion(x, y, max(18, sp * 0.55), (255, 150, 60), debris=False)
            self.sfx("explosion", x, y, 0.55)
        elif kind == "cannon":
            fx.explosion(x, y, 14, (255, 180, 90), smoke=True, debris=False, ring=False)
            self.sfx("hit", x, y, 0.4)
        elif kind == "shell":
            fx.explosion(x, y, max(30, sp * 0.6), (255, 140, 50))
            self.cam.add_shake(2.5)
            self.sfx("explosion", x, y, 0.8)
        elif kind == "boulder":
            fx.explosion(x, y, max(26, sp * 0.5), (200, 170, 130), debris=True)
            fx.debris_burst(x, y, 8, (120, 110, 100), 180, 4)
            self.cam.add_shake(2)
            self.sfx("explosion", x, y, 0.7)
        elif kind == "charge":
            fx.ring(x, y, 0, 8, 60, (255, 230, 150), 0.4, 4)
            fx.smoke_puff(x, y, 0, 4, (110, 96, 80), 12, 0.9, speed=60)
            self.cam.add_shake(3)
            self.sfx("stomp", x, y, 0.5)
        else:
            fx.magic_hit(x, y, 14, col, 12)

    def _death(self, u):
        fx = self.fx
        art = u.d["art"]
        col = self.team_col(u.team)
        big = u.tier >= 3
        if u.mech:
            fx.explosion(u.x, u.y, 22 if not big else 46, (255, 170, 80), debris=big, ring=big, z=u.z)
            fx.debris_burst(u.x, u.y, 5 if not big else 14, (90, 100, 116), 150, 3)
            self.sfx("death_mech" if not big else "explosion", u.x, u.y, 0.5 if not big else 0.9)
        elif art in ("skeleton", "skelarcher", "lichking", "wyrm"):
            fx.debris_burst(u.x, u.y, 6 if not big else 16, (226, 222, 196), 130, 2.5)
            fx.burst(u.x, u.y, u.z + 10, 6 if not big else 20, (130, 255, 150), 70, 0.7, 5, up=40)
            self.sfx("bones", u.x, u.y, 0.5)
        elif u.faction == "void":
            fx.burst(u.x, u.y, u.z + 10, 8 if not big else 26, (220, 90, 255), 110, 0.6, 6)
            fx.decal(u.x, u.y, u.r * 1.6, (90, 30, 110), 90, 6)
            self.sfx("death", u.x, u.y, 0.5)
        else:
            fx.burst(u.x, u.y, u.z + u.r, 6 if not big else 22, lighten(col, 0.3), 80, 0.7, 5, up=40)
            fx.glow_part(u.x, u.y, u.z + u.r, 0, 0, 55, 1.4, 7, 2, lighten(col, 0.5))
            fx.smoke_puff(u.x, u.y, u.z, 2, (80, 76, 74), 10, 0.9)
            self.sfx("death", u.x, u.y, 0.45)
        if big:
            fx.ring(u.x, u.y, 0, u.r, u.r * 4, lighten(col, 0.2), 0.6, 4)
            self.cam.add_shake(3 if u.tier < 4 else 7)
            if u.tier >= 4:
                self.add_feed(f"※ {self._fname(u.team)} 的传奇 {u.name} 阵亡", (255, 140, 120))
                fx.flash(lighten(col, 0.5), 50, 0.4)
        if self.selected is u:
            self.selected = None

    def _destroyed(self, s):
        fx = self.fx
        cam = self.cam
        big = s.kind == "core"
        size = 110 if big else 70
        if s.kind in ("turret", "hturret"):
            fx.explosion(s.x, s.y, 30 if s.kind == "turret" else 44, (120, 220, 255))
            return
        fx.explosion(s.x, s.y, size, (255, 160, 70), z=30)
        for i in range(6 if big else 3):
            fx.explosion(s.x + _uni(-s.r, s.r) * 1.2, s.y + _uni(-20, 20), size * 0.5, (255, 130, 50),
                         ring=False, z=_uni(20, 120))
        fx.debris_burst(s.x, s.y, 40 if big else 24, (110, 100, 92), 300, 6)
        fx.smoke_puff(s.x, s.y, 40, 16 if big else 9, (50, 46, 48), 40, 3.5, speed=80, rise=40, alpha=170)
        fx.ring(s.x, s.y, 0, 20, size * 4, (255, 200, 140), 1.2, 6)
        fx.pillar(s.x, s.y, (255, 170, 90), size * 1.4, 900, 1.5)
        fx.flash((255, 230, 200), 150 if big else 90, 0.6)
        cam.add_shake(14 if big else 10)
        self.sfx("collapse", s.x, s.y, 1.0)
        self.sfx("big_boom", s.x, s.y, 1.0)
        cam.director.notify("destroyed", s.x, s.y - 40, 120 if big else 100, 5.0 if big else 4.0,
                            1.05 if big else 1.15, ref=s, slow=1.3 if big else 0.9)
        name = self._fname(s.team)
        what = "核心" if big else ("上路护卫塔" if s.lane == "top" else "下路护卫塔")
        if s.kind == "rift":
            return
        self.announce.append(("destroyed", s.team, f"{name}{what} 被摧毁！", (255, 150, 110)))
        self.add_feed(f"■ {name}{what} 被摧毁", (255, 160, 120))

    def _strike(self, data, x, y, r, team):
        if self.ultfx.strike(data, x, y, r, team):
            return
        fx = self.fx
        cam = self.cam
        if data == "star":
            fx.beam(x + 70, y - 10, 520, x, y, 0, (200, 225, 255), 3, 0.25)
            fx.glow_part(x, y, 10, 0, 0, 0, 0.35, r * 1.2, r * 0.4, (200, 220, 255))
            fx.burst(x, y, 10, 10, (200, 230, 255), 140, 0.6, 5)
            fx.ring(x, y, 0, 6, r * 1.3, (190, 220, 255), 0.4, 3)
            self.sfx("magic", x, y, 0.5)
        elif data == "smite":
            fx.pillar(x, y, (255, 230, 150), r * 1.4, 700, 1.0)
            fx.ring(x, y, 0, 10, r * 1.6, (255, 230, 150), 0.6, 5)
            fx.burst(x, y, 20, 20, (255, 230, 150), 160, 0.8, 7, up=80)
            self.sfx("holy", x, y, 0.9)
            cam.add_shake(3)
        elif data == "orbital":
            fx.beam(x, y, 1400, x, y, 0, (120, 230, 255), 16, 0.5)
            fx.beam(x, y, 1400, x, y, 0, (255, 255, 255), 5, 0.35)
            fx.explosion(x, y, r * 0.8, (120, 220, 255))
            fx.decal(x, y, r, (20, 30, 40), 130, 10, 1)
            cam.add_shake(6)
            self.sfx("orbital", x, y, 0.9)
        elif data == "meteor":
            fx.beam(x - 160, y - 40, 700, x, y, 0, (255, 140, 60), 10, 0.35)
            fx.explosion(x, y, r * 0.9, (255, 120, 40))
            fx.decal(x, y, r * 1.1, (16, 10, 8), 150, 12, 1)
            cam.add_shake(7)
            self.sfx("meteor", x, y, 1.0)
        else:
            fx.explosion(x, y, r * 0.6, (255, 200, 140))

    def _spell(self, team, fac):
        fx = self.fx
        w = self.match.world
        col = self.team_col(team)
        f = defs.FACTIONS.get(fac)
        ts = w.teams[team]
        name = getattr(ts, "spell_name", "") or (f["spell"][0] if f else "法术")
        tpl = (getattr(ts, "spell_effect", None) or {}).get("template", fac)
        units = [u for u in w.units if u.alive and u.team == team]
        random.shuffle(units)
        if tpl == "light":
            for u in units[:16]:
                fx.pillar(u.x, u.y, (255, 230, 150), 26, 260, 0.9)
                fx.ring(u.x, u.y, 0, 4, 26, (255, 230, 150), 0.6, 2)
            fx.flash((255, 240, 190), 45, 0.5)
            self.ui_sfx("holy", 0.8)
        elif tpl == "undead":
            fx_ = w.frontline(team)
            fx.smoke_puff(fx_[0], fx_[1], 0, 14, (60, 120, 70), 28, 2.0, speed=90, alpha=130)
            fx.ring(fx_[0], fx_[1], 0, 20, 160, (120, 255, 150), 0.8, 4)
            self.ui_sfx("raise", 0.9)
        elif tpl == "orc":
            for u in units[:20]:
                fx.burst(u.x, u.y, u.z + u.r, 6, (255, 70, 40), 70, 0.6, 5, up=40)
            fx.flash((255, 80, 50), 45, 0.5)
            self.ui_sfx("roar", 0.9)
        elif tpl == "mech":
            for z in w.zones:
                if z.kind == "strike" and z.data == "orbital" and z.team == team:
                    fx.ring(z.x, z.y, 0, z.r * 1.6, z.r * 0.4, (120, 230, 255), z.delay, 3)
                    fx.ring(z.x, z.y, 0, z.r * 0.5, z.r * 0.5, (255, 90, 80), z.delay, 2)
            self.ui_sfx("orbital", 0.5)
        elif tpl == "elf":
            for z in w.zones:
                if z.kind == "roots" and z.team == team:
                    fx.ring(z.x, z.y, 0, 20, z.r, (120, 255, 140), 0.9, 5)
                    fx.burst(z.x, z.y, 6, 30, (120, 255, 140), 200, 1.0, 6)
            fx.flash((160, 255, 180), 35, 0.5)
            self.ui_sfx("nature", 0.9)
        elif tpl == "convert":
            c = w.teams[team].core
            if c is not None:
                fx.ring(c.x, c.y, 40, 30, 820, lighten(col, 0.4), 1.0, 7)
                fx.pillar(c.x, c.y, lighten(col, 0.35), 180, 900, 1.2)
            fx.flash((150, 255, 230), 55, 0.5)
            self.ui_sfx("zap", 0.9)
        elif tpl == "turret":
            c = w.teams[team].core
            if c is not None:
                fx.ring(c.x, c.y, 50, 20, 460, (255, 196, 120), 0.7, 6)
                fx.glow_part(c.x, c.y, 80, 0, 0, 0, 0.25, 40, 8, (255, 210, 140))
            for z in w.zones:
                if z.kind == "strike" and z.data == "turret_shell" and z.team == team:
                    fx.ring(z.x, z.y, 0, 20, z.r * 1.3, (255, 196, 120), 0.5, 3)
            fx.flash((255, 220, 170), 45, 0.45)
            self.ui_sfx("cannon", 0.9)
        self.add_feed(f"◆ {self._fname(team)} 施放 {name}", col)
        self.announce.append(("spell", team, name, col))

    # ------------------------------------------------------------ 每帧更新（持续性特效）
    def update(self, dt, cam):
        self.cam = cam
        self.time += dt
        fx = self.fx
        fx.update(dt)
        self.ultfx.update(dt)
        for f in self.feed:
            f[2] += dt
        self.feed = [f for f in self.feed if f[2] < 9.0]
        for i in (0, 1):
            if self.crisis_flash[i] > 0:
                self.crisis_flash[i] -= dt
        w = self.match.world
        self.smoke_t += dt
        tick = self.smoke_t > 0.12
        if tick:
            self.smoke_t = 0.0
        x0, y0, vw, vh = cam.visible_world_rect(200)
        engaged = 0
        for u in w.units:
            if not u.alive:
                continue
            if u.engaged:
                engaged += 1
            if not (x0 < u.x < x0 + vw and y0 < u.y < y0 + vh):
                continue
            ch = u.channel
            if ch is not None:
                k = ch["kind"]
                if k == "charge":
                    fx.glow_part(u.x, u.y, u.z + u.r, 0, 0, 0, 0.3, u.r * 0.9, 2, (255, 230, 150))
                elif k == "laser":
                    ang = ch.get("ang", ch["a0"])
                    L = ch["length"]
                    ex = u.x + math.cos(ang) * L
                    ey = u.y + math.sin(ang) * L
                    fx.spark_burst(ex, ey, 6, 2, (160, 240, 255), 240, 0.3)
                    if _rand() < 0.5:
                        fx.glow_part(ex, ey, 6, 0, 0, 0, 0.2, 30, 10, (140, 230, 255))
                    fx.decal(ex, ey, 14, (30, 40, 60), 60, 3)
                    cam.add_shake(0.6)
            if tick:
                if u.dots:
                    fx.glow_part(u.x + _uni(-5, 5), u.y, u.z + u.r, 0, 0, 30, 0.4, 5, 1, (255, 130, 50))
                if u.root_t > 0:
                    fx.glow_part(u.x + _uni(-8, 8), u.y + _uni(-3, 3), 3, 0, 0, 12, 0.5, 4, 1, (120, 255, 130))
                if u.slow > 0.25 and _rand() < 0.4:
                    fx.glow_part(u.x + _uni(-6, 6), u.y, u.z + u.r * 1.5, 0, 0, -10, 0.5, 3, 1, (170, 220, 255))
                if u.tier >= 4 and _rand() < 0.6:
                    col = self.team_col(u.team)
                    fx.glow_part(u.x + _uni(-u.r, u.r), u.y + _uni(-4, 4), u.z + _uni(0, u.r * 2), 0, 0, 40, 0.9,
                                 4, 1, lighten(col, 0.4))
        for s in w.structs:
            if s.kind in ("guard", "core") and tick:
                if s.alive:
                    f = s.hp / s.max_hp
                    if f < 0.5 and _rand() < (0.6 - f):
                        h = 60 if s.kind == "guard" else 90
                        fx.smoke_puff(s.x + _uni(-s.r, s.r) * 0.6, s.y, h * _uni(0.5, 1.2), 1, (46, 42, 44), 14, 2.2,
                                      speed=10, rise=35, alpha=140)
                        if f < 0.3:
                            fx.glow_part(s.x + _uni(-s.r, s.r) * 0.5, s.y, h * _uni(0.4, 1.0), 0, 0, 40, 0.6, 8, 2,
                                         (255, 140, 50))
                elif self.time - s.destroyed_t < 40 and _rand() < 0.3 and s.destroyed_t > 0:
                    fx.smoke_puff(s.x + _uni(-20, 20), s.y, 10, 1, (40, 38, 40), 16, 2.5, speed=8, rise=30, alpha=110)
        for z in w.zones:
            if z.delay > 0:
                continue
            if tick:
                if z.kind in ("poison", "fog"):
                    n = 2 if z.kind == "fog" else 1
                    for _ in range(n):
                        a = _uni(0, 6.28)
                        d = _uni(0, z.r)
                        fx.smoke_puff(z.x + math.cos(a) * d, z.y + math.sin(a) * d * 0.7, 0, 1,
                                      (70, 150, 70) if z.kind == "poison" else (40, 80, 50), 18 if z.kind == "fog" else 12,
                                      1.8, speed=10, rise=8, alpha=90)
                elif z.kind == "roots":
                    for _ in range(2):
                        a = _uni(0, 6.28)
                        d = _uni(0, z.r)
                        fx.glow_part(z.x + math.cos(a) * d, z.y + math.sin(a) * d * 0.7, 2, 0, 0, 20, 0.7, 6, 1,
                                     (110, 255, 130))
        self.intensity = min(1.0, engaged / 45.0 + (0.3 if any(t.crisis_t > 0 for t in w.teams) else 0.0))
        if self.audio is not None:
            self.audio.set_intensity(self.intensity)

    # ------------------------------------------------------------ 绘制
    def draw(self, screen, cam, hide_hp=False):
        self.cam = cam
        view = self.view
        bank().new_frame()
        screen.set_clip(view)
        self._draw_bg(screen, cam)
        w = self.match.world
        fx = self.fx
        fx.draw_decals(screen, cam)
        layer = self.layer
        layer.fill((0, 0, 0))
        self._addbox = None
        ox, oy = view.topleft
        t = self.time
        self.ultfx.draw_ground(screen, layer, cam, ox, oy)
        z = cam.zoom
        w2s = cam.w2s
        x0, y0, vw, vh = cam.visible_world_rect(160)
        x1 = x0 + vw
        y1 = y0 + vh + 200
        bk = bank()
        palks = [palk_for(w, 0), palk_for(w, 1)]
        # 尸体
        for c in w.corpses:
            if x0 < c[0] < x1 and y0 < c[1] < y1:
                sx, sy = w2s(c[0], c[1])
                a = int(min(1.0, c[2] / 3.0) * 70)
                if a > 4:
                    s = soft_circle((40, 30, 30), max(3, int(9 * z)), a)
                    screen.blit(s, (sx - s.get_width() // 2, sy - s.get_height() // 3))
        # 地面区域
        for zn in w.zones:
            if zn.delay > 0 and zn.kind == "strike":
                sx, sy = w2s(zn.x, zn.y)
                f = 1 - min(1.0, zn.delay / 1.2)
                col = (255, 90, 70) if zn.data in ("meteor", "orbital") else (255, 230, 150)
                rr = max(4, int(zn.r * z * (1.2 - 0.3 * f)))
                rect = pygame.Rect(0, 0, rr * 2, int(rr * 1.1))
                rect.center = (sx, sy)
                pygame.draw.ellipse(screen, mix((60, 20, 20), col, 0.5 + 0.5 * math.sin(self.time * 18)), rect,
                                    C.lw(2))
            elif zn.kind == "roots" and zn.delay <= 0:
                sx, sy = w2s(zn.x, zn.y)
                rr = int(zn.r * z)
                if rr > 4:
                    s = soft_circle((40, 120, 50), rr, 70, 0.8)
                    sq = pygame.transform.scale(s, (rr * 2, int(rr * 1.1)))
                    screen.blit(sq, (sx - rr, sy - int(rr * 0.55)))
        # 实体排序
        ground = []
        air = []
        for s in w.structs:
            if x0 - 200 < s.x < x1 + 200:
                ground.append((s.y, 1, s))
        for u in w.units:
            if u.alive and x0 < u.x < x1 and y0 < u.y < y1:
                (air if u.flying else ground).append((u.y, 0, u))
        ground.sort(key=lambda e: e[0])
        air.sort(key=lambda e: e[0])
        # 阴影
        seq = []
        for _, isst, e in ground:
            sx, sy = w2s(e.x, e.y)
            if isst:
                if e.kind == "rift":
                    continue
                sw = e.r * 2.6 * z
                sh = shadow(sw, sw * 0.42, 150)
            else:
                k = 1.0
                ch = e.channel
                if ch is not None and ch["kind"] == "descend":
                    k = 0.4 + 0.6 * min(1.0, ch["t"] / ch["dur"])
                sh = shadow(e.r * 2.3 * z * VIS * k, e.r * 0.95 * z * VIS * k, int(140 * k))
            seq.append((sh, (sx - sh.get_width() // 2, sy - sh.get_height() // 2)))
        for _, _, e in air:
            sx, sy = w2s(e.x, e.y)
            k = 1.0
            ch = e.channel
            if ch is not None and ch["kind"] == "descend":
                k = 0.4 + 0.6 * min(1.0, ch["t"] / ch["dur"])
            sh = shadow(e.r * 2.0 * z * VIS * k, e.r * 0.8 * z * VIS * k, int(80 * k))
            seq.append((sh, (sx - sh.get_width() // 2, sy - sh.get_height() // 2)))
        screen.blits(seq, doreturn=False)
        # 团队光圈
        for _, isst, e in ground:
            if not isst:
                self._team_ring(screen, e, w2s, z)
        # 实体
        for _, isst, e in ground:
            if isst:
                self._draw_struct(screen, layer, e, w2s, z, palks, ox, oy, t)
            else:
                self._draw_unit(screen, layer, e, w2s, z, palks, ox, oy, t, bk)
        for _, _, e in air:
            self._team_ring(screen, e, w2s, z)
            self._draw_unit(screen, layer, e, w2s, z, palks, ox, oy, t, bk)
        # 投射物
        self._draw_projs(screen, layer, w, w2s, z, ox, oy, x0, x1)
        fx.draw_debris(screen, cam)
        fx.draw_smoke(screen, cam)
        self.ultfx.draw_tint(screen, view)
        self.ultfx.draw_add(layer, cam, ox, oy)
        self._add_union(fx.draw_add(layer, cam, ox, oy))
        box = None if self.ultfx.layer_busy() else self._addbox
        if box is not None:
            bx0 = max(0, int(math.floor(box[0])))
            by0 = max(0, int(math.floor(box[1])))
            bx1 = min(view.w, int(math.ceil(box[2])))
            by1 = min(view.h, int(math.ceil(box[3])))
            clip = (bx0, by0, bx1 - bx0, by1 - by0) if bx1 > bx0 and by1 > by0 else None
        else:
            clip = None
        if box is None and self._addbox is None and not self.ultfx.layer_busy():
            # 完全没有加色内容：整层为纯黑，加 0 与泛光都为 0，直接跳过
            clip = (0, 0, 0, 0)
        if clip is None:
            screen.blit(layer, view.topleft, special_flags=pygame.BLEND_ADD)
        elif clip[2] > 0 and clip[3] > 0:
            screen.blit(layer, (view.left + clip[0], view.top + clip[1]), clip,
                        special_flags=pygame.BLEND_ADD)
        # 全屏泛光：视频导出始终开启；实时游戏在高分辨率下关闭（发光贴图已提供主要光效，节省大量 CPU）
        # 注意：pygame 的 smoothscale 对不同源尺寸存在末位取整差异，不能按区域裁剪重算，
        # 否则泛光会与整屏结果相差 1 个色阶；这里始终整幅缩放，只复用目标表面省掉分配。
        if self.quality == "high" and (self.force_bloom or C.S <= 1.35):
            if clip is not None and clip[2] <= 0:
                pass
            else:
                pygame.transform.smoothscale(layer, self.small.get_size(), self.small)
                self.small.fill((150, 150, 150), special_flags=pygame.BLEND_MULT)
                pygame.transform.smoothscale(self.small, view.size, self._bloom_big)
                screen.blit(self._bloom_big, view.topleft, special_flags=pygame.BLEND_ADD)
        if not hide_hp:
            self._draw_bars(screen, w, ground, air, w2s, z)
        fx.draw_texts(screen, cam)
        self.ultfx.draw_screen(screen, view)
        fx.draw_flash(screen, view, self.scratch() if fx.flashes else None)
        # 危机红色边缘（预生成渐变条，逐帧只改整体透明度）
        for team in (0, 1):
            ts = w.teams[team]
            if ts.crisis_t > 0 or self.crisis_flash[team] > 0:
                k = 0.5 + 0.5 * math.sin(t * 6)
                strip = self.edge_strip[team]
                strip.set_alpha(int(60 + 60 * k))
                screen.blit(strip, (view.left if team == 0 else view.right - strip.get_width(), view.top))
        vx, vy = view.topleft
        for (ox_, oy_), part in self.vignette:
            screen.blit(part, (vx + ox_, vy + oy_), special_flags=pygame.BLEND_RGB_MULT)
        screen.set_clip(None)

    def _team_ring(self, screen, u, w2s, z):
        sx, sy = w2s(u.x, u.y)
        col = self.team_col(u.team)
        rw = max(6, int(u.r * 2.2 * z * VIS))
        rh = max(3, int(u.r * 0.95 * z * VIS))
        k = (col, rw, rh, u is self.selected)
        s = self.ring_cache.get(k)
        if s is None:
            pad = max(2, C.px(2))
            s = pygame.Surface((rw + 2 * pad, rh + 2 * pad), pygame.SRCALPHA)
            if u is self.selected:
                pygame.draw.ellipse(s, (255, 255, 200, 230), (0, 0, rw + 2 * pad, rh + 2 * pad), C.lw(2))
            pygame.draw.ellipse(s, (*col, 150), (pad, pad, rw, rh), max(1, int(z * 1.4)))
            if len(self.ring_cache) > 500:
                self.ring_cache.clear()
            self.ring_cache[k] = s
        screen.blit(s, (sx - s.get_width() // 2, sy - s.get_height() // 2))

    def _draw_unit(self, screen, layer, u, w2s, z, palks, ox, oy, t, bk):
        sx, sy = w2s(u.x, u.y)
        # 本函数所有加色层绘制都落在以身体为心的保守圆内（覆盖光环/眩晕/剑刃风暴/英灵辉光）
        self._add_box(sx - ox, sy - oy - u.z * z, u.r * 4.8 * z + 20.0)
        base_r = u.d["r"]
        szm = u.r / base_r
        moving = u.vx != 0 or u.vy != 0
        lift = u.z
        if u.flying:
            lift += math.sin(t * 3 + u.seed * 6) * 5
        bob = 0.0
        if moving and not u.flying:
            bob = abs(math.sin(u.age * 9 + u.seed * 6)) * u.r * 0.22
        lunge = 0.0
        if u.atk_anim > 0:
            p = (0.25 - u.atk_anim) / 0.25
            lunge = math.sin(max(0.0, min(1.0, p)) * math.pi) * u.r * 0.45 * u.facing
        flip = u.facing < 0
        img, ax, ay = bk.unit(u.key, palks[u.team] if u.faction != "void" else ("void", False), z * szm * VIS, flip,
                              u.flash > 0)
        px = sx - ax + lunge * z
        py = sy - ay - (lift + bob) * z
        ch = u.channel
        if ch is not None and ch["kind"] == "bladestorm":
            ang = t * 18
            img2 = pygame.transform.rotate(img, (ang * 57.3) % 360) if False else img
            for i in range(3):
                a = ang + i * 2.094
                rx = math.cos(a) * u.r * 2.2 * z
                ry = math.sin(a) * u.r * 1.0 * z
                pygame.draw.line(layer, (255, 140, 90), (sx + rx * 0.3 - ox, sy - u.r * z + ry * 0.3 - oy),
                                 (sx + rx - ox, sy - u.r * z + ry - oy), max(2, int(3 * z)))
            g = glow((140, 50, 30), int(u.r * 3 * z))
            layer.blit(g, (sx - g.get_width() // 2 - ox, sy - u.r * z - g.get_height() // 2 - oy),
                       special_flags=pygame.BLEND_ADD)
        alpha = 255
        if u.giant and u.d.get("art") == "ancestor":
            # 英灵：半透明 + 魂火光晕，消散前逐渐淡出
            alpha = 205
            if 0 < u.life_t < 2.5:
                alpha = int(205 * u.life_t / 2.5)
            g = glow(mul((60, 130, 115), alpha / 205), int(u.r * 3.4 * z) + 2)
            layer.blit(g, (sx - g.get_width() // 2 - ox, sy - (lift + u.r * 1.4) * z - g.get_height() // 2 - oy),
                       special_flags=pygame.BLEND_ADD)
        if ch is not None and ch["kind"] == "emerge":
            f = ch.get("f", 0.0)
            if u.giant and u.d.get("art") == "sacredtree":
                # 破土而出：只绘制已露出地面的部分
                hv = int(f * ay)
                if hv > 1:
                    screen.blit(img, (px, py + (1 - f) * ay), (0, 0, img.get_width(), hv))
                img = None
            elif not u.flying:
                alpha = int(alpha * f)
        if img is not None:
            if alpha < 255:
                img.set_alpha(max(0, alpha))
                screen.blit(img, (px, py))
                img.set_alpha(255)
            else:
                screen.blit(img, (px, py))
        if u.frozen_t > 0:
            iw = u.r * 2.7 * z * VIS
            ih = u.r * 3.1 * z * VIS
            ice = self.ultfx.ice_block(iw, ih)
            screen.blit(ice, (sx - ice.get_width() // 2, sy - (lift + bob) * z - ice.get_height() + int(u.r * 0.3 * z)))
        # 光环/状态（加色层）
        cy = sy - (lift + u.r * 1.0) * z
        if u.tier >= 4 or u.elite:
            col = (230, 90, 255) if u.elite else self.team_col(u.team)
            pulse = 0.75 + 0.25 * math.sin(t * 4 + u.seed * 5)
            g = glow(mul(col, 0.45 * pulse), int(u.r * 2.6 * z) + 2)
            layer.blit(g, (sx - g.get_width() // 2 - ox, sy - g.get_height() // 2 - oy - lift * z),
                       special_flags=pygame.BLEND_ADD)
        if u.as_t > 0 or (self.match.world.teams[u.team].as_t > 0):
            g = glow((90, 20, 10), int(u.r * 1.8 * z) + 2)
            layer.blit(g, (sx - g.get_width() // 2 - ox, cy - g.get_height() // 2 - oy), special_flags=pygame.BLEND_ADD)
        if u.absorb > 0 or u.invuln_t > 0:
            rr = int(u.r * 1.6 * z) + 2
            pygame.draw.circle(layer, (110, 95, 40), (sx - ox, cy - oy), rr, max(1, int(2 * z)))
        if u.stun_t > 0:
            for i in range(3):
                a = t * 6 + i * 2.094
                hx = sx + math.cos(a) * u.r * 0.9 * z
                hy = sy - (lift + u.r * 2.6) * z + math.sin(a) * u.r * 0.3 * z
                pygame.draw.circle(layer, (255, 230, 90), (hx - ox, hy - oy), max(2, int(2.5 * z)))
        if u.root_t > 0:
            for i in range(4):
                a = i * 1.57 + u.seed
                hx = sx + math.cos(a) * u.r * 0.9 * z
                pygame.draw.line(screen, (70, 170, 70), (hx, sy + 2 * z),
                                 (hx + math.cos(a + 1) * 4 * z, sy - u.r * 1.2 * z), max(1, int(z * 1.6)))
        if ch is not None and ch["kind"] == "laser":
            ang = ch.get("ang", ch["a0"])
            L = ch["length"]
            hx = u.x + math.cos(ang) * u.r
            hy = u.y + math.sin(ang) * u.r * 0.5
            hz = u.z + u.r * 1.1
            a = w2s(hx, hy, hz)
            e = w2s(u.x + math.cos(ang) * L, u.y + math.sin(ang) * L, 4)
            a = (a[0] - ox, a[1] - oy)
            e = (e[0] - ox, e[1] - oy)
            fl = 0.85 + 0.15 * math.sin(t * 60)
            pygame.draw.line(layer, mul((40, 120, 160), fl), a, e, max(3, int(26 * z)))
            pygame.draw.line(layer, mul((80, 200, 255), fl), a, e, max(2, int(12 * z)))
            pygame.draw.line(layer, (255, 255, 255), a, e, max(1, int(5 * z)))
            hz_ = int(45 * z) + 4
            self._add_rect(min(a[0], e[0]) - hz_, min(a[1], e[1]) - hz_,
                           max(a[0], e[0]) + hz_, max(a[1], e[1]) + hz_)
            g = glow((120, 230, 255), int(40 * z))
            layer.blit(g, (a[0] - g.get_width() // 2, a[1] - g.get_height() // 2), special_flags=pygame.BLEND_ADD)

    def _draw_struct(self, screen, layer, s, w2s, z, palks, ox, oy, t):
        sx, sy = w2s(s.x, s.y)
        team = s.team
        palk = palks[team] if s.faction != "void" else ("void", False)
        if s.kind == "rift":
            self._draw_rift(screen, layer, s, sx, sy, z, ox, oy, t)
            return
        if not s.alive:
            dmg = 3
        else:
            f = s.hp / s.max_hp
            dmg = 0 if f > 0.66 else 1 if f > 0.33 else 2
        heavy = s.kind == "hturret"
        img, ax, ay, top_px = bank().struct(s.style, "turret" if heavy else s.kind, palk, dmg, z * 1.4 if heavy else z)
        if s.alive and s.flash > 0:
            img = bank().struct_flash(img)
        screen.blit(img, (sx - ax, sy - ay))
        if s.alive:
            self.struct_tops[s.uid] = sy - ay + top_px
        if not s.alive:
            return
        col = self.team_col(team)
        td = defs.TOWER_DRAW.get(s.style) if s.kind in ("guard", "core") else None
        custom = bool(td)
        style = defs.TOWER_ART.get(s.style, s.style)
        top = {"guard": 150, "core": 215, "turret": 50}.get(s.kind, 150)
        if custom:
            spec = td.get(s.kind) or td.get("guard")
            top = max(60.0, (spec["box"][3] - 0.3) * 0.85)
        elif style == "holy":
            top = 190 if s.kind == "guard" else 290
        elif style == "shadow":
            top = 140 if s.kind == "guard" else 205
        elif style == "boulder":
            top = 150 if s.kind == "guard" else 150
        elif style == "tesla":
            top = 150 if s.kind == "guard" else 125
        elif style == "volley":
            top = 175 if s.kind == "guard" else 200
        if s.kind == "turret":
            top = 52
        elif heavy:
            top = 74
        hx, hy = w2s(s.x, s.y, top + math.sin(t * 2 + s.uid) * 5)
        hx -= ox
        hy -= oy
        pulse = 0.75 + 0.25 * math.sin(t * 3 + s.uid)
        big = s.kind == "core"
        rr = int((26 if big else 16) * z * pulse) + 2
        # 加色层内容范围：顶部光晕 + 炮口光 + 侧翼火把 + 核心护盾（保守取值，只多不少）
        self._add_box(hx, hy, max(rr * 2 + 10, 120 * C.S))
        self._add_box(sx - ox, sy - oy, s.r * 5.2 * z + 16)
        if custom:
            # 自绘塔：塔身已有自己的发光部件，只叠一层阵营色顶部光晕
            g = glow(mul(col, 0.55 * pulse), rr * 2)
            layer.blit(g, (hx - rr * 2, hy - rr * 2), special_flags=pygame.BLEND_ADD)
        elif style == "holy":
            g = glow(mul((255, 220, 130), pulse), rr * 2)
            layer.blit(g, (hx - rr * 2, hy - rr * 2), special_flags=pygame.BLEND_ADD)
            d = rr * 0.6
            pygame.draw.polygon(layer, (255, 240, 180), [(hx, hy - d * 1.4), (hx + d * 0.7, hy), (hx, hy + d * 1.4),
                                                          (hx - d * 0.7, hy)])
            if big:
                rect = pygame.Rect(0, 0, int(140 * z), int(36 * z))
                rect.center = (hx, hy)
                pygame.draw.ellipse(layer, (150, 120, 50), rect, max(1, int(2 * z)))
        elif style == "shadow":
            g = glow(mul(col, 0.8 * pulse), rr * 2)
            layer.blit(g, (hx - rr * 2, hy - rr * 2), special_flags=pygame.BLEND_ADD)
            pygame.draw.circle(layer, lighten(col, 0.5), (hx, hy), max(2, int(rr * 0.35)))
            if _rand() < 0.3:
                self.fx.glow_part(s.x + _uni(-8, 8), s.y, top - 10, 0, 0, 50, 0.7, 6, 1, col)
        elif style == "boulder":
            for dx in ((-90, 90) if big else (0,)):
                fxp, fyp = w2s(s.x + dx, s.y, (95 if big else 160))
                fl = 0.7 + 0.3 * math.sin(t * 13 + dx)
                g = glow(mul((255, 140, 50), fl), int(18 * z) + 2)
                layer.blit(g, (fxp - ox - g.get_width() // 2, fyp - oy - g.get_height() // 2),
                           special_flags=pygame.BLEND_ADD)
                if _rand() < 0.25:
                    self.fx.glow_part(s.x + dx + _uni(-4, 4), s.y, (95 if big else 160), 0, 0, 60, 0.5, 5, 1,
                                      (255, 160, 60))
        elif style == "tesla":
            g = glow(mul(col, pulse), rr * 2)
            layer.blit(g, (hx - rr * 2, hy - rr * 2), special_flags=pygame.BLEND_ADD)
            if _rand() < 0.08:
                a = _uni(0, 6.28)
                self.fx.bolt([(s.x, s.y, top), (s.x + math.cos(a) * 50, s.y + math.sin(a) * 20, top - _uni(10, 60))],
                             (140, 230, 255), 0.12, 1)
            if big:
                rect = pygame.Rect(0, 0, int(120 * z), int(30 * z))
                rect.center = w2s(s.x, s.y, 110)
                rect.x -= ox
                rect.y -= oy
                pygame.draw.ellipse(layer, mul(col, 0.7), rect, max(1, int(2 * z)))
        elif style == "volley":
            g = glow(mul(col, 0.55 * pulse), rr * 2)
            layer.blit(g, (hx - rr * 2, hy - rr * 2), special_flags=pygame.BLEND_ADD)
            if _rand() < 0.15:
                self.fx.glow_part(s.x + _uni(-60, 60) * (1.5 if big else 0.6), s.y + _uni(-10, 10), top * _uni(0.5, 1.0),
                                  _uni(-10, 10), 0, _uni(-10, 10), 1.6, 3, 1, (180, 255, 160))
        if s.atk_anim > 0:
            g = glow(mul(col, s.atk_anim * 4), int(22 * z) + 2)
            layer.blit(g, (hx - g.get_width() // 2, hy - g.get_height() // 2), special_flags=pygame.BLEND_ADD)
        # 核心护盾
        if big:
            w = self.match.world
            shielded = w.core_shielded(team)
            if shielded or s.invuln_t > 0 or s.absorb > 0:
                k = 0.6 + 0.4 * math.sin(t * 2.5)
                if s.flash > 0:
                    k = 1.4
                c2 = (255, 220, 120) if s.invuln_t > 0 else (90, 200, 255) if s.absorb > 0 else col
                rw = int(s.r * 3.4 * z)
                rh = int(s.r * 4.6 * z)
                rect = pygame.Rect(0, 0, rw, rh)
                rect.midbottom = (sx - ox, sy - oy + int(s.r * 0.5 * z))
                pygame.draw.ellipse(layer, mul(c2, 0.35 * k), rect, max(1, int(3 * z)))
                inner = rect.inflate(-int(10 * z), -int(10 * z))
                if inner.width > 4 and inner.height > 4:
                    pygame.draw.ellipse(layer, mul(c2, 0.12 * k), inner, max(1, int(2 * z)))

    def _draw_rift(self, screen, layer, s, sx, sy, z, ox, oy, t):
        img, ax, ay, _ = bank().struct("void", "rift", ("void", False), 0, z)
        screen.blit(img, (sx - ax, sy - ay))
        cx = sx - ox
        cy = sy - oy - 130 * z
        self._add_box(cx, cy, 180 * z + 20)
        g = glow((120, 30, 160), int(150 * z))
        layer.blit(g, (cx - g.get_width() // 2, cy - g.get_height() // 2), special_flags=pygame.BLEND_ADD)
        for i in range(6):
            a = t * (1.2 + i * 0.3) + i
            w = int((70 - i * 9) * z * (1 + 0.08 * math.sin(a * 2)))
            h = int((150 - i * 18) * z)
            if w < 4 or h < 4:
                continue
            rect = pygame.Rect(0, 0, w * 2, h * 2)
            rect.center = (cx + math.sin(a) * 6 * z, cy)
            c = mix((230, 80, 255), (120, 255, 240), i / 6)
            pygame.draw.ellipse(layer, mul(c, 0.5 + 0.1 * i), rect, max(1, int(3 * z)))
        if _rand() < 0.6:
            a = _uni(0, 6.28)
            self.fx.glow_part(s.x + math.cos(a) * 120, s.y, 130 + math.sin(a) * 120, -math.cos(a) * 120, 0,
                              -math.sin(a) * 120, 0.9, 5, 1, (220, 120, 255))

    def _draw_projs(self, screen, layer, w, w2s, z, ox, oy, x0, x1):
        fx = self.fx
        t = self.time
        for p in w.projs:
            if not p.alive or not (x0 < p.x < x1):
                continue
            col = PROJ_COLORS.get(p.kind, (255, 255, 255))
            sx, sy = w2s(p.x, p.y, p.z)
            self._add_box(sx - ox, sy - oy, 20 * z + 8)
            k = p.kind
            if p.ballistic:
                gx, gy = w2s(p.x, p.y)
                sh = shadow(14 * z, 6 * z, 120)
                screen.blit(sh, (gx - sh.get_width() // 2, gy - sh.get_height() // 2))
                if k == "boulder":
                    r = max(2, int(9 * z))
                    pygame.draw.circle(screen, (120, 104, 90), (sx, sy), r)
                    pygame.draw.circle(screen, (160, 144, 126), (sx - r * 0.3, sy - r * 0.3), max(1, r // 2))
                else:
                    r = max(2, int(6 * z))
                    pygame.draw.circle(screen, (60, 56, 60), (sx, sy), r)
                    g = glow((255, 150, 60), int(14 * z) + 2)
                    layer.blit(g, (sx - g.get_width() // 2 - ox, sy - g.get_height() // 2 - oy),
                               special_flags=pygame.BLEND_ADD)
                    if _rand() < 0.4:
                        fx.smoke_puff(p.x, p.y, p.z, 1, (80, 76, 80), 5, 0.7, speed=5, rise=0, alpha=110)
                continue
            ca = math.cos(p.angle)
            sa = math.sin(p.angle)
            if k in ("arrow", "bone", "thorn", "moon"):
                L = 13 * z
                tx = sx - ca * L
                ty = sy - sa * L * 0.8
                pygame.draw.line(screen, mul(col, 0.7), (tx, ty), (sx, sy), max(1, int(2 * z)))
                pygame.draw.circle(screen, lighten(col, 0.4), (sx, sy), max(1, int(1.6 * z)))
                if k in ("moon", "thorn"):
                    g = glow(mul(col, 0.7), int(9 * z) + 2)
                    layer.blit(g, (sx - g.get_width() // 2 - ox, sy - g.get_height() // 2 - oy),
                               special_flags=pygame.BLEND_ADD)
            elif k == "axe":
                a = t * 20
                L = 6 * z
                for d in (0, 1.57):
                    pygame.draw.line(screen, (190, 190, 200), (sx - math.cos(a + d) * L, sy - math.sin(a + d) * L),
                                     (sx + math.cos(a + d) * L, sy + math.sin(a + d) * L), max(1, int(2.5 * z)))
            elif k == "rocket":
                pygame.draw.line(screen, (200, 200, 210), (sx - ca * 9 * z, sy - sa * 7 * z), (sx, sy),
                                 max(2, int(3 * z)))
                g = glow((255, 160, 70), int(10 * z) + 2)
                layer.blit(g, (sx - ca * 9 * z - g.get_width() // 2 - ox, sy - sa * 7 * z - g.get_height() // 2 - oy),
                           special_flags=pygame.BLEND_ADD)
                if _rand() < 0.7:
                    fx.smoke_puff(p.x - ca * 8, p.y, p.z, 1, (120, 116, 120), 5, 0.9, speed=6, rise=4, alpha=120)
            else:
                rr = 7 if k in ("holy", "shadow", "acid") else 5
                g = glow(col, int(rr * 2.2 * z) + 2)
                layer.blit(g, (sx - g.get_width() // 2 - ox, sy - g.get_height() // 2 - oy),
                           special_flags=pygame.BLEND_ADD)
                pygame.draw.circle(layer, lighten(col, 0.6), (sx - ox, sy - oy), max(1, int(rr * 0.5 * z)))
                if _rand() < 0.5:
                    fx.glow_part(p.x, p.y, p.z, 0, 0, 0, 0.25, rr * 0.9, 1, col)

    def _draw_bars(self, screen, w, ground, air, w2s, z):
        for lst in (ground, air):
            for _, isst, e in lst:
                if isst:
                    if not e.alive or e.kind == "rift":
                        continue
                    sx, sy = w2s(e.x, e.y)
                    bw = int((70 if e.kind == "guard" else 110 if e.kind == "core" else 56 if e.kind == "hturret"
                              else 40) * z)
                    h = max(3, int(6 * z))
                    o = max(1, C.px(1))
                    by = self.struct_tops.get(e.uid, sy - 200 * z) - h - int(4 * z)
                    f = max(0.0, e.hp / e.max_hp)
                    col = self.team_col(e.team)
                    pygame.draw.rect(screen, (10, 10, 14), (sx - bw // 2 - o, by - o, bw + 2 * o, h + 2 * o))
                    pygame.draw.rect(screen, mul(col, 0.35), (sx - bw // 2, by, bw, h))
                    pygame.draw.rect(screen, col, (sx - bw // 2, by, int(bw * f), h))
                    if e.absorb > 0:
                        ah = max(2, C.px(2))
                        pygame.draw.rect(screen, (120, 220, 255),
                                         (sx - bw // 2, by - ah - o, int(bw * min(1, e.absorb / 2500)), ah))
                    continue
                u = e
                if u.hp >= u.max_hp and u.tier < 3 and u is not self.selected and u.eshield >= u.eshield_max:
                    continue
                sx, sy = w2s(u.x, u.y)
                bw = max(int(12 * C.S), int(u.r * 2.2 * z * VIS))
                h = max(2, C.px(3 if u.tier < 3 else 4))
                o = max(1, C.px(1))
                by = sy - (u.z + u.r * (2.7 if u.tier < 4 else 3.0) * VIS) * z - C.px(6)
                f = max(0.0, u.hp / u.max_hp)
                col = self.team_col(u.team)
                pygame.draw.rect(screen, (10, 10, 14), (sx - bw // 2 - o, by - o, bw + 2 * o, h + 2 * o))
                pygame.draw.rect(screen, col if f > 0.35 else (255, 90, 70), (sx - bw // 2, by, int(bw * f), h))
                if u.eshield_max > 0 and u.eshield > 0:
                    sh_h = max(2, C.px(2))
                    pygame.draw.rect(screen, (120, 220, 255),
                                     (sx - bw // 2, by - sh_h, int(bw * u.eshield / u.eshield_max), sh_h))
                if u.tier >= 4:
                    blit_text_px(screen, u.name, max(11, int(13 * min(1.3, z / C.S))), lighten(col, 0.5),
                                 (sx, by - C.px(2)), "midbottom", bold=True, outline=1)

    def _draw_bg(self, screen, cam):
        view = self.view
        z = cam.zoom
        kh = self.bg_k / 2
        if z > kh * 1.1:
            src = self.bg_full
            k = self.bg_k
        else:
            src = self.bg_half
            k = kh
        x0, y0, vw, vh = cam.visible_world_rect(0)
        # 世界坐标 -> 源像素
        fx0 = math.floor(max(0, x0) * k)
        fy0 = math.floor(max(0, y0) * k)
        fx1 = math.ceil(min(WORLD_W, x0 + vw) * k)
        fy1 = math.ceil(min(WORLD_H, y0 + vh) * k)
        sw, sh = src.get_size()
        fx1 = min(fx1 + 1, sw)
        fy1 = min(fy1 + 1, sh)
        if fx1 - fx0 < 2 or fy1 - fy0 < 2:
            screen.fill((14, 26, 20), view)
            return
        if x0 < 0 or y0 < 0 or x0 + vw > WORLD_W or y0 + vh > WORLD_H:
            screen.fill((14, 26, 20), view)
        sub = src.subsurface((fx0, fy0, fx1 - fx0, fy1 - fy0))
        dx, dy = cam.w2s(fx0 / k, fy0 / k)
        dw = int((fx1 - fx0) / k * z + 1)
        dh = int((fy1 - fy0) / k * z + 1)
        if dw <= 0 or dh <= 0:
            return
        # 镜头在一段时间内常常只在亚像素级移动，缩放结果完全相同；缓存上一帧的整数变换结果，
        # 命中时省掉整幅缩放（像素与重新缩放完全一致）。
        key = (k, fx0, fy0, fx1, fy1, dw, dh)
        buf = self._bg_buf
        if key != self._bg_key:
            pygame.transform.scale(sub, (dw, dh), buf.subsurface((0, 0, dw, dh)))
            self._bg_key = key
        screen.blit(buf, (int(dx), int(dy)), (0, 0, dw, dh))

    def pick(self, sx, sy):
        cam = self.cam
        best = None
        bd = 1e9
        z = cam.zoom
        for u in self.match.world.units:
            if not u.alive:
                continue
            ux, uy = cam.w2s(u.x, u.y, u.z + u.r)
            d = math.hypot(ux - sx, uy - sy)
            if d < max(14 * C.S, u.r * 1.6 * z) and d < bd:
                bd = d
                best = u
        return best


# ================================================================ 背景生成
def make_background(team_cols, seed=0, scale=1.0):
    """生成战场背景。scale = 背景像素/世界单位；随机序列与 scale 无关，任何精度下地图布局完全一致。"""
    rng = random.Random(seed)
    k = float(scale)
    W, H = WORLD_W, WORLD_H
    PW, PH = int(W * k), int(H * k)

    def P(x, y):
        return (x * k, y * k)

    def Rk(x, y, w, h):
        return pygame.Rect(int(x * k), int(y * k), max(1, int(w * k)), max(1, int(h * k)))

    def L(w):
        return max(1, int(round(w * k)))

    bg = pygame.Surface((PW, PH)).convert()
    half = (WALK_Y1 - WALK_Y0) / 2
    for py in range(PH):
        y = py / k
        if y < WALK_Y0:
            c = mix((16, 30, 24), (30, 50, 36), y / WALK_Y0)
        elif y > WALK_Y1:
            c = mix((34, 54, 38), (14, 26, 20), (y - WALK_Y1) / (H - WALK_Y1))
        else:
            f = abs(y - MID_Y) / half
            c = mix((92, 118, 74), (60, 82, 54), f ** 1.6)
        pygame.draw.line(bg, c, (0, py), (PW, py))
    # 草地色斑
    tex = pygame.Surface((PW, PH), pygame.SRCALPHA)
    patches = [(104, 132, 78), (78, 104, 62), (112, 118, 74), (70, 96, 66), (118, 108, 76), (90, 124, 84),
               (126, 140, 86)]
    for _ in range(900):
        x = rng.uniform(0, W)
        y = rng.uniform(WALK_Y0 - 30, WALK_Y1 + 30)
        r = rng.uniform(26, 150)
        col = rng.choice(patches)
        a = rng.randint(18, 42)
        s = soft_circle(col, int(r * k), a, 1.0)
        tex.blit(s, (x * k - s.get_width() // 2, y * k - s.get_height() // 2))
    bg.blit(tex, (0, 0))
    # 领地色调
    for team, col in enumerate(team_cols):
        gw = int(1300 * k)
        g = pygame.Surface((gw, PH), pygame.SRCALPHA)
        step = max(1, int(4 * k))
        for i in range(0, gw, step):
            f = 1 - i / gw
            a = int(58 * f ** 1.7)
            x = i if team == 0 else gw - i - step
            g.fill((*col, a), (x, int((WALK_Y0 - 40) * k), step, int((WALK_Y1 - WALK_Y0 + 80) * k)))
        bg.blit(g, (0 if team == 0 else PW - gw, 0))
    # 土路
    road = pygame.Surface((PW, PH), pygame.SRCALPHA)
    r1 = soft_circle((150, 126, 88), int(52 * k), 34, 1.2)
    r2 = soft_circle((170, 146, 104), int(30 * k), 26, 1.0)
    for lane_y in (MID_Y - 220, MID_Y, MID_Y + 220):
        for i in range(0, W, 12):
            yy = lane_y + math.sin(i / 230 + lane_y) * 22
            if lane_y != MID_Y:
                ex = min(1.0, min(i, W - i) / 650)
                yy = MID_Y + (yy - MID_Y) * ex
            road.blit(r1, (i * k - r1.get_width() // 2, yy * k - r1.get_height() // 2))
            road.blit(r2, (i * k - r2.get_width() // 2, yy * k - r2.get_height() // 2))
    bg.blit(road, (0, 0))
    # 小花与碎石
    spk = pygame.Surface((PW, PH), pygame.SRCALPHA)
    flowers = [(250, 236, 150), (240, 170, 210), (210, 230, 255), (255, 200, 120), (190, 160, 230)]
    for _ in range(3200):
        x = rng.uniform(0, W)
        y = rng.uniform(WALK_Y0 + 4, WALK_Y1 - 4)
        if rng.random() < 0.6:
            c = rng.choice(flowers)
            rad = rng.choice((1, 1, 2))
            pygame.draw.circle(spk, (*c, 190), (int(x * k), int(y * k)), max(1, int(round(rad * k))))
        else:
            pygame.draw.circle(spk, (150, 146, 130, 150), (int(x * k), int(y * k)), max(1, int(round(k))))
    for _ in range(420):
        x = rng.uniform(0, W)
        y = rng.uniform(WALK_Y0 + 6, WALK_Y1 - 6)
        for _i in range(rng.randint(3, 7)):
            gx = x + rng.uniform(-9, 9)
            dx = rng.uniform(-4, 4)
            dy = rng.uniform(5, 12)
            pygame.draw.line(spk, (120, 168, 90, 200), P(gx, y), P(gx + dx, y - dy), L(2))
    bg.blit(spk, (0, 0))
    # 中央竞技符文
    rs = int(560 * k)
    c0 = rs // 2
    rune = pygame.Surface((rs, rs), pygame.SRCALPHA)
    for r, wdt, a in ((268, 4, 90), (250, 2, 70), (190, 2, 60), (120, 4, 80), (60, 2, 60)):
        pygame.draw.circle(rune, (236, 220, 170, a), (c0, c0), int(r * k), L(wdt))
    for i in range(12):
        ang = i * math.pi / 6
        pygame.draw.line(rune, (236, 220, 170, 60), (c0 + math.cos(ang) * 120 * k, c0 + math.sin(ang) * 120 * k),
                         (c0 + math.cos(ang) * 250 * k, c0 + math.sin(ang) * 250 * k), L(2))
        qx = c0 + math.cos(ang + 0.26) * 220 * k
        qy = c0 + math.sin(ang + 0.26) * 220 * k
        pygame.draw.polygon(rune, (236, 220, 170, 80), [(qx, qy - 9 * k), (qx + 6 * k, qy), (qx, qy + 9 * k),
                                                       (qx - 6 * k, qy)])
    rune = pygame.transform.smoothscale(rune, (int(560 * k), int(320 * k)))
    bg.blit(rune, P(W // 2 - 280, MID_Y - 160))
    # 基地石砌广场
    for team, col in enumerate(team_cols):
        cx = 250 if team == 0 else W - 250
        pl = pygame.Surface((int(560 * k), int(380 * k)), pygame.SRCALPHA)
        pygame.draw.ellipse(pl, (128, 124, 116, 200), Rk(0, 0, 560, 380))
        pygame.draw.ellipse(pl, (150, 146, 138, 200), Rk(30, 20, 500, 340))
        for i in range(24):
            ang = i * math.tau / 24
            pygame.draw.line(pl, (98, 94, 90, 150), P(280, 190), P(280 + math.cos(ang) * 270, 190 + math.sin(ang) * 182),
                             L(2))
        for rr in (80, 150, 220):
            pygame.draw.ellipse(pl, (98, 94, 90, 150), Rk(280 - rr, 190 - rr * 0.68, rr * 2, rr * 1.36), L(2))
        pygame.draw.ellipse(pl, (*col, 200), Rk(0, 0, 560, 380), L(5))
        pygame.draw.ellipse(pl, (*lighten(col, 0.3), 120), Rk(12, 9, 536, 362), L(2))
        bg.blit(pl, P(cx - 280, MID_Y - 190))
    # 装饰：岩石、池塘、遗迹
    deco = pygame.Surface((PW, PH), pygame.SRCALPHA)
    for _ in range(150):
        x = rng.uniform(40, W - 40)
        y = rng.uniform(WALK_Y0 + 14, WALK_Y1 - 14)
        if abs(y - MID_Y) < 240 and (x < 560 or x > W - 560):
            continue
        r = rng.uniform(5, 15)
        pts = [(x + math.cos(a) * r * rng.uniform(0.7, 1.1), y + math.sin(a) * r * 0.65)
               for a in [i * math.tau / 7 for i in range(7)]]
        pygame.draw.ellipse(deco, (30, 40, 30, 90), Rk(x - r, y - r * 0.1, r * 2.1, r * 0.9))
        pygame.draw.polygon(deco, (112, 114, 112, 255), [P(*q) for q in pts])
        pygame.draw.polygon(deco, (156, 158, 154, 255), [P(qx, qy - 2) for qx, qy in pts[4:7]] + [P(x, y - r * 0.35)])
    for _ in range(5):
        x = rng.uniform(500, W - 500)
        y = rng.choice((WALK_Y0 + 40, WALK_Y1 - 40)) + rng.uniform(-10, 10)
        rw = rng.uniform(70, 130)
        pygame.draw.ellipse(deco, (60, 84, 70, 255), Rk(x - rw - 6, y - rw * 0.32 - 4, rw * 2 + 12, rw * 0.64 + 8))
        pygame.draw.ellipse(deco, (60, 110, 150, 255), Rk(x - rw, y - rw * 0.32, rw * 2, rw * 0.64))
        pygame.draw.ellipse(deco, (110, 170, 210, 200), Rk(x - rw * 0.6, y - rw * 0.22, rw * 0.9, rw * 0.16))
    for _ in range(8):
        x = rng.uniform(600, W - 600)
        y = rng.uniform(WALK_Y0 + 30, WALK_Y1 - 30)
        if abs(y - MID_Y) < 120:
            continue
        for j in range(rng.randint(2, 4)):
            qx = x + j * 26 + rng.uniform(-4, 4)
            h = rng.uniform(18, 42)
            pygame.draw.ellipse(deco, (40, 50, 40, 110), Rk(qx - 12, y - 3, 26, 8))
            pygame.draw.rect(deco, (176, 170, 156, 255), Rk(qx - 7, y - h, 14, h))
            pygame.draw.rect(deco, (206, 200, 186, 255), Rk(qx - 7, y - h, 5, h))
            pygame.draw.rect(deco, (150, 144, 132, 255), Rk(qx - 9, y - h - 4, 18, 5))
    bg.blit(deco, (0, 0))
    # 边缘阴影与树林
    edge = pygame.Surface((PW, PH), pygame.SRCALPHA)
    n = int(60 * k)
    for i in range(n):
        a = int(110 * (1 - i / n) ** 2)
        edge.fill((10, 20, 14, a), (0, int(WALK_Y0 * k) + i, PW, 1))
        edge.fill((10, 20, 14, a), (0, int(WALK_Y1 * k) - i, PW, 1))
    bg.blit(edge, (0, 0))
    trees = pygame.Surface((PW, PH), pygame.SRCALPHA)
    for band_y, sign in ((WALK_Y0, -1), (WALK_Y1, 1)):
        items = []
        for _ in range(300):
            x = rng.uniform(-30, W + 30)
            dy = rng.uniform(-4, 118)
            items.append((band_y + sign * dy, x))
        items.sort()
        for y, x in items:
            r = rng.uniform(18, 40)
            c = rng.choice([(36, 70, 46), (44, 84, 52), (30, 60, 40), (52, 92, 58), (40, 76, 60)])
            pygame.draw.ellipse(trees, (8, 16, 10, 120), Rk(x - r, y + r * 0.4, r * 2.2, r * 0.8))
            pygame.draw.circle(trees, (*darken(c, 0.25), 255), P(x, y), r * k)
            pygame.draw.circle(trees, (*c, 255), P(x - r * 0.12, y - r * 0.15), r * 0.82 * k)
            pygame.draw.circle(trees, (*lighten(c, 0.22), 255), P(x - r * 0.35, y - r * 0.4), r * 0.42 * k)
    bg.blit(trees, (0, 0))
    return bg
