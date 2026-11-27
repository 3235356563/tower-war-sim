"""危机大招（红线反击）：每个阵营三个终极效果的时间轴与结算。

每次发动生成一个 UltRun，放入 world.ults，每帧推进：
  * at(t, fn) 登记时间轴动作；tick(dt) 处理持续效果（冲击波推进、裂谷蔓延等）；
  * 通过 ("ult_fx", team, key, phase, ...) 事件通知渲染层播放演出；
  * 渲染层也会直接读取 UltRun 的状态（倒计时、波前半径、裂谷长度……）绘制持续画面。
纯逻辑，不依赖 pygame；数值全部来自 defs.ULTS（可在数值控制台修改）。
"""
import math
from bisect import insort

from . import defs
from .defs import WORLD_W, WALK_Y0, WALK_Y1, MID_Y
from .world import Zone

_cos = math.cos
_sin = math.sin
_sqrt = math.sqrt
SUMMON_CAP = 70          # 大招召唤可超出人口上限的数量


class UltRun:
    dur = 4.0            # 时间轴长度（秒）
    show_t = 12.0        # HUD“危机爆发中”的显示时长

    def __init__(self, world, team, key):
        self.w = world
        self.team = team
        self.et = 1 - team
        self.key = key
        self.p = defs.ULTS[key]
        # 强度倍率（自动平衡得出，可在控制台调整）；危机模式另乘危机模式倍率
        self.k = float(self.p.get("power", 1.0))
        if world.mode == "crisis":
            self.k *= float(self.p.get("crisis_power", 1.0))
        self.ts = world.teams[team]
        self.core = self.ts.core
        self.sign = 1 if team == 0 else -1
        self.t = 0.0
        self.done = False
        self._steps = []
        self._seq = 0
        self.lx = self.core.x + self.sign * 300     # 主演出位置（核心前方）
        self.ly = MID_Y
        self.focus = (self.lx, self.ly)            # 导播镜头关注点
        self.setup()

    # ------------------------------------------------------------ 时间轴
    def at(self, t, fn, *args):
        self._seq += 1
        insort(self._steps, (t, self._seq, fn, args))

    def update(self, dt):
        self.t += dt
        st = self._steps
        while st and st[0][0] <= self.t:
            _, _, fn, args = st.pop(0)
            fn(*args)
        self.tick(dt)
        if self.t >= self.dur and not st:
            self.done = True

    def setup(self):
        pass

    def tick(self, dt):
        pass

    # ------------------------------------------------------------ 工具
    def fx(self, phase, *data):
        self.w.emit(("ult_fx", self.team, self.key, phase) + data)

    def src(self):
        c = self.core
        return c if (c is not None and c.alive) else None

    def foes(self, R=None, air=True, ground=True):
        """核心周围 R 内的敌方单位（默认使用大招的 range 参数）。"""
        c = self.core
        return self.w.near(self.et, c.x, c.y, R or self.p.get("range", 1100), air=air, ground=ground)

    def allies(self):
        return [u for u in self.w.units if u.alive and u.team == self.team]

    def protect_core(self, t):
        c = self.core
        if c is not None and c.alive:
            c.invuln_t = max(c.invuln_t, t)

    def shield_core(self, amount):
        c = self.core
        if c is not None and c.alive:
            c.absorb += amount * self.k

    def zone(self, kind, x, y, r, t, dps=0.0, delay=0.0, dmg=0.0, data=None, extra=None):
        z = Zone(kind, self.team, x, y, r, t, dps=dps * self.k, delay=delay, dmg=dmg * self.k, src=self.src(),
                 data=data, extra=extra)
        self.w.zones.append(z)
        return z

    def shield_allies(self, frac, t):
        for u in self.allies():
            u.absorb = max(u.absorb, u.max_hp * frac * self.k)
            u.absorb_t = max(u.absorb_t, t)

    def densest(self, R, radius, default=None):
        c = self.core
        cs = self.w.clusters(self.et, 1, radius, cx=(c.x, c.y), cr=R)
        return cs[0] if cs else default

    def front(self, d, dy=0.0):
        return self.core.x + self.sign * d, MID_Y + dy

    def summon(self, key, x, y, fx=True):
        if self.w.counts[self.team] >= defs.UNIT_CAP + SUMMON_CAP:
            return None
        # 内置模板里的兵种引用（light_t4 / orc_ancestor ...）会映射到导入阵营自己的兵种与神话单位
        key = defs.summon_ref(self.ts.faction, key)
        u = self.w.spawn(key, self.team, x, y, summoned=True, fx=fx, hp_mult=self.k, dmg_mult=self.k)
        u.regen *= self.k
        return u

    def hit(self, e, dmg, dtype="magic", stun=0.0, knock=0.0, cx=None, cy=None):
        w = self.w
        if not e.alive:
            return 0.0
        # 大招的群体伤害不逐个弹出伤害数字（画面由大招演出本身表现）
        d = w.deal(e, dmg * self.k, dtype, self.src(), self.team, silent=True, evadable=False)
        if e.alive:
            if stun:
                w.stun(e, stun)
            if knock:
                ox = self.core.x if cx is None else cx
                oy = self.core.y if cy is None else cy
                w.knock(e, e.x - ox, e.y - oy, knock)
        return d

    def team_buff(self, as_=0.0, dmg=0.0, ms=0.0, t=0.0):
        ts = self.ts
        k = self.k
        as_ *= k
        dmg *= k
        ms *= k
        if as_:
            ts.as_buff = max(ts.as_buff if ts.as_t > 0 else 0.0, as_)
            ts.as_t = max(ts.as_t, t)
        if dmg:
            ts.dmg_buff = max(ts.dmg_buff if ts.dmg_t > 0 else 0.0, dmg)
            ts.dmg_t = max(ts.dmg_t, t)
        if ms:
            ts.ms_buff = max(ts.ms_buff if ts.ms_t > 0 else 0.0, ms)
            ts.ms_t = max(ts.ms_t, t)

    def descend(self, u, z0, dur, dmg, r, knock=0.0, stun=0.0, fx=""):
        """从高空降落入场。"""
        z1 = u.z
        u.z = z0
        u.channel = dict(kind="descend", t=0.0, dur=dur, z0=z0, z1=z1, r=r, dmg=dmg * self.k, knock=knock, stun=stun,
                         fx=fx, unstoppable=True)
        u.invuln_t = dur + 0.2

    def emerge(self, u, dur, dmg, r, knock=0.0, stun=0.0, fx="", rise=False):
        """破土而出 / 显形入场；rise=True 时飞行单位从地面升空。"""
        ch = dict(kind="emerge", t=0.0, dur=dur, f=0.0, r=r, dmg=dmg * self.k, knock=knock, stun=stun, fx=fx,
                  unstoppable=True)
        if rise:
            ch["z1"] = u.z
            u.z = 0.0
        u.channel = ch
        u.invuln_t = dur + 0.2


