"""数值控制台：调整每个兵种/防御塔/阵营被动的全部数值，带恢复默认与快速评测。"""
import math
import os
import random

import pygame

from sim import defs
from gfx import common as C
from gfx import dd
from gfx.common import SW, SH, blit_text, text, mix, lighten, darken
from gfx.ui import Button, draw_panel
from gfx.sprites import bank
from .base import Scene

SKIP = {"name", "faction", "tier", "role", "art", "draw", "desc", "key", "prefer", "kind", "proj", "dtype",
        "air", "flying", "mech", "undead", "berserk"}
LABELS = {
    "hp": "生命值", "armor": "护甲(减伤比例)", "speed": "移动速度", "r": "体型半径", "squad": "每次出兵数量",
    "evasion": "闪避率", "regen": "生命再生/秒", "thorns": "荆棘反伤比例", "reassemble": "阵亡重组几率", "cost": "波次预算消耗",
    "dmg": "伤害", "cd": "间隔/冷却(秒)", "range": "射程/距离", "pspeed": "弹道速度", "splash": "溅射半径",
    "siege": "攻城倍率", "multishot": "多重目标数", "jumps": "弹射次数", "falloff": "弹射衰减", "jump_r": "弹射距离",
    "angle": "喷射角度", "cleave_r": "顺劈半径", "cleave_pct": "顺劈比例", "first": "首击倍率", "flight": "炮弹飞行(秒)",
    "slow.0": "减速比例", "slow.1": "减速时长", "burn.0": "灼烧伤害/秒", "burn.1": "灼烧时长",
    "heal": "治疗量", "amount": "治疗量", "n": "数量", "t": "持续(秒)", "dps": "每秒伤害", "dur": "持续(秒)",
    "length": "长度", "stun": "眩晕(秒)", "knock": "击退力度", "tick": "伤害间隔", "val": "数值", "r_": "半径",
    "w": "宽度", "pct": "治疗(最大生命比例)", "fly_z": "飞行高度", "hover": "悬浮高度",
    "heal_pulse": "治疗脉冲（每3秒）", "cost": "费用", "shield": "护盾", "shield_period": "护盾周期(秒)",
}
GROUP = {"atk": "攻击", "aura": "光环", "on_death": "亡语"}
SKILL_NAMES = {"heal": "治疗术", "charge": "俯冲", "holy_nova": "圣光新星", "raise": "唤起亡者", "army": "亡者大军",
               "bloodlust": "嗜血术", "stomp": "战争践踏", "bladestorm": "剑刃风暴", "laser": "湮灭激光",
               "entangle": "缠绕", "rejuv": "回春术", "starfall": "星辰坠落", "spawn_larva": "孵化",
               "judgment": "审判之光", "freeze_nova": "冰封新星", "warcry": "先祖战吼", "salvo": "导弹齐射",
               "deploy": "投放机器人", "rootwave": "根须穿刺", "grove": "林地之息"}
INTS = {"squad", "n", "jumps", "multishot", "waves", "seraphs", "paladins", "revive_max", "warriors", "archers",
        "aboms", "raise_max", "wyrms", "wolves", "taurens", "warheads", "turrets", "tanks", "flamers", "stars",
        "arrows", "rangers", "bears", "upg_cap", "upg_overflow_n", "bless_lv"}
