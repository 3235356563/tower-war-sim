"""战场模拟核心：单位、建筑、投射物、区域效果与战斗结算。

本模块不依赖 pygame，可无界面高速运行（用于平衡性批量模拟）。
所有视觉表现通过 world.events 事件队列交给渲染层。
"""
import math
import random
from bisect import bisect_left, bisect_right
from operator import attrgetter

from . import defs
from .defs import UNITS, WORLD_W, WALK_Y0, WALK_Y1, MID_Y

_sqrt = math.sqrt
_atan2 = math.atan2
_cos = math.cos
_sin = math.sin
_getx = attrgetter("x")

FLY_Z = 46.0


class TeamState:
    def __init__(self, team, faction):
        self.team = team
        self.faction = faction
        self.level = 0               # 强化等级
        self.upg = 0.0               # 当前强化加成（defs.upgrade_bonus(level) 的缓存）
        self.upg_xp = 0.0            # 强化进度（满 1 升 1 级；兵力满员时被挡下的出兵按比例累积）
        self.as_buff = 0.0
        self.as_t = 0.0
        self.ms_buff = 0.0
        self.ms_t = 0.0
        self.dmg_buff = 0.0
        self.dmg_t = 0.0
        self.stage_dmg = 1.0
        self.struct_taken = 1.0
        self.corrode_t = 0.0
        self.crisis_used = False
        self.crisis_t = 0.0          # 危机状态持续显示
        self.ult_cd = 0.0
        self.ult = None              # 危机大招 key（见 defs.ULTS）
        self.ult_time = None         # 最近一次发动大招的时间
        self.ls_buff = 0.0           # 吸血比例
        self.ls_t = 0.0
        # 阵营成长（导入阵营可配置）：累计“费”、百分比、已触发次数
        self.progression = defs.FACTIONS.get(faction, {}).get("progression")
        self.faction_points = 0.0
        self.faction_pct = float((self.progression or {}).get("initial_pct", 0.0))
        self.faction_buffs = 0
        # 当前生效的法术（可被 FACTION.spell_switch 在指定时点切换为第二套）
        _fi = defs.FACTIONS.get(faction) or {}
        self.spell_effect = dict(_fi.get("spell_effect") or {})
        _sp = _fi.get("spell") or ("法术", "")
        self.spell_name = _sp[0]
        self.spell_desc = _sp[1] if len(_sp) > 1 else ""
        self.spell_switch = _fi.get("spell_switch")
        self.spell_alt_active = False
        self.cc_t = 0.0              # 免疫控制
        self.ev_buff = 0.0           # 闪避加成
        self.ev_t = 0.0
        self.deaths = []             # 近期阵亡记录 (时间, key, x, y)，用于复活
        self.core = None
        self.guards = []
        self.stats = dict(spawned=0, kills=0, deaths=0, dmg=0.0, heal=0.0, structs=0, legends=0,
                          spells=0, upgrades=0, ults=0, ult_kills=0, converted=0, lost=0,
                          spell_switch=0, by_unit={})

    def unit_stat(self, key):
        d = self.stats["by_unit"].get(key)
        if d is None:
            d = self.stats["by_unit"][key] = [0, 0, 0.0]   # 出场, 击杀, 伤害
        return d


class Unit:
    __slots__ = (
        "uid", "d", "key", "name", "faction", "tier", "weight", "team", "x", "y", "z", "vx", "vy", "kbx", "kby",
        "r", "mass", "hp", "max_hp", "armor", "speed", "flying", "atk", "atk2", "range", "range2", "aggro",
        "cd", "cd2", "aim", "aim2", "target2", "retarget2", "can_air2",
        "target", "retarget", "lane_y", "facing", "alive", "age", "engaged",
        "slow", "slow_t", "stun_t", "root_t", "dots", "hot", "hot_t",
        "as_buff", "as_t", "ms_buff", "ms_t", "dr", "dr_t", "absorb", "absorb_t",
        "eshield", "eshield_max", "eshield_cd", "invuln_t",
        "skills", "channel", "aura", "aura_t", "evasion", "regen", "thorns", "berserk", "first",
        "struck", "summoned", "elite", "dmg_mult", "kills", "dmg_done", "atk_anim", "flash",
        "can_air", "is_ranged", "prefer", "mech", "undead", "reassemble", "reborn", "last_hit_t",
        "is_struct", "seed", "on_death", "spawn_fx", "ooc", "ooc_delay",
        "shield_delay", "shield_period", "shield_t", "shield_regen", "command_buff",
        "weapons", "abilities", "zerk_hp", "zerk_as", "zerk_ms",
        "life_t", "unstoppable", "giant", "frozen_t", "frozen_k", "fade_upg",
        "unlock", "unlock2",
    )

    def __init__(self, world, key, team, x, y, hp_mult=1.0, dmg_mult=1.0, summoned=False, elite=False):
        d = UNITS[key]
        ts = world.teams[team]
        self.uid = world.next_id()
        self.d = d
        self.key = key
        self.name = d["name"]
        self.faction = d["faction"]
        self.tier = d["tier"]
        self.weight = float(d.get("weight", {1: 1, 2: 3, 3: 8, 4: 16, 5: 24}.get(self.tier, 1.0)))
        self.team = team
        self.x = x
        self.y = y
        self.flying = d["flying"]
        if self.flying:
            self.z = d.get("fly_z", FLY_Z + (10 if d["tier"] >= 4 else 0))
        else:
            self.z = d.get("hover", 0.0)
        self.vx = self.vy = 0.0
        self.kbx = self.kby = 0.0
        self.r = d["r"] * (1.18 if elite else 1.0)
        self.mass = self.r * self.r
        lvl_mult = 1.0 + ts.upg
        self.max_hp = d["hp"] * hp_mult * lvl_mult * (defs.ELITE_HP if elite else 1.0)
        self.hp = self.max_hp
        prog = ts.progression
        if prog:
            key = str(min(5, int(d["tier"])))
            hp_bonus = ts.faction_pct * prog.get("hp_per_pct", {}).get(key, 0.0)
            self.max_hp += hp_bonus
            self.hp = self.max_hp
        self.armor = d.get("armor", 0.0)
        self.speed = d["speed"]
        a = d["atk"]
        self.atk = a
        self.range = a["range"]
        self.aim = a.get("aim")
        self.atk2 = d.get("atk2")
        self.range2 = self.atk2["range"] if self.atk2 else 0
        self.aim2 = self.atk2.get("aim") if self.atk2 else None
        self.can_air2 = self.atk2.get("air", False) if self.atk2 else False
        # 阵营成长的解锁阈值是常量，预先取出，主循环里不再逐帧查字典
        self.unlock = a.get("unlock", 0)
        self.unlock2 = self.atk2.get("unlock", 0) if self.atk2 else 0
        self.cd2 = world.rng.uniform(0.1, self.atk2["cd"]) if self.atk2 else 0.0
        self.target2 = None
        self.retarget2 = world.rng.uniform(0.0, 0.25)
        self.is_ranged = a["range"] > 60
        rmax = max(self.range, self.range2)
        self.aggro = max(rmax + 70, 230) if not self.flying else max(rmax + 90, 270)
        self.cd = world.rng.uniform(0.1, a["cd"])
        self.target = None
        self.retarget = world.rng.uniform(0.0, 0.25)
        self.lane_y = world.rng.uniform(WALK_Y0 + 90, WALK_Y1 - 90)
        self.facing = 1 if team == 0 else -1
        self.alive = True
        self.age = 0.0
        self.engaged = False
        self.slow = 0.0
        self.slow_t = 0.0
        self.stun_t = 0.0
        self.root_t = 0.0
        self.dots = None
        self.hot = 0.0
        self.hot_t = 0.0
        self.as_buff = 0.0
        self.as_t = 0.0
        self.ms_buff = 0.0
        self.ms_t = 0.0
        self.dr = 0.0
        self.dr_t = 0.0
        self.absorb = 0.0
        self.absorb_t = 0.0
        P = defs.PASSIVES
        T = defs.faction_traits(self.faction)
        self.mech = d.get("mech", False)
        # 被动参数：内置阵营来自 PASSIVES，导入阵营来自 JSON 的 traits；未给出的沿用同类默认值
        self.ooc_delay = T.get("ooc_delay", P["light_ooc_delay"])
        self.shield_delay = T.get("shield_delay", P["mech_shield_delay"])
        self.zerk_hp = T.get("berserk_hp", P["orc_berserk_hp"])
        self.zerk_as = T.get("berserk_as", P["orc_berserk_as"])
        self.zerk_ms = T.get("berserk_ms", P["orc_berserk_ms"])
        flat_shield = d.get("shield", 0.0)
        pct_shield = self.max_hp * T.get("shield", P["mech_shield"]) if self.mech else 0.0
        self.eshield_max = flat_shield + pct_shield
        if prog:
            key = str(min(5, int(d["tier"])))
            self.eshield_max += ts.faction_pct * prog.get("shield_per_pct", {}).get(key, 0.0)
        self.eshield = self.eshield_max
        self.eshield_cd = 0.0
        self.shield_period = d.get("shield_period", 0.0)
        self.shield_t = self.shield_period
        self.shield_regen = d.get("shield_regen", bool(self.mech))
        self.invuln_t = 0.0
        self.command_buff = False
        self.weapons = [[w, world.rng.uniform(0.1, w["cd"]), None, world.rng.uniform(0.0, 0.25)]
                        for w in d.get("weapons", [])]
        sk = d.get("skills")
        self.skills = [[s, world.rng.uniform(1.0, s["cd"] * 0.6)] for s in sk] if sk else None
        ab = d.get("abilities")
        self.abilities = [[s, world.rng.uniform(1.0, s["cd"] * 0.6)] for s in ab] if ab else None
        self.channel = None
        self.aura = d.get("aura")
        self.aura_t = world.rng.uniform(0, 0.5)
        self.evasion = max(d.get("evasion", 0.0), T.get("evasion", 0.0))
        self.regen = d.get("regen", 0.0)
        self.ooc = self.max_hp * T.get("ooc_regen", 0.0)
        self.thorns = d.get("thorns", 0.0)
        self.berserk = d.get("berserk", False)
        self.first = a.get("first", 0.0)
        self.struck = -1
        self.summoned = summoned
        self.elite = elite
        self.dmg_mult = dmg_mult * (defs.ELITE_DMG if elite else 1.0)
        self.kills = 0
        self.dmg_done = 0.0
        self.atk_anim = 0.0
        self.flash = 0.0
        self.can_air = a.get("air", False)
        self.prefer = d.get("prefer")
        self.undead = d.get("undead", False)
        self.reassemble = d.get("reassemble", 0.0)
        self.reborn = False
        self.last_hit_t = -99.0
        self.is_struct = False
        self.seed = world.rng.random()
        self.on_death = d.get("on_death")
        self.spawn_fx = True
        self.life_t = 0.0                       # >0 时为限时单位（倒计时结束后消散）
        self.unstoppable = d.get("unstoppable", False)
        self.giant = d["tier"] >= 5
        self.frozen_t = 0.0
        self.frozen_k = 1.0
        self.fade_upg = 0                       # 消散/阵亡时赐予本方的强化等级（先祖蛮王的“先祖之力”）


class Structure:
    __slots__ = (
        "uid", "kind", "team", "x", "y", "z", "r", "hp", "max_hp", "armor", "atk", "cd", "target",
        "alive", "invuln_t", "absorb", "flash", "is_struct", "flying", "lane", "pulse_t", "style",
        "faction", "dmg_done", "kills", "temp_t", "evasion", "name", "targetable", "range", "atk_anim",
        "destroyed_t", "facing", "last_hit_t",
    )

    def __init__(self, world, kind, team, x, y, faction, style, hp_mult=1.0, lane=None):
        self.uid = world.next_id()
        self.kind = kind
        self.team = team
        self.x = x
        self.y = y
        self.z = 0.0
        self.faction = faction
        # 保留完整塔型 key：导入阵营的塔外观由 TOWER_DRAW 自绘，模板塔型只用于行为/光效参考
        self.style = style
        self.lane = lane
        self.alive = True
        self.invuln_t = 0.0
        self.absorb = 0.0
        self.flash = 0.0
        self.is_struct = True
        self.flying = False
        self.pulse_t = 3.0
        self.dmg_done = 0.0
        self.kills = 0
        self.temp_t = 0.0
        self.evasion = 0.0
        self.targetable = True
        self.target = None
        self.atk_anim = 0.0
        self.destroyed_t = 0.0
        self.facing = 1 if team == 0 else -1
        self.last_hit_t = -99.0
        if kind in ("guard", "core"):
            base = defs.STRUCT_BASE[kind]
            self.r = base["r"]
            self.max_hp = base["hp"] * hp_mult
            self.armor = base["armor"]
            a = dict(defs.TOWER_ATK[style])
            if kind == "core":
                a["dmg"] = a["dmg"] * 1.4
                a["range"] = a["range"] + 30
                if a.get("behaviors"):
                    a["behaviors"] = [dict(b) for b in a["behaviors"]]
                    for b in a["behaviors"]:
                        if "dmg" in b:
                            b["dmg"] = b["dmg"] * 1.4
            self.atk = a
            self.name = "核心" if kind == "core" else "护卫塔"
        elif kind == "turret":
            self.r = 20
            self.max_hp = 900
            self.armor = 0.3
            self.atk = dict(kind="hitscan", proj="bullet", dmg=22, cd=0.3, range=280, air=True)
            self.name = "自动炮台"
        elif kind == "hturret":
            p = defs.ULTS["mech_bastion"]
            self.r = 26
            self.max_hp = p["turret_hp"] * hp_mult
            self.armor = 0.35
            self.atk = dict(kind="hitscan", proj="bullet", dmg=p["turret_dmg"], cd=0.35, range=340, air=True)
            self.name = "重型哨戒炮"
        else:  # rift
            self.r = 60
            self.max_hp = 1e9
            self.armor = 1.0
            self.atk = None
            self.targetable = False
            self.name = "虚空裂隙"
        self.hp = self.max_hp
        self.range = self.atk["range"] if self.atk else 0
        self.cd = world.rng.uniform(0.2, 1.0)