# ================================================================ 圣光王国
class Oracle(UltRun):
    """圣光神谕：神谕之眼 → 三轮审判之光（每个入侵者头顶一道）→ 神谕之剑。"""
    show_t = 9.0

    def setup(self):
        p = self.p
        n = int(p["waves"])
        self.dur = 1.0 + n * p["wave_gap"] + 1.8
        self.eye = self.front(560)
        self.focus = self.front(480)
        self.sword_at = None
        self.protect_core(p["invuln"])
        self.at(0.0, self.bless)
        for i in range(n):
            self.at(1.0 + i * p["wave_gap"], self.mark, i, i == n - 1)
        self.at(1.0 + n * p["wave_gap"] + 0.1, self.sword)

    def bless(self):
        for u in self.allies():
            self.w.heal(u, u.max_hp * self.p["heal"], None, silent=True)
        self.fx("eye", self.eye[0], self.eye[1])

    def mark(self, i, last):
        foes = self.foes()
        self.fx("mark", [(e.x, e.y) for e in foes])
        self.at(self.t + 0.3, self.judge, foes, last)

    def judge(self, foes, last):
        p = self.p
        pts = []
        for e in foes:
            if e.alive:
                pts.append((e.x, e.y))
                self.hit(e, p["wave_dmg"], stun=p["stun"] if last else 0.0)
        self.fx("judge", pts, last)

    def sword(self):
        p = self.p
        x, y = self.densest(p["range"], p["sword_r"], default=self.front(450))
        self.sword_at = (x, y)
        self.zone("strike", x, y, p["sword_r"], 0.0, delay=0.7, dmg=p["sword_dmg"], data="oracle_sword",
                  extra=dict(knock=340, struct=0.2))
        self.fx("sword", x, y, p["sword_r"])


