"""粒子与特效：加色发光粒子、烟雾、碎片、冲击环、光束、闪电、光柱、伤害数字、地面印记。"""
import math
import random

import pygame

from .common import glow, soft_circle, mul, lighten, text, mix

_rand = random.random
_uni = random.uniform


class Part:
    __slots__ = ("x", "y", "z", "vx", "vy", "vz", "t", "life", "r0", "r1", "c", "g", "drag", "k")

    def __init__(self, x, y, z, vx, vy, vz, life, r0, r1, c, g=0.0, drag=0.0, k=0):
        self.x = x
        self.y = y
        self.z = z
        self.vx = vx
        self.vy = vy
        self.vz = vz
        self.t = 0.0
        self.life = life
        self.r0 = r0
        self.r1 = r1
        self.c = c
        self.g = g
        self.drag = drag
        self.k = k


_pillar_master = None


def _pillar_sprite():
    global _pillar_master
    if _pillar_master is None:
        w, h = 48, 256
        s = pygame.Surface((w, h))
        s.fill((0, 0, 0))
        for x in range(w):
            fx = 1 - abs(x - w / 2) / (w / 2)
            fx = fx ** 1.6
            for y in range(0, h, 2):
                fy = min(1.0, (h - y) / (h * 0.15)) * min(1.0, y / (h * 0.55))
                v = int(255 * fx * fy)
                s.fill((v, v, v), (x, y, 1, 2))
        _pillar_master = s
    return _pillar_master


_pillar_cache = {}
_decal_cache = {}       # 压扁后的地面印记贴图（避免每帧缩放）