class Proj:
    __slots__ = (
        "kind", "team", "src", "target", "x", "y", "z", "z0", "tx", "ty", "tz", "speed", "dmg", "dtype",
        "splash", "splash_pct", "siege", "slow", "burn", "ballistic", "t", "T", "sx", "sy", "h", "alive",
        "angle", "air", "dist0", "homing", "extra", "max_targets", "splash_falloff",
    )


class Zone:
    __slots__ = ("kind", "team", "x", "y", "r", "t", "dps", "acc", "delay", "dmg", "src", "data", "alive", "t0",
                 "extra")

    def __init__(self, kind, team, x, y, r, t, dps=0.0, delay=0.0, dmg=0.0, src=None, data=None, extra=None):
        self.kind = kind
        self.team = team
        self.x = x
        self.y = y
        self.r = r
        self.t = t
        self.t0 = t
        self.dps = dps
        self.acc = 0.0
        self.delay = delay
        self.dmg = dmg
        self.src = src
        self.data = data
        self.alive = True
        self.extra = extra          # 打击附加效果：stun / knock / slow / dtype


def _clampy(y, r):
    lo = WALK_Y0 + r
    hi = WALK_Y1 - r
    return lo if y < lo else hi if y > hi else y


class World:
    def __init__(self, seed=None, mode="versus", factions=("light", "undead"), headless=False):
        self.rng = random.Random(seed)
        self.mode = mode
        self.headless = headless
        self.time = 0.0
        self._id = 0
        self.units = []
        self.structs = []
        self.projs = []
        self.zones = []
        self.corpses = []
        self.pending = []
        self.events = []
        self.emit = self.events.append
        self.teams = [TeamState(0, factions[0]), TeamState(1, factions[1])]
        self.tunits = [[], []]
        self.txs = [[], []]
        self.tstructs = [[], []]
        self.counts = [0, 0]
        self.hold_x = 1450.0   # 危机模式防守线
        self.sudden = 0.0
        self._tick = 0
        self.ults = []          # 正在进行的危机大招（sim.ults.UltRun），渲染层据此绘制持续性演出
        self.raise_fields = []  # 亡者复苏区域：区域内阵亡的敌人化为骷髅 [team, x, y, r, 剩余时间, 剩余数量]

    # ------------------------------------------------------------ 基础
    def next_id(self):
        self._id += 1
        return self._id

    def add_structure(self, kind, team, x, y, hp_mult=1.0, lane=None):
        ts = self.teams[team]
        fac = ts.faction
        style = defs.FACTIONS[fac]["tower"] if fac in defs.FACTIONS else defs.VOID["tower"]
        s = Structure(self, kind, team, x, y, fac, style, hp_mult, lane)
        self.structs.append(s)
        self.tstructs[team].append(s)
        if kind == "core":
            ts.core = s
        elif kind == "guard":
            ts.guards.append(s)
        return s

    def spawn(self, key, team, x, y, summoned=False, elite=False, hp_mult=1.0, dmg_mult=1.0, fx=True):
        u = Unit(self, key, team, x, _clampy(y, UNITS[key]["r"]), hp_mult, dmg_mult, summoned, elite)
        u.spawn_fx = fx
        self.units.append(u)
        self.counts[team] += 1
        ts = self.teams[team]
        if not summoned:
            ts.stats["spawned"] += 1
            ts.unit_stat(key)[0] += 1
        if u.tier >= 4 and not summoned:
            ts.stats["legends"] += 1
        self.emit(("spawn", u))
        return u

    # ------------------------------------------------------------ 控制效果
    def can_cc(self, u):
        """单位当前能否被控制（眩晕/定身/减速/击退）。神话单位与血怒中的部队免疫。"""
        if u.is_struct or u.unstoppable:
            return False
        return self.teams[u.team].cc_t <= 0

    def knock(self, u, dx, dy, power):
        if not self.can_cc(u):
            return
        d = _sqrt(dx * dx + dy * dy)
        if d < 1e-6:
            dx, dy, d = (1.0 if u.team == 1 else -1.0), 0.0, 1.0
        u.kbx += dx / d * power
        u.kby += dy / d * power

    def freeze(self, u, t, k=1.5):
        """冰冻：无法行动，受到的伤害×k。"""
        if not self.can_cc(u) or (u.channel is not None and u.channel.get("unstoppable")):
            return False
        if t > u.stun_t:
            u.stun_t = t
        u.frozen_t = max(u.frozen_t, t)
        u.frozen_k = k
        return True

    def root(self, u, t):
        if self.can_cc(u) and not u.flying and u.root_t < t:
            u.root_t = t

    def cleanse(self, u):
        u.stun_t = 0.0
        u.root_t = 0.0
        u.slow = 0.0
        u.slow_t = 0.0
        u.frozen_t = 0.0
        u.dots = None

    def core_shielded(self, team):
        for g in self.teams[team].guards:
            if g.alive:
                return True
        return False

    def dmg_mult(self, u):
        ts = self.teams[u.team]
        m = u.dmg_mult * (1.0 + ts.upg) * ts.stage_dmg
        if ts.dmg_t > 0:
            m *= 1.0 + ts.dmg_buff
        return m

    def upgrade(self, team, amount=1.0, overflow=False):
        """累积强化进度，满 1 升 1 级（全军生命与伤害按 defs.upgrade_bonus 提高，现有单位同步放大）。
        返回本次是否升级；已达上限时返回 False（“强化”槽据此改派基础兵种）。"""
        ts = self.teams[team]
        cap = defs.upgrade_cap()
        if cap is not None and ts.level >= cap:
            ts.upg_xp = 0.0
            return False
        ts.upg_xp += amount
        if ts.upg_xp < 0.999:
            return False
        ts.upg_xp = max(0.0, ts.upg_xp - 1.0)
        old = 1.0 + ts.upg
        ts.level += 1
        ts.upg = defs.upgrade_bonus(ts.level)
        ts.stats["upgrades"] += 1
        ratio = (1.0 + ts.upg) / old
        for u in self.units:
            if u.alive and u.team == team:
                u.max_hp *= ratio
                u.hp *= ratio
                if u.eshield_max:
                    u.eshield_max *= ratio
        self.emit(("upgrade", team, ts.level, overflow))
        return True

    # ------------------------------------------------------------ 阵营成长
    def add_faction_cost(self, team, cost):
        """把一次出兵的“费”累计到阵营成长，并即时给现有单位加生命/护盾。"""
        ts = self.teams[team]
        prog = ts.progression
        cost = float(cost or 0.0)
        if not prog or cost <= 0:
            return
        old = ts.faction_pct
        ts.faction_points += cost * prog.get("points_per_cost", 1.0)
        new = prog.get("initial_pct", 0.0) + ts.faction_points * prog.get("pct_per_point", 1.0)
        if new <= old:
            return
        delta = new - old
        ts.faction_pct = new
        hp_tab = prog.get("hp_per_pct") or {}
        sh_tab = prog.get("shield_per_pct") or {}
        for u in self.units:
            if u.alive and u.team == team:
                key = str(min(5, int(u.tier)))
                hp_add = delta * hp_tab.get(key, 0.0)
                if hp_add:
                    u.max_hp += hp_add
                    u.hp += hp_add
                sh_add = delta * sh_tab.get(key, 0.0)
                if sh_add:
                    u.eshield_max += sh_add
                    u.eshield += sh_add
        trigger = prog.get("trigger_every", 0.0)
        if trigger and prog.get("cast_all", True):
            old_n = int(old // trigger)
            new_n = int(new // trigger)
            for _ in range(max(0, new_n - old_n)):
                self.trigger_all_abilities(team)
                ts.faction_buffs += 1
        self.emit(("faction_progress", team, ts.faction_pct, ts.faction_buffs))

    def trigger_all_abilities(self, team):
        """触发该阵营所有单位的一次技能/自定义技能。"""
        for u in list(self.units):
            if not u.alive or u.team != team:
                continue
            if u.abilities:
                for ab in u.abilities:
                    if self.teams[team].faction_pct >= ab[0].get("unlock", 0) and self.cast_ability(u, ab[0]):
                        ab[1] = ab[0]["cd"]
            if u.skills:
                for sk in u.skills:
                    if self._cast(u, sk[0]):
                        sk[1] = sk[0]["cd"]

    def cast_ability(self, u, spec):
        target = spec.get("target", "enemy")
        t = u
        if target == "enemy":
            t = self._find_target_aim(u, spec.get("range", 300), True, "nearest")
            if t is None:
                return False
        elif target == "ally":
            best = None
            bf = 1.0
            for e in self.near(u.team, u.x, u.y, spec.get("range", 300)):
                f = e.hp / max(1.0, e.max_hp)
                if f < bf:
                    bf, best = f, e
            if best is None:
                return False
            t = best
        atk = dict(behaviors=spec["behaviors"], range=spec.get("range", 300), air=True)
        self._attack_behaviors(u, t, atk, 1.0)
        return True

    # ------------------------------------------------------------ 法术切换
    def switch_spell(self, team, reason=""):
        """把本队当前法术切换为 JSON 中 spell.switch.to 描述的第二套法术。"""
        ts = self.teams[team]
        sw = ts.spell_switch
        if not sw or ts.spell_alt_active:
            return False
        alt = sw.get("to") or {}
        old = ts.spell_name
        tpl = alt.get("template", "light")
        ts.spell_effect = dict(alt.get("params") or {}, template=tpl)
        ts.spell_name = alt.get("name") or "法术"
        ts.spell_desc = alt.get("desc") or ""
        ts.spell_alt_active = True
        ts.stats["spell_switch"] += 1
        self.emit(("spell_switch", team, old, ts.spell_name, reason))
        return True

    def _check_spell_switch(self, ts):
        """处理非大招触发的法术切换：time / progression / core_hp。"""
        sw = ts.spell_switch
        if not sw or ts.spell_alt_active:
            return
        on = sw.get("on")
        if on == "time":
            if self.time >= float(sw.get("at", 0.0)):
                self.switch_spell(ts.team, "time")
        elif on == "progression":
            if ts.faction_pct >= float(sw.get("pct", 0.0)):
                self.switch_spell(ts.team, "progression")
        elif on == "core_hp":
            c = ts.core
            if c is not None and c.alive and c.hp <= c.max_hp * float(sw.get("hp", 0.5)):
                self.switch_spell(ts.team, "core_hp")

    # ------------------------------------------------------------ 查询
    def _index(self):
        a = []
        b = []
        for u in self.units:
            if u.alive:
                (a if u.team == 0 else b).append(u)
        a.sort(key=_getx)
        b.sort(key=_getx)
        self.tunits[0] = a
        self.tunits[1] = b
        self.txs[0] = [u.x for u in a]
        self.txs[1] = [u.x for u in b]
        self.counts[0] = len(a)
        self.counts[1] = len(b)

    def near(self, team, x, y, R, air=True, ground=True):
        """返回 team 方在 (x,y) 半径 R 内（含体积）的存活单位。"""
        lst = self.tunits[team]
        xs = self.txs[team]
        lo = bisect_left(xs, x - R - 40)
        hi = bisect_right(xs, x + R + 40)
        out = []
        for i in range(lo, hi):
            e = lst[i]
            if not e.alive:
                continue
            if e.flying:
                if not air:
                    continue
            elif not ground:
                continue
            dx = e.x - x
            dy = e.y - y
            rr = R + e.r
            if dx * dx + dy * dy <= rr * rr:
                out.append(e)
        return out

    def near_structs(self, team, x, y, R):
        out = []
        for s in self.tstructs[team]:
            if s.alive and s.targetable:
                dx = s.x - x
                dy = s.y - y
                rr = R + s.r
                if dx * dx + dy * dy <= rr * rr:
                    out.append(s)
        return out

    def clusters(self, team, n, radius, cx=None, cr=None):
        """找出 team 方单位最密集的 n 个位置。"""
        pts = [u for u in self.units if u.alive and u.team == team]
        if cx is not None:
            pts = [u for u in pts if (u.x - cx[0]) ** 2 + (u.y - cx[1]) ** 2 <= cr * cr]
        res = []
        r2 = radius * radius
        for _ in range(n):
            if not pts:
                break
            best = None
            bests = -1
            # 采样以控制开销
            cand = pts if len(pts) <= 40 else self.rng.sample(pts, 40)
            for c in cand:
                s = 0.0
                for o in pts:
                    if (o.x - c.x) ** 2 + (o.y - c.y) ** 2 <= r2:
                        s += 1 + o.tier
                if s > bests:
                    bests = s
                    best = c
            res.append((best.x, best.y))
            pts = [o for o in pts if (o.x - best.x) ** 2 + (o.y - best.y) ** 2 > r2 * 1.6]
        return res

    def frontline(self, team):
        """返回 team 方最靠前的单位位置（没有则返回核心前方）。"""
        best = None
        sign = 1 if team == 0 else -1
        for u in self.units:
            if u.alive and u.team == team and not u.flying:
                if best is None or (u.x - best.x) * sign > 0:
                    best = u
        if best is None:
            c = self.teams[team].core
            return (c.x + sign * 160, c.y)
        return (best.x, best.y)

    # ------------------------------------------------------------ 伤害与死亡
    def deal(self, t, amount, dtype, src, team, siege=1.0, silent=False, evadable=True):
        if not t.alive or amount <= 0:
            return 0.0
        if t.is_struct:
            if t.invuln_t > 0 or not t.targetable:
                if not silent:
                    self.emit(("immune", t))
                return 0.0
            amount *= siege
            if dtype != "pure":
                amount *= 1.0 - t.armor
            ts = self.teams[t.team]
            if t.kind == "core" and self.core_shielded(t.team):
                amount *= 1.0 - defs.CORE_SHIELD
            amount *= ts.struct_taken
            if t.absorb > 0:
                a = t.absorb if t.absorb < amount else amount
                t.absorb -= a
                amount -= a
            t.hp -= amount
            t.flash = 0.12
            t.last_hit_t = self.time
            if src is not None:
                src.dmg_done += amount
                sts = self.teams[team]
                sts.stats["dmg"] += amount
                if not src.is_struct:
                    sts.unit_stat(src.key)[2] += amount
            if not silent:
                self.emit(("sdmg", t, amount))
            if t.hp <= 0:
                self._destroy(t, src, team)
            return amount
        if t.invuln_t > 0:
            return 0.0
        ev = t.evasion
        tts = self.teams[t.team]
        if tts.ev_t > 0:
            ev = min(0.75, ev + tts.ev_buff)
        if dtype == "phys" and evadable and ev > 0 and self.rng.random() < ev:
            if not silent:
                self.emit(("dodge", t))
            return 0.0
        if dtype == "phys":
            amount *= 1.0 - t.armor
        elif dtype == "magic":
            amount *= 1.0 - t.armor * 0.5
        if t.dr_t > 0:
            amount *= 1.0 - t.dr
        if t.frozen_t > 0:
            amount *= t.frozen_k
        shield_hit = False
        if t.absorb > 0:
            a = t.absorb if t.absorb < amount else amount
            t.absorb -= a
            amount -= a
            shield_hit = True
        if t.eshield_max > 0:
            t.eshield_cd = 99.0
            if t.eshield > 0:
                a = t.eshield if t.eshield < amount else amount
                t.eshield -= a
                amount -= a
                shield_hit = True
        t.hp -= amount
        t.flash = 0.1
        t.last_hit_t = self.time
        if src is not None:
            src.dmg_done += amount
            sts = self.teams[team]
            sts.stats["dmg"] += amount
            if not src.is_struct:
                sts.unit_stat(src.key)[2] += amount
                if sts.ls_t > 0 and amount > 0 and src.alive:
                    self.heal(src, amount * sts.ls_buff, None, silent=True)
        if not silent:
            self.emit(("dmg", t, amount, dtype, shield_hit))
        if t.hp <= 0:
            self._kill(t, src, team)
        return amount

    def heal(self, t, amount, src=None, silent=False):
        if not t.alive or t.is_struct:
            return 0.0
        h = t.max_hp - t.hp
        if h <= 0:
            return 0.0
        if amount < h:
            h = amount
        t.hp += h
        self.teams[t.team].stats["heal"] += h
        if not silent:
            self.emit(("heal", t, h, src))
        return h

    def _bless(self, u):
        """限时英灵离场时赐予本方强化等级。"""
        n = u.fade_upg
        if n <= 0:
            return
        u.fade_upg = 0
        for _ in range(n):
            self.upgrade(u.team, 1.0, overflow=True)
        self.emit(("bless", u.team, n, u))

    def _kill(self, u, src, team):
        u.alive = False
        u.hp = 0.0
        u.channel = None
        u.frozen_t = 0.0
        self._bless(u)
        ts = self.teams[u.team]
        ts.stats["deaths"] += 1
        if not u.summoned and not u.giant:
            ts.deaths.append((self.time, u.key, u.x, u.y))
            if len(ts.deaths) > 160:
                del ts.deaths[:40]
        for f in self.raise_fields:
            if f[0] != u.team and f[5] > 0 and f[4] > 0 and u.d["art"] not in ("larva",) and not u.giant:
                dx = u.x - f[1]
                dy = u.y - f[2]
                if dx * dx + dy * dy <= f[3] * f[3]:
                    f[5] -= 1
                    risen_key = defs.faction_role(self.teams[f[0]].faction, "m1") or "undead_m1"
                    self.pending.append([self.time + 0.9, "risen", risen_key, f[0], u.x, u.y])
                    self.emit(("risen_mark", u.x, u.y))
                    break
        ks = self.teams[team]
        ks.stats["kills"] += 1
        if src is not None:
            src.kills += 1
            if not src.is_struct:
                ks.unit_stat(src.key)[1] += 1
                if src.giant:
                    ks.stats["ult_kills"] += 1
            elif src.kind == "core" and ks.ult_time is not None and self.time - ks.ult_time < 15.0:
                ks.stats["ult_kills"] += 1
        self.emit(("death", u, src))
        if not u.mech and u.d["art"] not in ("skeleton", "skelarcher", "larva"):
            self.corpses.append([u.x, u.y, 12.0, u.key, u.team])
        if u.reassemble and not u.reborn and not u.summoned and self.rng.random() < u.reassemble:
            self.pending.append([self.time + 2.2, "reassemble", u.key, u.team, u.x, u.y])
            self.emit(("bones", u))
        od = u.on_death
        if od and od["kind"] == "poison":
            self.zones.append(Zone("poison", u.team, u.x, u.y, od["r"], od["t"], dps=od["dps"], src=None))
            self.emit(("poison_burst", u.x, u.y, od["r"]))

    def _destroy(self, s, src, team):
        s.alive = False
        s.hp = 0.0
        s.destroyed_t = self.time
        if s.kind in ("guard", "core"):
            self.teams[team].stats["structs"] += 1
        if src is not None:
            src.kills += 1
        self.emit(("destroyed", s, src))
        # 余波：周围敌方单位被冲击
        for e in self.near(1 - s.team, s.x, s.y, 140):
            if self.can_cc(e):
                e.kbx += (e.x - s.x) * 3
                e.kby += (e.y - s.y) * 3

    def convert_enemy(self, u, team, hp_pct=0.8, max_tier=4):
        """重铸：移除一个敌方单位，并在原处重构为我方同兵种（永久转化，不是限时魅惑）。

        返回新单位；不满足条件（建筑/神话/超过 tier 上限/人口满）时返回 None。
        被转化单位不进入阵亡统计，也不触发亡语/复活/头颅等死亡流程。
        """
        if u is None or not u.alive or u.is_struct or u.team == team:
            return None
        if u.tier > max_tier or u.unstoppable:
            return None
        if self.counts[team] >= defs.UNIT_CAP + 20:
            return None
        fac = self.teams[team].faction
        role = u.d.get("role", "")
        key = defs.faction_role(fac, role)
        if not key:
            # 异形/特殊兵种没有同名 role 时，按 tier 落到本阵营对应兵种
            role = {1: "r1", 2: "t2a", 3: "t3", 4: "t4"}.get(int(u.tier), "t4")
            key = defs.faction_role(fac, role)
        if not key:
            return None
        old_team = u.team
        # 先把旧单位从战场状态中摘掉，再清理所有指向它的目标引用，
        # 避免转换后出现“友军继续锁定它 / 飞行中的旧阵营炮弹继续打它”的怪事。
        u.alive = False
        u.hp = 0.0
        u.channel = None
        self.counts[old_team] = max(0, self.counts[old_team] - 1)
        self.teams[old_team].stats["lost"] += 1
        self.teams[team].stats["converted"] += 1
        for o in self.units:
            if o is u:
                continue
            if o.target is u:
                o.target = None
            if o.target2 is u:
                o.target2 = None
            if o.weapons:
                for w in o.weapons:
                    if w[2] is u:
                        w[2] = None
            ch = o.channel
            if ch is not None and ch.get("target") is u:
                o.channel = None
        for s in self.structs:
            if s.target is u:
                s.target = None
        for p in self.projs:
            if p.target is u:
                p.target = None
                p.homing = False
            if p.src is u:
                p.team = team
        for z in self.zones:
            if z.src is u:
                z.team = team
        hp_pct = max(0.05, min(1.0, float(hp_pct)))
        new = self.spawn(key, team, u.x, u.y, summoned=True, fx=False)
        new.hp = max(1.0, new.max_hp * hp_pct)
        new.facing = u.facing or (1 if team == 0 else -1)
        new.lane_y = u.lane_y
        new.age = u.age
        self.emit(("convert", u, new, old_team, team))
        return new

    # ------------------------------------------------------------ 攻击
    def attack(self, a_ent, t, atk, mult):
        if atk.get("behaviors"):
            self._attack_behaviors(a_ent, t, atk, mult)
            return
        kind = atk["kind"]
        team = a_ent.team
        dtype = atk.get("dtype", "phys")
        siege = atk.get("siege", 1.0)
        dmg = atk["dmg"] * mult
        a_ent.atk_anim = 0.25
        if t.x != a_ent.x:
            a_ent.facing = 1 if t.x > a_ent.x else -1
        if kind == "melee":
            if a_ent.first and a_ent.struck != t.uid:
                a_ent.struck = t.uid
                dmg *= a_ent.first
                self.emit(("pounce", a_ent, t))
            dealt = self.deal(t, dmg, dtype, a_ent, team, siege)
            self.emit(("melee", a_ent, t, dmg))
            cr = atk.get("cleave_r")
            if cr:
                cp = atk.get("cleave_pct", 0.5)
                for e in self.near(t.team, t.x, t.y, cr, air=a_ent.can_air if not a_ent.is_struct else True):
                    if e is not t:
                        self.deal(e, dmg * cp, dtype, a_ent, team, siege, silent=True)
                self.emit(("cleave", a_ent, t, cr))
            if not t.is_struct and t.thorns > 0 and dealt > 0 and not a_ent.is_struct:
                self.deal(a_ent, dealt * t.thorns, "pure", t, t.team, silent=True)
                self.emit(("thorns", t, a_ent))
            sl = atk.get("slow")
            if sl and not t.is_struct:
                self.apply_slow(t, sl[0], sl[1])
        elif kind == "proj":
            n = atk.get("multishot", 1)
            targets = [t]
            if n > 1:
                others = self.near(1 - team, a_ent.x, a_ent.y, atk["range"] + 10, air=atk.get("air", False))
                others.sort(key=lambda e: (e.x - a_ent.x) ** 2 + (e.y - a_ent.y) ** 2)
                for e in others:
                    if len(targets) >= n:
                        break
                    if e is not t:
                        targets.append(e)
            for tt in targets:
                self._fire(a_ent, tt, atk, dmg)
            self.emit(("shoot", a_ent, atk["proj"]))
        elif kind == "hitscan":
            self.deal(t, dmg, dtype, a_ent, team, siege)
            self.emit(("tracer", a_ent, t, atk["proj"]))
        elif kind == "beam":
            self.deal(t, dmg, dtype, a_ent, team, siege)
            sp = atk.get("splash", 0)
            if sp:
                for e in self.near(t.team, t.x, t.y, sp):
                    if e is not t:
                        self.deal(e, dmg * 0.5, dtype, a_ent, team, siege, silent=True)
            self.emit(("beam", a_ent, t, atk["proj"]))
        elif kind == "chain":
            hit = [t]
            pts = [(a_ent.x, a_ent.y - (40 if a_ent.is_struct else a_ent.z + a_ent.r)), (t.x, t.y - t.z)]
            self.deal(t, dmg, dtype, a_ent, team, siege)
            cur = t
            jr = atk.get("jump_r", 120)
            for _ in range(atk.get("jumps", 2)):
                dmg *= atk.get("falloff", 0.8)
                best = None
                bd = 1e18
                for e in self.near(1 - team, cur.x, cur.y, jr):
                    if e in hit:
                        continue
                    dd = (e.x - cur.x) ** 2 + (e.y - cur.y) ** 2
                    if dd < bd:
                        bd = dd
                        best = e
                if best is None:
                    break
                self.deal(best, dmg, dtype, a_ent, team, siege, silent=False)
                hit.append(best)
                pts.append((best.x, best.y - best.z))
                cur = best
            self.emit(("chain", pts, atk["proj"], team))
        elif kind == "cone":
            ang = _atan2(t.y - a_ent.y, t.x - a_ent.x)
            half = math.radians(atk.get("angle", 30)) * 0.5
            rng_ = atk["range"] + a_ent.r
            air = atk.get("air", False)
            sl = atk.get("slow")
            bu = atk.get("burn")
            victims = self.near(1 - team, a_ent.x, a_ent.y, rng_ + 10, air=air)
            if t.is_struct:
                victims.append(t)
            for e in victims:
                dx = e.x - a_ent.x
                dy = e.y - a_ent.y
                dist = _sqrt(dx * dx + dy * dy)
                if dist - e.r > rng_:
                    continue
                if dist > 1e-3:
                    da = _atan2(dy, dx) - ang
                    while da > math.pi:
                        da -= 2 * math.pi
                    while da < -math.pi:
                        da += 2 * math.pi
                    tol = half + math.atan2(e.r, dist)
                    if abs(da) > tol:
                        continue
                self.deal(e, dmg, dtype, a_ent, team, siege, silent=(e is not t))
                if not e.is_struct:
                    if sl:
                        self.apply_slow(e, sl[0], sl[1])
                    if bu:
                        self.add_dot(e, bu[0], bu[1], a_ent)
            self.emit(("cone", a_ent, ang, rng_, atk["proj"]))
        elif kind == "artillery":
            self._lob(a_ent, t, atk, dmg)
            self.emit(("shoot", a_ent, atk["proj"]))

    def _attack_behaviors(self, a, t, atk, mult):
        """执行 JSON 自定义攻击：按 behaviors 顺序组合多种攻击组件。"""
        a.atk_anim = 0.25
        if t is not None and t.x != a.x:
            a.facing = 1 if t.x > a.x else -1
        team = a.team
        for b in atk.get("behaviors", []):
            if t is not None and not t.alive and b["type"] not in ("heal", "buff", "spawn", "zone", "shield"):
                break
            typ = b["type"]
            dmg = b.get("dmg", 0.0) * mult
            if typ == "projectile":
                self._b_projectile(a, t, atk, b, dmg)
            elif typ == "hitscan":
                self._b_hitscan(a, t, b, dmg)
            elif typ == "melee":
                self._b_melee(a, t, b, dmg)
            elif typ == "beam":
                self._b_beam(a, t, b, dmg)
            elif typ == "chain":
                self._b_chain(a, t, b, dmg)
            elif typ == "cone":
                self._b_cone(a, t, atk, b, dmg)
            elif typ == "heal":
                px, py = (a.x, a.y) if b.get("at", "self") == "self" else (t.x, t.y)
                for e in self.near(team, px, py, b["radius"]):
                    self.heal(e, b["amount"], a)
            elif typ == "buff":
                if b.get("at", "team") == "self":
                    e = t
                    e.as_buff = max(e.as_buff if e.as_t > 0 else 0.0, b.get("as", 0.0))
                    e.as_t = max(e.as_t, b["t"])
                    e.ms_buff = max(e.ms_buff if e.ms_t > 0 else 0.0, b.get("ms", 0.0))
                    e.ms_t = max(e.ms_t, b["t"])
                else:
                    ts = self.teams[team]
                    ts.as_buff = max(ts.as_buff if ts.as_t > 0 else 0.0, b.get("as", 0.0))
                    ts.as_t = max(ts.as_t, b["t"])
                    ts.ms_buff = max(ts.ms_buff if ts.ms_t > 0 else 0.0, b.get("ms", 0.0))
                    ts.ms_t = max(ts.ms_t, b["t"])
                    ts.dmg_buff = max(ts.dmg_buff if ts.dmg_t > 0 else 0.0, b.get("dmg_buff", 0.0))
                    ts.dmg_t = max(ts.dmg_t, b["t"])
            elif typ == "shield":
                self._b_shield(t, b)
            elif typ == "spawn":
                key = defs.FACTIONS[a.faction]["roles"].get(b["role"])
                if key:
                    px, py = (a.x, a.y) if b.get("at", "self") == "self" else (t.x, t.y)
                    for i in range(b["n"]):
                        ang = i * math.tau / max(1, b["n"])
                        self.spawn(key, team, px + math.cos(ang) * b["radius"],
                                   py + math.sin(ang) * b["radius"], summoned=True)
            elif typ == "zone":
                px, py = (a.x, a.y) if b.get("at", "target") == "self" else (t.x, t.y)
                self.zones.append(Zone(b["zone"], team, px, py, b["r"], b["t"], dps=b["dps"], src=a))
        if t is not None and t.x != a.x:
            a.facing = 1 if t.x > a.x else -1

    def _b_shield(self, u, b):
        if u is None or not u.alive:
            return
        amount = b.get("amount", 0.0)
        pct = b.get("pct", 0.75)
        mode = b.get("mode", "restore")
        if mode == "set":
            u.eshield_max = max(u.eshield_max, amount)
            u.eshield = u.eshield_max
        elif mode == "add":
            if u.eshield_max <= 0:
                u.eshield_max = amount
            u.eshield = min(u.eshield_max, u.eshield + amount)
        else:
            if u.eshield_max <= 0:
                u.eshield_max = amount or u.max_hp * pct
                u.eshield = u.eshield_max
            else:
                u.eshield = min(u.eshield_max, u.eshield + u.eshield_max * pct)

    def _b_status(self, e, b, a):
        if e is None or not e.alive or e.is_struct:
            return
        if b.get("stun"):
            self.stun(e, b["stun"])
        if b.get("root"):
            self.root(e, b["root"])
        if b.get("slow"):
            self.apply_slow(e, b["slow"][0], b["slow"][1])
        if b.get("burn"):
            self.add_dot(e, b["burn"][0], b["burn"][1], a)
        if b.get("knock"):
            dx, dy = e.x - a.x, e.y - a.y
            self.knock(e, dx, dy, b["knock"])

    def _b_projectile(self, a, t, atk, b, dmg):
        count = b.get("count", 1)
        targets = [t]
        if count > 1:
            others = self.near(1 - a.team, a.x, a.y, atk["range"] + 20, air=atk["air"])
            others.sort(key=lambda e: (e.x - a.x) ** 2 + (e.y - a.y) ** 2)
            for e in others:
                if len(targets) >= count:
                    break
                if e is not t:
                    targets.append(e)
        for i in range(count):
            tt = targets[i % len(targets)]
            if b["motion"] == "ballistic":
                fake = dict(proj=b["proj"], dtype=b.get("dtype", "phys"), splash=b["splash"],
                            splash_pct=b["splash_pct"], siege=b.get("siege", 1.0), slow=b.get("slow"),
                            burn=b.get("burn"), flight=b["flight"], air=atk["air"],
                            max_targets=b.get("max_targets", 0),
                            splash_falloff=b.get("splash_falloff", 1.0))
                p = self._lob(a, tt, fake, dmg)
                p.extra = b.get("on_hit")
            else:
                p = Proj()
                p.kind = b["proj"]
                p.team = a.team
                p.src = a
                p.target = tt
                p.x = a.x + a.facing * (a.r * 0.6 if not a.is_struct else 0)
                p.y = a.y
                p.z0 = 70.0 if (a.is_struct and a.kind == "core") else (56.0 if a.is_struct else a.z + a.r * 0.9)
                p.z = p.z0
                p.tx = tt.x
                p.ty = tt.y
                p.tz = tt.z + (tt.r * 0.6 if not tt.is_struct else 30)
                p.speed = b["speed"]
                p.dmg = dmg
                p.dtype = b.get("dtype", "phys")
                p.splash = b["splash"]
                p.splash_pct = b["splash_pct"]
                p.siege = b.get("siege", 1.0)
                p.slow = b.get("slow")
                p.burn = b.get("burn")
                p.max_targets = b.get("max_targets", 0)
                p.splash_falloff = b.get("splash_falloff", 0.6)
                p.ballistic = False
                p.t = 0.0
                p.T = 0.0
                p.sx, p.sy = p.x, p.y
                p.h = 0.0
                p.alive = True
                p.air = atk["air"]
                p.angle = 0.0
                p.dist0 = max(1.0, _sqrt((p.tx - p.x) ** 2 + (p.ty - p.y) ** 2))
                p.homing = b["motion"] == "homing"
                p.extra = b.get("on_hit")
                self.projs.append(p)
            self.emit(("shoot", a, b["proj"]))

    def _b_melee(self, a, t, b, dmg):
        dtype = b.get("dtype", "phys")
        siege = b.get("siege", 1.0)
        dealt = self.deal(t, dmg, dtype, a, a.team, siege)
        self.emit(("melee", a, t, dmg))
        cr = b.get("cleave_r", 0)
        if cr:
            for e in self.near(t.team, t.x, t.y, cr, air=a.can_air if not a.is_struct else True):
                if e is not t:
                    self.deal(e, dmg * b.get("cleave_pct", 0.5), dtype, a, a.team, siege, silent=True)
            self.emit(("cleave", a, t, cr))
        if not t.is_struct and t.thorns > 0 and dealt > 0 and not a.is_struct:
            self.deal(a, dealt * t.thorns, "pure", t, t.team, silent=True)
            self.emit(("thorns", t, a))
        self._b_status(t, b, a)

    def _b_hitscan(self, a, t, b, dmg):
        dtype = b.get("dtype", "phys")
        siege = b.get("siege", 1.0)
        for _ in range(b.get("count", 1)):
            if not t.alive:
                break
            self.deal(t, dmg, dtype, a, a.team, siege)
        self._b_status(t, b, a)
        self.emit(("tracer", a, t, b.get("proj", "bullet")))

    def _b_beam(self, a, t, b, dmg):
        dtype = b.get("dtype", "phys")
        siege = b.get("siege", 1.0)
        pierce = b.get("pierce", 1)
        if pierce > 1:
            dx, dy = t.x - a.x, t.y - a.y
            L = max(1.0, _sqrt(dx * dx + dy * dy))
            ux, uy = dx / L, dy / L
            width = b.get("width", 20)
            hit = []
            for e in self.near(1 - a.team, a.x, a.y, L + 60, air=True):
                ex, ey = e.x - a.x, e.y - a.y
                proj = ex * ux + ey * uy
                if proj < -e.r or proj > L + e.r:
                    continue
                if abs(ex * uy - ey * ux) <= width * 0.5 + e.r:
                    hit.append((proj, e))
            if t.is_struct and t not in [e for _, e in hit]:
                hit.append((L, t))
            hit.sort(key=lambda x: x[0])
            for _, e in hit[:pierce]:
                self.deal(e, dmg, dtype, a, a.team, siege)
                self._b_status(e, b, a)
            self.emit(("beam", a, t, b.get("proj", "beam")))
            return
        self.deal(t, dmg, dtype, a, a.team, siege)
        sp = b.get("splash", 0)
        if sp:
            for e in self.near(t.team, t.x, t.y, sp):
                if e is not t:
                    self.deal(e, dmg * 0.5, dtype, a, a.team, siege, silent=True)
        self._b_status(t, b, a)
        self.emit(("beam", a, t, b.get("proj", "beam")))

    def _b_chain(self, a, t, b, dmg):
        dtype = b.get("dtype", "phys")
        siege = b.get("siege", 1.0)
        hit = [t]
        pts = [(a.x, a.y - (40 if a.is_struct else a.z + a.r)), (t.x, t.y - t.z)]
        self.deal(t, dmg, dtype, a, a.team, siege)
        self._b_status(t, b, a)
        cur = t
        for _ in range(b.get("jumps", 2)):
            dmg *= b.get("falloff", 0.8)
            best, bd = None, 1e18
            for e in self.near(1 - a.team, cur.x, cur.y, b.get("jump_r", 120)):
                if e in hit:
                    continue
                dd = (e.x - cur.x) ** 2 + (e.y - cur.y) ** 2
                if dd < bd:
                    bd, best = dd, e
            if best is None:
                break
            self.deal(best, dmg, dtype, a, a.team, siege)
            self._b_status(best, b, a)
            hit.append(best)
            pts.append((best.x, best.y - best.z))
            cur = best
        self.emit(("chain", pts, b.get("proj", "tesla"), a.team))

    def _b_cone(self, a, t, atk, b, dmg):
        dtype = b.get("dtype", "phys")
        siege = b.get("siege", 1.0)
        ang = _atan2(t.y - a.y, t.x - a.x)
        half = math.radians(b.get("angle", 60)) * 0.5
        rng_ = atk["range"] + a.r
        victims = self.near(1 - a.team, a.x, a.y, rng_ + 10, air=atk["air"])
        if t.is_struct:
            victims.append(t)
        for e in victims:
            dx, dy = e.x - a.x, e.y - a.y
            dist = _sqrt(dx * dx + dy * dy)
            if dist - e.r > rng_:
                continue
            if dist > 1e-3:
                da = _atan2(dy, dx) - ang
                while da > math.pi:
                    da -= 2 * math.pi
                while da < -math.pi:
                    da += 2 * math.pi
                if abs(da) > half + math.atan2(e.r, dist):
                    continue
            self.deal(e, dmg, dtype, a, a.team, siege, silent=(e is not t))
            self._b_status(e, b, a)
        self.emit(("cone", a, ang, rng_, b.get("proj", "flame")))

    def _fire(self, a_ent, t, atk, dmg):
        p = Proj()
        p.kind = atk["proj"]
        p.team = a_ent.team
        p.src = a_ent
        p.target = t
        p.x = a_ent.x + a_ent.facing * (a_ent.r * 0.6 if not a_ent.is_struct else 0)
        p.y = a_ent.y
        if a_ent.is_struct:
            p.z0 = 70.0 if a_ent.kind == "core" else 56.0
        else:
            p.z0 = a_ent.z + a_ent.r * 0.9
        p.z = p.z0
        p.tx = t.x
        p.ty = t.y
        p.tz = t.z + (t.r * 0.6 if not t.is_struct else 30)
        p.speed = atk.get("pspeed", 500)
        p.dmg = dmg
        p.dtype = atk.get("dtype", "phys")
        p.splash = atk.get("splash", 0)
        p.splash_pct = 0.6
        p.siege = atk.get("siege", 1.0)
        p.max_targets = 0
        p.splash_falloff = 0.6
        p.slow = atk.get("slow")
        p.burn = atk.get("burn")
        p.ballistic = False
        p.alive = True
        p.air = atk.get("air", False)
        p.angle = _atan2(t.y - p.y, t.x - p.x)
        p.dist0 = max(1.0, _sqrt((t.x - p.x) ** 2 + (t.y - p.y) ** 2))
        p.t = 0.0
        p.homing = True
        p.extra = None
        self.projs.append(p)

    def _lob(self, a_ent, t, atk, dmg):
        p = Proj()
        p.kind = atk["proj"]
        p.team = a_ent.team
        p.src = a_ent
        p.target = t if t.is_struct else None
        T = atk.get("flight", 1.0)
        if t.is_struct:
            tx = t.x
            ty = t.y
        else:
            tx = t.x + t.vx * T * 0.8
            ty = t.y + t.vy * T * 0.8
        p.sx = p.x = a_ent.x
        p.sy = p.y = a_ent.y
        p.tx = tx
        p.ty = ty
        p.z0 = 60.0 if a_ent.is_struct else a_ent.r
        p.z = p.z0
        p.tz = 0.0
        p.T = T
        p.t = 0.0
        p.h = 90 + 0.25 * _sqrt((tx - p.x) ** 2 + (ty - p.y) ** 2)
        p.speed = 0
        p.dmg = dmg
        p.dtype = atk.get("dtype", "phys")
        p.splash = atk.get("splash", 60)
        p.splash_pct = atk.get("splash_pct", 1.0)
        p.siege = atk.get("siege", 1.0)
        p.max_targets = atk.get("max_targets", 0)
        p.splash_falloff = atk.get("splash_falloff", 0.6)
        p.slow = atk.get("slow")
        p.burn = atk.get("burn")
        p.ballistic = True
        p.alive = True
        p.air = atk.get("air", False)
        p.angle = 0.0
        p.dist0 = 1.0
        p.homing = False
        p.extra = None
        self.projs.append(p)
        return p

    def apply_slow(self, u, pct, t):
        if not self.can_cc(u):
            return
        if pct >= u.slow:
            u.slow = pct
        if t > u.slow_t:
            u.slow_t = t

    def add_dot(self, u, dps, t, src):
        if u.dots is None:
            u.dots = []
        for d in u.dots:
            if d[2] is src:
                d[1] = t
                d[0] = max(d[0], dps)
                return
        u.dots.append([dps, t, src])

    def stun(self, u, t):
        if u.channel is not None and u.channel.get("unstoppable"):
            return
        if not self.can_cc(u):
            return
        if t > u.stun_t:
            u.stun_t = t
        self.emit(("stunned", u))

    # ------------------------------------------------------------ 主循环
    def step(self, dt):
        self.time += dt
        self._tick += 1
        self._index()
        if self.zones:
            self._update_zones(dt)
        if self.ults:
            for r in self.ults:
                r.update(dt)
            self.ults = [r for r in self.ults if not r.done]
        if self.raise_fields:
            for f in self.raise_fields:
                f[4] -= dt
            self.raise_fields = [f for f in self.raise_fields if f[4] > 0 and f[5] > 0]
        # 每帧交替正/反向更新，消除先手优势
        order = self.units if self._tick & 1 else reversed(self.units)
        for u in order:
            if u.alive:
                self._update_unit(u, dt)
        self._separate(dt)
        sorder = self.structs if self._tick & 1 else reversed(self.structs)
        for s in sorder:
            if s.alive:
                self._update_struct(s, dt)
        for p in self.projs:
            if p.alive:
                self._update_proj(p, dt)
        for ts in self.teams:
            if ts.as_t > 0:
                ts.as_t -= dt
            if ts.ms_t > 0:
                ts.ms_t -= dt
            if ts.dmg_t > 0:
                ts.dmg_t -= dt
            if ts.crisis_t > 0:
                ts.crisis_t -= dt
            if ts.ult_cd > 0:
                ts.ult_cd -= dt
            if ts.ls_t > 0:
                ts.ls_t -= dt
            if ts.cc_t > 0:
                ts.cc_t -= dt
            if ts.ev_t > 0:
                ts.ev_t -= dt
            if ts.corrode_t > 0:
                ts.corrode_t -= dt
                if ts.corrode_t <= 0:
                    ts.struct_taken = 1.0
            self._check_spell_switch(ts)
        if self.pending:
            self._update_pending()
        if self.corpses:
            for c in self.corpses:
                c[2] -= dt
            self.corpses = [c for c in self.corpses if c[2] > 0]
        self.units = [u for u in self.units if u.alive]
        self.projs = [p for p in self.projs if p.alive]
        if self.zones:
            self.zones = [z for z in self.zones if z.alive]
        if self.headless:
            self.events.clear()

    def _update_pending(self):
        keep = []
        for p in self.pending:
            if p[0] <= self.time:
                if p[1] == "reassemble":
                    if self.counts[p[3]] < defs.UNIT_CAP + 10:
                        u = self.spawn(p[2], p[3], p[4], p[5], summoned=True, fx=False)
                        u.reborn = True
                        u.hp = u.max_hp * 0.6
                        self.emit(("reassembled", u))
                elif p[1] == "spawn":
                    self.spawn(p[2], p[3], p[4], p[5], **p[6])
                elif p[1] == "risen":
                    if self.counts[p[3]] < defs.UNIT_CAP + 60:
                        u = self.spawn(p[2], p[3], p[4], p[5], summoned=True, fx=False)
                        self.emit(("risen", u))
            else:
                keep.append(p)
        self.pending = keep

    # ------------------------------------------------------------ 单位
    def _update_unit(self, u, dt):
        u.age += dt
        if u.life_t > 0:
            u.life_t -= dt
            if u.life_t <= 0:
                # 限时单位消散（不计入击杀/阵亡）
                u.alive = False
                u.hp = 0.0
                u.channel = None
                self._bless(u)
                self.emit(("fade", u))
                return
        if u.frozen_t > 0:
            u.frozen_t -= dt
        if u.atk_anim > 0:
            u.atk_anim -= dt
        if u.flash > 0:
            u.flash -= dt
        if u.slow_t > 0:
            u.slow_t -= dt
            if u.slow_t <= 0:
                u.slow = 0.0
        if u.root_t > 0:
            u.root_t -= dt
        if u.as_t > 0:
            u.as_t -= dt
        if u.ms_t > 0:
            u.ms_t -= dt
        if u.dr_t > 0:
            u.dr_t -= dt
        if u.absorb_t > 0:
            u.absorb_t -= dt
            if u.absorb_t <= 0:
                u.absorb = 0.0
        if u.invuln_t > 0:
            u.invuln_t -= dt
        if u.dots:
            for d in u.dots:
                d[1] -= dt
                self.deal(u, d[0] * dt, "pure", d[2] if (d[2] is not None and d[2].alive) else None,
                          1 - u.team, silent=True)
            if not u.alive:
                return
            u.dots = [d for d in u.dots if d[1] > 0] or None
        if u.hot_t > 0:
            u.hot_t -= dt
            self.heal(u, u.hot * dt, silent=True)
        if u.hp < u.max_hp:
            rg = u.regen
            if u.ooc and self.time - u.last_hit_t > u.ooc_delay:
                rg += u.ooc
            if rg > 0:
                u.hp += rg * dt
                if u.hp > u.max_hp:
                    u.hp = u.max_hp
        if u.shield_period > 0:
            u.shield_t -= dt
            if u.shield_t <= 0:
                u.shield_t = u.shield_period
                if u.eshield_max > 0:
                    u.eshield = u.eshield_max
        if u.eshield_max > 0 and u.shield_regen:
            if u.eshield_cd > 0:
                if u.eshield_cd > u.shield_delay:
                    u.eshield_cd = u.shield_delay
                u.eshield_cd -= dt
            elif u.eshield < u.eshield_max:
                u.eshield = min(u.eshield_max, u.eshield + u.eshield_max * dt * 0.5)
        if u.kbx or u.kby:
            u.x += u.kbx * dt
            u.y += u.kby * dt
            k = 1.0 - 9.0 * dt
            u.kbx *= k
            u.kby *= k
            if abs(u.kbx) < 2 and abs(u.kby) < 2:
                u.kbx = u.kby = 0.0
        if u.aura is not None:
            u.aura_t -= dt
            if u.aura_t <= 0:
                u.aura_t = 0.5
                self._apply_aura(u)
        if u.channel is not None:
            self._update_channel(u, dt)
            return
        if u.stun_t > 0:
            u.stun_t -= dt
            u.vx = u.vy = 0.0
            u.engaged = False
            return
        if u.skills is not None:
            for sk in u.skills:
                sk[1] -= dt
                if sk[1] <= 0:
                    if self._cast(u, sk[0]):
                        sk[1] = sk[0]["cd"]
                    else:
                        sk[1] = 0.35
                    if u.channel is not None:
                        return
        if u.abilities:
            ts = self.teams[u.team]
            for ab in u.abilities:
                ab[1] -= dt
                if ab[1] <= 0:
                    ok = ts.faction_pct >= ab[0].get("unlock", 0) and self.cast_ability(u, ab[0])
                    ab[1] = ab[0]["cd"] if ok else 0.35
                    if u.channel is not None:
                        return

        ts = self.teams[u.team]
        asm = 1.0
        msm = 1.0 - u.slow
        if u.as_t > 0:
            asm += u.as_buff
        if u.ms_t > 0:
            msm += u.ms_buff
        if ts.as_t > 0:
            asm += ts.as_buff
        if ts.ms_t > 0:
            msm += ts.ms_buff
        if u.berserk and u.hp < u.max_hp * u.zerk_hp:
            asm += u.zerk_as
            msm += u.zerk_ms
        if u.cd > 0:
            u.cd -= dt * asm

        t = u.target
        if t is not None and not t.alive:
            t = u.target = None
        u.retarget -= dt
        if u.retarget <= 0 or t is None:
            u.retarget = 0.3 + self.rng.random() * 0.15
            keep = False
            if t is not None and not t.is_struct:
                dx = t.x - u.x
                dy = t.y - u.y
                if _sqrt(dx * dx + dy * dy) - u.r - t.r <= u.range + 4:
                    keep = True
            if not keep:
                t = u.target = self._pick_target(u)

        sp = u.speed * msm
        if u.root_t > 0:
            sp = 0.0
        u.engaged = False
        if t is not None:
            dx = t.x - u.x
            dy = t.y - u.y
            dist = _sqrt(dx * dx + dy * dy)
            edge = dist - u.r - t.r
            if edge <= u.range:
                u.vx = u.vy = 0.0
                u.engaged = True
                if dx:
                    u.facing = 1 if dx > 0 else -1
                if u.cd <= 0 and self.teams[u.team].faction_pct >= u.unlock:
                    self.attack(u, t, u.atk, self.dmg_mult(u))
                    u.cd += u.atk["cd"]
                    if u.cd < 0:
                        u.cd = 0.0
                self._secondary(u, dt, asm)
                self._update_extra_weapons(u, dt, asm)
                return
            if edge > u.aggro * 1.6:
                u.target = None
            if dist > 0:
                u.vx = dx / dist * sp
                u.vy = dy / dist * sp
        else:
            if u.cd < 0:
                u.cd = 0.0
            tx, ty = self._march(u)
            dx = tx - u.x
            dy = ty - u.y
            dist = _sqrt(dx * dx + dy * dy)
            if dist > 6:
                u.vx = dx / dist * sp
                u.vy = dy / dist * sp
            else:
                u.vx = u.vy = 0.0
        if u.vx:
            u.facing = 1 if u.vx > 0 else -1
        u.x += u.vx * dt
        u.y += u.vy * dt
        self._secondary(u, dt, asm)
        self._update_extra_weapons(u, dt, asm)

    def _secondary(self, u, dt, asm):
        """副武器：独立冷却/射程/选敌，在移动或主武器交战时都可开火。"""
        if u.atk2 is None:
            return
        if self.teams[u.team].faction_pct < u.unlock2:
            return
        u.cd2 -= dt * asm
        if u.cd2 < 0:
            u.cd2 = 0.0
        u.retarget2 -= dt
        t2 = u.target2
        if t2 is not None and not t2.alive:
            t2 = u.target2 = None
        if t2 is None or u.retarget2 <= 0:
            u.retarget2 = 0.3 + self.rng.random() * 0.15
            keep = False
            if t2 is not None:
                dx = t2.x - u.x
                dy = t2.y - u.y
                if _sqrt(dx * dx + dy * dy) - u.r - t2.r <= u.range2 + 4:
                    keep = True
            if not keep:
                t2 = u.target2 = self._find_target2(u)
        if t2 is None:
            return
        dx = t2.x - u.x
        dy = t2.y - u.y
        if _sqrt(dx * dx + dy * dy) - u.r - t2.r <= u.range2 and u.cd2 <= 0:
            self.attack(u, t2, u.atk2, self.dmg_mult(u))
            u.cd2 += u.atk2["cd"]
            if u.cd2 < 0:
                u.cd2 = 0.0

    def _update_extra_weapons(self, u, dt, asm):
        if not u.weapons:
            return
        ts = self.teams[u.team]
        for w in u.weapons:
            spec = w[0]
            if ts.faction_pct < spec.get("unlock", 0):
                continue
            w[1] -= dt * asm
            if w[1] < 0:
                w[1] = 0.0
            w[3] -= dt
            t = w[2]
            if t is not None and not t.alive:
                t = w[2] = None
            rng = spec["range"]
            can_air = spec.get("air", True)
            if t is None or w[3] <= 0:
                w[3] = 0.3 + self.rng.random() * 0.2
                keep = False
                if t is not None:
                    dx, dy = t.x - u.x, t.y - u.y
                    if _sqrt(dx * dx + dy * dy) - u.r - t.r <= rng + 4:
                        keep = True
                if not keep:
                    t = w[2] = self._find_target_aim(u, rng, can_air, spec.get("aim") or "nearest")
            if t is None:
                continue
            dx, dy = t.x - u.x, t.y - u.y
            if _sqrt(dx * dx + dy * dy) - u.r - t.r <= rng and w[1] <= 0:
                self.attack(u, t, spec, self.dmg_mult(u))
                w[1] += spec["cd"]
                if w[1] < 0:
                    w[1] = 0.0

    def _march(self, u):
        if self.mode == "crisis" and u.team == 0:
            # 防守方：追击最近敌人，否则回到防线
            best = None
            bd = 1e18
            ux = u.x
            uy = u.y
            can_air = u.can_air
            for e in self.tunits[1]:
                if e.alive and (can_air or not e.flying):
                    dx = e.x - ux
                    dy = e.y - uy
                    d = dx * dx + dy * dy
                    if d < bd:
                        bd = d
                        best = e
            if best is not None and best.x < self.hold_x + 500:
                return best.x, best.y
            return self.hold_x - (u.seed * 260 if u.is_ranged else u.seed * 80), u.lane_y
        et = 1 - u.team
        ets = self.teams[et]
        obj = None
        bd = 1e18
        ux = u.x
        uy = u.y
        for g in ets.guards:
            if g.alive:
                dx = g.x - ux
                dy = g.y - uy
                d = dx * dx + dy * dy
                if d < bd:
                    bd = d
                    obj = g
        if obj is None:
            obj = ets.core
        if obj is None or not obj.alive:
            return ux + (1 if u.team == 0 else -1) * 100, uy
        if abs(obj.x - ux) > 380:
            return obj.x, u.lane_y
        return obj.x, obj.y

    def _pick_target(self, u):
        if u.aim:
            return self._find_target_aim(u, u.range, u.can_air, u.aim)
        return self._find_target(u)

    def _find_target2(self, u):
        return self._find_target_aim(u, u.range2, u.can_air2, u.aim2 or "nearest")

    def _find_target_aim(self, u, R, can_air, aim):
        et = 1 - u.team
        ux, uy = u.x, u.y
        sqrt = _sqrt
        # 常见目标选择（nearest / struct / strongest / backline）无需先建候选列表，
        # 直接按原顺序扫描并保留“距离最小/生命最高”的第一个，结果与原实现完全一致。
        if aim == "nearest" or aim is None:
            best = None
            bd = 1e18
            for e in self.tunits[et]:
                if not e.alive or (e.flying and not can_air):
                    continue
                d = sqrt((e.x - ux) ** 2 + (e.y - uy) ** 2) - e.r
                if d <= R and d < bd:
                    bd = d
                    best = e
            if best is not None:
                return best
            for s in self.tstructs[et]:
                if s.alive and s.targetable:
                    d = sqrt((s.x - ux) ** 2 + (s.y - uy) ** 2) - s.r
                    if d <= R and d < bd:
                        bd = d
                        best = s
            return best
        if aim == "struct":
            best = None
            bd = 1e18
            for s in self.tstructs[et]:
                if s.alive and s.targetable:
                    d = sqrt((s.x - ux) ** 2 + (s.y - uy) ** 2) - s.r
                    if d <= R and d < bd:
                        bd = d
                        best = s
            if best is not None:
                return best
            for e in self.tunits[et]:
                if not e.alive or (e.flying and not can_air):
                    continue
                d = sqrt((e.x - ux) ** 2 + (e.y - uy) ** 2) - e.r
                if d <= R and d < bd:
                    bd = d
                    best = e
            return best
        if aim == "strongest":
            best = None
            bh = -1e18
            for e in self.tunits[et]:
                if not e.alive or (e.flying and not can_air):
                    continue
                d = sqrt((e.x - ux) ** 2 + (e.y - uy) ** 2) - e.r
                if d <= R:
                    hp = getattr(e, "max_hp", 0)
                    if hp > bh:
                        bh = hp
                        best = e
            if best is not None:
                return best
            for s in self.tstructs[et]:
                if s.alive and s.targetable:
                    d = sqrt((s.x - ux) ** 2 + (s.y - uy) ** 2) - s.r
                    if d <= R:
                        hp = getattr(s, "max_hp", 0)
                        if hp > bh:
                            bh = hp
                            best = s
            return best
        if aim == "backline":
            best = None
            bd = 1e18
            rbest = None
            rbd = 1e18
            for e in self.tunits[et]:
                if not e.alive or (e.flying and not can_air):
                    continue
                d = sqrt((e.x - ux) ** 2 + (e.y - uy) ** 2) - e.r
                if d <= R:
                    if d < bd:
                        bd = d
                        best = e
                    if getattr(e, "is_ranged", False) and d < rbd:
                        rbd = d
                        rbest = e
            if rbest is not None:
                return rbest
            if best is not None:
                return best
            for s in self.tstructs[et]:
                if s.alive and s.targetable:
                    d = sqrt((s.x - ux) ** 2 + (s.y - uy) ** 2) - s.r
                    if d <= R and d < bd:
                        bd = d
                        best = s
            return best
        units = []
        for e in self.tunits[et]:
            if not e.alive or (e.flying and not can_air):
                continue
            d = sqrt((e.x - ux) ** 2 + (e.y - uy) ** 2) - e.r
            if d <= R:
                units.append((d, e))
        structs = []
        for s in self.tstructs[et]:
            if s.alive and s.targetable:
                d = sqrt((s.x - ux) ** 2 + (s.y - uy) ** 2) - s.r
                if d <= R:
                    structs.append((d, s))
        cand = units or structs
        if not cand:
            return None
        if aim == "random":
            return self.rng.choice(cand)[1]
        if aim == "densest":
            best, bn = cand[0][1], -1
            for d, e in cand:
                n = len(self.near(et, e.x, e.y, 130, air=can_air))
                if n > bn:
                    bn, best = n, e
            return best
        return min(cand, key=lambda x: x[0])[1]

    def _find_target(self, u):
        et = 1 - u.team
        R = u.aggro
        lst = self.tunits[et]
        xs = self.txs[et]
        lo = bisect_left(xs, u.x - R - 40)
        hi = bisect_right(xs, u.x + R + 40)
        can_air = u.can_air
        backline = u.prefer == "backline"
        best = None
        bestd = 1e18
        ux = u.x
        uy = u.y
        R40 = R + 40
        sqrt = _sqrt
        for i in range(lo, hi):
            e = lst[i]
            if not e.alive:
                continue
            if e.flying and not can_air:
                continue
            dx = e.x - ux
            dy = e.y - uy
            if dy > R40 or dy < -R40:
                continue
            d = sqrt(dx * dx + dy * dy) - e.r
            if d > R:
                continue
            if backline and e.is_ranged:
                d -= 150
            if d < bestd:
                bestd = d
                best = e
        if u.prefer == "struct" or best is None:
            r30 = u.range + 30
            for s in self.tstructs[et]:
                if s.alive and s.targetable:
                    dx = s.x - ux
                    dy = s.y - uy
                    d = sqrt(dx * dx + dy * dy) - s.r
                    if u.prefer == "struct":
                        if d <= r30:
                            return s
                    elif d <= R and d < bestd:
                        bestd = d
                        best = s
        return best

    def _apply_aura(self, u):
        a = u.aura
        k = a["kind"]
        if k == "devotion":
            for e in self.near(u.team, u.x, u.y, a["r"]):
                if a["val"] >= e.dr or e.dr_t <= 0:
                    e.dr = a["val"]
                e.dr_t = 0.6
        elif k == "plague":
            for e in self.near(1 - u.team, u.x, u.y, a["r"], air=False):
                self.deal(e, a["val"] * 0.5, "magic", u, u.team, silent=True)
        elif k == "chill":
            for e in self.near(1 - u.team, u.x, u.y, a["r"]):
                self.apply_slow(e, a["val"], 0.6)
        elif k == "command":
            for e in self.near(u.team, u.x, u.y, a["r"]):
                if e is u or e.command_buff or e.tier >= a.get("exclude_tier", 4):
                    continue
                e.command_buff = True
                e.max_hp *= a.get("hp_mult", 2.0)
                e.hp *= a.get("hp_mult", 2.0)
                e.dmg_mult *= a.get("dmg_mult", 2.0)
                self.emit(("command_buff", e, u))

    # ------------------------------------------------------------ 技能
    def _cast(self, u, sk):
        n = sk["name"]
        team = u.team
        et = 1 - team
        if n == "heal":
            best = None
            bf = 0.92
            for e in self.near(team, u.x, u.y, sk["range"]):
                f = e.hp / e.max_hp
                if f < bf:
                    bf = f
                    best = e
            if best is None:
                return False
            amt = self.heal(best, sk["amount"] * (1 + self.teams[team].upg), u)
            self.emit(("healbeam", u, best, amt))
            u.atk_anim = 0.25
            return True
        if n == "charge":
            t = u.target
            if t is None or t.is_struct or not t.alive:
                return False
            d = _sqrt((t.x - u.x) ** 2 + (t.y - u.y) ** 2)
            if d < 70 or d > 320:
                return False
            u.channel = dict(kind="charge", t=0.0, target=t, dmg=sk["dmg"], knock=sk["knock"], unstoppable=True)
            self.emit(("charge", u, t))
            return True
        if n == "holy_nova":
            r = sk["r"]
            foes = self.near(et, u.x, u.y, r)
            hurt = [e for e in self.near(team, u.x, u.y, r) if e.hp < e.max_hp * 0.8]
            if len(foes) < 2 and len(hurt) < 3:
                return False
            m = self.dmg_mult(u)
            for e in foes:
                self.deal(e, sk["dmg"] * m, "magic", u, team)
            for e in self.near(team, u.x, u.y, r):
                self.heal(e, sk["heal"] * u.dmg_mult, u, silent=True)
            self.emit(("nova", u.x, u.y, r, "holy", team))
            return True
        if n == "raise":
            best = None
            bd = sk["range"] ** 2
            for c in self.corpses:
                d = (c[0] - u.x) ** 2 + (c[1] - u.y) ** 2
                if d < bd:
                    bd = d
                    best = c
            if best is None or self.counts[team] >= defs.UNIT_CAP + 10:
                return False
            self.corpses.remove(best)
            key = defs.faction_role(self.teams[team].faction, "m1") or "undead_m1"
            s = self.spawn(key, team, best[0], best[1], summoned=True, fx=False)
            self.emit(("raise", u, s))
            return True
        if n == "army":
            if not self.near(et, u.x, u.y, 320):
                return False
            k = max(1, int(sk["n"]))
            key = defs.faction_role(self.teams[team].faction, "m1") or "undead_m1"
            for i in range(k):
                if self.counts[team] >= defs.UNIT_CAP + 15:
                    break
                a = i / k * math.tau
                self.spawn(key, team, u.x + _cos(a) * 55, u.y + _sin(a) * 45, summoned=True, fx=False)
            self.emit(("army", u))
            return True
        if n == "bloodlust":
            best = None
            bt = -1
            for e in self.near(team, u.x, u.y, sk["range"]):
                if e.engaged and e.as_t <= 0 and e.tier > bt:
                    bt = e.tier
                    best = e
            if best is None:
                return False
            best.as_buff = 0.35
            best.as_t = 6.0
            best.ms_buff = 0.15
            best.ms_t = 6.0
            self.emit(("bloodlust", u, best))
            return True
        if n == "stomp":
            foes = self.near(et, u.x, u.y, sk["r"], air=False)
            if len(foes) < (1 if u.tier >= 4 else 2):
                return False
            m = self.dmg_mult(u)
            for e in foes:
                self.deal(e, sk["dmg"] * m, "phys", u, team, evadable=False)
                if e.alive:
                    self.stun(e, sk["stun"])
            for s in self.near_structs(et, u.x, u.y, sk["r"]):
                self.deal(s, sk["dmg"] * m, "phys", u, team, u.atk.get("siege", 1.0))
            self.emit(("stomp", u, sk["r"]))
            u.atk_anim = 0.4
            return True
        if n == "bladestorm":
            foes = self.near(et, u.x, u.y, sk["r"] + 30, air=False)
            if len(foes) < 2:
                return False
            u.channel = dict(kind="bladestorm", t=sk["dur"], acc=0.0, tick=sk["tick"], r=sk["r"], dmg=sk["dmg"],
                             unstoppable=True)
            u.stun_t = 0.0
            self.emit(("bladestorm", u))
            return True
        if n == "laser":
            foes = self.near(et, u.x, u.y, sk["length"] * 0.85)
            if len(foes) < 2:
                return False
            sx = sum(e.x for e in foes) / len(foes)
            sy = sum(e.y for e in foes) / len(foes)
            a0 = _atan2(sy - u.y, sx - u.x)
            u.channel = dict(kind="laser", t=0.0, dur=sk["dur"], a0=a0, sweep=math.radians(26),
                             length=sk["length"], dmg=sk["dmg"] * self.dmg_mult(u), hit=set(), unstoppable=True)
            u.facing = 1 if math.cos(a0) > 0 else -1
            self.emit(("laser", u))
            return True
        if n == "entangle":
            best = None
            bh = -1
            for e in self.near(et, u.x, u.y, sk["range"], air=False):
                if e.root_t <= 0 and e.max_hp > bh:
                    bh = e.max_hp
                    best = e
            if best is None:
                return False
            r = sk.get("r", 0)
            victims = [best]
            if r:
                victims += [e for e in self.near(et, best.x, best.y, r, air=False) if e is not best]
            for e in victims:
                self.root(e, sk["t"])
                self.add_dot(e, sk["dps"], sk["t"], u)
            self.emit(("entangle", u, best, sk["t"], r))
            return True
        if n == "rejuv":
            best = None
            bf = 0.85
            for e in self.near(team, u.x, u.y, sk["range"]):
                f = e.hp / e.max_hp
                if f < bf and e.hot_t <= 0:
                    bf = f
                    best = e
            if best is None:
                return False
            best.hot = sk["amount"] / 3.0
            best.hot_t = 3.0
            self.emit(("rejuv", u, best))
            return True
        if n == "starfall":
            foes = self.near(et, u.x, u.y, sk["r"])
            if len(foes) < 3:
                return False
            m = self.dmg_mult(u)
            for i in range(sk["n"]):
                e = self.rng.choice(foes)
                x = e.x + self.rng.uniform(-25, 25)
                y = e.y + self.rng.uniform(-20, 20)
                self.zones.append(Zone("strike", team, x, y, sk["splash"], 0.0, delay=0.25 + i * 0.2,
                                       dmg=sk["dmg"] * m, src=u, data="star"))
            self.emit(("starfall", u))
            return True
        if n == "spawn_larva":
            if self.counts[team] >= defs.UNIT_CAP + 20:
                return False
            if self.mode == "crisis" and u.x > 3000:
                return False
            for i in range(sk["n"]):
                a = self.rng.uniform(0, math.tau)
                self.spawn("void_larva", team, u.x + _cos(a) * (u.r + 14), u.y + _sin(a) * (u.r + 10),
                           summoned=True, hp_mult=u.max_hp / u.d["hp"] / (2.0 if u.elite else 1.0) ** 0.5,
                           fx=False)
            self.emit(("brood", u))
            return True
        # ---- 神话单位技能
        if n == "judgment":
            foes = self.near(et, u.x, u.y, sk["r"])
            if len(foes) < 2:
                return False
            m = self.dmg_mult(u)
            for i in range(sk["n"]):
                e = self.rng.choice(foes)
                self.zones.append(Zone("strike", team, e.x + self.rng.uniform(-18, 18), e.y + self.rng.uniform(-14, 14),
                                       sk["splash"], 0.0, delay=0.35 + i * 0.12, dmg=sk["dmg"] * m, src=u,
                                       data="judgment"))
            self.emit(("judgment", u))
            return True
        if n == "freeze_nova":
            foes = self.near(et, u.x, u.y, sk["r"])
            if len(foes) < 3:
                return False
            m = self.dmg_mult(u)
            for e in foes:
                self.deal(e, sk["dmg"] * m, "magic", u, team, silent=True)
                if e.alive:
                    self.freeze(e, sk["stun"], 1.25)
            self.emit(("freeze_nova", u, sk["r"]))
            return True
        if n == "warcry":
            allies = [e for e in self.near(team, u.x, u.y, sk["r"]) if e is not u]
            if len(allies) < 2 or not self.near(et, u.x, u.y, 320):
                return False
            for e in allies:
                e.as_buff = max(e.as_buff if e.as_t > 0 else 0.0, sk["val"])
                e.as_t = max(e.as_t, sk["t"])
                e.ms_buff = max(e.ms_buff if e.ms_t > 0 else 0.0, 0.2)
                e.ms_t = max(e.ms_t, sk["t"])
            self.emit(("warcry", u, sk["r"]))
            return True
        if n == "salvo":
            foes = self.near(et, u.x, u.y, sk["r"])
            if len(foes) < 3:
                return False
            m = self.dmg_mult(u)
            tg = []
            for i in range(sk["n"]):
                e = self.rng.choice(foes)
                x = e.x + self.rng.uniform(-20, 20)
                y = e.y + self.rng.uniform(-16, 16)
                dl = 0.55 + i * 0.07
                self.zones.append(Zone("strike", team, x, y, sk["splash"], 0.0, delay=dl, dmg=sk["dmg"] * m, src=u,
                                       data="missile"))
                tg.append((x, y, dl))
            self.emit(("salvo", u, tg))
            return True
        if n == "deploy":
            if self.counts[team] >= defs.UNIT_CAP + 20 or not self.near(et, u.x, u.y, 450):
                return False
            k = max(1, int(sk["n"]))
            key = defs.faction_role(self.teams[team].faction, "m1") or "mech_m1"
            for i in range(k):
                a = (i / max(1, k - 1) - 0.5) * 2.0 + (0.0 if team == 0 else math.pi)
                self.spawn(key, team, u.x + _cos(a) * (u.r + 30), u.y + _sin(a) * (u.r + 20), summoned=True,
                           fx=False)
            self.emit(("deploy", u))
            return True
        if n == "rootwave":
            foes = self.near(et, u.x, u.y, sk["length"], air=False)
            if len(foes) < 2:
                return False
            sx = sum(e.x for e in foes) / len(foes)
            sy = sum(e.y for e in foes) / len(foes)
            a = _atan2(sy - u.y, sx - u.x)
            m = self.dmg_mult(u)
            pts = []
            for i in range(1, int(sk["length"] / 60) + 1):
                x = u.x + _cos(a) * i * 60
                y = _clampy(u.y + _sin(a) * i * 60, 10)
                self.zones.append(Zone("strike", team, x, y, sk["w"], 0.0, delay=0.07 * i, dmg=sk["dmg"] * m, src=u,
                                       data="rootspike", extra=dict(stun=sk["stun"], ground=True, struct=0.3)))
                pts.append((x, y))
            self.emit(("rootwave", u, pts))
            return True
        if n == "grove":
            allies = [e for e in self.near(team, u.x, u.y, sk["r"]) if e.hp < e.max_hp * 0.9]
            if len(allies) < 2:
                return False
            for e in allies:
                self.heal(e, e.max_hp * sk["pct"] * min(1.5, u.dmg_mult), u, silent=True)
            self.emit(("grove", u, sk["r"]))
            return True
        return False

    def _update_channel(self, u, dt):
        ch = u.channel
        k = ch["kind"]
        et = 1 - u.team
        if k == "charge":
            t = ch["target"]
            ch["t"] += dt
            if not t.alive or ch["t"] > 0.7:
                u.channel = None
                return
            dx = t.x - u.x
            dy = t.y - u.y
            dist = _sqrt(dx * dx + dy * dy)
            if dist - u.r - t.r <= u.range + 6:
                m = self.dmg_mult(u)
                self.deal(t, ch["dmg"] * m, "phys", u, u.team, evadable=False)
                if t.alive and dist > 0:
                    self.knock(t, dx, dy, ch["knock"] * 4)
                    self.stun(t, 0.5)
                self.emit(("impact", "charge", t.x, t.y, 40, u.team))
                u.channel = None
                u.cd = 0.2
                return
            sp = u.speed * 4.2
            u.vx = dx / dist * sp
            u.vy = dy / dist * sp
            u.facing = 1 if dx > 0 else -1
            u.x += u.vx * dt
            u.y += u.vy * dt
        elif k == "bladestorm":
            ch["t"] -= dt
            ch["acc"] += dt
            if ch["acc"] >= ch["tick"]:
                ch["acc"] -= ch["tick"]
                m = self.dmg_mult(u)
                for e in self.near(et, u.x, u.y, ch["r"], air=False):
                    self.deal(e, ch["dmg"] * m, "phys", u, u.team, silent=True, evadable=False)
                for s in self.near_structs(et, u.x, u.y, ch["r"]):
                    self.deal(s, ch["dmg"] * m * 0.5, "phys", u, u.team, silent=True)
                self.emit(("spin", u))
            foes = self.near(et, u.x, u.y, 260, air=False)
            if foes:
                best = min(foes, key=lambda e: (e.x - u.x) ** 2 + (e.y - u.y) ** 2)
                dx = best.x - u.x
                dy = best.y - u.y
                d = _sqrt(dx * dx + dy * dy)
                if d > 20:
                    u.vx = dx / d * u.speed * 0.8
                    u.vy = dy / d * u.speed * 0.8
                    u.x += u.vx * dt
                    u.y += u.vy * dt
            if ch["t"] <= 0:
                u.channel = None
        elif k == "laser":
            ch["t"] += dt
            f = ch["t"] / ch["dur"]
            ang = ch["a0"] + ch["sweep"] * (f * 2 - 1)
            ch["ang"] = ang
            L = ch["length"]
            ex = u.x + _cos(ang) * L
            ey = u.y + _sin(ang) * L
            ax = u.x
            ay = u.y
            vx = ex - ax
            vy = ey - ay
            vv = vx * vx + vy * vy
            hit = ch["hit"]
            for e in self.near(et, u.x, u.y, L + 20):
                if e.uid in hit:
                    continue
                t_ = ((e.x - ax) * vx + (e.y - ay) * vy) / vv
                if t_ < 0:
                    continue
                if t_ > 1:
                    t_ = 1
                px = ax + vx * t_ - e.x
                py = ay + vy * t_ - e.y
                if px * px + py * py <= (e.r + 18) ** 2:
                    hit.add(e.uid)
                    self.deal(e, ch["dmg"], "magic", u, u.team)
            for s in self.near_structs(et, u.x, u.y, L):
                if s.uid in hit:
                    continue
                t_ = max(0, min(1, ((s.x - ax) * vx + (s.y - ay) * vy) / vv))
                px = ax + vx * t_ - s.x
                py = ay + vy * t_ - s.y
                if px * px + py * py <= (s.r + 18) ** 2:
                    hit.add(s.uid)
                    self.deal(s, ch["dmg"] * 0.6, "magic", u, u.team)
            if ch["t"] >= ch["dur"]:
                u.channel = None
                u.cd = 0.5
        elif k == "descend":
            # 从天而降入场（护卫舰 / 大天使 / 炽天使），期间无敌、不行动
            ch["t"] += dt
            f = min(1.0, ch["t"] / ch["dur"])
            u.z = ch["z0"] + (ch["z1"] - ch["z0"]) * (1 - (1 - f) ** 2)
            u.invuln_t = max(u.invuln_t, 0.15)
            u.vx = u.vy = 0.0
            if f >= 1.0:
                u.z = ch["z1"]
                u.channel = None
                self._landing(u, ch)
        elif k == "emerge":
            # 破土而出 / 显形入场（圣木 / 先祖英灵 / 骸骨巨龙），f 为显形进度
            ch["t"] += dt
            f = min(1.0, ch["t"] / ch["dur"])
            ch["f"] = f
            if "z1" in ch:
                u.z = ch["z1"] * f * f
            u.invuln_t = max(u.invuln_t, 0.15)
            u.vx = u.vy = 0.0
            if f >= 1.0:
                u.channel = None
                self._landing(u, ch)

    def _landing(self, u, ch):
        """入场落地冲击：伤害、眩晕、击退。"""
        r = ch.get("r", 0)
        if r > 0:
            for e in self.near(1 - u.team, u.x, u.y, r):
                self.deal(e, ch.get("dmg", 0), "magic", u, u.team, silent=True, evadable=False)
                if e.alive:
                    if ch.get("stun"):
                        self.stun(e, ch["stun"])
                    if ch.get("knock"):
                        self.knock(e, e.x - u.x, e.y - u.y, ch["knock"])
        self.emit(("landing", u, r, ch.get("fx", "")))

    # ------------------------------------------------------------ 分离
    def _separate(self, dt):
        # 雅可比式求解：先累计所有推挤位移再统一应用，避免扫描顺序带来的左右偏差
        ground = [u for u in self.units if u.alive and not u.flying]
        ground.sort(key=_getx)
        n = len(ground)
        px = [0.0] * n
        py = [0.0] * n
        xs = [u.x for u in ground]
        ys = [u.y for u in ground]
        for i in range(n):
            a = ground[i]
            ar = a.r
            ax = xs[i]
            ay = ys[i]
            reach = ar + 36
            ma0 = a.mass * (4.0 if a.engaged else 1.0)
            for j in range(i + 1, n):
                dx = xs[j] - ax
                if dx > reach:
                    break
                b = ground[j]
                dy = ys[j] - ay
                rr = ar + b.r
                if dy >= rr or dy <= -rr:
                    continue
                d2 = dx * dx + dy * dy
                if d2 >= rr * rr:
                    continue
                if d2 < 1e-6:
                    dx = (a.seed - b.seed) or 0.3
                    dy = (b.seed - 0.5) or 0.2
                    d2 = dx * dx + dy * dy
                d = _sqrt(d2)
                ov = (rr - d) * 0.5
                nx = dx / d
                ny = dy / d
                mb = b.mass * (4.0 if b.engaged else 1.0)
                tot = ma0 + mb
                wa = mb / tot * ov
                wb = ma0 / tot * ov
                px[i] -= nx * wa
                py[i] -= ny * wa
                px[j] += nx * wb
                py[j] += ny * wb
        for i in range(n):
            if px[i] or py[i]:
                u = ground[i]
                u.x += px[i]
                u.y += py[i]
        flyers = [u for u in self.units if u.alive and u.flying]
        if len(flyers) > 1:
            flyers.sort(key=_getx)
            n = len(flyers)
            for i in range(n):
                a = flyers[i]
                for j in range(i + 1, n):
                    b = flyers[j]
                    dx = b.x - a.x
                    if dx > a.r + 40:
                        break
                    dy = b.y - a.y
                    rr = (a.r + b.r) * 0.8
                    d2 = dx * dx + dy * dy
                    if d2 >= rr * rr or d2 < 1e-6:
                        continue
                    d = _sqrt(d2)
                    ov = (rr - d) * 0.3
                    a.x -= dx / d * ov
                    a.y -= dy / d * ov
                    b.x += dx / d * ov
                    b.y += dy / d * ov
        structs = [s for s in self.structs if s.alive and s.kind != "rift"]
        for u in ground:
            for s in structs:
                dx = u.x - s.x
                if dx > s.r + u.r or dx < -s.r - u.r:
                    continue
                dy = u.y - s.y
                rr = s.r + u.r
                d2 = dx * dx + dy * dy
                if d2 < rr * rr:
                    d = _sqrt(d2) or 0.01
                    u.x = s.x + dx / d * rr
                    u.y = s.y + dy / d * rr
            r = u.r
            if u.y < WALK_Y0 + r:
                u.y = WALK_Y0 + r
            elif u.y > WALK_Y1 - r:
                u.y = WALK_Y1 - r
            if u.x < 30:
                u.x = 30
            elif u.x > WORLD_W - 30:
                u.x = WORLD_W - 30
        for u in flyers:
            if u.y < WALK_Y0:
                u.y = WALK_Y0
            elif u.y > WALK_Y1:
                u.y = WALK_Y1
            if u.x < 30:
                u.x = 30
            elif u.x > WORLD_W - 30:
                u.x = WORLD_W - 30

    # ------------------------------------------------------------ 建筑
    def _update_struct(self, s, dt):
        if s.flash > 0:
            s.flash -= dt
        if s.atk_anim > 0:
            s.atk_anim -= dt
        if s.invuln_t > 0:
            s.invuln_t -= dt
        if s.kind in ("turret", "hturret"):
            s.temp_t -= dt
            if s.temp_t <= 0:
                s.alive = False
                self.emit(("expire", s))
                return
        a = s.atk
        if a is None:
            return
        pulse = a.get("heal_pulse", 0)
        if pulse and s.kind in ("guard", "core"):
            s.pulse_t -= dt
            if s.pulse_t <= 0:
                s.pulse_t = 3.0
                hs = self.near(s.team, s.x, s.y, 210)
                if hs:
                    for e in hs:
                        self.heal(e, pulse, s, silent=True)
                    self.emit(("tower_pulse", s))
        s.cd -= dt
        if s.cd > 0:
            return
        t = s.target
        R = a["range"]
        if t is not None:
            if not t.alive or (t.x - s.x) ** 2 + (t.y - s.y) ** 2 > (R + t.r) ** 2:
                t = None
        if t is None:
            best = None
            bd = 1e18
            for e in self.near(1 - s.team, s.x, s.y, R):
                d = (e.x - s.x) ** 2 + (e.y - s.y) ** 2
                if e.tier >= 3:
                    d *= 0.7
                if d < bd:
                    bd = d
                    best = e
            t = best
        s.target = t
        if t is None:
            s.cd = 0.2
            return
        self.attack(s, t, a, self.teams[s.team].stage_dmg)
        s.cd = a["cd"]

    # ------------------------------------------------------------ 投射物
    def _update_proj(self, p, dt):
        if p.ballistic:
            p.t += dt
            f = p.t / p.T
            if f >= 1.0:
                p.x = p.tx
                p.y = p.ty
                p.z = 0.0
                p.alive = False
                self._explode(p)
                return
            p.x = p.sx + (p.tx - p.sx) * f
            p.y = p.sy + (p.ty - p.sy) * f
            p.z = p.z0 * (1 - f) + 4 * p.h * f * (1 - f)
            return
        t = p.target
        if p.homing and t is not None and t.alive:
            p.tx = t.x
            p.ty = t.y
            p.tz = t.z + (t.r * 0.6 if not t.is_struct else 30)
        dx = p.tx - p.x
        dy = p.ty - p.y
        d = _sqrt(dx * dx + dy * dy)
        step = p.speed * dt
        p.t += dt
        if d <= step + 4 or p.t > 3.0:
            p.x = p.tx
            p.y = p.ty
            p.alive = False
            if t is not None and t.alive:
                self._hit(p, t)
            elif p.splash:
                self._explode(p)
            else:
                self.emit(("impact", p.kind, p.x, p.y, 0, p.team))
            return
        p.x += dx / d * step
        p.y += dy / d * step
        p.angle = _atan2(dy, dx)
        f = 1 - min(1.0, d / p.dist0)
        p.z = p.z0 + (p.tz - p.z0) * f

    def _proj_extra(self, p, e):
        ex = p.extra
        if not ex or e is None or not e.alive or e.is_struct:
            return
        if ex.get("stun"):
            self.stun(e, ex["stun"])
        if ex.get("root"):
            self.root(e, ex["root"])
        if ex.get("slow"):
            self.apply_slow(e, ex["slow"][0], ex["slow"][1])
        if ex.get("burn"):
            self.add_dot(e, ex["burn"][0], ex["burn"][1], p.src)
        if ex.get("knock"):
            self.knock(e, e.x - p.x, e.y - p.y, ex["knock"])

    def _hit(self, p, t):
        src = p.src if (p.src is not None and p.src.alive) else None
        self.deal(t, p.dmg, p.dtype, src, p.team, p.siege)
        if t.alive and not t.is_struct:
            if p.slow:
                self.apply_slow(t, p.slow[0], p.slow[1])
            if p.burn:
                self.add_dot(t, p.burn[0], p.burn[1], src)
        self._proj_extra(p, t)
        if p.splash:
            victims = [e for e in self.near(1 - p.team, p.x, p.y, p.splash, air=p.air) if e is not t]
            victims.sort(key=lambda e: (e.x - p.x) ** 2 + (e.y - p.y) ** 2)
            if p.max_targets:
                victims = victims[:max(0, p.max_targets - 1)]
            for e in victims:
                dd = _sqrt((e.x - p.x) ** 2 + (e.y - p.y) ** 2)
                fall = 1.0 if dd < p.splash * 0.4 else p.splash_falloff
                self.deal(e, p.dmg * p.splash_pct * fall, p.dtype, src, p.team, p.siege, silent=True)
                self._proj_extra(p, e)
            if not t.is_struct:
                for s in self.near_structs(1 - p.team, p.x, p.y, p.splash * 0.5):
                    self.deal(s, p.dmg * p.splash_pct, p.dtype, src, p.team, p.siege, silent=True)
        self.emit(("impact", p.kind, p.x, p.y - p.z * 0.0, p.splash, p.team))

    def _explode(self, p):
        src = p.src if (p.src is not None and p.src.alive) else None
        R = p.splash or 30
        victims = list(self.near(1 - p.team, p.x, p.y, R, air=p.air))
        victims.sort(key=lambda e: (e.x - p.x) ** 2 + (e.y - p.y) ** 2)
        if p.max_targets:
            victims = victims[:p.max_targets]
        for e in victims:
            dd = _sqrt((e.x - p.x) ** 2 + (e.y - p.y) ** 2)
            fall = 1.0 if dd < R * 0.4 else p.splash_falloff
            self.deal(e, p.dmg * fall, p.dtype, src, p.team, p.siege, silent=dd > R * 0.4)
            if e.alive and p.slow:
                self.apply_slow(e, p.slow[0], p.slow[1])
            self._proj_extra(p, e)
        for s in self.near_structs(1 - p.team, p.x, p.y, R * 0.6):
            self.deal(s, p.dmg, p.dtype, src, p.team, p.siege)
        self.emit(("impact", p.kind, p.x, p.y, R, p.team))

    # ------------------------------------------------------------ 区域
    def _update_zones(self, dt):
        for z in self.zones:
            if z.delay > 0:
                z.delay -= dt
                if z.delay <= 0:
                    if z.kind == "strike":
                        self._strike(z)
                        z.alive = False
                    elif z.kind == "nova":
                        self._zone_nova(z)
                        z.alive = False
                continue
            z.t -= dt
            if z.t <= 0:
                z.alive = False
                continue
            z.acc += dt
            if z.acc < 0.5:
                continue
            z.acc -= 0.5
            k = z.kind
            if k in ("poison", "fog"):
                for e in self.near(1 - z.team, z.x, z.y, z.r, air=(k == "fog")):
                    self.deal(e, z.dps * 0.5, "magic", None, z.team, silent=True)
            elif k == "roots":
                for e in self.near(1 - z.team, z.x, z.y, z.r, air=False):
                    self.root(e, 0.7)
                    self.deal(e, z.dps * 0.5, "magic", None, z.team, silent=True)
            elif k in ("lava", "rad"):
                for e in self.near(1 - z.team, z.x, z.y, z.r, air=(k == "rad")):
                    self.deal(e, z.dps * 0.5, "magic", None, z.team, silent=True)

    def _strike(self, z):
        src = z.src if (z.src is not None and z.src.alive) else None
        ex = z.extra
        dtype = ex.get("dtype", "magic") if ex else "magic"
        quiet = bool(ex and ex.get("quiet"))
        for e in self.near(1 - z.team, z.x, z.y, z.r, air=not (ex and ex.get("ground"))):
            self.deal(e, z.dmg, dtype, src, z.team, silent=quiet, evadable=not ex)
            if ex and e.alive:
                if ex.get("stun"):
                    self.stun(e, ex["stun"])
                if ex.get("knock"):
                    self.knock(e, e.x - z.x, e.y - z.y, ex["knock"])
                if ex.get("slow"):
                    self.apply_slow(e, ex["slow"], ex.get("slow_t", 2.0))
        sf = ex.get("struct", 0.5) if ex else 0.5
        if sf > 0:
            for s in self.near_structs(1 - z.team, z.x, z.y, z.r * 0.5):
                self.deal(s, z.dmg * sf, dtype, src, z.team)
        self.emit(("strike", z.data, z.x, z.y, z.r, z.team))

    def _zone_nova(self, z):
        d = z.data
        for e in self.near(1 - z.team, z.x, z.y, z.r):
            self.deal(e, z.dmg, "magic", None, z.team)
        for e in self.near(z.team, z.x, z.y, z.r):
            self.heal(e, e.max_hp * d.get("heal", 0.0), None, silent=True)
        self.emit(("nova", z.x, z.y, z.r, d.get("fx", "holy"), z.team))

    # ------------------------------------------------------------ 阵营法术 / 危机大招
    def cast_spell(self, team):
        ts = self.teams[team]
        fac = ts.faction
        et = 1 - team
        # 法术可能从界面/测试里直接调用；先刷新一次空间索引，保证 clusters/near 看到最新单位。
        self._index()
        ts.stats["spells"] += 1
        info = defs.FACTIONS.get(fac) or {}
        eff = dict(ts.spell_effect or info.get("spell_effect") or {})
        tpl = eff.get("template", fac)
        P = dict(defs.SPELL_DEFAULTS.get(tpl, {}))
        P.update({k: v for k, v in eff.items() if k != "template"})
        m1 = defs.faction_role(fac, "m1")
        if tpl == "light":
            for u in self.units:
                if u.alive and u.team == team:
                    self.heal(u, u.max_hp * P["heal"], None, silent=True)
                    u.absorb = u.max_hp * P["shield"]
                    u.absorb_t = P["shield_t"]
            for (x, y) in self.clusters(et, int(P["strikes"]), P["search_r"]):
                self.zones.append(Zone("strike", team, x, y, P["strike_r"], 0,
                                       delay=P["delay"], dmg=P["strike_dmg"], data="smite"))
        elif tpl == "undead":
            fx, fy = self.frontline(team)
            n = max(0, int(P["n"]))
            for i in range(n):
                if self.counts[team] >= defs.UNIT_CAP + 20 or not m1:
                    break
                a = i / max(1, n) * math.tau
                self.spawn(m1, team, fx + _cos(a) * P["radius"], fy + _sin(a) * P["radius_y"],
                           summoned=True, fx=False)
        elif tpl == "orc":
            ts.as_buff = P["as_buff"]
            ts.as_t = P["as_t"]
            ts.ms_buff = P["ms_buff"]
            ts.ms_t = P["ms_t"]
            for u in self.units:
                if u.alive and u.team == team:
                    self.heal(u, u.max_hp * P["heal"], None, silent=True)
        elif tpl == "mech":
            for i, (x, y) in enumerate(self.clusters(et, int(P["strikes"]), P["search_r"])):
                self.zones.append(Zone("strike", team, x, y, P["strike_r"], 0,
                                       delay=P["delay"] + i * P["gap"], dmg=P["strike_dmg"], data="orbital"))
        elif tpl == "elf":
            cs = self.clusters(et, 1, P["search_r"])
            if cs:
                x, y = cs[0]
                self.zones.append(Zone("roots", team, x, y, P["root_r"], P["root_t"], dps=P["dps"]))
                for u in self.near(team, x, y, P["root_r"]):
                    self.heal(u, u.max_hp * P["heal"], None, silent=True)
        elif tpl == "convert":
            # 重铸：锁定敌军最密集处，拆除范围内至多 n 个敌人，并在原处重构为我方同兵种。
            cs = self.clusters(et, 1, P["search_r"])
            if cs:
                x, y = cs[0]
                rr = P["r"]
                self.emit(("convert_pulse", team, x, y, rr))
                victims = self.near(et, x, y, rr, air=bool(P.get("air", 1)))
                # 按前线位置从前往后依次选；放不进预算就跳过，继续看下一个。
                fx, fy = self.frontline(team)
                victims.sort(key=lambda e: (e.x - fx) ** 2 + (e.y - fy) ** 2)
                cap = int(P.get("total_cap", 0))
                max_n = int(P.get("n", 0) or 0)
                if cap > 0:
                    remain = max(0, cap - int(ts.stats["converted"]))
                    max_n = remain if max_n <= 0 else min(max_n, remain)
                budget = float(P.get("budget", 0) or 0)
                done = 0
                spent = 0.0
                for e in victims:
                    if max_n > 0 and done >= max_n:
                        break
                    w = float(getattr(e, "weight", 1.0))
                    if budget > 0 and spent + w > budget + 1e-6:
                        continue
                    if self.convert_enemy(e, team, P["hp_pct"], int(P["max_tier"])) is not None:
                        done += 1
                        spent += w
        elif tpl == "turret":
            # 炮台齐射：锁定最密集敌群，核心/炮台向该处打出数发重弹。
            cs = self.clusters(et, 1, P["search_r"])
            if cs:
                cx, cy = cs[0]
                n = max(1, int(P["shells"]))
                rr = float(P["r"])
                self.emit(("spell_turret", team, cx, cy, rr, n))
                for i in range(n):
                    a = i / max(1, n) * math.tau
                    x = cx + _cos(a) * rr * 0.45
                    y = cy + _sin(a) * rr * 0.45
                    self.zones.append(Zone("strike", team, x, y, P["splash"], 0,
                                           delay=P["flight"] + i * 0.08, dmg=P["dmg"],
                                           data="turret_shell",
                                           extra=dict(stun=P["stun"], dtype="phys")))
        self.emit(("spell", team, fac))

    def cast_ultimate(self, team):
        """发动危机大招（具体演出与效果见 sim/ults.py）。"""
        from .ults import start_ult
        ts = self.teams[team]
        key = ts.ult if ts.ult in defs.ULTS else defs.default_ult(ts.faction)
        if key is None:
            return
        self._index()
        ts.ult = key
        ts.ult_time = self.time
        ts.stats["ults"] += 1
        # 大招触发的第二套法术切换（例如“保护大招后，法术改为炮台攻击”）
        sw = ts.spell_switch
        if sw and sw.get("on") == "ult" and not ts.spell_alt_active:
            ui = defs.ULTS.get(key, {})
            tpl = ui.get("template", key)
            cat = ui.get("cat")
            if (not sw.get("template") or sw.get("template") == tpl) and \
                    (not sw.get("cat") or sw.get("cat") == cat):
                self.switch_spell(team, "ult")
        run = start_ult(self, team, key)
        self.ults.append(run)
        ts.crisis_t = max(ts.crisis_t, run.show_t)
        self.emit(("ultimate", team, key))
