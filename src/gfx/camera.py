"""镜头：手动/跟随/全景/自动导播。自动导播根据战斗热度与重大事件选择镜头。"""
import math

from sim.defs import WORLD_W, WORLD_H, WALK_Y0, WALK_Y1, MID_Y
from . import common as C


class Camera:
    """镜头工作在像素坐标：zoom = 像素/世界单位（已包含分辨率缩放 S）。"""
    BASE_MAX_ZOOM = 2.4

    @property
    def MAX_ZOOM(self):
        return self.BASE_MAX_ZOOM * C.S

    def __init__(self, view):
        self.view = view
        self.x = WORLD_W / 2
        self.y = MID_Y
        self.zoom = self.fit_zoom()
        self.tx = self.x
        self.ty = self.y
        self.tz = self.zoom
        self.mode = "auto"          # auto / manual / follow / overview
        self.follow = None
        self.shake_amt = 0.0
        self.shake_x = 0.0
        self.shake_y = 0.0
        self.t = 0.0
        self.director = Director(self)
        self.manual_idle = 0.0
        self.prepare()

    # ------------------------------------------------------------ 坐标变换
    def fit_zoom(self):
        return min(self.view.w / WORLD_W, self.view.h / WORLD_H)

    def prepare(self):
        z = self.zoom
        ax = self.view.centerx - self.x * z + self.shake_x
        ay = self.view.centery - self.y * z + self.shake_y

        def w2s(x, y, h=0.0):
            return (ax + x * z, ay + (y - h) * z)
        self.w2s = w2s
        self._ax = ax
        self._ay = ay

    def s2w(self, sx, sy):
        return ((sx - self._ax) / self.zoom, (sy - self._ay) / self.zoom)

    def visible_world_rect(self, margin=0):
        z = self.zoom
        x0 = (self.view.left - self._ax) / z - margin
        y0 = (self.view.top - self._ay) / z - margin
        return x0, y0, self.view.w / z + margin * 2, self.view.h / z + margin * 2

    # ------------------------------------------------------------ 控制
    def set_mode(self, mode, follow=None):
        self.mode = mode
        self.follow = follow
        self.manual_idle = 0.0
        if mode == "overview":
            self.tx = WORLD_W / 2
            self.ty = (WALK_Y0 + WALK_Y1) / 2
            self.tz = self.fit_zoom()

    def pan(self, dx, dy):
        if self.mode in ("auto", "overview", "follow"):
            self.mode = "manual"
        self.tx -= dx / self.zoom
        self.ty -= dy / self.zoom
        self.x = self.tx
        self.y = self.ty
        self.manual_idle = 0.0
        self._clamp_target(True)

    def zoom_at(self, factor, sx, sy):
        if self.mode in ("auto", "overview"):
            self.mode = "manual"
            self.tx, self.ty, self.tz = self.x, self.y, self.zoom
        wx, wy = self.s2w(sx, sy)
        nz = max(self.fit_zoom(), min(self.MAX_ZOOM, self.tz * factor))
        self.tz = nz
        # 保持鼠标下的世界点不动
        self.tx = wx - (sx - self.view.centerx) / nz
        self.ty = wy - (sy - self.view.centery) / nz
        self.manual_idle = 0.0
        self._clamp_target(False)

    def jump(self, wx, wy):
        if self.mode != "follow":
            self.mode = "manual"
        self.tx = wx
        self.ty = wy
        self.manual_idle = 0.0
        self._clamp_target(False)

    def add_shake(self, amt):
        self.shake_amt = min(18.0, self.shake_amt + amt)

    def rescale(self, view, ratio):
        """渲染分辨率改变：视口换成新的像素矩形，像素缩放按比例换算，取景的世界范围保持不变。"""
        self.view = view
        self.zoom *= ratio
        self.tz *= ratio
        self.shake_amt *= ratio
        s = self.director.shot
        if s is not None:
            s.zoom *= ratio
        self.prepare()

    def _clamp_target(self, snap):
        z = self.tz
        hw = self.view.w / z / 2
        hh = self.view.h / z / 2
        x0, x1 = 0, WORLD_W
        y0, y1 = 0, WORLD_H
        if hw * 2 >= x1 - x0:
            self.tx = WORLD_W / 2
        else:
            self.tx = max(x0 + hw, min(x1 - hw, self.tx))
        if hh * 2 >= y1 - y0:
            self.ty = (y0 + y1) / 2
        else:
            self.ty = max(y0 + hh, min(y1 - hh, self.ty))
        if snap:
            self.x = self.tx
            self.y = self.ty

    # ------------------------------------------------------------ 更新
    def update(self, dt, world, match):
        self.t += dt
        if self.mode == "auto":
            self.director.update(dt, world, match)
            sx, sy, sz = self.director.target()
            self.tx, self.ty, self.tz = sx, sy, sz
            kp, kz = 1.9, 1.5
        elif self.mode == "follow":
            u = self.follow
            if u is None or not u.alive:
                self.mode = "auto"
                self.follow = None
            else:
                self.tx = u.x
                self.ty = u.y - u.z * 0.5
                self.tz = max(self.tz, 1.3 * C.S)
            kp, kz = 4.0, 3.0
        elif self.mode == "overview":
            self.tx = WORLD_W / 2
            self.ty = (WALK_Y0 + WALK_Y1) / 2 - 20
            self.tz = self.fit_zoom()
            kp, kz = 3.0, 3.0
        else:
            self.manual_idle += dt
            kp, kz = 12.0, 9.0
        self._clamp_target(False)
        a = 1 - math.exp(-kp * dt)
        b = 1 - math.exp(-kz * dt)
        self.zoom += (self.tz - self.zoom) * b
        self.x += (self.tx - self.x) * a
        self.y += (self.ty - self.y) * a
        # 镜头不超出世界
        z = self.zoom
        hw = self.view.w / z / 2
        hh = self.view.h / z / 2
        if hw * 2 < WORLD_W:
            self.x = max(hw, min(WORLD_W - hw, self.x))
        else:
            self.x = WORLD_W / 2
        y0, y1 = 0, WORLD_H
        if hh * 2 < y1 - y0:
            self.y = max(y0 + hh, min(y1 - hh, self.y))
        else:
            self.y = (y0 + y1) / 2
        if self.shake_amt > 0.05:
            self.shake_amt *= math.exp(-6.0 * dt)
            s = self.shake_amt
            self.shake_x = math.sin(self.t * 71.0) * s + math.sin(self.t * 23.0) * s * 0.5
            self.shake_y = math.cos(self.t * 63.0) * s * 0.7 + math.sin(self.t * 31.0) * s * 0.4
        else:
            self.shake_x = self.shake_y = 0.0
        self.prepare()