class Legion(UltRun):
    """天使军团：大天使·圣裁者与炽天使自天而降，圣骑士团集结。"""
    show_t = 10.0

    def setup(self):
        p = self.p
        self.dur = 3.6
        self.lx, self.ly = self.front(330)
        self.focus = (self.lx, self.ly)
        self.protect_core(p["invuln"])
        self.at(0.0, self.fx, "heaven", self.lx, self.ly)
        self.at(0.6, self.archangel)
        n = int(p["seraphs"])
        for i in range(n):
            self.at(1.3 + i * 0.45, self.seraph, i, n)
        self.at(2.4, self.paladins)

    def archangel(self):
        u = self.summon("light_archangel", self.lx, self.ly, fx=False)
        if u is not None:
            self.descend(u, 700, 2.4, self.p["land_dmg"], self.p["land_r"], knock=280, fx="holy")

    def seraph(self, i, n):
        dy = (i / max(1, n - 1) - 0.5) * 2 * 180 if n > 1 else 0.0
        u = self.summon("light_t4", self.lx - self.sign * 40, self.ly + dy, fx=False)
        if u is not None:
            self.descend(u, 560, 1.8, 150, 120, knock=150, fx="holy")

    def paladins(self):
        n = int(self.p["paladins"])
        for i in range(n):
            dy = (i / max(1, n - 1) - 0.5) * 2 * 120 if n > 1 else 0.0
            self.summon("light_t2a", *self.front(170, dy))


class Revive(UltRun):
    """神圣复苏：核心圣盾、圣光新星击退、复活近期阵亡将士、全军护盾与狂热。"""
    show_t = 12.0

    def setup(self):
        p = self.p
        self.dur = 3.0
        self.focus = self.front(260)
        self.protect_core(p["invuln"])
        self.at(0.0, self.fx, "dome", p["invuln"])
        self.at(0.3, self.nova)
        self.at(0.6, self.bless)
        self.at(0.9, self.revive_all)

    def nova(self):
        p = self.p
        c = self.core
        for e in self.w.near(self.et, c.x, c.y, p["nova_r"]):
            self.hit(e, p["nova_dmg"], knock=280)
        if c.alive:
            c.hp = min(c.max_hp, c.hp + c.max_hp * p["core_heal"] * self.k)
        self.fx("nova", c.x, c.y, p["nova_r"])

    def bless(self):
        p = self.p
        for u in self.allies():
            self.w.cleanse(u)
            self.w.heal(u, u.max_hp, None, silent=True)
        self.shield_allies(p["shield"], p["shield_t"])
        self.team_buff(as_=p["as_buff"], dmg=p["dmg_buff"], t=p["buff_t"])
        self.fx("bless")

    def revive_all(self):
        p = self.p
        now = self.w.time
        recs = [d for d in reversed(self.ts.deaths) if now - d[0] <= p["window"]][:int(p["revive_max"])]
        used = set(id(d) for d in recs)
        self.ts.deaths = [d for d in self.ts.deaths if id(d) not in used]
        for i, (_, key, x, y) in enumerate(recs):
            self.at(self.t + 0.06 * i, self.revive_one, key, x, y)
        self.dur = max(self.dur, self.t + 0.06 * len(recs) + 0.3)

    def revive_one(self, key, x, y):
        u = self.summon(key, x, y, fx=False)
        if u is not None:
            u.hp = u.max_hp * self.p["revive_hp"]
            self.fx("revive", u.x, u.y)


# ================================================================ 亡灵天灾
class Army(UltRun):
    """亡者大军：大地龟裂，亡者破土包围入侵者，骸骨巨龙自深渊升起。"""
    show_t = 10.0

    def setup(self):
        p = self.p
        self.dur = 3.6
        self.lx, self.ly = self.front(330)
        self.focus = self.front(380)
        self.protect_core(p["invuln"])
        self.at(0.0, self.fx, "abyss", self.lx, self.ly)
        keys = ["undead_m1"] * int(p["warriors"]) + ["undead_r1"] * int(p["archers"])
        self.w.rng.shuffle(keys)
        n = len(keys)
        for i, k in enumerate(keys):
            self.at(0.4 + 2.4 * i / max(1, n), self.rise, k, False)
        for i in range(int(p["aboms"])):
            self.at(1.8 + i * 0.3, self.rise, "undead_t2a", True)
        self.at(1.1, self.dragon)

    def rise(self, key, front):
        rng = self.w.rng
        foes = [] if front else self.foes()
        if foes and rng.random() < 0.65:
            e = rng.choice(foes)
            a = rng.uniform(0, math.tau)
            d = rng.uniform(40, 80)
            x, y = e.x + _cos(a) * d, e.y + _sin(a) * d * 0.8
        else:
            x, y = self.front(rng.uniform(120, 420), rng.uniform(-300, 300))
        u = self.summon(key, x, y, fx=False)
        if u is not None:
            self.fx("rise", u.x, u.y, u.tier)

    def dragon(self):
        u = self.summon("undead_bonedragon", self.lx, self.ly, fx=False)
        if u is not None:
            self.emerge(u, 2.0, self.p["land_dmg"], self.p["land_r"], knock=220, fx="dragon", rise=True)