def pillar_sprite(color, w, h):
    w = max(4, int(w) // 2 * 2)
    h = max(8, int(h) // 8 * 8)
    k = (color, w, h)
    s = _pillar_cache.get(k)
    if s is None:
        s = pygame.transform.smoothscale(_pillar_sprite(), (w, h))
        s.fill(color, special_flags=pygame.BLEND_RGB_MULT)
        if len(_pillar_cache) > 300:
            _pillar_cache.clear()
        _pillar_cache[k] = s
    return s


class FX:
    MAX_PARTS = 2600

    def __init__(self):
        self.parts = []      # 加色发光
        self.smoke = []      # 烟雾（alpha）
        self.sparks = []     # 火花线（加色）
        self.debris = []     # 碎片（实色，带重力）
        self.rings = []      # [x,y,z,r0,r1,t,life,color,width,ground]
        self.beams = []      # [x1,y1,z1,x2,y2,z2,color,width,t,life]
        self.bolts = []      # [pts,color,t,life,width]
        self.pillars = []    # [x,y,color,w,h,t,life]
        self.texts = []      # [x,y,z,str,color,size,t,life,vz]
        self.decals = []     # [x,y,r,color,alpha,t,life,kind]
        self.flashes = []    # [color,alpha,t,life]
        self.quality = 1.0
        self.time = 0.0

    def clear(self):
        for l in (self.parts, self.smoke, self.sparks, self.debris, self.rings, self.beams, self.bolts,
                  self.pillars, self.texts, self.decals, self.flashes):
            l.clear()

    # ------------------------------------------------------------ 基础生成
    def glow_part(self, x, y, z, vx, vy, vz, life, r0, r1, c, g=0.0, drag=0.0):
        if len(self.parts) < self.MAX_PARTS:
            self.parts.append(Part(x, y, z, vx, vy, vz, life, r0, r1, c, g, drag))

    def burst(self, x, y, z, n, color, speed=120, life=0.5, size=6, size_end=0.0, g=0.0, up=0.0, drag=2.0):
        n = int(n * self.quality + 0.5)
        if len(self.parts) + n > self.MAX_PARTS:
            n = max(0, self.MAX_PARTS - len(self.parts))
        P = self.parts
        for _ in range(n):
            a = _rand() * 6.2832
            s = speed * (0.3 + _rand() * 0.7)
            P.append(Part(x, y, z, math.cos(a) * s, math.sin(a) * s * 0.6, up * (0.5 + _rand()) + _uni(-0.3, 0.3) * s,
                          life * (0.6 + _rand() * 0.6), size * (0.6 + _rand() * 0.6), size_end, color, g, drag))

    def spark_burst(self, x, y, z, n, color, speed=260, life=0.35):
        n = int(n * self.quality + 0.5)
        for _ in range(n):
            a = _rand() * 6.2832
            s = speed * (0.4 + _rand() * 0.8)
            self.sparks.append(Part(x, y, z, math.cos(a) * s, math.sin(a) * s * 0.6, _uni(40, 220), life * (0.6 + _rand() * 0.6),
                                    1, 1, color, 520.0, 1.5))

    def smoke_puff(self, x, y, z, n, color=(60, 56, 60), size=14, life=1.4, speed=30, rise=24, alpha=150):
        n = int(n * self.quality + 0.5)
        for _ in range(n):
            a = _rand() * 6.2832
            s = speed * _rand()
            p = Part(x + _uni(-6, 6), y + _uni(-4, 4), z, math.cos(a) * s, math.sin(a) * s * 0.5, rise * (0.5 + _rand()),
                     life * (0.7 + _rand() * 0.6), size * (0.6 + _rand() * 0.5), size * (1.8 + _rand()), color, 0.0, 1.2)
            p.k = alpha
            self.smoke.append(p)
        if len(self.smoke) > 500:
            del self.smoke[:len(self.smoke) - 500]

    def debris_burst(self, x, y, n, color, speed=160, size=3.5):
        n = int(n * self.quality + 0.5)
        for _ in range(n):
            a = _rand() * 6.2832
            s = speed * (0.3 + _rand() * 0.7)
            self.debris.append(Part(x, y, 5, math.cos(a) * s, math.sin(a) * s * 0.6, _uni(120, 320), _uni(0.9, 1.6),
                                    size * (0.6 + _rand() * 0.8), 0, color, 700.0, 0.6))
        if len(self.debris) > 400:
            del self.debris[:len(self.debris) - 400]

    def ring(self, x, y, z, r0, r1, color, life=0.5, width=3, ground=True):
        self.rings.append([x, y, z, r0, r1, 0.0, life, color, width, ground])

    def beam(self, x1, y1, z1, x2, y2, z2, color, width=4, life=0.15):
        self.beams.append([x1, y1, z1, x2, y2, z2, color, width, 0.0, life])

    def bolt(self, pts, color, life=0.22, width=2):
        self.bolts.append([pts, color, 0.0, life, width, None])

    def pillar(self, x, y, color, w=40, h=260, life=0.9):
        self.pillars.append([x, y, color, w, h, 0.0, life])

    def number(self, x, y, z, s, color, size=16, life=0.9):
        if len(self.texts) > 90:
            return
        self.texts.append([x + _uni(-6, 6), y, z, s, color, size, 0.0, life, 60.0])

    def label(self, x, y, z, s, color, size=18, life=1.4):
        self.texts.append([x, y, z, s, color, size, 0.0, life, 34.0])

    def decal(self, x, y, r, color, alpha=120, life=8.0, kind=0):
        self.decals.append([x, y, r, color, alpha, 0.0, life, kind])
        if len(self.decals) > 160:
            del self.decals[0]

    def flash(self, color=(255, 255, 255), alpha=120, life=0.35):
        self.flashes.append([color, alpha, 0.0, life])

    # ------------------------------------------------------------ 组合特效
    def explosion(self, x, y, size=40, color=(255, 150, 60), smoke=True, debris=True, ring=True, z=0):
        q = self.quality
        self.glow_part(x, y, z + 6, 0, 0, 0, 0.32, size * 1.6, size * 2.2, lighten(color, 0.3))
        self.glow_part(x, y, z + 6, 0, 0, 0, 0.18, size * 0.9, size * 0.6, (255, 255, 230))
        self.burst(x, y, z + 6, 10 + size * 0.5, color, speed=size * 5, life=0.6, size=size * 0.35, up=size * 2)
        self.spark_burst(x, y, z + 5, 6 + size * 0.25, lighten(color, 0.5), speed=size * 7)
        if ring:
            self.ring(x, y, z, size * 0.3, size * 2.1, lighten(color, 0.2), life=0.45, width=3)
        if smoke:
            self.smoke_puff(x, y, z + 8, 3 + size * 0.12 * q, size=size * 0.45, life=1.6)
        if debris and size >= 30:
            self.debris_burst(x, y, 4 + size * 0.12, (60, 52, 46), speed=size * 4)
        self.decal(x, y, size * 0.9, (18, 14, 12), 110, 9.0, 1)

    def magic_hit(self, x, y, z, color, size=14):
        self.glow_part(x, y, z, 0, 0, 0, 0.22, size * 1.6, size * 0.4, color)
        self.burst(x, y, z, 6, color, speed=90, life=0.4, size=size * 0.4)

    def summon(self, x, y, color, big=False):
        r = 46 if big else 26
        self.ring(x, y, 0, r * 0.3, r * 1.4, color, life=0.6, width=3)
        self.pillar(x, y, color, w=r * 1.1, h=r * (6 if big else 4), life=0.7 if not big else 1.2)
        self.burst(x, y, 10, 14 if big else 7, color, speed=70, life=0.8, size=5, up=90, drag=1.0)

    def heal_fx(self, x, y, z, color=(120, 255, 150)):
        for _ in range(3):
            self.glow_part(x + _uni(-10, 10), y + _uni(-4, 4), z + _uni(0, 20), 0, 0, _uni(30, 60), 0.8,
                           5, 1, color)

    # ------------------------------------------------------------ 更新
    def update(self, dt):
        self.time += dt
        if self.parts:
            keep = []
            ap = keep.append
            for p in self.parts:
                p.t += dt
                if p.t < p.life:
                    if p.drag:
                        k = 1.0 - p.drag * dt
                        if k < 0:
                            k = 0
                        p.vx *= k
                        p.vy *= k
                        p.vz *= k
                    p.vz -= p.g * dt
                    p.x += p.vx * dt
                    p.y += p.vy * dt
                    p.z += p.vz * dt
                    if p.z < 0:
                        p.z = 0
                    ap(p)
            self.parts = keep
        if self.sparks:
            keep = []
            for p in self.sparks:
                p.t += dt
                if p.t < p.life:
                    k = 1.0 - p.drag * dt
                    p.vx *= k
                    p.vy *= k
                    p.vz -= p.g * dt
                    p.x += p.vx * dt
                    p.y += p.vy * dt
                    p.z += p.vz * dt
                    if p.z < 0:
                        p.z = 0
                        p.vz = -p.vz * 0.4
                    keep.append(p)
            self.sparks = keep
        if self.smoke:
            keep = []
            for p in self.smoke:
                p.t += dt
                if p.t < p.life:
                    k = 1.0 - p.drag * dt
                    p.vx *= k
                    p.vy *= k
                    p.x += p.vx * dt
                    p.y += p.vy * dt
                    p.z += p.vz * dt
                    keep.append(p)
            self.smoke = keep
        if self.debris:
            keep = []
            for p in self.debris:
                p.t += dt
                if p.t < p.life + 1.5:
                    if p.z > 0 or p.vz > 0:
                        p.vz -= p.g * dt
                        p.x += p.vx * dt
                        p.y += p.vy * dt
                        p.z += p.vz * dt
                        if p.z <= 0:
                            p.z = 0
                            if p.vz < -60:
                                p.vz = -p.vz * 0.35
                                p.vx *= 0.5
                                p.vy *= 0.5
                            else:
                                p.vz = 0
                    keep.append(p)
            self.debris = keep
        for lst in (self.rings, self.pillars):
            for r in lst:
                r[5] += dt
        self.rings = [r for r in self.rings if r[5] < r[6]]
        self.pillars = [r for r in self.pillars if r[5] < r[6]]
        for b in self.beams:
            b[8] += dt
        self.beams = [b for b in self.beams if b[8] < b[9]]
        for b in self.bolts:
            b[2] += dt
        self.bolts = [b for b in self.bolts if b[2] < b[3]]
        for t in self.texts:
            t[6] += dt
            t[2] += t[8] * dt
            t[8] *= 1.0 - 2.2 * dt
        self.texts = [t for t in self.texts if t[6] < t[7]]
        for d in self.decals:
            d[5] += dt
        self.decals = [d for d in self.decals if d[5] < d[6]]
        for f in self.flashes:
            f[2] += dt
        self.flashes = [f for f in self.flashes if f[2] < f[3]]

    # ------------------------------------------------------------ 绘制
    def draw_decals(self, screen, cam):
        z = cam.zoom
        w2s = cam.w2s
        cache = _decal_cache
        for d in self.decals:
            x, y, r, color, alpha, t, life, kind = d
            f = t / life
            a = alpha * (1 - f) ** 0.7 if f > 0.3 else alpha
            sx, sy = w2s(x, y)
            rr = r * z
            if rr < 2:
                continue
            # 大块地面印记透明度按 32 一档量化（淡出时少生成大贴图）
            s = soft_circle(color, max(2, int(rr)), int(a) // (32 if rr > 160 else 8) * (32 if rr > 160 else 8), 1.0)
            k = id(s)
            sq = cache.get(k)
            if sq is None or sq[0] is not s:
                w = s.get_width()
                sq = (s, pygame.transform.scale(s, (w, max(2, int(w * 0.55)))))
                if len(cache) > 600:
                    cache.clear()
                cache[k] = sq
            img = sq[1]
            screen.blit(img, (sx - img.get_width() // 2, sy - img.get_height() // 2))

    def draw_smoke(self, screen, cam):
        if not self.smoke:
            return
        z = cam.zoom
        w2s = cam.w2s
        seq = []
        for p in self.smoke:
            f = p.t / p.life
            r = (p.r0 + (p.r1 - p.r0) * f) * z
            if r < 1.5:
                continue
            a = int(p.k * (1 - f) * min(1.0, p.t * 6))
            if r > 64:
                # 大烟团：半径按约 10% 一档、透明度按 32 一档量化，大幅减少缓存未命中（烟雾很柔和，看不出差别）
                a = a // 32 * 32
                r = math.exp(round(math.log(r) * 10) / 10)
            else:
                a = a // 16 * 16
            if a <= 0:
                continue
            sx, sy = w2s(p.x, p.y, p.z)
            s = soft_circle(p.c, int(r) // 2 * 2 + 2, a, 1.3)
            seq.append((s, (sx - s.get_width() // 2, sy - s.get_height() // 2)))
        screen.blits(seq, doreturn=False)

    def draw_debris(self, screen, cam):
        z = cam.zoom
        w2s = cam.w2s
        for p in self.debris:
            sx, sy = w2s(p.x, p.y, p.z)
            r = max(1, int(p.r0 * z))
            if p.t > p.life:
                f = (p.t - p.life) / 1.5
                c = mix(p.c, (30, 30, 34), f)
            else:
                c = p.c
            pygame.draw.rect(screen, c, (sx - r, sy - r, r * 2, r * 2))

    def draw_add(self, layer, cam, ox, oy):
        """绘制到加色图层（图层坐标 = 屏幕坐标 - (ox, oy)）。返回本帧加色内容的包围盒。

        包围盒只用于把整屏加色合成/泛光限制到真正有内容的区域（区域外为纯黑，
        加 0 不改变任何像素），因此始终取保守值：只多不少。"""
        z = cam.zoom
        w2s = cam.w2s
        seq = []
        add = pygame.BLEND_ADD
        lw, lh = layer.get_size()
        bx0 = by0 = 1e18
        bx1 = by1 = -1e18
        for p in self.parts:
            f = p.t / p.life
            r = (p.r0 + (p.r1 - p.r0) * f) * z
            if r < 1.0:
                continue
            inten = (1 - f) ** 1.3
            q = int(inten * 12 + 0.999)
            if q <= 0:
                continue
            sx, sy = w2s(p.x, p.y, p.z)
            sx -= ox
            sy -= oy
            ri = int(r) + 1
            if sx < -ri or sy < -ri or sx > lw + ri or sy > lh + ri:
                continue
            g = glow(mul(p.c, q / 12), ri)
            seq.append((g, (sx - ri, sy - ri), None, add))
            if sx - ri < bx0:
                bx0 = sx - ri
            if sy - ri < by0:
                by0 = sy - ri
            if sx + ri > bx1:
                bx1 = sx + ri
            if sy + ri > by1:
                by1 = sy + ri
        if seq:
            layer.blits(seq, doreturn=False)
        spw = max(1, min(5, int(round(z * 1.4))))
        for p in self.sparks:
            f = p.t / p.life
            c = mul(p.c, (1 - f) ** 0.8)
            sx, sy = w2s(p.x, p.y, p.z)
            ex, ey = w2s(p.x - p.vx * 0.03, p.y - p.vy * 0.03, p.z - p.vz * 0.03)
            ax, ay, ex, ey = sx - ox, sy - oy, ex - ox, ey - oy
            pygame.draw.line(layer, c, (ax, ay), (ex, ey), spw)
            h = spw * 0.5 + 1
            if min(ax, ex) - h < bx0:
                bx0 = min(ax, ex) - h
            if min(ay, ey) - h < by0:
                by0 = min(ay, ey) - h
            if max(ax, ex) + h > bx1:
                bx1 = max(ax, ex) + h
            if max(ay, ey) + h > by1:
                by1 = max(ay, ey) + h
        for r in self.rings:
            x, y, zz, r0, r1, t, life, color, width, ground = r
            f = t / life
            rad = (r0 + (r1 - r0) * (1 - (1 - f) ** 2.2)) * z
            c = mul(color, (1 - f) ** 1.2)
            sx, sy = w2s(x, y, zz)
            if rad < 2:
                continue
            w = max(1, int(width * z * (1 - f * 0.6)))
            if ground:
                rect = pygame.Rect(0, 0, rad * 2, rad * 1.1)
            else:
                rect = pygame.Rect(0, 0, rad * 2, rad * 2)
            rect.center = (sx - ox, sy - oy)
            if rect.width > 3 and rect.height > 3:
                pygame.draw.ellipse(layer, c, rect, min(w, rect.height // 2))
                if rect.left < bx0:
                    bx0 = rect.left
                if rect.top < by0:
                    by0 = rect.top
                if rect.right > bx1:
                    bx1 = rect.right
                if rect.bottom > by1:
                    by1 = rect.bottom
        for b in self.beams:
            x1, y1, z1, x2, y2, z2, color, width, t, life = b
            f = t / life
            k = (1 - f) ** 0.7
            a = w2s(x1, y1, z1)
            e = w2s(x2, y2, z2)
            a = (a[0] - ox, a[1] - oy)
            e = (e[0] - ox, e[1] - oy)
            w = max(1, int(width * z * k))
            pygame.draw.line(layer, mul(color, 0.45 * k), a, e, w * 3)
            pygame.draw.line(layer, mul(color, k), a, e, w)
            pygame.draw.line(layer, mul((255, 255, 255), k), a, e, max(1, w // 2))
            h = w * 1.5 + 1
            if min(a[0], e[0]) - h < bx0:
                bx0 = min(a[0], e[0]) - h
            if min(a[1], e[1]) - h < by0:
                by0 = min(a[1], e[1]) - h
            if max(a[0], e[0]) + h > bx1:
                bx1 = max(a[0], e[0]) + h
            if max(a[1], e[1]) + h > by1:
                by1 = max(a[1], e[1]) + h
        for b in self.bolts:
            pts, color, t, life, width, cache = b
            f = t / life
            k = (1 - f) ** 0.6
            # 每帧随机抖动形成闪烁
            spts = []
            for i, (x, y, zz) in enumerate(pts):
                sx, sy = w2s(x, y, zz)
                spts.append((sx - ox, sy - oy))
            full = []
            for i in range(len(spts) - 1):
                (ax, ay), (bx, by) = spts[i], spts[i + 1]
                full.append((ax, ay))
                segs = 5
                for s in range(1, segs):
                    tt = s / segs
                    jx = _uni(-1, 1) * 9 * z
                    jy = _uni(-1, 1) * 9 * z
                    full.append((ax + (bx - ax) * tt + jx, ay + (by - ay) * tt + jy))
            full.append(spts[-1])
            if len(full) >= 2:
                pygame.draw.lines(layer, mul(color, 0.5 * k), False, full, max(1, int(width * 3 * z)))
                pygame.draw.lines(layer, mul(lighten(color, 0.6), k), False, full, max(1, int(width * z)))
                h = max(1, int(width * 3 * z)) * 0.5 + 9 * z + 2
                xs = [q[0] for q in full]
                ys = [q[1] for q in full]
                if min(xs) - h < bx0:
                    bx0 = min(xs) - h
                if min(ys) - h < by0:
                    by0 = min(ys) - h
                if max(xs) + h > bx1:
                    bx1 = max(xs) + h
                if max(ys) + h > by1:
                    by1 = max(ys) + h
        for p in self.pillars:
            x, y, color, w, h, t, life = p
            f = t / life
            k = math.sin(min(1.0, f * 4) * math.pi / 2) * (1 - f) ** 0.8
            if k <= 0.02:
                continue
            sw = w * z * (1.0 - 0.5 * f)
            sh = h * z
            spr = pillar_sprite(mul(color, k), sw, sh)
            sx, sy = w2s(x, y)
            px = sx - spr.get_width() // 2 - ox
            py = sy - spr.get_height() + 6 * z - oy
            layer.blit(spr, (px, py), special_flags=pygame.BLEND_ADD)
            if px < bx0:
                bx0 = px
            if py < by0:
                by0 = py
            if px + spr.get_width() > bx1:
                bx1 = px + spr.get_width()
            if py + spr.get_height() > by1:
                by1 = py + spr.get_height()
        if bx1 < bx0:
            return None
        return (bx0, by0, bx1, by1)

    def draw_texts(self, screen, cam):
        w2s = cam.w2s
        for t in self.texts:
            x, y, zz, s, color, size, tt, life, vz = t
            f = tt / life
            sx, sy = w2s(x, y, zz)
            sc = 1.0 + max(0.0, 0.35 - tt * 2.5)
            surf = text(s, int(size * sc), color, True, outline=2, ocolor=(10, 8, 12))
            if f > 0.6:
                surf.set_alpha(int(255 * (1 - (f - 0.6) / 0.4)))
            else:
                surf.set_alpha(255)
            screen.blit(surf, (sx - surf.get_width() // 2, sy - surf.get_height()))

    def draw_flash(self, screen, rect, scratch=None):
        """全屏闪光：所有闪光都是加色，先求和成一种颜色，再用一次加色贴图完成。
        （pygame 带混合模式的 fill 没有 SIMD 优化，比“纯色 fill + 混合 blit”慢约 8 倍）"""
        r = g = b = 0.0
        for c, alpha, t, life in self.flashes:
            f = t / life
            a = alpha * (1 - f) ** 1.5
            if a > 2:
                k = a / 255.0 * 0.85
                r += c[0] * k
                g += c[1] * k
                b += c[2] * k
        if r + g + b < 3:
            return
        col = (min(255, int(r)), min(255, int(g)), min(255, int(b)))
        if scratch is None:
            screen.fill(col, rect, special_flags=pygame.BLEND_RGB_ADD)
        else:
            scratch.fill(col)
            screen.blit(scratch, rect.topleft, special_flags=pygame.BLEND_RGB_ADD)
