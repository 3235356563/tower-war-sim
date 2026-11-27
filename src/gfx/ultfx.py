"""危机大招的渲染演出。

* event(ev)：处理 ("ultimate"/"ult_fx"/"landing"/……) 事件，生成一次性特效、音效、横幅与导播镜头；
* update(dt)：推进持续性效果（裂谷、瘟疫波、导弹、空降舱、雪花……）；
* draw_ground / draw_add / draw_tint / draw_screen：在渲染流程的不同阶段绘制
  （地面裂谷与法阵、加色光效、夜幕/暴风雪调色、屏幕空间的神谕之眼/月亮/倒计时/雪花）。
画面状态部分直接读取 world.ults 中的 UltRun（倒计时、夜幕进度等）。
"""
import math
import random

import pygame

from sim import defs
from sim.defs import MID_Y
from . import common as C
from .common import glow, soft_circle, mul, lighten, mix, text

_rand = random.random
_uni = random.uniform
ADD = pygame.BLEND_ADD

# 发动时的音效
INTRO_SFX = {
    "light_oracle": ("ult_holy",), "light_legion": ("ult_holy",), "light_revive": ("ult_holy", "heal"),
    "undead_army": ("ult_dark", "raise"), "undead_blight": ("ult_dark", "plague"), "undead_frost": ("blizzard",),
    "orc_ancestor": ("drums",), "orc_bloodrage": ("drums", "roar"), "orc_rift": ("drums",),
    "mech_nuke": ("siren",), "mech_frigate": ("engine",), "mech_bastion": ("ult_mech",),
    "elf_tree": ("tree",), "elf_starfall": ("night",), "elf_volley": ("ult_nature",),
    "tower_barrage": ("cannon", "explosion"),
}
# 导播镜头（设计缩放）：全场类用远景，召唤类用近景
SHOT_ZOOM = {
    "light_oracle": 0.62, "undead_blight": 0.6, "undead_frost": 0.62, "elf_starfall": 0.62, "elf_volley": 0.66,
    "orc_rift": 0.66, "mech_nuke": 0.82, "mech_bastion": 0.8, "light_revive": 0.85, "orc_bloodrage": 0.85,
    "tower_barrage": 0.56,
}


def ult_name(key):
    u = defs.ULTS.get(key)
    return u["name"] if u else "危机大招"


# ---------------------------------------------------------------- JSON 自定义大招演出
# 导入阵营可以在 ults[i].fx 里写一套“特效脚本”：按时间轴在 core/front/focus 位置调用
# 引擎已有的特效原语（ring/pillar/burst/spark/debris/smoke/glow/flash/shake/decal/sound），
# 并给每个打击点一套 strike 特效。写了 fx 且 replace 为真时，模板自带的演出会被跳过，
# 因此同一个模板（例如 light_oracle）也能做出完全不同的画面。
FX_OPS = ("ring", "pillar", "burst", "spark", "debris", "smoke", "glow", "flash", "shake", "decal", "sound")
FX_ANCHORS = ("core", "front", "focus")


def fx_color(v, default):
    if isinstance(v, str) and v.startswith("#") and len(v) == 7:
        try:
            return tuple(int(v[i:i + 2], 16) for i in (1, 3, 5))
        except ValueError:
            return default
    if isinstance(v, (list, tuple)) and len(v) >= 3:
        try:
            return tuple(max(0, min(255, int(x))) for x in v[:3])
        except (TypeError, ValueError):
            return default
    return default


def fx_points(d):
    """从模板阶段的参数里抠出落点坐标（mark/judge/shatter/roots 传点表，sword/boom 传单点）。"""
    pts = []
    if not d:
        return pts
    first = d[0]
    if isinstance(first, (list, tuple)) and first and isinstance(first[0], (list, tuple)):
        for p in first:
            if isinstance(p, (list, tuple)) and len(p) >= 2 and \
                    isinstance(p[0], (int, float)) and isinstance(p[1], (int, float)):
                pts.append((float(p[0]), float(p[1])))
        return pts
    if len(d) >= 2 and isinstance(first, (int, float)) and isinstance(d[1], (int, float)):
        pts.append((float(d[0]), float(d[1])))
    return pts


def _kind(run):
    """大招的实现模板（导入阵营复用内置演出）。"""
    if run is None:
        return ""
    return run.p.get("template", run.key)