class Blight(UltRun):
    """死亡凋零：瘟疫之潮由核心向外席卷，被吞噬者化为骷髅。"""
    show_t = 12.0

    def setup(self):
        p = self.p
        self.dur = p["wave_t"] + 0.6
        self.R = 0.0
        self.hit_ids = set()
        self.focus = self.front(420)
        self.protect_core(p["invuln"])
        self.at(0.0, self.start)

    def start(self):
        p = self.p
        c = self.core
        self.w.raise_fields.append([self.team, c.x, c.y, p["radius"] + 60, p["wave_t"] + p["field_t"],
                                    int(p["raise_max"])])
        fx_, fy = self.front(p["field_r"] * 0.7)
        self.zone("fog", fx_, fy, p["field_r"], p["field_t"], dps=p["field_dps"])
        self.fx("blight", c.x, c.y, p["radius"], p["wave_t"])

    def tick(self, dt):
        p = self.p
        if self.t > p["wave_t"] + 0.05:
            return
        self.R = p["radius"] * min(1.0, self.t / p["wave_t"])
        c = self.core
        for e in self.w.near(self.et, c.x, c.y, self.R):
            if e.uid in self.hit_ids:
                continue
            self.hit_ids.add(e.uid)
            self.hit(e, p["dmg"] + min(p["pct_cap"], e.max_hp * p["pct"]))
            if e.alive:
                self.w.add_dot(e, p["dot"] * self.k, p["dot_t"], None)


class Frost(UltRun):
    """冰封王座：暴风雪冰封敌军，冰晶碎裂重创，冰霜巨龙助战。"""
    show_t = 10.0

    def setup(self):
        p = self.p
        self.dur = 0.5 + p["freeze"] + 0.8
        self.frozen = []
        self.focus = self.front(420)
        self.shield_core(p["absorb"])
        self.at(0.0, self.fx, "blizzard", self.dur)
        self.at(0.5, self.freeze_all)
        self.at(0.7, self.wyrms)
        self.at(0.5 + p["freeze"], self.shatter)

    def freeze_all(self):
        p = self.p
        for e in self.foes():
            if self.w.freeze(e, p["freeze"], p["frozen_mult"]):
                self.frozen.append(e)
        self.team_buff(as_=p["as_buff"], t=p["buff_t"])
        self.fx("freeze", len(self.frozen))

    def wyrms(self):
        n = int(self.p["wyrms"])
        for i in range(n):
            dy = (i / max(1, n - 1) - 0.5) * 2 * 170 if n > 1 else 0.0
            self.summon("undead_t3", *self.front(220, dy))

    def shatter(self):
        p = self.p
        pts = []
        for e in self.frozen:
            if not e.alive:
                continue
            e.frozen_t = 0.0
            e.stun_t = 0.0
            pts.append((e.x, e.y, e.z))
            self.hit(e, p["shatter"] + min(p["shatter_cap"], e.max_hp * p["shatter_pct"]))
            if e.alive:
                self.w.apply_slow(e, p["slow"], p["slow_t"])
        self.fx("shatter", pts)


# ================================================================ 兽人部落
class Ancestor(UltRun):
    """先祖蛮王：战鼓与雷霆中，先祖英灵显形（限时），落地践踏。"""
    show_t = 12.0

    def setup(self):
        p = self.p
        self.dur = 3.0
        self.lx, self.ly = self.front(330)
        self.focus = (self.lx, self.ly)
        self.protect_core(p["invuln"])
        self.at(0.0, self.drums)
        for i, (dx, dy) in enumerate(((-70, 90), (50, -80), (0, 0))):
            self.at(0.35 + i * 0.35, self.fx, "thunder", self.lx + self.sign * dx, self.ly + dy)
        self.at(1.3, self.manifest)

    def drums(self):
        self.team_buff(dmg=self.p["dmg_buff"], t=self.p["buff_t"])
        self.fx("drums")

    def manifest(self):
        p = self.p
        u = self.summon("orc_ancestor", self.lx, self.ly, fx=False)
        if u is not None:
            u.life_t = p["life"]
            u.fade_upg = max(0, int(p["bless_lv"]))
            self.emerge(u, 1.2, p["land_dmg"], p["land_r"], knock=200, stun=p["land_stun"], fx="ancestor")