class Shot:
    __slots__ = ("x", "y", "zoom", "until", "prio", "kind", "ref", "start")

    def __init__(self, x, y, zoom, until, prio, kind, ref=None, start=0.0):
        self.x = x
        self.y = y
        self.zoom = zoom
        self.until = until
        self.prio = prio
        self.kind = kind
        self.ref = ref
        self.start = start


class Director:
    """自动导播。"""

    def __init__(self, cam):
        self.cam = cam
        self.t = 0.0
        self.shot = None
        self.eval_t = 0.0
        self.slow_t = 0.0
        self.slow_scale = 1.0
        self.last_combat = None
        self.heat = {}

    def notify(self, kind, x, y, prio, dur, zoom, ref=None, slow=0.0):
        """外部事件请求镜头（zoom 为设计缩放，内部换算为像素缩放）。"""
        cur = self.shot
        if cur is not None and cur.prio > prio and self.t < cur.until:
            return
        self.shot = Shot(x, y, zoom * C.S, self.t + dur, prio, kind, ref, self.t)
        if slow > 0:
            self.slow_t = max(self.slow_t, slow)

    def timescale(self):
        if self.slow_t > 0:
            return 0.3
        return 1.0

    def update(self, dt, world, match):
        self.t += dt
        if self.slow_t > 0:
            self.slow_t -= dt
        s = self.shot
        if s is not None and s.ref is not None:
            r = s.ref
            if getattr(r, "alive", True) or r.is_struct:
                s.x = r.x
                s.y = r.y - getattr(r, "z", 0) * 0.5
        expired = s is None or self.t >= s.until
        self.eval_t -= dt
        if self.eval_t <= 0 or expired:
            self.eval_t = 0.5
            cand = self._combat_shot(world, match)
            if expired or (s.kind == "combat" and self.t - s.start > 3.5):
                if cand is not None:
                    if s is not None and s.kind == "combat" and not expired:
                        # 平滑跟随同一热点
                        s.x, s.y, s.zoom = cand.x, cand.y, cand.zoom
                        if self.t - s.start > 9.0:
                            s.start = self.t
                    else:
                        self.shot = cand
                else:
                    self.shot = self._overview_shot(world)
            elif s.kind == "combat" and cand is not None:
                d = math.hypot(cand.x - s.x, cand.y - s.y)
                if d < 500:
                    s.x += (cand.x - s.x) * 0.5
                    s.y += (cand.y - s.y) * 0.5
                    s.zoom = cand.zoom

    def target(self):
        s = self.shot
        if s is None:
            c = self.cam
            return WORLD_W / 2, MID_Y, c.fit_zoom()
        return s.x, s.y, s.zoom

    def _overview_shot(self, world):
        xs = [u.x for u in world.units if u.alive]
        if xs:
            cx = (min(xs) + max(xs)) / 2
            span = max(xs) - min(xs) + 700
        else:
            cx = WORLD_W / 2
            span = WORLD_W
        z = max(self.cam.fit_zoom(), min(1.0 * C.S, self.cam.view.w / span))
        return Shot(cx, MID_Y, z, self.t + 3.0, 1, "overview", None, self.t)

    def _combat_shot(self, world, match):
        cell = 260.0
        heat = {}
        now = world.time
        for u in world.units:
            if not u.alive:
                continue
            w = 0.0
            if u.engaged:
                w += 1.0 + u.tier * 0.6
            if now - u.last_hit_t < 1.5:
                w += 0.8 + u.tier * 0.4
            if u.channel is not None:
                w += 4.0
            if w <= 0:
                continue
            k = (int(u.x // cell), int(u.y // cell))
            heat[k] = heat.get(k, 0.0) + w
        for st in world.structs:
            if st.alive and now - st.last_hit_t < 1.5 and st.kind in ("guard", "core"):
                k = (int(st.x // cell), int(st.y // cell))
                heat[k] = heat.get(k, 0.0) + (6.0 if st.kind == "core" else 3.5)
        if not heat:
            return None
        # 3x3 邻域求和
        best = None
        bv = 0.0
        for (cx, cy), v in heat.items():
            tot = 0.0
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    tot += heat.get((cx + dx, cy + dy), 0.0)
            if self.last_combat is not None:
                lx, ly = self.last_combat
                if abs(lx - cx) <= 1 and abs(ly - cy) <= 1:
                    tot *= 1.25      # 镜头粘性，减少来回切换
            if tot > bv:
                bv = tot
                best = (cx, cy)
        if best is None or bv < 2.5:
            return None
        self.last_combat = best
        cx = (best[0] + 0.5) * cell
        cy = (best[1] + 0.5) * cell
        xs = []
        ys = []
        R = 430
        sx = sy = sw = 0.0
        for u in world.units:
            if u.alive and abs(u.x - cx) < R and abs(u.y - cy) < R:
                w = 1.0 + u.tier * 0.5 + (1.5 if u.engaged else 0.0)
                sx += u.x * w
                sy += (u.y - u.z * 0.6) * w
                sw += w
                xs.append(u.x)
                ys.append(u.y)
        if sw <= 0:
            return None
        fx = sx / sw
        fy = sy / sw
        w = max(xs) - min(xs) + 260
        h = max(ys) - min(ys) + 230
        z = min(self.cam.view.w / w, self.cam.view.h / h)
        z = max(0.92 * C.S, min(1.7 * C.S, z))
        return Shot(fx, fy, z, self.t + 6.0, 10, "combat", None, self.t)