RULE_ORDER = ["upg_cap_on", "upg_cap", "upg_a", "upg_k", "upg_overflow_n"]
RULE_LABELS = {
    "upg_cap_on": "强化等级上限开关", "upg_cap": "强化等级上限", "upg_a": "收益曲线·强度",
    "upg_k": "收益曲线·平缓度", "upg_overflow_n": "满员时每N次出兵=1级",
}
FLAT = {"passives", "rules"}        # 没有子条目的平铺分区
ULT_LABELS = {
    "power": "强度倍率（整体缩放）", "crisis_power": "危机模式额外强度倍率", "invuln": "核心无敌(秒)", "heal": "全军治疗比例", "range": "作用范围",
    "waves": "审判轮数", "wave_dmg": "每轮审判伤害", "wave_gap": "轮次间隔(秒)", "stun": "眩晕(秒)",
    "sword_dmg": "神谕之剑伤害", "sword_r": "神谕之剑半径", "seraphs": "炽天使数量", "paladins": "圣骑士数量",
    "land_dmg": "降临冲击伤害", "land_r": "降临冲击半径", "core_heal": "核心恢复比例", "window": "可复活时间窗(秒)",
    "revive_max": "最多复活数量", "revive_hp": "复活生命比例", "shield": "护盾(最大生命比例)", "shield_t": "护盾持续(秒)",
    "dmg_buff": "伤害加成", "as_buff": "攻速加成", "ms_buff": "移速加成", "buff_t": "增益持续(秒)",
    "nova_dmg": "圣光新星伤害", "nova_r": "圣光新星半径", "warriors": "骷髅战士数量", "archers": "骷髅弓手数量",
    "aboms": "憎恶数量", "radius": "瘟疫潮半径", "wave_t": "瘟疫潮扩散(秒)", "dmg": "伤害",
    "pct": "额外伤害(最大生命比例)", "pct_cap": "额外伤害上限", "dot": "凋零每秒伤害", "dot_t": "凋零持续(秒)",
    "field_r": "瘟疫区半径", "field_t": "瘟疫区持续(秒)", "field_dps": "瘟疫区每秒伤害", "raise_max": "最多化为骷髅",
    "freeze": "冰冻(秒)", "frozen_mult": "冰冻易伤倍率", "shatter": "碎冰伤害", "shatter_pct": "碎冰额外(最大生命比例)",
    "shatter_cap": "碎冰额外上限", "slow": "减速比例", "slow_t": "减速(秒)", "absorb": "核心护盾值",
    "wyrms": "冰霜巨龙数量", "life": "英灵存在(秒)", "land_stun": "降临眩晕(秒)", "lifesteal": "吸血比例",
    "bless_lv": "英灵回归时全军强化等级",
    "wolves": "狼骑兵数量", "taurens": "牛头人数量", "length": "裂谷长度", "width": "裂谷宽度", "speed": "裂谷蔓延速度",
    "lava_t": "熔岩持续(秒)", "lava_dps": "熔岩每秒伤害", "slam_r": "震地半径", "slam_dmg": "震地伤害",
    "slam_stun": "震地眩晕(秒)",
    "search": "锁定搜索范围", "delay": "核弹倒计时(秒)", "warheads": "弹头数量", "gap": "弹头间隔(秒)",
    "r_in": "毁灭中心半径", "r_out": "冲击波半径", "dmg_in": "中心伤害", "dmg_out": "边缘伤害", "rad_r": "辐射区半径",
    "rad_t": "辐射持续(秒)", "rad_dps": "辐射每秒伤害", "emp_r": "电磁脉冲半径", "emp_stun": "电磁脉冲瘫痪(秒)",
    "emp_dmg": "电磁脉冲伤害", "turrets": "重型炮台数量", "turret_hp": "炮台生命", "turret_dmg": "炮台伤害",
    "turret_t": "炮台持续(秒)", "tanks": "空降坦克数量", "flamers": "空降喷火机甲数量", "root_r": "缠绕范围",
    "root_t": "缠绕(秒)", "root_dmg": "缠绕伤害", "stars": "流星数量", "star_dmg": "流星伤害", "star_r": "流星半径",
    "dur": "流星雨持续(秒)", "spear_dmg": "月神之矛伤害", "spear_r": "月神之矛半径", "rain_r": "箭雨范围",
    "arrows": "箭雨轮数", "arrow_dmg": "每轮箭雨伤害", "ev_buff": "闪避加成", "rangers": "游侠数量", "bears": "熊德数量",
}
SECTIONS = {"unit": "units", "tower": "towers", "struct": "struct", "ult": "ults"}
PASSIVE_LABELS = {
    "light_ooc_regen": "圣光·脱战每秒回复比例", "light_ooc_delay": "圣光·脱战判定(秒)", "elf_evasion": "精灵·基础闪避",
    "orc_berserk_hp": "兽人·狂怒生命阈值", "orc_berserk_as": "兽人·狂怒攻速加成", "orc_berserk_ms": "兽人·狂怒移速加成",
    "mech_shield": "机械·护盾比例", "mech_shield_delay": "机械·护盾回复延迟(秒)",
}
def draw_reset_icon(screen, rect):
    """“恢复默认”小图标：绘制的圆形箭头（字体里没有 ↺ 字形，会显示成方框）。"""
    cx, cy = rect.center
    r = min(rect.w, rect.h) * 0.28
    a0, a1 = math.radians(-200), math.radians(40)
    pts = [(cx + math.cos(a0 + (a1 - a0) * i / 12) * r, cy + math.sin(a0 + (a1 - a0) * i / 12) * r) for i in range(13)]
    dd.lines(screen, (255, 255, 255), False, pts, 2)
    ex, ey = pts[-1]
    tx, ty = -math.sin(a1), math.cos(a1)
    nx, ny = math.cos(a1), math.sin(a1)
    s = r * 0.75
    dd.polygon(screen, (255, 255, 255), [(ex + tx * s, ey + ty * s), (ex + nx * s * 0.6, ey + ny * s * 0.6),
                                          (ex - nx * s * 0.6, ey - ny * s * 0.6)])


def collect(dd, prefix=""):
    out = []
    for k, v in dd.items():
        if k in SKIP or isinstance(v, bool) or isinstance(v, str):
            continue
        # 组合攻击的 atk.dmg 只是 HUD 摘要，实际伤害在各 behavior 里，避免误以为改它有效
        if k == "dmg" and prefix.rstrip(".") in ("atk", "atk2") and isinstance(dd.get("behaviors"), list):
            continue
        p = prefix + k
        if isinstance(v, (int, float)):
            out.append(p)
        elif isinstance(v, dict):
            out += collect(v, p + ".")
        elif isinstance(v, (list, tuple)):
            if v and isinstance(v[0], dict):
                for i, sk in enumerate(v):
                    out += collect(sk, f"{p}.{i}.")
            else:
                for i, x in enumerate(v):
                    if isinstance(x, (int, float)) and not isinstance(x, bool):
                        out.append(f"{p}.{i}")
    return out