class Bloodrage(UltRun):
    """血怒战鼓：全军血怒（攻速/伤害/移速/吸血/免控），狼骑兵与牛头人冲出。"""
    show_t = 20.0

    def setup(self):
        p = self.p
        self.dur = 2.0
        self.focus = self.front(300)
        self.protect_core(p["invuln"])
        self.at(0.0, self.rage)
        nw = int(p["wolves"])
        for i in range(nw):
            self.at(0.5 + i * 0.12, self.charge, "orc_t2a", i, nw)
        nt = int(p["taurens"])
        for i in range(nt):
            self.at(1.0 + i * 0.25, self.charge, "orc_t3", i, nt)

    def rage(self):
        p = self.p
        ts = self.ts
        for u in self.allies():
            self.w.cleanse(u)
            self.w.heal(u, u.max_hp * p["heal"], None, silent=True)
        self.team_buff(as_=p["as_buff"], dmg=p["dmg_buff"], ms=p["ms_buff"], t=p["buff_t"])
        ts.ls_buff = p["lifesteal"] * self.k
        ts.ls_t = max(ts.ls_t, p["buff_t"])
        ts.cc_t = max(ts.cc_t, p["buff_t"])
        self.fx("bloodrage", p["buff_t"])

    def charge(self, key, i, n):
        dy = (i / max(1, n - 1) - 0.5) * 2 * 260 if n > 1 else 0.0
        self.summon(key, *self.front(90, dy))


class Rift(UltRun):
    """裂地猛击：震地一击，三道裂谷呈扇形冲向敌阵，沿途掀飞，随后熔岩喷涌。"""
    show_t = 10.0

    def setup(self):
        p = self.p
        self.protect_core(p["invuln"])
        self.cracks = []          # (x0, y0, 角度, 长度)
        self.front_d = 0.0
        self.t_open = None
        self.lava_done = False
        self.hit_ids = set()
        self.dur = 0.3 + p["length"] / max(1.0, p["speed"]) + 0.8
        self.focus = self.front(520)
        self.at(0.0, self.slam)
        self.at(0.3, self.open)

    def slam(self):
        p = self.p
        c = self.core
        for e in self.w.near(self.et, c.x, c.y, p["slam_r"], air=False):
            self.hit(e, p["slam_dmg"], dtype="phys", stun=p["slam_stun"])
        self.fx("slam", c.x, c.y, p["slam_r"])

    def open(self):
        """三道裂谷分别冲向敌军最密集的三处（与水平方向夹角不超过 ±1.0 弧度），没有敌群时呈扇形展开。"""
        p = self.p
        c = self.core
        hor = 0.0 if self.sign > 0 else math.pi
        x0 = c.x + self.sign * 70
        y0 = c.y
        angles = []
        for (tx, ty) in self.w.clusters(self.et, 3, 200, cx=(c.x, c.y), cr=p["length"]):
            d = (math.atan2(ty - y0, tx - x0) - hor + math.pi) % math.tau - math.pi
            a = hor + max(-1.0, min(1.0, d))
            if all(abs(a - b) > 0.18 for b in angles):
                angles.append(a)
        for off in (0.0, -0.5, 0.5, -0.85, 0.85):
            if len(angles) >= 3:
                break
            a = (angles[0] if angles else hor) + off
            if all(abs(a - b) > 0.18 for b in angles):
                angles.append(a)
        for i, a in enumerate(angles[:3]):
            L = p["length"] * (1.0 if i == 0 else 0.85)
            s = _sin(a)
            if s < -1e-3:
                L = min(L, (y0 - WALK_Y0 - 10) / -s)
            elif s > 1e-3:
                L = min(L, (WALK_Y1 - 10 - y0) / s)
            self.cracks.append((x0, y0, a, L))
        self.t_open = self.t
        self.fx("rift", self.cracks, p["speed"])

    def tick(self, dt):
        if self.t_open is None:
            return
        p = self.p
        self.front_d = (self.t - self.t_open) * p["speed"]
        hw = p["width"] / 2
        for (x0, y0, a, L) in self.cracks:
            d = min(self.front_d, L)
            if d <= 0:
                continue
            ux, uy = _cos(a), _sin(a)
            for e in self.w.near(self.et, x0 + ux * d / 2, y0 + uy * d / 2, d / 2 + hw, air=False):
                if e.uid in self.hit_ids:
                    continue
                rx = e.x - x0
                ry = e.y - y0
                along = rx * ux + ry * uy
                if along < 0 or along > d or abs(ry * ux - rx * uy) > hw + e.r:
                    continue
                self.hit_ids.add(e.uid)
                self.hit(e, p["dmg"], dtype="phys", stun=p["stun"])
                if e.alive:
                    self.w.emit(("knockup", e))
        if not self.lava_done and self.front_d >= max(c[3] for c in self.cracks):
            self.lava_done = True
            for (x0, y0, a, L) in self.cracks:
                for i in range(1, int(L / 110) + 1):
                    x = x0 + _cos(a) * i * 110
                    y = y0 + _sin(a) * i * 110
                    if 0 < x < WORLD_W:
                        self.zone("lava", x, y, 75, p["lava_t"], dps=p["lava_dps"])
            self.fx("lava")


