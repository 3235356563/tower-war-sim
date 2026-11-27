"""对局规则：对战模式（阶段解锁、危机爆发、终焉衰减）与危机模式（无尽虚空波次）。"""
import math
import random

from . import defs
from .defs import UNITS, FACTIONS, SLOTS, WORLD_W, MID_Y
from .world import World, Zone
from .plinko import Board

CORE_X = 250
GUARD_X = 700
GUARD_DY = 220


class BaseMatch:
    mode = "versus"

    def __init__(self, seed, factions, headless):
        if seed is None:
            seed = random.randrange(1 << 30)
        self.seed = seed
        self.headless = headless
        self.world = World(seed, self.mode, factions, headless)
        self.rng = self.world.rng
        self.boards = [Board(self.world.rng, track=not headless),
                       Board(self.world.rng, track=not headless)]
        self.phase = "intro"
        self.intro_t = 3.2
        self.t = 0.0
        self.over_t = 0.0
        self.stage = 1
        self.winner = None
        self.desperate = [False, False]
        self.surge_t = [0.0, 0.0]
        self.upgrade_ok = [True, True]   # 最近一次“强化”槽是否成功（达到等级上限时改派基础兵种）
        self.slot_log = [[], []]      # 最近出兵记录（HUD 显示）

    @property
    def events(self):
        return self.world.events

    def emit(self, ev):
        self.world.emit(ev)

    def _build_side(self, team, hp_mult=1.0):
        w = self.world
        sx = CORE_X if team == 0 else WORLD_W - CORE_X
        gx = GUARD_X if team == 0 else WORLD_W - GUARD_X
        w.add_structure("core", team, sx, MID_Y, hp_mult)
        w.add_structure("guard", team, gx, MID_Y - GUARD_DY, hp_mult, lane="top")
        w.add_structure("guard", team, gx, MID_Y + GUARD_DY, hp_mult, lane="bot")

    def spawn_point(self, team):
        c = self.world.teams[team].core
        sign = 1 if team == 0 else -1
        return c.x + sign * self.rng.uniform(80, 120), c.y + self.rng.uniform(-120, 120)

    def front_spawn_point(self, team):
        """距离敌方最近的我方单位处；没有单位时返回 None。"""
        units = [u for u in self.world.units if u.alive and u.team == team]
        if not units:
            return None
        u = max(units, key=lambda e: e.x) if team == 0 else min(units, key=lambda e: e.x)
        return u.x + (30 if team == 0 else -30), u.y

    def deploy_point(self, team, deploy):
        """按 JSON 的 deploy 配置计算生成点。

        deploy 已由 factions 规范化为 {"mode": "front|mid|base", "ratio": 0.0~1.0}。
        mid 表示“最前排友军与己方核心之间的 ratio 处”（ratio=0.5 即二分之一处）。
        """
        if not deploy:
            return None
        if isinstance(deploy, str):
            mode, ratio = deploy, 0.5
        else:
            mode = deploy.get("mode", "front")
            ratio = float(deploy.get("ratio", 0.5))
        if mode == "front":
            return self.front_spawn_point(team)
        if mode == "base":
            return self.spawn_point(team)
        c = self.world.teams[team].core
        if c is None or not c.alive:
            return None
        fx, fy = self.world.frontline(team)
        return c.x + (fx - c.x) * ratio, c.y + (fy - c.y) * ratio

    def spawn_role(self, team, role, n):
        w = self.world
        fac = w.teams[team].faction
        key = FACTIONS[fac]["roles"][role]
        squad = UNITS[key]["squad"]
        deploy = UNITS[key].get("deploy")
        out = []
        for _ in range(n):
            if w.counts[team] >= defs.UNIT_CAP:
                # 兵力满员：被挡下的出兵折算为强化进度（每 N 次 = 1 级）
                w.upgrade(team, 1.0 / max(1, defs.RULES["upg_overflow_n"]), overflow=True)
                continue
            pt = self.deploy_point(team, deploy)
            x, y = pt if pt is not None else self.spawn_point(team)
            for k in range(squad):
                u = w.spawn(key, team, x + self.rng.uniform(-14, 14), y + (k - (squad - 1) / 2) * 22)
                out.append(u)
                if u.tier >= 4:
                    self.emit(("legend", u))
        cost = float(UNITS[key].get("cost", 0.0)) * len(out)
        if cost:
            w.add_faction_cost(team, cost)
        return out

    def apply_slot(self, team, si):
        slot = SLOTS[si]
        locked = slot["unlock"] > self.stage
        if locked:
            kind = "unit"
            items = slot.get("fb", [("m1", 1)])
        else:
            kind = slot["kind"]
            items = slot.get("units")
        self.emit(("slot", team, si, locked))
        log = self.slot_log[team]
        log.append((self.t, si, locked))
        if len(log) > 6:
            del log[0]
        w = self.world
        if kind == "unit":
            for role, n in items:
                self.spawn_role(team, role, n)
        elif kind == "spell":
            w.cast_spell(team)
        elif kind == "upgrade":
            ok = w.upgrade(team)
            self.upgrade_ok[team] = ok
            if not ok:
                self.spawn_role(team, "m1", 1)
        elif kind == "multi":
            self.boards[team].add_extra(slot["n"])
            self.emit(("multi", team))

    def check_crisis(self, team, recharge=None):
        ts = self.world.teams[team]
        core = ts.core
        if core is None or not core.alive:
            return
        if core.hp < core.max_hp * defs.CRISIS_THRESHOLD:
            if recharge is None:
                if ts.crisis_used:
                    return
            elif ts.ult_cd > 0:
                return
            ts.crisis_used = True
            if recharge is not None:
                ts.ult_cd = recharge
            else:
                # 对战：核心紧急修复 + 反攻号角（出兵速度翻倍），让反击能真正扭转局面
                core.hp = max(core.hp, core.max_hp * defs.CRISIS_REPAIR)
                self.surge_t[team] = defs.CRISIS_SURGE_T
            self.desperate[team] = True
            self.emit(("crisis", team))
            self.world.cast_ultimate(team)

    def decay_core(self, team, amount):
        c = self.world.teams[team].core
        if c.alive and c.invuln_t <= 0:
            c.hp -= amount
            if c.hp <= 0:
                self.world._destroy(c, None, 1 - team)