class UltFX:
    def __init__(self, renderer):
        self.r = renderer
        self.time = 0.0
        self.cracks = []      # 裂谷：dict(pts, L, speed, t, life)
        self.waves = []       # 冲击波：dict(x, y, R, T, t, col)
        self.missiles = []    # [x0, y0, z0, x1, y1, t, T]
        self.pods = []        # [x, y, t, T]
        self.runes = []       # [x, y, r, col, t, life]
        self.snow = []        # 屏幕雪花 [x, y, vx, vy, r]（视口内归一化坐标）
        self.ice_cache = {}
        self.custom = {}      # (team, key) -> {"t", "fired", "spec", "pal"}：JSON 自定义大招演出
        self.hold_until = 0.0

    # ------------------------------------------------------------ 工具
    @property
    def fx(self):
        return self.r.fx

    @property
    def cam(self):
        return self.r.cam

    def world(self):
        return self.r.match.world

    def _run(self, team, key):
        for run in self.world().ults:
            if run.team == team and run.key == key:
                return run
        return None

    def col(self, team):
        return self.r.team_col(team)

    # ------------------------------------------------------------ JSON 自定义大招演出
    def _custom_spec(self, team, key):
        """取这一发大招的 JSON 演出脚本（没有就返回 None）。"""
        run = self._run(team, key)
        src = run.p if run is not None else defs.ULTS.get(key, {})
        spec = src.get("fx") if isinstance(src, dict) else None
        return spec if isinstance(spec, dict) and spec else None

    def _pal(self, spec, team):
        """颜色别名 a/b/c → RGB；没写的用阵营色系兜底。"""
        base = lighten(self.col(team), 0.25)
        pal = {"a": base, "b": (255, 255, 255), "c": base}
        cols = spec.get("colors") or []
        for i, k in enumerate(("a", "b", "c")):
            if i < len(cols):
                pal[k] = fx_color(cols[i], pal[k])
        return pal

    def _anchor(self, team, at, run):
        core = self.world().teams[team].core
        if at in ("front", "focus") and run is not None:
            return run.focus
        if at == "front" and run is None:
            sign = 1 if team == 0 else -1
            return core.x + sign * 420, MID_Y
        return core.x, core.y

    def _start_custom(self, team, key, spec):
        self.custom[(team, key)] = {"t": 0.0, "fired": set(), "spec": spec, "pal": self._pal(spec, team)}

    def _active_custom(self, team):
        for (t, _k), st in self.custom.items():
            if t == team:
                return st["spec"]
        return None

    def _run_ops(self, ops, pal, x, y, scale=1.0):
        fx = self.fx
        for op in ops:
            if not isinstance(op, dict):
                continue
            kind = op.get("do")
            col = pal.get(op.get("color", "a"), pal["a"])
            o = op
            if kind == "ring":
                fx.ring(x, y, 0, float(o.get("r0", 0)) * scale, float(o.get("r1", o.get("r", 200))) * scale,
                        col, float(o.get("life", 0.6)), float(o.get("w", 4)))
            elif kind == "pillar":
                fx.pillar(x, y, col, float(o.get("w", 40)) * scale, float(o.get("h", 420)) * scale,
                          float(o.get("life", 1.0)))
            elif kind == "burst":
                fx.burst(x, y, float(o.get("z", 60)), int(o.get("n", 30)), col,
                         float(o.get("speed", 240)) * scale, float(o.get("life", 0.8)),
                         float(o.get("size", 8)) * scale, up=float(o.get("up", 120)) * scale)
            elif kind == "spark":
                fx.spark_burst(x, y, float(o.get("z", 20)), int(o.get("n", 20)), col,
                               float(o.get("speed", 260)) * scale, float(o.get("life", 0.4)))
            elif kind == "debris":
                fx.debris_burst(x, y, int(o.get("n", 12)), col, float(o.get("speed", 160)) * scale,
                                float(o.get("size", 3.5)))
            elif kind == "smoke":
                fx.smoke_puff(x, y, float(o.get("z", 10)), int(o.get("n", 4)), col, float(o.get("size", 14)),
                              float(o.get("life", 1.2)), float(o.get("speed", 30)))
            elif kind == "glow":
                fx.glow_part(x, y, float(o.get("z", 30)), 0, 0, 0, float(o.get("life", 0.6)),
                             float(o.get("r0", 10)), float(o.get("r1", 40)), col)
            elif kind == "flash":
                fx.flash(col, int(o.get("alpha", 110)), float(o.get("life", 0.4)))
            elif kind == "shake":
                self.cam.add_shake(float(o.get("v", 8)))
            elif kind == "decal":
                fx.decal(x, y, float(o.get("r", 140)) * scale, col, int(o.get("alpha", 120)),
                         float(o.get("life", 8.0)), int(o.get("kd", 0)))
            elif kind == "sound":
                self.r.sfx(str(o.get("name", "holy")), x, y, float(o.get("vol", 0.8)))

    def _tick_custom(self, dt):
        for (team, key), st in list(self.custom.items()):
            st["t"] += dt
            spec = st["spec"]
            timeline = spec.get("timeline") or []
            run = self._run(team, key)
            for i, op in enumerate(timeline):
                if i in st["fired"] or not isinstance(op, dict):
                    continue
                if float(op.get("t", 0.0)) <= st["t"]:
                    st["fired"].add(i)
                    x, y = self._anchor(team, op.get("at", "core"), run)
                    self._run_ops([op], st["pal"], x, y)
            if st["t"] > float(spec.get("duration", 6.0)):
                del self.custom[(team, key)]

    # ------------------------------------------------------------ 事件
    def event(self, ev):
        k = ev[0]
        if k == "ultimate":
            self._ultimate(ev[1], ev[2])
        elif k == "ult_fx":
            self._phase(ev[1], ev[2], ev[3], ev[4:])
        elif k == "landing":
            self._landing(ev[1], ev[2], ev[3])
        elif k == "fade":
            u = ev[1]
            self.fx.burst(u.x, u.y, u.r * 1.5, 40, (150, 240, 220), 160, 1.6, 10, up=120, drag=1.0)
            self.fx.ring(u.x, u.y, 0, u.r, u.r * 5, (150, 240, 220), 1.2, 4)
            self.fx.pillar(u.x, u.y, (120, 220, 200), u.r * 3, 700, 1.6)
            self.r.sfx("spirit", u.x, u.y, 0.9)
            self.r.add_feed(f"✦ {u.name} 的英灵回归大地", (160, 240, 220))
        elif k == "bless":
            team, n = ev[1], ev[2]
            col = self.col(team)
            for u in self.world().units:
                if u.alive and u.team == team and _rand() < 0.6:
                    self.fx.glow_part(u.x, u.y, u.z + u.r, 0, 0, 70, 1.1, 8, 1, (255, 220, 140))
            self.r.ui_sfx("upgrade", 0.7)
            ts = self.world().teams[team]
            self.r.announce.append(("spell", team, f"先祖之力 · 全军强化 +{n} 级", lighten(col, 0.3)))
            self.r.add_feed(f"✦ 先祖之力：{self.r._fname(team)} 全军强化 +{n} 级（Lv{ts.level} +{ts.upg * 100:.0f}%）",
                            (255, 220, 150))
        elif k == "risen_mark":
            x, y = ev[1], ev[2]
            self.fx.glow_part(x, y, 8, 0, 0, 20, 0.9, 14, 4, (90, 255, 140))
        elif k == "risen":
            u = ev[1]
            self.fx.burst(u.x, u.y, 6, 10, (120, 255, 150), 70, 0.7, 5, up=60)
            self.fx.debris_burst(u.x, u.y, 4, (90, 80, 70), 90, 2.5)
            self.r.sfx("bones", u.x, u.y, 0.35)
        elif k == "knockup":
            e = ev[1]
            self.fx.debris_burst(e.x, e.y, 3, (120, 96, 72), 140, 3)
        elif k == "judgment":
            u = ev[1]
            self.r.sfx("holy", u.x, u.y, 0.8)
        elif k == "freeze_nova":
            u, rr = ev[1], ev[2]
            fx = self.fx
            fx.ring(u.x, u.y, 0, 10, rr, (170, 230, 255), 0.6, 6)
            fx.ring(u.x, u.y, 0, 6, rr * 0.7, (255, 255, 255), 0.45, 3)
            fx.burst(u.x, u.y, 20, 30, (190, 235, 255), rr * 1.3, 0.8, 7, up=60)
            self.r.sfx("frost", u.x, u.y, 1.0)
            self.cam.add_shake(4)
        elif k == "warcry":
            u, rr = ev[1], ev[2]
            self.fx.ring(u.x, u.y, 0, 20, rr, (255, 90, 60), 0.7, 5)
            self.fx.ring(u.x, u.y, 0, 10, rr * 0.6, (255, 200, 140), 0.5, 3)
            self.r.sfx("roar", u.x, u.y, 1.0)
        elif k == "salvo":
            u, tg = ev[1], ev[2]
            z0 = u.z + u.r * 1.2
            for (x, y, dl) in tg:
                self.missiles.append([u.x + _uni(-u.r, u.r) * 0.6, u.y, z0, x, y, 0.0, dl])
            self.r.sfx("rocket", u.x, u.y, 0.9)
        elif k == "deploy":
            u = ev[1]
            self.fx.spark_burst(u.x, u.y, 20, 12, (140, 220, 255), 220)
            self.fx.smoke_puff(u.x, u.y, 4, 6, (90, 96, 104), 14, 1.0, speed=60)
            self.r.sfx("spawn", u.x, u.y, 0.6)
        elif k == "rootwave":
            u = ev[1]
            self.r.sfx("nature", u.x, u.y, 0.9)
            self.cam.add_shake(3)
        elif k == "grove":
            u, rr = ev[1], ev[2]
            self.fx.ring(u.x, u.y, 0, 20, rr, (120, 255, 140), 0.9, 4)
            for _ in range(int(18 * self.fx.quality)):
                a = _uni(0, 6.28)
                d = _uni(0, rr)
                self.fx.glow_part(u.x + math.cos(a) * d, u.y + math.sin(a) * d * 0.6, 4, 0, 0, _uni(30, 70), 1.2, 6, 1,
                                  (140, 255, 150))
            self.r.sfx("heal", u.x, u.y, 0.6)

    def strike(self, data, x, y, r, team):
        """大招相关的打击特效；返回 True 表示已处理。"""
        fx = self.fx
        cam = self.cam
        spec = self._active_custom(team)
        if spec is not None and spec.get("strike"):
            scale = max(0.45, min(2.0, r / 160.0))
            self._run_ops(spec["strike"], self._pal(spec, team), x, y, scale)
            return True
        if data == "judgment":
            fx.pillar(x, y, (255, 228, 140), r * 1.6, 820, 0.7)
            fx.ring(x, y, 0, 6, r * 1.8, (255, 230, 150), 0.45, 4)
            fx.burst(x, y, 20, 12, (255, 236, 170), 120, 0.6, 6, up=70)
            return True
        if data == "oracle_sword":
            fx.pillar(x, y, (255, 240, 190), r * 1.8, 1400, 1.4)
            fx.pillar(x, y, (255, 255, 255), r * 0.8, 1400, 0.9)
            for i in range(3):
                fx.ring(x, y, 0, 20, r * (2.0 + i * 1.2), (255, 225, 140), 0.8 + i * 0.25, 7 - i)
            fx.burst(x, y, 40, 70, (255, 236, 170), r * 3, 1.3, 10, up=200)
            fx.debris_burst(x, y, 24, (150, 130, 100), 320, 5)
            fx.decal(x, y, r * 1.2, (60, 50, 30), 140, 20, 1)
            fx.flash((255, 245, 210), 150, 0.7)
            cam.add_shake(16)
            self.r.sfx("big_boom", x, y, 1.0)
            self.r.sfx("ult_holy", x, y, 0.7)
            cam.director.notify("ult_hit", x, y, 112, 2.6, 0.95, slow=0.8)
            return True
        if data == "bigstar":
            fx.beam(x + 160, y - 30, 780, x, y, 0, (190, 220, 255), 6, 0.3)
            fx.beam(x + 160, y - 30, 780, x, y, 0, (255, 255, 255), 2, 0.22)
            fx.glow_part(x, y, 10, 0, 0, 0, 0.4, r * 1.3, r * 0.4, (200, 225, 255))
            fx.ring(x, y, 0, 8, r * 1.4, (190, 220, 255), 0.45, 4)
            fx.burst(x, y, 10, 14, (210, 235, 255), 160, 0.7, 6, up=60)
            fx.decal(x, y, r * 0.8, (30, 40, 70), 110, 8, 1)
            if _rand() < 0.35:
                self.r.sfx("magic", x, y, 0.6)
            cam.add_shake(1.5)
            return True
        if data == "moonspear":
            fx.beam(x, y, 1600, x, y, 0, (170, 210, 255), 34, 0.9)
            fx.beam(x, y, 1600, x, y, 0, (255, 255, 255), 12, 0.6)
            for i in range(3):
                fx.ring(x, y, 0, 15, r * (1.6 + i), (190, 220, 255), 0.7 + i * 0.2, 6 - i)
            fx.burst(x, y, 20, 60, (200, 230, 255), r * 3, 1.1, 9, up=160)
            fx.decal(x, y, r, (30, 40, 80), 150, 20, 1)
            fx.flash((210, 230, 255), 130, 0.6)
            cam.add_shake(13)
            self.r.sfx("orbital", x, y, 1.0)
            self.r.sfx("big_boom", x, y, 0.7)
            cam.director.notify("ult_hit", x, y, 112, 2.4, 1.0, slow=0.7)
            return True
        if data == "missile":
            fx.explosion(x, y, r * 0.75, (255, 160, 70))
            if _rand() < 0.5:
                self.r.sfx("explosion", x, y, 0.6)
            cam.add_shake(1.5)
            return True
        if data == "rootspike":
            for _ in range(3):
                a = _uni(-0.6, 0.6)
                fx.beam(x + _uni(-r, r) * 0.5, y + _uni(-6, 6), 0, x + math.sin(a) * 30, y, _uni(50, 90),
                        (120, 90, 50), 5, 0.6)
            fx.glow_part(x, y, 10, 0, 0, 0, 0.4, r, 4, (110, 255, 130))
            fx.debris_burst(x, y, 4, (100, 80, 56), 140, 3)
            return True
        if data == "turret_shell":
            fx.beam(x + _uni(-24, 24), y - 12, 620, x, y, 0, (255, 196, 120), 4.0, 0.16)
            fx.explosion(x, y, r * 0.75, (255, 170, 80), smoke=True, debris=False)
            fx.debris_burst(x, y, 5, (100, 90, 80), 130, 3)
            if _rand() < 0.4:
                self.r.sfx("cannon", x, y, 0.4)
            cam.add_shake(2.5)
            return True
        if data == "barrage_shell":
            fx.beam(x + _uni(-30, 30), y - 10, 560, x, y, 0, (255, 190, 100), 2.5, 0.15)
            fx.explosion(x, y, r * 0.7, (255, 180, 90), smoke=True, debris=False)
            fx.debris_burst(x, y, 4, (100, 90, 80), 120, 3)
            if _rand() < 0.35:
                self.r.sfx("cannon", x, y, 0.35)
            cam.add_shake(1.5)
            return True
        if data == "barrage_heavy":
            fx.beam(x, y, 900, x, y, 0, (255, 205, 130), 18, 0.4)
            fx.explosion(x, y, r, (255, 150, 60))
            fx.debris_burst(x, y, 14, (110, 96, 80), 220, 4)
            fx.decal(x, y, r, (30, 24, 16), 120, 8, 1)
            cam.add_shake(6)
            if _rand() < 0.6:
                self.r.sfx("explosion", x, y, 0.7)
            return True
        return False

    # ------------------------------------------------------------ 发动
    def _ultimate(self, team, key):
        r = self.r
        fx = self.fx
        w = self.world()
        core = w.teams[team].core
        col = self.col(team)
        info = defs.ULTS.get(key, {})
        name = info.get("name", "危机大招")
        run = self._run(team, key)
        spec = self._custom_spec(team, key)
        if spec is not None and spec.get("replace", True):
            # JSON 自定义演出：跳过模板通用起手特效，改播时间轴脚本
            self._start_custom(team, key, spec)
            self.cam.add_shake(float(spec.get("shake", 6)))
        else:
            fx.flash(lighten(col, 0.4), 130, 0.9)
            fx.pillar(core.x, core.y, lighten(col, 0.3), 220, 1200, 2.4)
            fx.ring(core.x, core.y, 0, 40, 700, lighten(col, 0.3), 1.5, 8)
            fx.burst(core.x, core.y, 80, 60, col, 380, 1.5, 10, up=160)
            self.cam.add_shake(12)
        r.ui_sfx("legend", 0.9)
        for s in INTRO_SFX.get(info.get("template", key), ()):
            r.ui_sfx(s, 1.0)
        fx_, fy = run.focus if run is not None else (core.x, core.y)
        dur = (run.dur + 1.5) if run is not None else 5.0
        zoom = SHOT_ZOOM.get(info.get("template", key), 0.95)
        if spec is not None:
            zoom = float(spec.get("zoom", zoom))
        self.cam.director.notify("ultimate", fx_, fy, 110, dur, zoom, slow=0.9)
        self.hold_until = self.time + dur
        r.announce.append(("ultimate", team, f"危机爆发 · {name}", col, info.get("short", "")))
        r.add_feed(f"▲ {r._fname(team)} 危机爆发：{name}", col)
        if w.mode == "versus":
            r.add_feed(f"◆ 紧急修复：核心恢复至{int(defs.CRISIS_REPAIR * 100)}% · 反攻号角：出兵速度翻倍", lighten(col, 0.2))

    # ------------------------------------------------------------ 时间轴阶段
    def _phase(self, team, key, ph, d):
        r = self.r
        fx = self.fx
        cam = self.cam
        col = self.col(team)
        spec = self._custom_spec(team, key)
        if spec is not None and spec.get("replace", True):
            # 模板阶段被 JSON 脚本接管：把这一阶段的落点交给自定义 strike 特效
            pts = fx_points(d)
            if pts and spec.get("strike"):
                pal = self._pal(spec, team)
                for (px, py) in pts[:40]:
                    self._run_ops(spec["strike"], pal, px, py, 1.0)
            return
        if ph == "eye":
            fx.flash((255, 240, 200), 90, 0.8)
        elif ph == "mark":
            for (x, y) in d[0]:
                fx.ring(x, y, 0, 26, 6, (255, 230, 140), 0.32, 3)
                fx.glow_part(x, y, 6, 0, 0, 0, 0.32, 14, 26, (255, 220, 120))
        elif ph == "judge":
            pts, last = d[0], d[1]
            for (x, y) in pts:
                fx.pillar(x, y, (255, 230, 150), 34, 900, 0.65)
                fx.burst(x, y, 16, 5, (255, 240, 180), 110, 0.5, 5, up=60)
                fx.ring(x, y, 0, 4, 34, (255, 235, 160), 0.35, 3)
            fx.flash((255, 240, 190), 55 if not last else 90, 0.4)
            cam.add_shake(5 if not last else 8)
            r.ui_sfx("holy", 1.0)
            r.ui_sfx("nova", 0.6)
        elif ph == "sword":
            x, y, rr = d
            fx.ring(x, y, 0, rr * 2.2, rr * 0.3, (255, 235, 160), 0.7, 5)
            fx.pillar(x, y, (255, 230, 150), rr * 0.6, 1400, 0.7)
            r.sfx("laser", x, y, 0.6)
        elif ph == "heaven":
            x, y = d
            fx.pillar(x, y, (255, 240, 190), 260, 1500, 3.2)
            fx.pillar(x, y, (255, 255, 255), 90, 1500, 2.6)
            fx.ring(x, y, 0, 40, 380, (255, 230, 150), 2.0, 6)
            self.runes.append([x, y, 240, (255, 220, 130), 0.0, 4.0])
        elif ph == "dome":
            w = self.world()
            c = w.teams[team].core
            fx.ring(c.x, c.y, 60, 30, 260, (255, 230, 150), 1.0, 6, ground=False)
            fx.flash((255, 240, 200), 70, 0.6)
        elif ph == "nova":
            x, y, rr = d
            fx.ring(x, y, 0, 20, rr, (255, 225, 130), 0.9, 8)
            fx.ring(x, y, 0, 10, rr * 0.7, (255, 255, 255), 0.6, 3)
            fx.burst(x, y, 30, 50, (255, 230, 150), rr * 1.4, 1.0, 8, up=80)
            fx.pillar(x, y, (255, 230, 150), 200, 1100, 1.5)
            cam.add_shake(9)
            r.sfx("nova", x, y, 1.0)
        elif ph == "bless":
            for u in self.world().units:
                if u.alive and u.team == team and _rand() < 0.5:
                    fx.glow_part(u.x, u.y, u.z + u.r, 0, 0, 60, 0.9, 7, 1, lighten(col, 0.4))
        elif ph == "revive":
            x, y = d
            fx.pillar(x, y, (255, 236, 170), 46, 700, 1.0)
            fx.ring(x, y, 0, 6, 46, (255, 236, 170), 0.6, 3)
            fx.burst(x, y, 20, 8, (255, 245, 200), 70, 0.8, 5, up=90)
            if _rand() < 0.3:
                r.sfx("heal", x, y, 0.6)
        elif ph == "abyss":
            x, y = d
            self.runes.append([x, y, 300, (110, 255, 140), 0.0, 4.5])
            fx.smoke_puff(x, y, 0, 18, (50, 110, 70), 34, 2.5, speed=140, rise=12, alpha=140)
            fx.flash((120, 255, 150), 45, 0.6)
            cam.add_shake(8)
            r.sfx("collapse", x, y, 0.7)
        elif ph == "rise":
            x, y, tier = d
            fx.debris_burst(x, y, 6 if tier < 2 else 12, (88, 74, 60), 130, 3)
            fx.burst(x, y, 6, 8 if tier < 2 else 18, (110, 255, 140), 70, 0.8, 5, up=70)
            fx.decal(x, y, 18 if tier < 2 else 34, (30, 26, 22), 120, 10, 1)
            if _rand() < 0.25:
                r.sfx("bones", x, y, 0.5)
        elif ph == "blight":
            x, y, R, T = d
            self.waves.append(dict(x=x, y=y, R=R, T=T, t=0.0, col=(120, 255, 120)))
            fx.flash((110, 255, 120), 60, 0.8)
            cam.add_shake(8)
        elif ph == "blizzard":
            fx.flash((210, 235, 255), 70, 0.8)
        elif ph == "freeze":
            fx.flash((220, 240, 255), 120, 0.5)
            cam.add_shake(6)
            r.ui_sfx("frost", 1.0)
        elif ph == "shatter":
            pts = d[0]
            for (x, y, z) in pts:
                fx.burst(x, y, z + 14, 8, (210, 240, 255), 160, 0.6, 5, up=50)
                fx.spark_burst(x, y, z + 14, 4, (230, 248, 255), 260)
            fx.flash((230, 245, 255), 80, 0.4)
            cam.add_shake(7)
            r.ui_sfx("shatter", 1.0)
        elif ph == "drums":
            w = self.world()
            c = w.teams[team].core
            for i in range(3):
                fx.ring(c.x, c.y, 0, 40, 500 + i * 150, (255, 80, 50), 0.8 + i * 0.3, 6)
            fx.flash((255, 60, 40), 60, 0.6)
        elif ph == "thunder":
            x, y = d
            pts = [(x + _uni(-30, 30), y, 900)]
            for i in range(6):
                pts.append((x + _uni(-40, 40), y + _uni(-10, 10), 900 - (i + 1) * 150))
            pts.append((x, y, 0))
            fx.bolt(pts, (255, 170, 120), 0.35, 4)
            fx.bolt(pts, (255, 255, 255), 0.25, 2)
            fx.glow_part(x, y, 10, 0, 0, 0, 0.5, 90, 30, (255, 150, 90))
            fx.ring(x, y, 0, 10, 120, (255, 160, 100), 0.5, 4)
            fx.flash((255, 220, 200), 90, 0.25)
            cam.add_shake(7)
            r.sfx("thunder", x, y, 1.0)
        elif ph == "bloodrage":
            for u in self.world().units:
                if u.alive and u.team == team:
                    fx.burst(u.x, u.y, u.z + u.r, 6, (255, 60, 40), 80, 0.7, 5, up=50)
            fx.flash((255, 50, 30), 90, 0.7)
            cam.add_shake(8)
        elif ph == "slam":
            x, y, rr = d
            for i in range(3):
                fx.ring(x, y, 0, 30, rr * (0.7 + i * 0.35), (230, 190, 140), 0.6 + i * 0.2, 7 - i)
            fx.smoke_puff(x, y, 0, 16, (120, 100, 80), 30, 1.8, speed=200, rise=10)
            fx.debris_burst(x, y, 30, (110, 92, 70), 320, 5)
            cam.add_shake(18)
            r.sfx("big_boom", x, y, 1.0)
            r.ui_sfx("quake", 1.0)
        elif ph == "rift":
            self.add_cracks(d[0], d[1])
        elif ph == "lava":
            fx.flash((255, 120, 50), 50, 0.5)
            r.ui_sfx("explosion", 0.8)
        elif ph == "lock":
            x, y, t, idx = d
            fx.ring(x, y, 0, 220, 40, (255, 70, 50), 0.6, 4)
            if idx > 1:
                r.ui_sfx("siren", 0.7)
                r.announce.append(("spell", team, "第二枚弹头锁定！", (255, 120, 90)))
                cam.director.notify("ult_hit", x, y - 80, 116, t + 2.6, 0.85)
        elif ph == "boom":
            self._nuke_boom(team, *d)
        elif ph == "inbound":
            x, y, t = d
            self.runes.append([x, y, 260, (120, 220, 255), 0.0, 4.0])
            fx.flash((180, 220, 255), 50, 0.6)
        elif ph == "barrage":
            fx.flash((255, 200, 140), 90, 0.7)
            cam.add_shake(7)
            r.ui_sfx("cannon", 1.0)
            r.announce.append(("spell", team, "要塞齐射 · 全弹发射！", (255, 196, 120)))
        elif ph == "barrage_fire":
            x, y = d
            c = self.world().teams[team].core
            fx.beam(c.x, c.y, 70, x, y, 0, (255, 190, 100), 3.0, 0.12)
            fx.glow_part(c.x, c.y, 70, 0, 0, 0, 0.14, 18, 5, (255, 220, 150))
        elif ph == "barrage_heavy":
            x, y, rr = d
            fx.beam(x, y, 900, x, y, 0, (255, 200, 120), 18, 0.35)
            fx.flash((255, 220, 170), 80, 0.5)
            cam.add_shake(9)
            r.sfx("big_boom", x, y, 0.9)
        elif ph == "emp":
            x, y, rr = d
            for i in range(3):
                fx.ring(x, y, 0, 30, rr * (0.55 + i * 0.25), (110, 210, 255), 0.7 + i * 0.25, 7 - i * 2)
            for _ in range(10):
                a = _uni(0, 6.28)
                d1 = _uni(100, rr * 0.8)
                fx.bolt([(x, y, 60), (x + math.cos(a) * d1 * 0.5, y + math.sin(a) * d1 * 0.3, 40),
                         (x + math.cos(a) * d1, y + math.sin(a) * d1 * 0.6, 10)], (140, 220, 255), 0.4, 2)
            fx.flash((160, 220, 255), 110, 0.6)
            cam.add_shake(10)
            r.ui_sfx("emp", 1.0)
        elif ph == "pod":
            x, y = d
            self.pods.append([x, y, 0.0, 0.55])
        elif ph == "landed":
            x, y = d
            fx.ring(x, y, 0, 10, 80, (150, 220, 255), 0.5, 4)
            fx.smoke_puff(x, y, 0, 6, (110, 110, 116), 16, 1.2, speed=90)
        elif ph == "roots":
            pts = d[0]
            for (x, y) in pts:
                for _ in range(2):
                    a = _uni(0, 6.28)
                    fx.beam(x + math.cos(a) * 18, y + math.sin(a) * 8, 0, x + math.cos(a) * 6, y, _uni(30, 55),
                            (100, 80, 46), 4, 0.9)
                fx.glow_part(x, y, 4, 0, 0, 0, 0.8, 20, 8, (100, 255, 120))
            fx.flash((140, 255, 160), 50, 0.6)
            cam.add_shake(6)
            r.ui_sfx("nature", 1.0)
        elif ph == "night":
            pass
        elif ph == "rain":
            r.ui_sfx("starfall", 1.0)
        elif ph == "spear":
            x, y, rr = d
            fx.ring(x, y, 0, rr * 2.4, rr * 0.4, (190, 220, 255), 0.7, 5)
            fx.pillar(x, y, (180, 210, 255), rr * 0.7, 1500, 0.7)
        elif ph == "arrows":
            pts = d[0]
            for (x, y) in pts:
                for _ in range(2):
                    sx = x - _uni(40, 90)
                    fx.beam(sx, y + _uni(-8, 8), _uni(160, 260), x + _uni(-8, 8), y + _uni(-6, 6), 0,
                            (210, 255, 200), 1.6, 0.22)
                fx.spark_burst(x, y, 6, 2, (220, 255, 200), 120, 0.25)
            r.ui_sfx("volley", 1.0)
            cam.add_shake(3)

    def _nuke_boom(self, team, x, y, rr):
        fx = self.fx
        cam = self.cam
        fx.flash((255, 255, 245), 205, 0.9)
        # 火球：多个固定半径的中等光斑组成（避免单个超大光斑在 4K 下反复生成上千万像素的贴图）
        fb = rr * 0.42
        for i in range(7):
            a = i / 7 * 6.283
            d = 0.0 if i == 0 else rr * 0.32
            fx.glow_part(x + math.cos(a) * d, y + math.sin(a) * d * 0.55, 70 + (40 if i == 0 else 0), 0, 0, 25, 1.1,
                         fb, fb, (255, 210, 140))
        fx.glow_part(x, y, 80, 0, 0, 0, 0.55, rr * 0.3, rr * 0.3, (255, 255, 255))
        for i in range(4):
            fx.ring(x, y, 0, 40, rr * (1.4 + i * 0.7), (255, 220 - i * 30, 150 - i * 30), 1.0 + i * 0.35, 9 - i * 2)
        fx.ring(x, y, 0, 20, rr * 3.2, (255, 255, 255), 1.6, 3)
        fx.burst(x, y, 40, 90, (255, 170, 80), rr * 2.6, 1.6, 12, up=260, drag=1.4)
        fx.spark_burst(x, y, 30, 40, (255, 230, 170), rr * 3)
        fx.debris_burst(x, y, 50, (70, 60, 52), rr * 1.6, 6)
        # 蘑菇云：深色烟柱 + 浅色云冠 + 内部火光。
        # 斜俯视下高度会投影到屏幕上方，云高控制在约 300 以内、上升缓慢，保证整朵云留在画面中
        for i in range(8):
            fx.smoke_puff(x + _uni(-14, 14), y + _uni(-5, 5), 20 + i * 28, 1, (76, 62, 56), 50, 6.0, speed=4,
                          rise=6 + i * 1.2, alpha=245)
        for i in range(12):
            a = i / 12 * 6.28
            fx.smoke_puff(x + math.cos(a) * 92, y + math.sin(a) * 34, 248 + _uni(-12, 12), 1, (150, 132, 120), 70,
                          6.5, speed=34, rise=9, alpha=245)
        for i in range(6):
            a = i / 6 * 6.28 + 0.4
            fx.smoke_puff(x + math.cos(a) * 46, y + math.sin(a) * 16, 292 + _uni(0, 16), 1, (232, 224, 214), 62,
                          6.5, speed=16, rise=11, alpha=245)
        # 火光只在烟柱下部（亮度适中），避免把整朵云冲成一片白光
        for i in range(5):
            fx.glow_part(x + _uni(-20, 20), y, 40 + i * 28, 0, 0, 6 + i, 2.4, 42, 24, (200, 92, 32))
        for i in range(14):
            a = _uni(0, 6.28)
            d = _uni(0.3, 1.0) * rr
            fx.smoke_puff(x + math.cos(a) * d, y + math.sin(a) * d * 0.6, 10, 1, (80, 70, 64), 46, 3.5, speed=60,
                          rise=8, alpha=180)
        fx.decal(x, y, rr * 0.55, (8, 6, 4), 245, 45, 1)
        fx.decal(x, y, rr * 1.05, (30, 22, 14), 150, 45, 1)
        cam.add_shake(26)
        self.r.ui_sfx("nuke", 1.0)
        # 镜头中心抬高到爆心上方，让烟柱与云冠都在画面内
        cam.director.notify("ult_hit", x, y - 190, 115, 3.4, 0.8, slow=1.4)

    def _landing(self, u, rr, kind):
        fx = self.fx
        cam = self.cam
        col = self.col(u.team)
        x, y = u.x, u.y
        if kind == "holy":
            big = u.giant
            for i in range(3 if big else 1):
                fx.ring(x, y, 0, 20, rr * (1.0 + i * 0.5), (255, 230, 150), 0.7 + i * 0.25, 7 - i * 2)
            fx.pillar(x, y, (255, 240, 190), rr * (0.9 if big else 0.5), 1400, 1.2)
            fx.burst(x, y, 30, 60 if big else 20, (255, 236, 170), rr * 2, 1.2, 9, up=180)
            if big:
                fx.flash((255, 245, 210), 120, 0.7)
                cam.add_shake(14)
                self.r.sfx("big_boom", x, y, 1.0)
                cam.director.notify("ult_hit", x, y - 60, 112, 2.6 + 1.2, 1.0, ref=u, slow=0.7)
            self.r.sfx("holy", x, y, 1.0)
        elif kind == "dragon":
            for i in range(3):
                fx.ring(x, y, 0, 20, rr * (1.0 + i * 0.5), (110, 255, 140), 0.7 + i * 0.25, 7 - i * 2)
            fx.smoke_puff(x, y, 10, 20, (40, 90, 56), 36, 2.4, speed=160, rise=30, alpha=160)
            fx.debris_burst(x, y, 30, (90, 80, 70), 300, 5)
            fx.burst(x, y, 40, 50, (120, 255, 150), rr * 2, 1.2, 8, up=200)
            fx.flash((140, 255, 160), 90, 0.6)
            cam.add_shake(13)
            self.r.sfx("roar", x, y, 1.0)
            self.r.sfx("big_boom", x, y, 0.8)
            cam.director.notify("ult_hit", x, y - 80, 112, 2.6 + 1.2, 1.0, ref=u, slow=0.7)
        elif kind == "ancestor":
            for i in range(3):
                fx.ring(x, y, 0, 30, rr * (0.9 + i * 0.45), (255, 140, 90), 0.7 + i * 0.25, 8 - i * 2)
            fx.smoke_puff(x, y, 0, 18, (110, 90, 70), 34, 2.0, speed=220, rise=10)
            fx.debris_burst(x, y, 40, (110, 90, 70), 360, 6)
            fx.burst(x, y, 60, 60, (160, 240, 220), rr * 1.8, 1.4, 9, up=220)
            fx.pillar(x, y, (150, 240, 220), rr, 1300, 1.4)
            fx.flash((255, 210, 180), 120, 0.6)
            cam.add_shake(18)
            self.r.sfx("stomp", x, y, 1.0)
            self.r.sfx("big_boom", x, y, 1.0)
            self.r.ui_sfx("roar", 1.0)
            cam.director.notify("ult_hit", x, y - 70, 112, 2.8 + 1.2, 1.0, ref=u, slow=0.8)
        elif kind == "frigate":
            for i in range(4):
                fx.ring(x, y, 0, 40, rr * (0.8 + i * 0.5), (190, 220, 255), 0.8 + i * 0.25, 8 - i * 2)
            for i in range(26):
                a = i / 26 * 6.28
                fx.smoke_puff(x + math.cos(a) * u.r * 2, y + math.sin(a) * u.r * 0.8, 6, 1, (130, 124, 120), 40,
                              2.6, speed=260, rise=6, alpha=170)
            fx.debris_burst(x, y, 40, (100, 96, 92), 360, 5)
            fx.flash((220, 235, 255), 120, 0.6)
            cam.add_shake(20)
            self.r.sfx("big_boom", x, y, 1.0)
            self.r.sfx("collapse", x, y, 0.7)
            cam.director.notify("ult_hit", x, y - 60, 112, 2.8 + 1.2, 0.95, ref=u, slow=0.8)
        elif kind == "tree":
            for i in range(3):
                fx.ring(x, y, 0, 30, rr * (0.9 + i * 0.5), (140, 255, 150), 0.8 + i * 0.25, 7 - i * 2)
            fx.debris_burst(x, y, 40, (96, 70, 46), 300, 5)
            fx.burst(x, y, 160, 80, (120, 230, 120), rr * 2.2, 1.8, 7, g=60, up=120, drag=1.2)
            fx.burst(x, y, 200, 30, lighten(col, 0.3), rr * 1.6, 1.6, 6, up=80)
            fx.flash((170, 255, 180), 90, 0.6)
            cam.add_shake(14)
            self.r.sfx("stomp", x, y, 1.0)
            self.r.sfx("nature", x, y, 1.0)
            cam.director.notify("ult_hit", x, y - 120, 112, 2.6 + 1.2, 0.9, ref=u, slow=0.7)
        else:
            fx.ring(x, y, 0, 10, max(60, rr), lighten(col, 0.4), 0.5, 4)
            fx.burst(x, y, 10, 14, lighten(col, 0.4), 120, 0.6, 5, up=60)

    # ------------------------------------------------------------ 更新
    def update(self, dt):
        self.time += dt
        fx = self.fx
        self._tick_custom(dt)
        for c in self.cracks:
            c["t"] += dt
            d = c["t"] * c["speed"]
            if d < c["L"] and _rand() < 0.8:
                x, y = self._crack_point(c, d)
                fx.debris_burst(x, y, 2, (110, 88, 64), 160, 3.5)
                fx.smoke_puff(x, y, 0, 1, (110, 92, 76), 20, 1.0, speed=40, rise=10, alpha=140)
                fx.glow_part(x, y, 6, 0, 0, 30, 0.5, 18, 4, (255, 140, 60))
        self.cracks = [c for c in self.cracks if c["t"] < c["life"]]
        for wv in self.waves:
            wv["t"] += dt
            if wv["t"] < wv["T"]:
                R = wv["R"] * wv["t"] / wv["T"]
                for _ in range(int(10 * fx.quality)):
                    a = _uni(0, 6.28)
                    fx.smoke_puff(wv["x"] + math.cos(a) * R, wv["y"] + math.sin(a) * R * 0.55, 4, 1, (60, 140, 70), 26,
                                  1.6, speed=30, rise=10, alpha=120)
        self.waves = [wv for wv in self.waves if wv["t"] < wv["T"] + 0.6]
        keep = []
        for m in self.missiles:
            m[5] += dt
            if m[5] < m[6]:
                keep.append(m)
                if _rand() < 0.8:
                    x, y, z = self._missile_pos(m)
                    fx.smoke_puff(x, y, z, 1, (130, 126, 128), 6, 0.6, speed=4, rise=2, alpha=110)
        self.missiles = keep
        for p in self.pods:
            p[2] += dt
        for p in self.pods:
            if p[2] >= p[3] and len(p) == 4:
                p.append(True)
                fx.explosion(p[0], p[1], 34, (150, 220, 255))
                self.cam.add_shake(4)
                self.r.sfx("explosion", p[0], p[1], 0.7)
        self.pods = [p for p in self.pods if p[2] < p[3] + 0.1]
        for rn in self.runes:
            rn[4] += dt
        self.runes = [rn for rn in self.runes if rn[4] < rn[5]]
        # 屏幕雪花
        bz = self.blizzard_k()
        if bz > 0.01:
            for _ in range(int(14 * bz)):
                self.snow.append([_uni(-0.1, 1.0), -0.02, _uni(0.12, 0.3), _uni(0.35, 0.7), _uni(1.0, 2.6)])
        if self.snow:
            for s in self.snow:
                s[0] += s[2] * dt
                s[1] += s[3] * dt
            self.snow = [s for s in self.snow if s[1] < 1.05][-600:]
        # 持续状态特效：血怒火焰、护卫舰推进器、英灵魂火
        w = self.world()
        tick = _rand() < 0.5
        for u in w.units:
            if not u.alive:
                continue
            ch = u.channel
            if ch is not None and ch["kind"] == "descend" and u.d.get("art") == "frigate":
                for k in (-1.6, 0.2, 1.4):
                    fx.glow_part(u.x + k * u.r, u.y, u.z - 6, _uni(-10, 10), 0, -260, 0.25, 16, 30, (140, 210, 255))
                if u.z < 260:
                    fx.smoke_puff(u.x + _uni(-1.5, 1.5) * u.r, u.y + _uni(-10, 10), 0, 1, (130, 124, 120), 30, 1.4,
                                  speed=160, rise=4, alpha=150)
            elif ch is not None and ch["kind"] == "emerge" and tick:
                c2 = (120, 255, 150) if u.d.get("art") == "bonedragon" else (150, 240, 220) \
                    if u.d.get("art") == "ancestor" else (130, 220, 110)
                fx.debris_burst(u.x + _uni(-1, 1) * u.r, u.y, 2, (100, 80, 60), 180, 3.5)
                fx.glow_part(u.x + _uni(-1, 1) * u.r, u.y, _uni(0, 3) * u.r, 0, 0, 80, 0.7, 10, 2, c2)
            if u.d.get("art") == "ancestor" and tick:
                fx.glow_part(u.x + _uni(-1, 1) * u.r, u.y + _uni(-6, 6), u.z + _uni(0, 3) * u.r, 0, 0, 70, 1.0, 7, 1,
                             (150, 240, 220))
            elif tick and w.teams[u.team].ls_t > 0 and _rand() < 0.25:
                fx.glow_part(u.x + _uni(-u.r, u.r), u.y, u.z + _uni(0, u.r * 2), 0, 0, 60, 0.6, 5, 1, (255, 80, 40))

    def _crack_point(self, c, d):
        pts = c["pts"]
        step = c["step"]
        i = min(len(pts) - 2, int(d / step))
        f = min(1.0, (d - i * step) / step)
        (x0, y0), (x1, y1) = pts[i], pts[i + 1]
        return x0 + (x1 - x0) * f, y0 + (y1 - y0) * f

    def _missile_pos(self, m):
        x0, y0, z0, x1, y1, t, T = m
        f = min(1.0, t / max(0.01, T))
        h = 140 + 0.25 * math.hypot(x1 - x0, y1 - y0)
        return x0 + (x1 - x0) * f, y0 + (y1 - y0) * f, z0 * (1 - f) + 4 * h * f * (1 - f)

    def add_cracks(self, cracks, speed):
        rng = random.Random(int(self.time * 1000))
        step = 40.0
        for (x0, y0, a, L) in cracks:
            n = max(2, int(L / step) + 1)
            ux, uy = math.cos(a), math.sin(a)
            pts = []
            for i in range(n + 1):
                d = min(L, i * step)
                j = rng.uniform(-14, 14) if 0 < i < n else 0.0
                pts.append((x0 + ux * d - uy * j, y0 + uy * d + ux * j))
            self.cracks.append(dict(pts=pts, L=L, speed=speed, t=0.0, life=12.0, step=step))

    # ------------------------------------------------------------ 持续状态
    def _custom_replaces(self, run):
        """这一发大招是否由 JSON fx 脚本接管（接管时跳过模板自带的画面）。"""
        p = getattr(run, "p", None)
        spec = p.get("fx") if isinstance(p, dict) else None
        return isinstance(spec, dict) and bool(spec) and spec.get("replace", True)

    def night_k(self):
        k = 0.0
        for run in self.world().ults:
            if _kind(run) == "elf_starfall" and not self._custom_replaces(run):
                k = max(k, min(1.0, run.t / 0.8, max(0.0, (run.dur - run.t) / 1.0)))
        return k

    def blizzard_k(self):
        k = 0.0
        for run in self.world().ults:
            if _kind(run) == "undead_frost" and not self._custom_replaces(run):
                k = max(k, min(1.0, run.t / 0.6, max(0.0, (run.dur - run.t) / 0.8)))
        return k

    def layer_busy(self):
        """加色层里是否有大招演出内容（这些效果跨度大、形状复杂，此时不做裁剪）。"""
        if self.cracks or self.waves or self.runes or self.missiles or self.pods:
            return True
        w = self.world()
        if w.ults:
            return True
        for u in w.units:
            ch = u.channel
            if u.alive and ch is not None and ch["kind"] == "descend" and ch.get("fx") == "holy":
                return True
        return False

    # ------------------------------------------------------------ 绘制：地面（单位之前）
    def draw_ground(self, screen, layer, cam, ox, oy):
        z = cam.zoom
        w2s = cam.w2s
        for c in self.cracks:
            d = c["t"] * c["speed"]
            fade = 1.0 if c["t"] < c["life"] - 3 else max(0.0, (c["life"] - c["t"]) / 3)
            pts = c["pts"]
            vis = [pts[0]]
            step = c["step"]
            for i in range(1, len(pts)):
                if i * step <= d:
                    vis.append(pts[i])
                else:
                    vis.append(self._crack_point(c, min(d, c["L"])))
                    break
            if len(vis) < 2:
                continue
            sp = [w2s(x, y) for (x, y) in vis]
            wd = max(2, int(16 * z))
            pygame.draw.lines(screen, mix((70, 50, 36), (16, 10, 8), fade), False, sp, wd)
            pygame.draw.lines(screen, (10, 6, 4), False, sp, max(1, int(8 * z)))
            fl = (0.75 + 0.25 * math.sin(self.time * 9 + c["L"])) * fade
            lp = [(x - ox, y - oy) for (x, y) in sp]
            pygame.draw.lines(layer, mul((255, 110, 30), fl), False, lp, max(2, int(9 * z)))
            pygame.draw.lines(layer, mul((255, 210, 120), fl), False, lp, max(1, int(3 * z)))
        for wv in self.waves:
            f = min(1.0, wv["t"] / wv["T"])
            R = wv["R"] * f
            a = 1.0 if wv["t"] < wv["T"] else max(0.0, 1 - (wv["t"] - wv["T"]) / 0.6)
            sx, sy = w2s(wv["x"], wv["y"])
            rw = int(R * z)
            if rw > 6:
                rect = pygame.Rect(0, 0, rw * 2, int(rw * 1.1))
                rect.center = (sx - ox, sy - oy)
                pygame.draw.ellipse(layer, mul(wv["col"], 0.55 * a), rect, max(2, int(22 * z)))
                pygame.draw.ellipse(layer, mul((210, 255, 200), 0.5 * a), rect, max(1, int(5 * z)))
        for x, y, rr, col, t, life in self.runes:
            f = t / life
            k = min(1.0, t * 3) * (1 - f) ** 0.8
            sx, sy = w2s(x, y)
            for i, (kk, wd) in enumerate(((1.0, 5), (0.8, 3), (0.55, 4))):
                rw = int(rr * kk * z)
                if rw > 4:
                    rect = pygame.Rect(0, 0, rw * 2, int(rw * 1.1))
                    rect.center = (sx - ox, sy - oy)
                    pygame.draw.ellipse(layer, mul(col, 0.6 * k), rect, max(1, int(wd * z)))
            for i in range(8):
                a = t * 0.8 + i * math.pi / 4
                px = sx + math.cos(a) * rr * 0.9 * z - ox
                py = sy + math.sin(a) * rr * 0.5 * z - oy
                pygame.draw.circle(layer, mul(col, 0.8 * k), (px, py), max(2, int(6 * z)))

    # ------------------------------------------------------------ 绘制：加色层（单位之后）
    def draw_add(self, layer, cam, ox, oy):
        z = cam.zoom
        w2s = cam.w2s
        t = self.time
        for m in self.missiles:
            x, y, zz = self._missile_pos(m)
            sx, sy = w2s(x, y, zz)
            g = glow((255, 170, 90), int(12 * z) + 2)
            layer.blit(g, (sx - ox - g.get_width() // 2, sy - oy - g.get_height() // 2), special_flags=ADD)
            pygame.draw.circle(layer, (255, 240, 200), (sx - ox, sy - oy), max(1, int(2.5 * z)))
        for p in self.pods:
            f = min(1.0, p[2] / p[3])
            zz = 1100 * (1 - f)
            a = w2s(p[0], p[1], zz + 160)
            b = w2s(p[0], p[1], zz)
            pygame.draw.line(layer, (90, 160, 220), (a[0] - ox, a[1] - oy), (b[0] - ox, b[1] - oy), max(2, int(10 * z)))
            pygame.draw.line(layer, (220, 240, 255), (a[0] - ox, a[1] - oy), (b[0] - ox, b[1] - oy), max(1, int(3 * z)))
            g = glow((150, 210, 255), int(26 * z) + 2)
            layer.blit(g, (b[0] - ox - g.get_width() // 2, b[1] - oy - g.get_height() // 2), special_flags=ADD)
        w = self.world()
        for run in w.ults:
            if self._custom_replaces(run):
                continue
            if _kind(run) == "mech_nuke":
                for h in run.heads:
                    if h[4]:
                        continue
                    rem = h[3] - run.t
                    sx, sy = w2s(h[0], h[1])
                    pul = 0.6 + 0.4 * math.sin(t * (10 if rem < 1.2 else 5))
                    rr = int(run.p["r_out"] * (0.35 + 0.25 * max(0.0, rem) / max(0.1, run.p["delay"])) * z)
                    col = mul((255, 60, 40), pul)
                    for kk in (1.0, 0.62):
                        rect = pygame.Rect(0, 0, int(rr * 2 * kk), int(rr * 1.1 * kk))
                        rect.center = (sx - ox, sy - oy)
                        if rect.w > 6:
                            pygame.draw.ellipse(layer, col, rect, max(2, int(4 * z)))
                    for i in range(4):
                        a = t * 1.5 + i * math.pi / 2
                        x1 = sx - ox + math.cos(a) * rr * 1.15
                        y1 = sy - oy + math.sin(a) * rr * 0.62
                        x2 = sx - ox + math.cos(a) * rr * 0.45
                        y2 = sy - oy + math.sin(a) * rr * 0.25
                        pygame.draw.line(layer, col, (x1, y1), (x2, y2), max(2, int(4 * z)))
                    if rem < 0.7:
                        f = max(0.0, rem / 0.7)
                        top = w2s(h[0] + 140 * f, h[1], 1400 * f + 30)
                        head = w2s(h[0] + 140 * f * 0.9, h[1], 1400 * f)
                        pygame.draw.line(layer, (255, 200, 140), (top[0] - ox, top[1] - oy),
                                         (head[0] - ox, head[1] - oy), max(2, int(8 * z)))
                        g = glow((255, 220, 160), int(40 * z) + 2)
                        layer.blit(g, (head[0] - ox - g.get_width() // 2, head[1] - oy - g.get_height() // 2),
                                   special_flags=ADD)
            elif _kind(run) == "light_oracle":
                self._draw_eye(layer, run, cam, ox, oy)
        # 神话单位的光束入场（天使降临）
        for u in w.units:
            ch = u.channel
            if u.alive and ch is not None and ch["kind"] == "descend" and ch.get("fx") == "holy":
                sx, sy = w2s(u.x, u.y, u.z)
                top = sy - 2000
                wd = max(4, int(u.r * 2.6 * z))
                for kk, col in ((1.0, (90, 76, 30)), (0.45, (200, 180, 110))):
                    rect = pygame.Rect(0, 0, int(wd * kk), int(sy - top))
                    rect.midbottom = (sx - ox, sy - oy)
                    layer.fill(col, rect, special_flags=ADD)

    def _draw_eye(self, layer, run, cam, ox, oy):
        z = cam.zoom
        k = min(1.0, run.t / 0.7, max(0.0, (run.dur - run.t) / 0.9))
        if k <= 0.01:
            return
        sx, sy = self._eye_pos(run, self.r.view)
        lx, ly = sx - ox, sy - oy
        S = C.S
        t = self.time
        g = glow(mul((255, 210, 120), 0.8 * k), int(220 * S))
        layer.blit(g, (lx - g.get_width() // 2, ly - g.get_height() // 2), special_flags=ADD)
        for i, (rx, ry, sp, wd) in enumerate(((170, 64, 0.6, 4), (130, 50, -0.9, 3), (92, 38, 1.4, 2))):
            for j in range(12):
                a0 = t * sp + j * math.pi / 6
                pts = []
                for s in range(5):
                    a = a0 + s * 0.07
                    pts.append((lx + math.cos(a) * rx * S * (0.85 + 0.15 * k), ly + math.sin(a) * ry * S))
                pygame.draw.lines(layer, mul((255, 225, 150), (0.9 - i * 0.2) * k), False, pts, max(1, int(wd * S)))
        ew = 120 * S * k
        eh = 46 * S * k
        pts = [(lx - ew, ly)]
        for s in range(1, 12):
            a = s / 12 * math.pi
            pts.append((lx - ew * math.cos(a), ly - eh * math.sin(a)))
        pts.append((lx + ew, ly))
        for s in range(1, 12):
            a = s / 12 * math.pi
            pts.append((lx + ew * math.cos(a), ly + eh * math.sin(a)))
        if ew > 4:
            pygame.draw.polygon(layer, mul((150, 130, 90), k), pts)
            pygame.draw.polygon(layer, mul((255, 240, 200), k), pts, max(1, int(3 * S)))
            g2 = glow(mul((255, 200, 90), k), int(40 * S * k) + 2)
            layer.blit(g2, (lx - g2.get_width() // 2, ly - g2.get_height() // 2), special_flags=ADD)
            pygame.draw.circle(layer, mul((255, 250, 230), k), (lx, ly), max(2, int(14 * S * k)))
        for i in range(16):
            a = i / 16 * 6.283 + t * 0.2
            r0 = 150 * S
            r1 = (230 + 30 * math.sin(t * 3 + i)) * S
            pygame.draw.line(layer, mul((255, 220, 140), 0.35 * k), (lx + math.cos(a) * r0, ly + math.sin(a) * r0 * 0.6),
                             (lx + math.cos(a) * r1, ly + math.sin(a) * r1 * 0.6), max(1, int(2 * S)))

    def _eye_pos(self, run, view):
        ex, ey = run.eye
        sx, _ = self.cam.w2s(ex, ey)
        sx = max(view.left + view.w * 0.15, min(view.right - view.w * 0.15, sx))
        return sx, view.top + view.h * 0.2

    def _draw_iris(self, screen, run, view):
        """神谕之眼的实体眼瞳（正常混合，叠在光晕之上）。"""
        k = min(1.0, run.t / 0.7, max(0.0, (run.dur - run.t) / 0.9))
        if k <= 0.05:
            return
        S = C.S
        sx, sy = self._eye_pos(run, view)
        t = self.time
        look = math.sin(t * 1.3) * 10 * S
        r1 = int(30 * S * k)
        if r1 < 2:
            return
        pygame.draw.circle(screen, (214, 160, 50), (int(sx + look), int(sy)), r1)
        pygame.draw.circle(screen, (255, 222, 120), (int(sx + look), int(sy)), int(r1 * 0.72))
        pygame.draw.circle(screen, (60, 34, 12), (int(sx + look), int(sy)), int(r1 * 0.36))
        pygame.draw.circle(screen, (255, 255, 240), (int(sx + look - r1 * 0.28), int(sy - r1 * 0.3)),
                           max(1, int(r1 * 0.16)))

    # ------------------------------------------------------------ 绘制：调色（加色层之前）
    def draw_tint(self, screen, view):
        """夜幕/暴风雪整屏调色：纯色填充临时画布 + 混合贴图（避免慢速的混合 fill）。"""
        nk = self.night_k()
        bk = self.blizzard_k()
        for (team, key), st in list(self.custom.items()):
            tint = st["spec"].get("tint")
            if not isinstance(tint, dict):
                continue
            col = fx_color(tint.get("color"), (255, 255, 255))
            a = float(tint.get("alpha", 60)) / 255.0
            t0 = max(0.05, float(tint.get("t0", 0.25)))
            t1 = max(t0 + 0.1, float(tint.get("t1", 2.2)))
            tt = st["t"]
            k = min(1.0, tt / t0) * max(0.0, min(1.0, (t1 - tt) / max(0.1, t1 - t0)))
            if k <= 0.01:
                continue
            sc = self.r.scratch()
            sc.fill((int(col[0] * a * k * 0.5), int(col[1] * a * k * 0.5), int(col[2] * a * k * 0.5)))
            screen.blit(sc, view.topleft, special_flags=pygame.BLEND_RGB_ADD)
        if nk <= 0.01 and bk <= 0.01:
            return
        sc = self.r.scratch()
        pos = view.topleft
        if nk > 0.01:
            sc.fill((int(255 - 160 * nk), int(255 - 140 * nk), int(255 - 70 * nk)))
            screen.blit(sc, pos, special_flags=pygame.BLEND_RGB_MULT)
        if bk > 0.01:
            sc.fill((int(255 - 70 * bk), int(255 - 35 * bk), 255))
            screen.blit(sc, pos, special_flags=pygame.BLEND_RGB_MULT)
            sc.fill((int(14 * bk), int(26 * bk), int(44 * bk)))
            screen.blit(sc, pos, special_flags=pygame.BLEND_RGB_ADD)

    # ------------------------------------------------------------ 绘制：屏幕空间（加色层之后）
    def draw_screen(self, screen, view):
        S = C.S
        t = self.time
        nk = self.night_k()
        if nk > 0.01:
            mx = view.left + view.w * 0.82
            my = view.top + view.h * 0.2
            g = glow(mul((150, 180, 255), 0.7 * nk), int(160 * S))
            screen.blit(g, (mx - g.get_width() // 2, my - g.get_height() // 2), special_flags=ADD)
            pygame.draw.circle(screen, mix((40, 44, 70), (236, 240, 255), nk), (int(mx), int(my)), int(44 * S))
            pygame.draw.circle(screen, mix((40, 44, 70), (205, 212, 236), nk), (int(mx + 12 * S), int(my - 8 * S)),
                               int(12 * S))
            pygame.draw.circle(screen, mix((40, 44, 70), (215, 220, 240), nk), (int(mx - 16 * S), int(my + 12 * S)),
                               int(8 * S))
            rng = random.Random(7)
            for i in range(70):
                px = view.left + rng.random() * view.w
                py = view.top + rng.random() * view.h * 0.45
                tw = 0.5 + 0.5 * math.sin(t * rng.uniform(2, 6) + i)
                c = mul((220, 230, 255), nk * tw)
                pygame.draw.circle(screen, c, (int(px), int(py)), max(1, int(rng.uniform(1, 2.4) * S)))
        if self.snow:
            for x, y, vx, vy, r in self.snow:
                px = view.left + x * view.w
                py = view.top + y * view.h
                pygame.draw.circle(screen, (236, 244, 255), (int(px), int(py)), max(1, int(r * S)))
        w = self.world()
        cam = self.cam
        for run in w.ults:
            if self._custom_replaces(run):
                continue
            if _kind(run) == "light_oracle":
                self._draw_iris(screen, run, view)
            if _kind(run) == "mech_nuke":
                for h in run.heads:
                    if h[4]:
                        continue
                    rem = h[3] - run.t
                    if rem <= 0:
                        continue
                    sx, sy = cam.w2s(h[0], h[1], 260)
                    n = int(math.ceil(rem))
                    sc = 1.0 + (math.ceil(rem) - rem) * 0.5
                    surf = text(str(n), int(64 * sc), (255, 90, 70), True, outline=4, ocolor=(40, 6, 4))
                    screen.blit(surf, (sx - surf.get_width() // 2, sy - surf.get_height() // 2))
                    lab = text("核弹打击", 18, (255, 200, 180), True, outline=2, ocolor=(40, 6, 4))
                    screen.blit(lab, (sx - lab.get_width() // 2, sy + surf.get_height() // 2))

    # ------------------------------------------------------------ 单位附加绘制
    def ice_block(self, w, h):
        w = max(8, int(w) // 4 * 4)
        h = max(8, int(h) // 4 * 4)
        k = (w, h)
        s = self.ice_cache.get(k)
        if s is None:
            s = pygame.Surface((w, h), pygame.SRCALPHA)
            pts = [(w * 0.18, 0), (w * 0.82, 0), (w, h * 0.28), (w * 0.92, h), (w * 0.08, h), (0, h * 0.28)]
            pygame.draw.polygon(s, (170, 225, 255, 120), pts)
            pygame.draw.polygon(s, (235, 248, 255, 200), pts, max(1, w // 30))
            pygame.draw.line(s, (255, 255, 255, 170), (w * 0.3, h * 0.1), (w * 0.18, h * 0.7), max(1, w // 24))
            pygame.draw.line(s, (255, 255, 255, 120), (w * 0.62, h * 0.08), (w * 0.8, h * 0.5), max(1, w // 30))
            if len(self.ice_cache) > 200:
                self.ice_cache.clear()
            self.ice_cache[k] = s
        return s