# ================================================================ 机械联邦
class Nuke(UltRun):
    """战术核弹：锁定 → 倒计时 → 核爆（中心毁灭、外圈衰减）→ 辐射区；后续弹头锁定全场残余的最大敌群。"""
    show_t = 10.0

    def setup(self):
        p = self.p
        self.shield_core(p["absorb"])
        n = max(1, int(p["warheads"]))
        self.dur = p["delay"] + (n - 1) * p["gap"] + 1.4
        self.heads = []          # [x, y, 锁定时间, 爆炸时间, 已爆炸]
        x, y = self.densest(p["search"], 240, default=self.front(520))
        self._add_head(x, y, p["delay"])
        self.focus = (self.heads[0][0], self.heads[0][1])
        for i in range(1, n):
            ti = p["delay"] + i * p["gap"]
            # 提前 1 秒锁定下一枚：让镜头先停留在前一次核爆的蘑菇云上
            self.at(max(0.2, ti - 1.0), self.lock_next, ti)

    def _add_head(self, x, y, t_imp):
        y = max(WALK_Y0 + 40, min(WALK_Y1 - 40, y))
        h = [x, y, self.t, t_imp, False]
        self.heads.append(h)
        self.at(t_imp, self.boom, h)
        self.fx("lock", x, y, t_imp - self.t, len(self.heads))

    def lock_next(self, t_imp):
        rr = (self.p["r_out"] * 0.9) ** 2
        cs = self.w.clusters(self.et, 3, 260)
        for (x, y) in cs:
            if all((x - h[0]) ** 2 + (y - h[1]) ** 2 > rr for h in self.heads):
                self._add_head(x, y, t_imp)
                return
        if cs:
            self._add_head(cs[0][0], cs[0][1], t_imp)

    def boom(self, h):
        p = self.p
        x, y = h[0], h[1]
        r_in, r_out = p["r_in"], p["r_out"]
        for e in self.w.near(self.et, x, y, r_out):
            d = _sqrt((e.x - x) ** 2 + (e.y - y) ** 2)
            f = 0.0 if d <= r_in else min(1.0, (d - r_in) / max(1.0, r_out - r_in))
            self.hit(e, p["dmg_in"] + (p["dmg_out"] - p["dmg_in"]) * f, stun=p["stun"], knock=560 * (1 - 0.6 * f),
                     cx=x, cy=y)
        for s in self.w.near_structs(self.et, x, y, r_out * 0.6):
            self.w.deal(s, p["dmg_in"] * 0.3 * self.k, "magic", self.src(), self.team)
        self.zone("rad", x, y, p["rad_r"], p["rad_t"], dps=p["rad_dps"])
        h[4] = True
        self.fx("boom", x, y, r_out)


class Frigate(UltRun):
    """星际护卫舰：巨舰从轨道降落，落地冲击后在地面作战。"""
    show_t = 10.0

    def setup(self):
        p = self.p
        self.shield_core(p["absorb"])
        self.dur = 4.0
        self.lx, self.ly = self.front(380)
        self.focus = (self.lx, self.ly)
        self.at(0.0, self.fx, "inbound", self.lx, self.ly, 3.6)
        self.at(0.3, self.drop)

    def drop(self):
        u = self.summon("mech_frigate", self.lx, self.ly, fx=False)
        if u is not None:
            self.descend(u, 980, 3.3, self.p["land_dmg"], self.p["land_r"], knock=380, fx="frigate")