class VersusMatch(BaseMatch):
    mode = "versus"

    def __init__(self, factions, seed=None, headless=False, ults=None):
        super().__init__(seed, factions, headless)
        self.factions = factions
        ults = ults or (None, None)
        for team in (0, 1):
            self.world.teams[team].ult = defs.resolve_ult(factions[team], ults[team], self.rng)
        self._build_side(0)
        self._build_side(1)

    def stage_info(self, n=None):
        return defs.STAGES[(n or self.stage) - 1]

    def next_stage_t(self):
        if self.stage >= len(defs.STAGES):
            return None
        return defs.STAGES[self.stage][0]

    def update(self, dt):
        w = self.world
        if self.phase == "intro":
            self.intro_t -= dt
            for b in self.boards:
                b.update(dt, 0, False)
            w.step(dt)
            if self.intro_t <= 0:
                self.phase = "battle"
                self.emit(("start",))
                for b in self.boards:
                    b.acc = b.rng.uniform(0.6, 1.2)
            return
        if self.phase == "over":
            self.over_t += dt
            for b in self.boards:
                b.update(dt, 0, False)
            w.step(dt)
            return
        self.t += dt
        while self.stage < len(defs.STAGES) and self.t >= defs.STAGES[self.stage][0]:
            self.stage += 1
            self.emit(("stage", self.stage))
            if self.stage == 5:
                for ts in w.teams:
                    ts.stage_dmg = 1.2
                    ts.struct_taken = 1.25
        base = defs.STAGES[self.stage - 1][3]
        for team in ((0, 1) if self.world._tick & 1 else (1, 0)):
            iv = base * (0.8 if self.desperate[team] else 1.0)
            if self.surge_t[team] > 0:
                self.surge_t[team] -= dt
                iv = base * defs.CRISIS_SURGE_IV
            for si, ball in self.boards[team].update(dt, iv, True):
                self.apply_slot(team, si)
        w.step(dt)
        if self.t > defs.SUDDEN_DEATH_T:
            if self.t - dt <= defs.SUDDEN_DEATH_T:
                self.emit(("sudden",))
            rate = 0.002 + 0.00005 * (self.t - defs.SUDDEN_DEATH_T)
            for team in (0, 1):
                c = w.teams[team].core
                self.decay_core(team, c.max_hp * rate * dt)
        for team in (0, 1):
            self.check_crisis(team)
        alive = [w.teams[0].core.alive, w.teams[1].core.alive]
        if not all(alive):
            if alive[0]:
                self.winner = 0
            elif alive[1]:
                self.winner = 1
            else:
                self.winner = 0 if w.teams[0].stats["kills"] >= w.teams[1].stats["kills"] else 1
            self.phase = "over"
            self.emit(("victory", self.winner))