def label_for(path, dd):
    parts = path.split(".")
    if parts[0] == "skills":
        sk = dd["skills"][int(parts[1])]
        leaf = parts[2]
        nm = SKILL_NAMES.get(sk.get("name"), sk.get("name"))
        lab = LABELS.get(leaf, leaf)
        if leaf == "r":
            lab = "半径"
        return f"{nm}·{lab}"
    if parts[0] == "atk2" and len(parts) == 2:
        return {"cd": "副武器·间隔/冷却", "range": "副武器·射程/距离"}.get(parts[1], "副武器·" + LABELS.get(parts[1], parts[1]))
    if len(parts) >= 4 and parts[0] in ("atk", "atk2") and parts[1] == "behaviors":
        leaf = parts[-1]
        lab = {"speed": "弹道速度", "count": "数量", "splash_pct": "溅射比例"}.get(leaf, LABELS.get(leaf, leaf))
        if leaf == "r":
            lab = "半径"
        which = "副武器" if parts[0] == "atk2" else "主武器"
        return f"{which}·行为{int(parts[2]) + 1}·{lab}"
    if parts[0] in GROUP:
        leaf = ".".join(parts[1:])
        lab = LABELS.get(leaf, leaf)
        if leaf == "r":
            lab = "半径"
        return f"{GROUP[parts[0]]}·{lab}"
    return LABELS.get(path, PASSIVE_LABELS.get(path, path))


def step_for(path, default):
    leaf = path.split(".")[-1]
    if leaf in INTS:
        return 1
    if leaf == "hp":
        return 10
    a = abs(default)
    if a == 0:
        return 0.01
    if a < 1:
        return 0.01
    if a < 10:
        return 0.1
    if a < 100:
        return 1
    if a < 1000:
        return 5
    return 50


def fmt(v, path, default):
    leaf = path.split(".")[-1]
    if leaf in INTS:
        return str(int(round(v)))
    a = abs(default) if default else abs(v)
    if a >= 100:
        return f"{v:.0f}"
    if a >= 10:
        return f"{v:.1f}"
    return f"{v:.2f}"