class Bastion(UltRun):
    """钢铁壁垒：核心超级护盾 → 电磁脉冲瘫痪敌军 → 重型炮台空降 → 全军超载。"""
    show_t = 15.0

    def setup(self):
        p = self.p
        self.shield_core(p["absorb"])
        self.dur = 2.6
        self.focus = self.front(300)
        self.at(0.0, self.fx, "dome")
        self.at(0.5, self.emp)
        self.at(0.6, self.overcharge)
        n = int(p["turrets"])
        for i in range(n):
            dy = (i / max(1, n - 1) - 0.5) * 2 * 270 if n > 1 else 0.0
            x, y = self.front(190 + (i % 2) * 80, dy)
            self.at(0.7 + i * 0.18, self.fx, "pod", x, y)
            self.at(1.25 + i * 0.18, self.turret, x, y)
        # 机甲空降部队
        keys = ["mech_t3"] * int(p["tanks"]) + ["mech_t2a"] * int(p["flamers"])
        m = len(keys)
        for i, k in enumerate(keys):
            dy = (i / max(1, m - 1) - 0.5) * 2 * 300 if m > 1 else 0.0
            x, y = self.front(360 + (i % 2) * 70, dy)
            t0 = 1.0 + i * 0.16
            self.at(t0, self.fx, "pod", x, y)
            self.at(t0 + 0.55, self.drop_unit, k, x, y)
        self.dur = max(self.dur, 1.0 + m * 0.16 + 0.8)

    def drop_unit(self, key, x, y):
        u = self.summon(key, x, y, fx=False)
        if u is not None:
            self.fx("landed", u.x, u.y)

    def emp(self):
        p = self.p
        c = self.core
        for e in self.w.near(self.et, c.x, c.y, p["emp_r"]):
            e.eshield = 0.0
            e.absorb = 0.0
            self.hit(e, p["emp_dmg"], stun=p["emp_stun"])
        self.fx("emp", c.x, c.y, p["emp_r"])

    def overcharge(self):
        p = self.p
        self.shield_allies(p["shield"], p["buff_t"])
        self.team_buff(as_=p["as_buff"], dmg=p["dmg_buff"], t=p["buff_t"])

    def turret(self, x, y):
        s = self.w.add_structure("hturret", self.team, x, y, hp_mult=self.k)
        s.atk = dict(s.atk, dmg=s.atk["dmg"] * self.k)
        s.temp_t = self.p["turret_t"]
        self.w.emit(("turret", s))


# ================================================================ 精灵森林
class Tree(UltRun):
    """圣木苏醒：根须缠住入侵者，远古圣木破土而出。"""
    show_t = 10.0

    def setup(self):
        p = self.p
        self.dur = 3.4
        self.lx, self.ly = self.front(300)
        self.focus = (self.lx, self.ly)
        self.protect_core(p["invuln"])
        self.at(0.0, self.roots)
        self.at(0.6, self.grow)

    def roots(self):
        p = self.p
        pts = []
        for e in self.foes(p["root_r"], air=False):
            self.w.root(e, p["root_t"])
            self.hit(e, p["root_dmg"])
            pts.append((e.x, e.y))
        self.fx("roots", pts, p["root_t"])

    def grow(self):
        u = self.summon("elf_sacredtree", self.lx, self.ly, fx=False)
        if u is not None:
            self.emerge(u, 2.4, self.p["land_dmg"], self.p["land_r"], knock=260, fx="tree")


class Starfall(UltRun):
    """星辰陨落：夜幕降临，流星雨覆盖战场，月神之矛贯穿最强之敌。"""
    show_t = 10.0

    def setup(self):
        p = self.p
        self.dur = 1.0 + p["dur"] + 2.2
        self.focus = self.front(480)
        self.protect_core(p["invuln"])
        self.at(0.0, self.fx, "night", self.dur)
        self.at(1.0, self.rain)
        self.at(1.0 + p["dur"] + 0.3, self.spear)

    def rain(self):
        p = self.p
        rng = self.w.rng
        foes = self.foes()
        n = int(p["stars"])
        order = list(foes)
        rng.shuffle(order)
        while foes and len(order) < n:
            order.append(rng.choice(foes))
        order = order[:n]
        if not order:
            for i in range(12):
                self.at(self.t + p["dur"] * i / 12, self.star_at, None)
        for i, e in enumerate(order):
            self.at(self.t + p["dur"] * i / max(1, len(order)), self.star_at, e)
        self.fx("rain", len(order))

    def star_at(self, e):
        p = self.p
        rng = self.w.rng
        if e is None or not e.alive:
            foes = self.foes()
            if foes:
                e = rng.choice(foes)
        if e is not None and e.alive:
            x, y = e.x + rng.uniform(-14, 14), e.y + rng.uniform(-10, 10)
        else:
            x, y = self.front(rng.uniform(250, 900), rng.uniform(-320, 320))
        self.zone("strike", x, y, p["star_r"], 0.0, delay=0.35, dmg=p["star_dmg"], data="bigstar",
                  extra=dict(quiet=True))

    def spear(self):
        p = self.p
        foes = self.foes()
        if foes:
            e = max(foes, key=lambda u: u.max_hp)
            x, y = e.x, e.y
        else:
            x, y = self.front(500)
        self.zone("strike", x, y, p["spear_r"], 0.0, delay=0.7, dmg=p["spear_dmg"], data="moonspear",
                  extra=dict(knock=320, struct=0.2))
        self.fx("spear", x, y, p["spear_r"])