class CrisisMatch(BaseMatch):
    mode = "crisis"
    WAVE_IV = 32.0

    def __init__(self, faction, difficulty="normal", seed=None, headless=False, ult=None):
        super().__init__(seed, (faction, "void"), headless)
        self.faction = faction
        self.world.teams[0].ult = defs.resolve_ult(faction, ult, self.rng)
        self.difficulty = difficulty
        self.diff = defs.CRISIS_DIFFICULTY[difficulty]
        self._build_side(0, hp_mult=1.15)
        self.rift = self.world.add_structure("rift", 1, WORLD_W - 140, MID_Y)
        self.world.teams[1].core = self.rift
        self.wave = 0
        self.next_wave = 5.0
        self.queue = []
        self.wave_mods = set()
        self.pending_wave = None     # (spawn_at, wave)
        self.calamity_wait = 0
        self.mod_log = []
        self.best_wave = 0
        self.kills_at_wave = 0

    def void_adapt(self):
        """虚空适应倍率：守方强化加成超过 Lv8 的部分按 CRISIS_ADAPT 比例转移给新生成的虚空单位。
        （强化无上限时保持危机模式难度，并抵消各阵营升级快慢的差异）"""
        base = 1.0 + defs.upgrade_bonus(8)
        excess = (1.0 + self.world.teams[0].upg) / base - 1.0
        return 1.0 + defs.CRISIS_ADAPT * max(0.0, excess)

    def stage_for_wave(self, w):
        return 1 + (w >= 3) + (w >= 6) + (w >= 10) + (w >= 15)

    def update(self, dt):
        w = self.world
        if self.phase == "intro":
            self.intro_t -= dt
            for b in self.boards:
                b.update(dt, 0, False)
            w.step(dt)
            if self.intro_t <= 0:
                self.phase = "battle"
                self.emit(("start",))
            return
        if self.phase == "over":
            self.over_t += dt
            for b in self.boards:
                b.update(dt, 0, False)
            w.step(dt)
            return
        self.t += dt
        if self.t >= self.next_wave:
            self._start_wave()
        ns = self.stage_for_wave(self.wave)
        while self.stage < ns:
            self.stage += 1
            self.emit(("stage", self.stage))
        iv = max(1.25, 2.4 - 0.06 * self.wave) * (0.85 if self.desperate[0] else 1.0)
        for si, ball in self.boards[0].update(dt, iv, self.wave > 0):
            self.apply_slot(0, si)
        for si, ball in self.boards[1].update(dt, 0, False):
            self._apply_calamity(si)
        if self.pending_wave is not None:
            at, wave = self.pending_wave
            if self.t >= at or (self.calamity_wait <= 0 and self.t >= at - 2.0):
                self.pending_wave = None
                self._compose(wave)
        if self.queue:
            keep = []
            for item in self.queue:
                if item[0] <= self.t:
                    self._spawn_void(*item[1:])
                else:
                    keep.append(item)
            self.queue = keep
        w.step(dt)
        self.check_crisis(0, recharge=defs.CRISIS_ULT_CD)
        if not w.teams[0].core.alive:
            self.phase = "over"
            self.winner = 1
            self.emit(("defeat", self.wave))

    def _start_wave(self):
        self.wave += 1
        self.next_wave = self.t + self.WAVE_IV
        self.wave_mods = set()
        n = min(3, 1 + self.wave // 6)
        self.calamity_wait = n
        b = self.boards[1]
        for i in range(n):
            b.add_extra(1)
        self.pending_wave = (self.t + 4.5, self.wave)
        w = self.world
        for s in w.tstructs[0]:
            if s.alive and s.kind in ("guard", "core"):
                s.hp = min(s.max_hp, s.hp + s.max_hp * 0.04)
        self.emit(("wave", self.wave))
        if self.wave == 21:
            self.emit(("surge",))

    def _apply_calamity(self, si):
        self.calamity_wait -= 1
        slot = defs.CALAMITY_SLOTS[si]
        k = slot["kind"]
        self.wave_mods.add(k)
        self.mod_log.append((self.t, si))
        if len(self.mod_log) > 6:
            del self.mod_log[0]
        self.emit(("calamity", si, k))
        w = self.world
        if k == "corrode":
            w.teams[0].struct_taken = 1.3
            w.teams[0].corrode_t = 30.0
        elif k == "meteor":
            cnt = 5 + self.wave // 3
            for i in range(cnt):
                self.queue.append([self.t + 3.0 + i * 1.6, "__meteor__", None, None])

    def _compose(self, wave):
        mods = self.wave_mods
        budget = (10 + 5 * wave + 0.25 * wave * wave) * self.diff["budget"]
        if "swarm" in mods:
            budget *= 1.4
        pool = [("void_larva", 4.0)]
        if wave >= 2:
            pool.append(("void_spitter", 3.0))
        if wave >= 4:
            pool.append(("void_carapace", 2.0))
        if wave >= 6:
            pool.append(("void_flyer", 2.5))
        if wave >= 9:
            pool.append(("void_brood", 1.0))
        tot = sum(p[1] for p in pool)
        keys = []
        if wave % 5 == 0:
            for _ in range(1 + wave // 15):
                keys.append(("void_behemoth", False))
        if wave % 10 == 0:
            keys.append(("void_lord", False))
        if "boss" in mods:
            keys.append(("void_carapace", True))
        while budget > 0:
            r = self.rng.uniform(0, tot)
            for k, wt in pool:
                r -= wt
                if r <= 0:
                    break
            elite = "elite" in mods and self.rng.random() < 0.25
            keys.append((k, elite))
            budget -= UNITS[k]["cost"]
        self.rng.shuffle(keys)
        dur = 5.0 + len(keys) * 0.18
        for i, (k, elite) in enumerate(keys):
            delay = (i / max(1, len(keys))) * dur
            if UNITS[k]["tier"] >= 4:
                delay = dur * 0.5
            self.queue.append([self.t + delay, k, elite, wave])

    def _spawn_void(self, key, elite, wave):
        w = self.world
        if key == "__meteor__":
            targets = [u for u in w.units if u.alive and u.team == 0]
            targets += [s for s in w.tstructs[0] if s.alive]
            if not targets:
                return
            t = self.rng.choice(targets)
            w.zones.append(Zone("strike", 1, t.x + self.rng.uniform(-40, 40), t.y + self.rng.uniform(-30, 30), 75,
                                0, delay=1.2, dmg=60 + 8 * self.wave, data="meteor"))
            self.emit(("meteor_warn", t.x, t.y))
            return
        if w.counts[1] >= defs.UNIT_CAP + 30 and UNITS[key]["tier"] < 4:
            return
        surge = max(0, wave - 20)       # 第20波后“虚空狂潮”加速升级，保证无尽模式终会结束
        hp_mult = (1 + 0.10 * (wave - 1) + 0.004 * (wave - 1) ** 2) * self.diff["hp"] * (1 + 0.08 * surge)
        dmg_mult = (1 + 0.05 * (wave - 1)) * (1 + 0.12 * surge)
        adapt = self.void_adapt()
        hp_mult *= adapt
        dmg_mult *= adapt
        sq = UNITS[key]["squad"]
        bx = self.rift.x - 40 + self.rng.uniform(-30, 30)
        by = MID_Y + self.rng.uniform(-260, 260)
        mods = self.wave_mods
        for k in range(sq):
            u = w.spawn(key, 1, bx + self.rng.uniform(-12, 12), by + (k - (sq - 1) / 2) * 20,
                        elite=elite, hp_mult=hp_mult, dmg_mult=dmg_mult)
            if "frenzy" in mods:
                u.as_buff = 0.35
                u.as_t = 1e9
            if "swift" in mods:
                u.ms_buff = 0.3
                u.ms_t = 1e9
            if "armor" in mods:
                u.armor = min(0.75, u.armor + 0.15)
            if u.tier >= 4:
                self.emit(("boss", u))