class ConsoleScene(Scene):
    def __init__(self, app):
        super().__init__(app)
        self.t = 0.0
        self.bg = C.screen_gradient((14, 16, 24), (6, 7, 10))
        self.cats = [(f, defs.FACTIONS[f]["name"]) for f in defs.FACTION_ORDER] + [
            ("void", "虚空天灾"), ("towers", "防御塔"), ("passives", "阵营被动"), ("ults", "危机大招"),
            ("rules", "对局规则")]
        self.cat = defs.FACTION_ORDER[0]
        self.cat_scroll = 0
        self.entries = []
        self.entry = None
        self.rows = []
        self.scroll = 0
        self.edit = None           # (row_index, text)
        self.text_input = False
        self.msg = ""
        self.msg_t = 0.0
        self.pool = None
        self.futures = []
        self.test_res = None
        self.test_key = None
        self.confirm_all = 0.0
        self.buttons = [
            Button((600, SH - 70, 200, 46), "恢复此项默认", self._reset_entry, (120, 90, 60), 17),
            Button((812, SH - 70, 200, 46), "全部恢复默认", self._reset_all, (140, 60, 60), 17),
            Button((1024, SH - 70, 200, 46), "快速评测", self._quick_test, (60, 110, 80), 17),
            Button((SW - 230, SH - 70, 200, 46), "返回", self._back, (80, 80, 100), 18),
        ]
        self._select_cat(self.cat)

    # ------------------------------------------------------------ 数据
    CAT_ROWS = 13

    def _cat_rects(self):
        out = []
        for i, (c, name) in enumerate(self.cats[self.cat_scroll:self.cat_scroll + self.CAT_ROWS]):
            out.append((c, name, pygame.Rect(30, 110 + i * 52, 200, 46)))
        return out

    def _select_cat(self, c):
        self.cat = c
        try:
            idx = [k for k, _ in self.cats].index(c)
        except ValueError:
            idx = 0
        if idx < self.cat_scroll:
            self.cat_scroll = idx
        elif idx >= self.cat_scroll + self.CAT_ROWS:
            self.cat_scroll = idx - self.CAT_ROWS + 1
        self.cat_scroll = max(0, min(max(0, len(self.cats) - self.CAT_ROWS), self.cat_scroll))
        if c in defs.FACTIONS or c == "void":
            keys = [k for k, u in defs.DEFAULT_UNITS.items() if u["faction"] == c]
            keys.sort(key=lambda k: (defs.DEFAULT_UNITS[k]["tier"], k))
            self.entries = [("unit", k) for k in keys]
        elif c == "towers":
            self.entries = [("struct", "guard"), ("struct", "core")] + \
                           [("tower", s) for s in defs.TOWER_NAMES if s in defs.TOWER_ATK]
        elif c == "ults":
            self.entries = [("ult", k) for f in defs.FACTION_ORDER for k in defs.ults_of(f)]
        elif c == "rules":
            self.entries = [("rules", None)]
        else:
            self.entries = [("passives", None)]
        self._select_entry(self.entries[0])

    def _dicts(self, entry):
        kind, key = entry
        if kind == "unit":
            return defs.UNITS[key], defs.DEFAULT_UNITS[key], "units"
        if kind == "tower":
            return defs.TOWER_ATK[key], defs.DEFAULT_TOWER_ATK[key], "towers"
        if kind == "struct":
            return defs.STRUCT_BASE[key], defs.DEFAULT_STRUCT[key], "struct"
        if kind == "ult":
            return defs.ULTS[key], defs.DEFAULT_ULTS[key], "ults"
        if kind == "rules":
            return defs.RULES, defs.DEFAULT_RULES, "rules"
        return defs.PASSIVES, defs.DEFAULT_PASSIVES, "passives"

    def _entry_rect(self, i):
        if len(self.entries) > 9:
            return pygame.Rect(250, 110 + i * 40, 320, 36)
        return pygame.Rect(250, 110 + i * 70, 320, 64)

    def _select_entry(self, e):
        self.entry = e
        self.scroll = 0
        self.edit = None
        self.text_input = False
        self.test_res = None
        cur, dd, _ = self._dicts(e)
        # collect() 只收集数值；对局规则含开关，按固定顺序列出
        paths = list(RULE_ORDER) if e[0] == "rules" else collect(dd)
        self.rows = []
        for p in paths:
            self.rows.append(p)

    def _entry_name(self, e):
        kind, key = e
        if kind == "unit":
            return defs.DEFAULT_UNITS[key]["name"]
        if kind == "tower":
            return defs.TOWER_NAMES.get(key, key)
        if kind == "struct":
            return "护卫塔·基础属性" if key == "guard" else "核心·基础属性"
        if kind == "ult":
            u = defs.DEFAULT_ULTS[key]
            return f"{defs.FACTIONS[u['faction']]['short']} · {u['name']}"
        if kind == "rules":
            return "强化规则"
        return "阵营被动"

    def _modified(self, e):
        kind, key = e
        ov = self.app.settings.overrides
        if kind in FLAT:
            return bool(ov.get(kind))
        return bool(ov.get(SECTIONS[kind], {}).get(key))

    def _get(self, path):
        cur, dd, _ = self._dicts(self.entry)
        return defs.get_path(cur, path), defs.get_path(dd, path)

    def _set(self, path, v):
        kind, key = self.entry
        cur, dd, sec = self._dicts(self.entry)
        d = defs.get_path(dd, path)
        leaf = path.split(".")[-1]
        if isinstance(d, bool):
            v = bool(v)
        elif leaf in INTS:
            v = max(1, int(round(v)))
        else:
            v = max(0.0, float(v))
            if leaf in ("armor", "evasion", "thorns", "reassemble", "cleave_pct", "falloff", "0") and v > 0.95 and d <= 1:
                v = 0.95
            if leaf == "cd" and v < 0.05:
                v = 0.05
            if leaf == "upg_k" and v < 0.5:
                v = 0.5
            v = round(v, 4)
        ov = self.app.settings.overrides
        if sec in FLAT:
            tgt = ov.setdefault(sec, {})
            if v == d if isinstance(d, bool) else abs(v - d) < 1e-9:
                tgt.pop(path, None)
                if not tgt:
                    ov.pop(sec, None)
            else:
                tgt[path] = v
        else:
            tgt = ov.setdefault(sec, {}).setdefault(key, {})
            if abs(v - d) < 1e-9:
                tgt.pop(path, None)
                if not tgt:
                    ov[sec].pop(key, None)
            else:
                tgt[path] = v
        defs.apply_overrides(ov)
        self.app.settings.save_overrides()

    def _reset_entry(self):
        kind, key = self.entry
        ov = self.app.settings.overrides
        if kind in FLAT:
            ov.pop(kind, None)
        else:
            ov.get(SECTIONS[kind], {}).pop(key, None)
        defs.apply_overrides(ov)
        self.app.settings.save_overrides()
        self._flash(f"已恢复「{self._entry_name(self.entry)}」的默认数值")

    def _reset_all(self):
        if self.confirm_all <= 0:
            self.confirm_all = 3.0
            self._flash("再次点击「全部恢复默认」以确认")
            return
        self.confirm_all = 0
        self.app.settings.overrides = {}
        defs.apply_overrides({})
        self.app.settings.save_overrides()
        self._flash("已恢复全部默认数值")

    def _flash(self, s):
        self.msg = s
        self.msg_t = 3.0

    def _back(self):
        self._stop_pool()
        from .menu import MenuScene
        self.app.switch(MenuScene(self.app))

    def leave(self):
        self._stop_pool()

    def _stop_pool(self):
        if self.pool is not None:
            try:
                self.pool.shutdown(wait=False, cancel_futures=True)
            except Exception:
                pass
            self.pool = None

    # ------------------------------------------------------------ 快速评测
    def _quick_test(self):
        kind, key = self.entry
        if kind != "unit" or defs.UNITS[key]["faction"] not in defs.FACTIONS or \
                defs.UNITS[key]["role"] not in defs.FACTIONS[defs.UNITS[key]["faction"]]["roles"]:
            self._flash("快速评测仅适用于具备 m1/r1/t2a/t2b/t3/t4 六个角色的常规兵种")
            return
        if self.futures:
            return
        from concurrent.futures import ProcessPoolExecutor
        from sim.arena import fight
        role = defs.UNITS[key]["role"]
        fac = defs.UNITS[key]["faction"]
        if self.pool is None:
            self.pool = ProcessPoolExecutor(max_workers=max(2, min(8, (os.cpu_count() or 4) - 1)))
        ov = self.app.settings.overrides
        self.futures = []
        for f in defs.FACTION_ORDER:
            if f == fac:
                continue
            ok = defs.FACTIONS[f]["roles"][role]
            for s in range(6):
                seed = random.randrange(1 << 30)
                self.futures.append(self.pool.submit(fight, (key, ok, seed, ov)))
                self.futures.append(self.pool.submit(fight, (ok, key, seed + 1, ov)))
        self.test_key = key
        self.test_res = None
        self._flash("评测中……（每个对手 12 场同价值部队对战）")

    def _poll_test(self):
        if not self.futures:
            return
        if all(f.done() for f in self.futures):
            key = self.test_key
            agg = {}
            for f in self.futures:
                try:
                    a, b, s = f.result()
                except Exception:
                    continue
                if a == key:
                    opp, sc = b, s
                else:
                    opp, sc = a, -s
                agg.setdefault(opp, []).append(sc)
            self.futures = []
            self.test_res = (key, {k: (sum(1 for x in v if x > 0) / len(v), sum(v) / len(v)) for k, v in agg.items()})
            self._flash("评测完成")

    # ------------------------------------------------------------ 输入
    def _row_rects(self):
        out = []
        top = 250
        rowh = 36
        per_col = 13
        for i, p in enumerate(self.rows[self.scroll:self.scroll + per_col * 2]):
            col = i // per_col
            r = i % per_col
            x = 600 + col * 490
            y = top + r * rowh
            out.append((self.scroll + i, p, pygame.Rect(x, y, 470, rowh - 4)))
        return out

    def handle(self, ev):
        if self.edit is not None and ev.type == pygame.KEYDOWN:
            idx, s = self.edit
            if ev.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
                try:
                    self._set(self.rows[idx], float(s))
                except ValueError:
                    self._flash("请输入数字")
                self.edit = None
                self.text_input = False
            elif ev.key == pygame.K_ESCAPE:
                self.edit = None
                self.text_input = False
            elif ev.key == pygame.K_BACKSPACE:
                self.edit = (idx, s[:-1])
            else:
                ch = ev.unicode
                if ch and (ch.isdigit() or ch in ".-") and len(s) < 10:
                    self.edit = (idx, s + ch)
            return
        for b in self.buttons:
            if b.handle(ev):
                self.app.click()
                return
        if ev.type == pygame.KEYDOWN and ev.key == pygame.K_ESCAPE:
            self._back()
            return
        if ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1:
            mx, my = ev.pos
            for c, name, r in self._cat_rects():
                if r.collidepoint(mx, my):
                    self.app.click()
                    self._select_cat(c)
                    return
            for i, e in enumerate(self.entries):
                r = self._entry_rect(i)
                if r.collidepoint(mx, my):
                    self.app.click()
                    self._select_entry(e)
                    return
            for idx, p, r in self._row_rects():
                cur, d = self._get(p)
                minus = pygame.Rect(r.x + 250, r.y + 3, 26, r.h - 6)
                plus = pygame.Rect(r.x + 366, r.y + 3, 26, r.h - 6)
                box = pygame.Rect(r.x + 280, r.y + 3, 82, r.h - 6)
                reset = pygame.Rect(r.x + 440, r.y + 3, 26, r.h - 6)
                if isinstance(d, bool):
                    if pygame.Rect(r.x + 250, r.y + 3, 142, r.h - 6).collidepoint(mx, my) or \
                            (reset.collidepoint(mx, my) and cur != d):
                        self._set(p, not cur)
                        self.app.click()
                        return
                    continue
                mult = 10 if pygame.key.get_mods() & pygame.KMOD_SHIFT else 1
                st = step_for(p, d) * mult
                if minus.collidepoint(mx, my):
                    self._set(p, cur - st)
                    self.app.click()
                    return
                if plus.collidepoint(mx, my):
                    self._set(p, cur + st)
                    self.app.click()
                    return
                if box.collidepoint(mx, my):
                    self.edit = (idx, "")
                    self.text_input = True
                    return
                if reset.collidepoint(mx, my) and abs(cur - d) > 1e-9:
                    self._set(p, d)
                    self.app.click()
                    return
        if ev.type == pygame.MOUSEWHEEL:
            mx, my = C.mouse_design()
            if mx < 240 and len(self.cats) > self.CAT_ROWS:
                self.cat_scroll = max(0, min(len(self.cats) - self.CAT_ROWS,
                                             self.cat_scroll - ev.y))
                return
            for idx, p, r in self._row_rects():
                if r.collidepoint(mx, my):
                    cur, d = self._get(p)
                    if isinstance(d, bool):
                        return
                    mult = 10 if pygame.key.get_mods() & pygame.KMOD_SHIFT else 1
                    self._set(p, cur + step_for(p, d) * mult * (1 if ev.y > 0 else -1))
                    return
            if mx > 590 and len(self.rows) > 26:
                self.scroll = max(0, min(len(self.rows) - 26, self.scroll - ev.y * 2))

    def update(self, dt):
        self.t += dt
        if self.msg_t > 0:
            self.msg_t -= dt
        if self.confirm_all > 0:
            self.confirm_all -= dt
        self._poll_test()
        if self.app.audio:
            self.app.audio.update(dt)

    # ------------------------------------------------------------ 绘制
    def draw(self, screen):
        screen.blit(self.bg, (0, 0))
        blit_text(screen, "数值控制台", 34, (255, 226, 160), (30, 30), bold=True, outline=2)
        blit_text(screen, "调整兵种 / 防御塔 / 阵营被动 / 危机大招 / 对局规则。点击数值可直接输入，＋/－ 或滚轮微调（按住 Shift ×10）。"
                          "修改自动保存，对新开局生效，也会用于视频工坊。", 15, (170, 176, 192), (32, 76))
        for c, name, r in self._cat_rects():
            col = defs.FACTIONS[c]["color"] if c in defs.FACTIONS else defs.VOID["color"] if c == "void" else (180, 180, 200)
            sel = c == self.cat
            draw_panel(screen, r, mix((20, 22, 30), col, 0.25 if sel else 0.08),
                       lighten(col, 0.3) if sel else (70, 72, 84), 235, 10)
            blit_text(screen, name, 19, lighten(col, 0.3) if sel else (210, 214, 226), r.center, "center", bold=True)
        if len(self.cats) > self.CAT_ROWS:
            blit_text(screen, f"滚轮查看分类 {self.cat_scroll + 1}-"
                              f"{min(len(self.cats), self.cat_scroll + self.CAT_ROWS)}/{len(self.cats)}",
                      12, (150, 156, 172), (30, 110 + self.CAT_ROWS * 52 + 4))
        for i, e in enumerate(self.entries):
            r = self._entry_rect(i)
            sel = e == self.entry
            draw_panel(screen, r, (26, 28, 40) if sel else (18, 20, 28), (200, 170, 100) if sel else (60, 62, 76), 235, 10)
            kind, key = e
            if kind == "ult":
                u = defs.DEFAULT_ULTS[key]
                em = bank().emblem(u["faction"], 26)
                dd.blit(screen, em, (r.x + 6, r.y + 5))
                blit_text(screen, ("★" if u["default"] else "") + u["name"], 17, (235, 238, 245), (r.x + 40, r.centery),
                          "midleft", bold=True)
                blit_text(screen, u["cat"], 13, (230, 170, 120), (r.x + 170, r.centery), "midleft")
            elif kind == "unit":
                u = defs.DEFAULT_UNITS[key]
                fac = u["faction"]
                por = bank().portrait(key, (fac, False), 50)
                dd.blit_center(screen, por, (r.x + 33, r.y + 32))
                blit_text(screen, u["name"], 19, (235, 238, 245), (r.x + 66, r.y + 10), bold=True)
                blit_text(screen, "★" * u["tier"], 13, (255, 210, 110), (r.x + 66, r.y + 38))
            else:
                blit_text(screen, self._entry_name(e), 17, (235, 238, 245), (r.x + 14, r.centery), "midleft", bold=True)
            if self._modified(e):
                blit_text(screen, "已修改", 13, (255, 150, 90), (r.right - 10, r.y + 8), "topright", bold=True)
        self._draw_editor(screen)
        for b in self.buttons:
            b.draw(screen, self.t)
        if self.msg_t > 0:
            blit_text(screen, self.msg, 18, (255, 230, 160), (SW - 30, 44), "midright", bold=True, outline=1)

    def _draw_editor(self, screen):
        r = pygame.Rect(590, 110, SW - 620, SH - 200)
        draw_panel(screen, r, (16, 18, 26), (110, 100, 80), 235, 14)
        e = self.entry
        kind, key = e
        x = r.x + 16
        if kind == "unit":
            u = defs.UNITS[key]
            fac = u["faction"]
            por = bank().portrait(key, (fac, False), 96)
            dd.blit_center(screen, por, (x + 48, r.y + 62))
            blit_text(screen, u["name"], 28, (255, 236, 200), (x + 112, r.y + 14), bold=True)
            blit_text(screen, u.get("desc", ""), 15, (180, 186, 200), (x + 112, r.y + 54))
            a = u["atk"]
            dps = a["dmg"] / max(0.05, a["cd"]) * a.get("multishot", 1)
            ehp = u["hp"] / max(0.05, 1 - u.get("armor", 0))
            blit_text(screen, f"推算秒伤 {dps:.1f}   有效生命(物理) {ehp:.0f}   每次出兵 ×{u['squad']}", 16, (140, 220, 160),
                      (x + 112, r.y + 80), bold=True)
        elif kind == "ult":
            u = defs.ULTS[key]
            em = bank().emblem(u["faction"], 72)
            dd.blit(screen, em, (x, r.y + 14))
            blit_text(screen, self._entry_name(e) + ("（默认）" if u["default"] else ""), 26, (255, 236, 200),
                      (x + 88, r.y + 14), bold=True)
            blit_text(screen, f"〔{u['cat']}〕{u['short']}", 15, (180, 186, 200), (x + 88, r.y + 52))
            blit_text(screen, "强度倍率由自动平衡得出，统一缩放该大招的伤害、召唤单位属性、增益与护盾；召唤的神话单位数值在对应阵营分类中调整。",
                      13, (140, 220, 160), (x + 88, r.y + 80))
        elif kind == "rules":
            blit_text(screen, "对局规则 · 强化", 26, (255, 236, 200), (x, r.y + 14), bold=True)
            blit_text(screen, "每次强化提高全军生命与伤害。加成按对数增长：总加成 = 强度 × ln(1 + 等级 ÷ 平缓度)，越往后每级收益越少。",
                      15, (180, 186, 200), (x, r.y + 54))
            blit_text(screen, "上限开关关闭时没有等级上限；打开后到达上限，“强化”槽改为派出基础兵种。兵力满员时被挡下的出兵也会折算为强化进度。",
                      15, (180, 186, 200), (x, r.y + 78))
            blit_text(screen, "修改对新开局生效，同样作用于视频工坊。", 13, (140, 220, 160), (x, r.y + 104))
        else:
            blit_text(screen, self._entry_name(e), 26, (255, 236, 200), (x, r.y + 18), bold=True)
            tip = {"struct": "影响所有阵营的同类建筑。", "tower": "该阵营防御塔的攻击方式数值（核心伤害为护卫塔×1.4，射程+30）。",
                   "passives": "内置五大阵营的被动能力参数（导入阵营的被动数值在 JSON 的 passive.traits 中）。"}[kind]
            blit_text(screen, tip, 15, (180, 186, 200), (x, r.y + 60))
        dd.line(screen, (70, 66, 56), (r.x + 12, 240), (r.right - 12, 240), 1)
        for idx, p, rr in self._row_rects():
            cur, d = self._get(p)
            is_bool = isinstance(d, bool)
            mod = (cur != d) if is_bool else abs(cur - d) > 1e-9
            dd.rect(screen, (28, 30, 42) if not mod else (46, 36, 24), rr, border_radius=6)
            if kind == "ult":
                lab = ULT_LABELS.get(p, p)
            elif kind == "rules":
                lab = RULE_LABELS.get(p, p)
            else:
                lab = label_for(p, defs.DEFAULT_UNITS[key] if kind == "unit" else self._dicts(e)[1])
            dim = kind == "rules" and p == "upg_cap" and not defs.RULES["upg_cap_on"]
            lc = (130, 134, 146) if dim else (220, 224, 234) if not mod else (255, 210, 140)
            blit_text(screen, lab + ("（未启用）" if dim else ""), 15, lc, (rr.x + 10, rr.centery), "midleft", bold=mod)
            if is_bool:
                tb = pygame.Rect(rr.x + 250, rr.y + 3, 142, rr.h - 6)
                dd.rect(screen, (60, 130, 80) if cur else (70, 72, 86), tb, border_radius=5)
                dd.rect(screen, (150, 230, 170) if cur else (110, 114, 130), tb, 1, border_radius=5)
                blit_text(screen, "开 · 有上限" if cur else "关 · 无上限", 15, (255, 255, 255), tb.center, "center",
                          bold=True)
                blit_text(screen, f"默认 {'开' if d else '关'}", 12, (130, 136, 150), (rr.x + 398, rr.centery), "midleft")
                if mod:
                    rs = pygame.Rect(rr.x + 440, rr.y + 3, 26, rr.h - 6)
                    dd.rect(screen, (110, 70, 50), rs, border_radius=5)
                    draw_reset_icon(screen, rs)
                continue
            minus = pygame.Rect(rr.x + 250, rr.y + 3, 26, rr.h - 6)
            plus = pygame.Rect(rr.x + 366, rr.y + 3, 26, rr.h - 6)
            box = pygame.Rect(rr.x + 280, rr.y + 3, 82, rr.h - 6)
            for b, s in ((minus, "－"), (plus, "＋")):
                dd.rect(screen, (60, 66, 90), b, border_radius=5)
                blit_text(screen, s, 15, (255, 255, 255), b.center, "center", bold=True)
            editing = self.edit is not None and self.edit[0] == idx
            dd.rect(screen, (12, 12, 18), box, border_radius=5)
            dd.rect(screen, (255, 210, 120) if editing else (80, 84, 100), box, 1, border_radius=5)
            vs = (self.edit[1] + ("|" if int(self.t * 2) % 2 == 0 else "")) if editing else fmt(cur, p, d)
            blit_text(screen, vs, 15, (255, 240, 200), box.center, "center", bold=True)
            blit_text(screen, f"默认 {fmt(d, p, d)}", 12, (130, 136, 150), (rr.x + 398, rr.centery), "midleft")
            if mod:
                rs = pygame.Rect(rr.x + 440, rr.y + 3, 26, rr.h - 6)
                dd.rect(screen, (110, 70, 50), rs, border_radius=5)
                draw_reset_icon(screen, rs)
        if kind == "rules":
            self._draw_upgrade_chart(screen, pygame.Rect(r.x + 500, 250, r.w - 516, 440))
        if len(self.rows) > 26:
            blit_text(screen, f"滚轮翻页 {self.scroll + 1}-{min(len(self.rows), self.scroll + 26)}/{len(self.rows)}", 13,
                      (150, 156, 170), (r.right - 16, r.bottom - 12), "bottomright")
        if self.futures:
            done = sum(1 for f in self.futures if f.done())
            blit_text(screen, f"评测进度 {done}/{len(self.futures)}", 16, (140, 220, 255), (r.x + 16, r.bottom - 40), bold=True)
        elif self.test_res and self.test_res[0] == key:
            y = r.bottom - 66
            blit_text(screen, "快速评测（同价值部队对战，胜率 / 平均剩余优势）：", 15, (140, 220, 255), (r.x + 16, y), bold=True)
            xx = r.x + 16
            for opp, (wr, adv) in self.test_res[1].items():
                u = defs.UNITS[opp]
                c = (140, 255, 150) if 0.35 <= wr <= 0.65 else (255, 150, 110)
                s = f"vs {u['name']} {wr * 100:.0f}% ({adv:+.2f})"
                rr = blit_text(screen, s, 15, c, (xx, y + 26), bold=True)
                xx = rr.right + 22

    def _draw_upgrade_chart(self, screen, r):
        """强化收益曲线实时预览：当前规则（含上限）与旧规则（每级 +4%、上限 Lv8）对比。"""
        draw_panel(screen, r, (14, 16, 22), (70, 70, 84), 235, 10)
        blit_text(screen, "强化收益曲线（全军生命与伤害加成）", 16, (255, 226, 160), (r.x + 14, r.y + 10), bold=True)
        cap = defs.upgrade_cap()
        lmax = 60 if cap is None else max(40, min(200, int(cap * 1.35) + 5))
        cur = [defs.upgrade_bonus(min(L, cap) if cap is not None else L) for L in range(lmax + 1)]
        old = [0.04 * min(L, 8) for L in range(lmax + 1)]
        ymax = max(0.4, max(cur), max(old)) * 1.12
        plot = pygame.Rect(r.x + 56, r.y + 44, r.w - 76, r.h - 128)

        def P(L, v):
            return plot.x + plot.w * L / lmax, plot.bottom - plot.h * v / ymax

        for i in range(5):
            yv = ymax * i / 4
            y = plot.bottom - plot.h * i / 4
            dd.line(screen, (38, 40, 52), (plot.x, y), (plot.right, y), 1)
            blit_text(screen, f"+{yv * 100:.0f}%", 12, (150, 156, 170), (plot.x - 6, y), "midright")
        step = 10 if lmax <= 80 else 20 if lmax <= 160 else 40
        for L in range(0, lmax + 1, step):
            x = plot.x + plot.w * L / lmax
            dd.line(screen, (38, 40, 52), (x, plot.y), (x, plot.bottom), 1)
            blit_text(screen, f"Lv{L}", 12, (150, 156, 170), (x, plot.bottom + 4), "midtop")
        dd.lines(screen, (110, 112, 124), False, [P(L, old[L]) for L in range(lmax + 1)], 2)
        dd.lines(screen, (255, 200, 90), False, [P(L, cur[L]) for L in range(lmax + 1)], 3)
        if cap is not None and cap <= lmax:
            x, yc = P(cap, cur[cap])
            dd.line(screen, (255, 110, 90), (x, plot.y), (x, plot.bottom), 2)
            blit_text(screen, f"上限 Lv{cap} · +{cur[cap] * 100:.0f}%", 13, (255, 140, 120), (x + 6, yc + 8), "topleft",
                      bold=True)
        for L in (8, 16, 32):
            if L > lmax or (cap is not None and L >= cap):
                continue
            x, y = P(L, cur[L])
            dd.circle(screen, (255, 236, 180), (x, y), 4)
            blit_text(screen, f"Lv{L} +{cur[L] * 100:.0f}%", 12, (255, 226, 160), (x - 4, y - 6), "bottomright",
                      bold=True, outline=1)
        ly = plot.bottom + 26
        dd.line(screen, (255, 200, 90), (r.x + 16, ly + 8), (r.x + 40, ly + 8), 3)
        blit_text(screen, "当前规则", 13, (225, 228, 236), (r.x + 46, ly + 8), "midleft")
        dd.line(screen, (110, 112, 124), (r.x + 130, ly + 8), (r.x + 154, ly + 8), 2)
        blit_text(screen, "旧规则（每级 +4%，上限 Lv8）", 13, (160, 164, 176), (r.x + 160, ly + 8), "midleft")
        parts = []
        for L in (1, 8, 16, 32):
            if cap is not None and L > cap:
                break
            parts.append(f"第{L}级 +{(defs.upgrade_bonus(L) - defs.upgrade_bonus(L - 1)) * 100:.1f}%")
        blit_text(screen, "每级收益：" + " · ".join(parts), 13, (190, 196, 210), (r.x + 16, ly + 30), "midleft")