class Volley(UltRun):
    """万箭齐发：根须缠绕 → 全军加持 → 两轮漫天箭雨 → 游侠与熊德从林中驰援。"""
    show_t = 18.0

    def setup(self):
        p = self.p
        self.dur = 2.8
        self.focus = self.front(420)
        self.protect_core(p["invuln"])
        self.at(0.0, self.roots)
        self.at(0.3, self.bless)
        for k in range(int(p["arrows"])):
            self.at(0.7 + k * 0.6, self.rain)
        n = int(p["rangers"]) + int(p["bears"])
        for i in range(n):
            self.at(0.9 + i * 0.1, self.reinforce, i)

    def roots(self):
        p = self.p
        pts = []
        for e in self.foes(p["root_r"], air=False):
            self.w.root(e, p["root_t"])
            pts.append((e.x, e.y))
        self.fx("roots", pts, p["root_t"])

    def bless(self):
        p = self.p
        ts = self.ts
        for u in self.allies():
            self.w.heal(u, u.max_hp * p["heal"], None, silent=True)
        self.team_buff(as_=p["as_buff"], dmg=p["dmg_buff"], t=p["buff_t"])
        ts.ev_buff = p["ev_buff"] * self.k
        ts.ev_t = max(ts.ev_t, p["buff_t"])
        self.fx("bless")

    def rain(self):
        p = self.p
        pts = []
        for e in self.foes(p["rain_r"]):
            pts.append((e.x, e.y))
            self.hit(e, p["arrow_dmg"], dtype="phys")
        self.fx("arrows", pts)

    def reinforce(self, i):
        p = self.p
        key = "elf_r1" if i < int(p["rangers"]) else "elf_t2a"
        top = i % 2 == 0
        x = self.core.x + self.sign * (160 + (i // 2) * 90)
        y = WALK_Y0 + 20 if top else WALK_Y1 - 20
        self.summon(key, x, y)


class Barrage(UltRun):
    """要塞齐射：主炮台在数秒内把大量炮弹倾泻到敌阵，最后三发重弹贯穿最密集处。"""
    show_t = 12.0

    def setup(self):
        p = self.p
        self.protect_core(p["invuln"])
        self.dur = float(p["duration"]) + 1.4
        self.focus = self.front(520)
        self.at(0.0, self.fx, "barrage", int(p["shells"]), float(p["duration"]))
        n = max(1, int(p["shells"]))
        for i in range(n):
            self.at(i * float(p["gap"]), self.fire)
        self.heavy_i = 0
        for i in range(max(1, int(p["final_n"]))):
            self.at(float(p["duration"]) + i * 0.22, self.heavy)

    def _point(self, spread):
        foes = self.foes(3600)
        if foes:
            e = self.w.rng.choice(foes)
            x = e.x + self.w.rng.uniform(-spread, spread)
            y = e.y + self.w.rng.uniform(-spread * 0.6, spread * 0.6)
        else:
            x, y = self.front(self.w.rng.uniform(260, 900), self.w.rng.uniform(-320, 320))
        return x, max(WALK_Y0 + 30, min(WALK_Y1 - 30, y))

    def fire(self):
        p = self.p
        x, y = self._point(85)
        self.zone("strike", x, y, p["splash"], 0.0, delay=p["flight"], dmg=p["dmg"],
                  data="barrage_shell")
        self.fx("barrage_fire", x, y)

    def heavy(self):
        p = self.p
        self.heavy_i += 1
        if self.heavy_i == 1:
            # 首发重弹锁定最强敌人，避免传奇单位脱离密集处时只吃零星溅射
            foes = self.foes(3600)
            if foes:
                e = max(foes, key=lambda u: (u.tier, u.max_hp))
                x, y = e.x, e.y
            else:
                x, y = self.densest(3600, 240, default=self.front(650))
        else:
            x, y = self.densest(3600, 240, default=self.front(650))
        self.zone("strike", x, y, p["final_r"], 0.0, delay=0.55, dmg=p["final_dmg"],
                  data="barrage_heavy", extra=dict(stun=p["final_stun"], knock=220, dtype="phys"))
        self.fx("barrage_heavy", x, y, p["final_r"])


RUNS = {
    "light_oracle": Oracle, "light_legion": Legion, "light_revive": Revive,
    "undead_army": Army, "undead_blight": Blight, "undead_frost": Frost,
    "orc_ancestor": Ancestor, "orc_bloodrage": Bloodrage, "orc_rift": Rift,
    "mech_nuke": Nuke, "mech_frigate": Frigate, "mech_bastion": Bastion,
    "elf_tree": Tree, "elf_starfall": Starfall, "elf_volley": Volley,
    "tower_barrage": Barrage,
}


def start_ult(world, team, key):
    tpl = defs.ULTS.get(key, {}).get("template", key)
    return RUNS[tpl](world, team, key)
