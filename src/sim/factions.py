"""阵营 JSON 导入：把外部 JSON 注册为完整的可玩阵营。

一个阵营 JSON 包含：名称/简称/格言/配色/说明、6 个常规兵种（m1 r1 t2a t2b t3 t4）、
可选的 1 个神话单位（危机大招召唤）、防御塔（引用现有塔型并覆盖数值）、被动（数值化）、
法术（复用 5 种法术模板）与 1~3 个危机大招（复用 15 个内置大招模板并覆盖数值）。

设计原则：
  * 兵种外观复用程序化美术（art 字段），按阵营配色重新上色；
  * 大招复用已经平衡过的实现（template），既能自由改名字/分类/说明/数值，又不需要写代码；
  * 导入后写入 %APPDATA%\\TowerWarSim\\factions\\<id>.json，下次启动自动加载；
  * 所有错误集中收集为 FactionError.errors，界面里逐条显示，便于修正 JSON。

本模块不依赖 pygame，可在无界面环境（视频子进程、平衡工具）中使用。
"""
import copy
import json
import os
import re

BUILTIN_IDS = ("light", "undead", "orc", "mech", "elf")
RESERVED_IDS = set(BUILTIN_IDS) | {"random", "void", "neutral", "towers", "passives", "ults", "rules"}

ROLES = ("m1", "r1", "t2a", "t2b", "t3", "t4")
ROLE_TIER = {"m1": 1, "r1": 1, "t2a": 2, "t2b": 2, "t3": 3, "t4": 4}
ATK_KINDS = ("melee", "proj", "hitscan", "beam", "chain", "cone", "artillery")
AURA_KINDS = ("devotion", "plague", "chill", "command")
EMBLEMS = ("light", "undead", "orc", "mech", "elf", "rune", "void")
SKILL_NAMES = (
    "heal", "charge", "holy_nova", "raise", "army", "bloodlust", "stomp", "bladestorm", "laser",
    "entangle", "rejuv", "starfall", "spawn_larva", "judgment", "freeze_nova", "warcry", "salvo",
    "deploy", "rootwave", "grove",
)
SKILL_REQUIRED = {
    "heal": ("range", "amount"), "charge": ("dmg", "knock"), "holy_nova": ("r", "dmg", "heal"),
    "raise": ("range",), "army": ("n",), "bloodlust": ("range",), "stomp": ("r", "dmg", "stun"),
    "bladestorm": ("dur", "tick", "r", "dmg"), "laser": ("length", "dmg", "dur"),
    "entangle": ("range", "t", "dps"), "rejuv": ("range", "amount"),
    "starfall": ("r", "n", "dmg", "splash"), "spawn_larva": ("n",),
    "judgment": ("r", "n", "dmg", "splash"), "freeze_nova": ("r", "dmg", "stun"),
    "warcry": ("r", "val", "t"), "salvo": ("r", "n", "dmg", "splash"), "deploy": ("n",),
    "rootwave": ("length", "dmg", "stun", "w"), "grove": ("r", "pct"),
}
# 程序化美术中可用的兵种外观（与本文件同目录的 gfx/art.py 中 ART 键保持一致）
UNIT_ARTS = (
    "footman", "longbow", "paladin", "cleric", "gryphon", "seraph",
    "skeleton", "skelarcher", "abomination", "necro", "wyrm", "lichking",
    "grunt", "axethrower", "wolfrider", "shaman", "tauren", "warchief",
    "droid", "rifleman", "flamewalker", "rocketeer", "tank", "titan",
    "bladedancer", "ranger", "bear", "druid", "treant", "priestess",
    "larva", "spitter", "carapace", "flyer", "brood", "behemoth", "voidlord",
    "archangel", "bonedragon", "ancestor", "frigate", "sacredtree",
)
TOWER_BASES = ("holy", "shadow", "boulder", "tesla", "volley", "void")
SPELL_TEMPLATES = ("light", "undead", "orc", "mech", "elf", "convert", "turret")
# 与内置阵营一致：每个阵营三个大招，分别属于不同类别
ULT_CATS = ("清场", "召唤", "增益", "控制")
# 这些模板会召唤本阵营的神话单位，因此导入时必须提供 "mythic"
MYTHIC_ULT_TEMPLATES = ("light_legion", "undead_army", "orc_ancestor", "mech_frigate", "elf_tree")
TRAIT_KEYS = ("ooc_regen", "ooc_delay", "evasion", "shield", "shield_delay",
              "berserk_hp", "berserk_as", "berserk_ms")
FRACTION_TRAITS = ("ooc_regen", "evasion", "shield", "berserk_hp")
MAX_NAME = 14
MAX_SHORT = 6
MAX_MOTTO = 24
MAX_DESC = 160
MAX_FILE_BYTES = 2 * 1024 * 1024

_SPEC_FORMAT = "towerwar-faction"
_SPEC_VERSION = 1


class FactionError(ValueError):
    """JSON 校验/导入失败；errors 为逐条中文提示。"""

    def __init__(self, errors, source=""):
        self.errors = [str(e) for e in (errors if isinstance(errors, (list, tuple)) else [errors])]
        self.source = source
        super().__init__("\n".join(self.errors))

    def short(self, n=3):
        lines = self.errors[:n]
        more = len(self.errors) - len(lines)
        if more > 0:
            lines.append(f"……另有 {more} 条错误")
        return "\n".join(lines)


# ---------------------------------------------------------------- 注册表
REGISTRY = {}          # fac_id -> dict(spec=..., units=[...], ults=[...], tower=..., mythic=..., file=...)
ORDER = []             # 导入阵营的 id（按导入顺序）
LOAD_ERRORS = []       # 启动自动加载失败的 (path, message)
_BOOTED = False

# 事件回调（界面注册）：导入/移除后刷新界面
LISTENERS = []


def add_listener(fn):
    if fn not in LISTENERS:
        LISTENERS.append(fn)


def remove_listener(fn):
    try:
        LISTENERS.remove(fn)
    except ValueError:
        pass


def _notify(kind, fac):
    for fn in list(LISTENERS):
        try:
            fn(kind, fac)
        except Exception:
            pass


def _defs():
    from . import defs
    return defs


# ---------------------------------------------------------------- 目录
def app_data_dir():
    base = os.environ.get("APPDATA") or os.path.expanduser("~")
    return os.path.join(base, "TowerWarSim")


def faction_dir():
    d = os.path.join(app_data_dir(), "factions")
    try:
        os.makedirs(d, exist_ok=True)
    except Exception:
        pass
    return d


def export_dir():
    d = os.path.join(faction_dir(), "exports")
    try:
        os.makedirs(d, exist_ok=True)
    except Exception:
        pass
    return d


def bundled_dirs():
    """随程序/源码分发的阵营目录（只读，不复制）。"""
    out = []
    here = os.path.dirname(os.path.abspath(__file__))
    out.append(os.path.join(os.path.dirname(os.path.dirname(here)), "factions"))
    if getattr(__import__("sys"), "frozen", False):
        import sys
        out.append(os.path.join(os.path.dirname(sys.executable), "factions"))
    out.append(os.path.join(os.getcwd(), "factions"))
    return out


def search_dirs():
    """自动加载目录：环境变量目录（测试/便携用）+ 用户数据目录。

    随程序分发的 factions/ 目录只作为导入界面里的“示例模板”，不自动加入游戏 ——
    否则删除示例后下次启动又会回来。用户想用示例，在导入界面点一下即可（会复制到用户目录）。
    """
    out = []
    env = os.environ.get("TW_FACTIONS_DIR", "")
    for p in env.split(os.pathsep) if env else ():
        if p.strip():
            out.append(os.path.abspath(os.path.expanduser(p.strip())))
    out.append(faction_dir())
    seen, res = set(), []
    for p in out:
        try:
            key = os.path.normcase(os.path.abspath(p))
        except Exception:
            continue
        if key not in seen:
            seen.add(key)
            res.append(p)
    return res


def load_errors():
    return list(LOAD_ERRORS)


# ---------------------------------------------------------------- 校验工具
def _unknown(d, allowed, where, E):
    for k in d:
        if k not in allowed:
            E.append(f"{where}：未知字段「{k}」（可用字段：{', '.join(sorted(allowed))}）")


def _txt(d, key, where, E, required=True, default="", limit=MAX_DESC):
    v = d.get(key, default)
    if v is None:
        v = ""
    if not isinstance(v, str):
        E.append(f"{where}.{key}：应为字符串")
        return str(v)
    v = v.strip()
    if required and not v:
        E.append(f"{where}.{key}：不能为空")
    if len(v) > limit:
        E.append(f"{where}.{key}：太长（最多 {limit} 个字符）")
        v = v[:limit]
    return v


def _num(d, key, where, E, default=None, lo=None, hi=None, required=False, integer=False):
    if key not in d:
        if required:
            E.append(f"{where}.{key}：缺少必填数值")
        return default
    v = d.get(key)
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        E.append(f"{where}.{key}：应为数字")
        return default
    v = float(v)
    if v != v or v in (float("inf"), float("-inf")):
        E.append(f"{where}.{key}：数值无效")
        return default
    if lo is not None and v < lo:
        E.append(f"{where}.{key}：不能小于 {lo}")
        v = lo
    if hi is not None and v > hi:
        E.append(f"{where}.{key}：不能大于 {hi}")
        v = hi
    return int(round(v)) if integer else v


def _bool(d, key, where, E, default=False):
    if key not in d:
        return default
    v = d.get(key)
    if isinstance(v, bool):
        return v
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return bool(v)
    E.append(f"{where}.{key}：应为 true/false")
    return default


def _color(d, key, where, E, default=(180, 180, 200)):
    v = d.get(key, None)
    if v is None:
        E.append(f"{where}.{key}：缺少颜色（[R,G,B] 或 \"#RRGGBB\"）")
        return default
    if isinstance(v, str):
        s = v.strip().lstrip("#")
        if len(s) == 6:
            try:
                return tuple(int(s[i:i + 2], 16) for i in (0, 2, 4))
            except ValueError:
                pass
    elif isinstance(v, (list, tuple)) and len(v) == 3:
        try:
            c = tuple(max(0, min(255, int(round(float(x))))) for x in v)
            return c
        except (TypeError, ValueError):
            pass
    E.append(f"{where}.{key}：颜色应为 [R,G,B]（0~255）或 \"#RRGGBB\"")
    return default


def _vec2(d, key, where, E, default=None):
    if key not in d:
        return default
    v = d.get(key)
    if isinstance(v, (list, tuple)) and len(v) == 2 and all(
            isinstance(x, (int, float)) and not isinstance(x, bool) for x in v):
        return [float(v[0]), float(v[1])]
    E.append(f"{where}.{key}：应为两个数字的数组，例如 [0.3, 2.0]")
    return default


def _pair_default(v):
    return [float(v[0]), float(v[1])] if isinstance(v, (list, tuple)) else v


# ---------------------------------------------------------------- 单位校验
_UNIT_KEYS = {
    "role", "tier", "name", "art", "draw", "hp", "armor", "speed", "r", "squad", "flying", "fly_z", "hover",
    "mech", "undead", "berserk", "evasion", "regen", "thorns", "reassemble", "prefer", "atk", "atk2",
    "weapons", "abilities", "shield", "shield_period", "shield_regen", "deploy",
    "aura", "on_death", "skills", "desc", "cost", "weight", "summon_only", "unstoppable",
}

# ---------------------------------------------------------------- 自定义矢量绘制
# 颜色名：阵营调色板（p/s/a/d/l/pd）或固定材质色；也接受 [R,G,B] / "#RRGGBB"
DRAW_PALETTE_KEYS = ("p", "s", "a", "d", "l", "pd")
DRAW_MATERIAL_KEYS = (
    "white", "dark", "steel", "steel_d", "steel_l", "wood", "wood_d", "leather", "gold", "gold_d",
    "bone", "bone_d", "skin", "orc", "orc_d", "troll", "fur", "fur_d", "ice", "ice_d", "flesh",
    "flesh_d", "bark", "bark_d", "leaf", "leaf_d", "void", "void_d", "void_l",
)
DRAW_COLORS = set(DRAW_PALETTE_KEYS) | set(DRAW_MATERIAL_KEYS)
DRAW_KINDS = ("circle", "ring", "ellipse", "rect", "poly", "line", "bar", "arc", "shade", "star")
_DRAW_REQ = {
    "circle": ("x", "y", "r"), "ring": ("x", "y", "r", "w"),
    "ellipse": ("x", "y", "w", "h"), "rect": ("x", "y", "w", "h"),
    "poly": ("pts",), "line": ("x1", "y1", "x2", "y2", "w"),
    "bar": ("x1", "y1", "x2", "y2", "w"), "arc": ("x", "y", "rx", "ry", "a0", "a1", "w"),
    "shade": ("x", "y", "r"), "star": ("x", "y", "r"),
}
_ATK_KEYS = {
    "kind", "dmg", "cd", "range", "proj", "pspeed", "splash", "dtype", "air", "multishot", "jumps",
    "falloff", "jump_r", "angle", "cleave_r", "cleave_pct", "first", "flight", "slow", "burn", "siege",
    "struct", "splash_pct", "heal_pulse", "aim", "unlock",
}
ATTACK_AIMS = ("nearest", "backline", "struct", "strongest", "densest", "random")
# 大招自定义演出（JSON fx 脚本）可用的特效原语
ULT_FX_OPS = ("ring", "pillar", "burst", "spark", "debris", "smoke", "glow", "flash", "shake",
              "decal", "sound")
ULT_FX_ANCHORS = ("core", "front", "focus", "strike")
ULT_FX_NUM = {"t", "r0", "r1", "r", "w", "h", "life", "alpha", "n", "speed", "size", "up", "z",
              "vol", "kd", "v"}
BEHAVIOR_TYPES = ("projectile", "hitscan", "melee", "beam", "chain", "cone", "heal", "buff", "spawn",
                  "zone", "shield")
_BEHAVIOR_COMMON = {"type", "dmg", "dtype", "siege", "slow", "burn", "stun", "root", "knock"}
_BEHAVIOR_FIELDS = {
    "projectile": {"motion", "speed", "splash", "splash_pct", "flight", "count", "proj", "on_hit",
                   "max_targets", "splash_falloff"},
    "hitscan": {"count", "proj"},
    "melee": {"cleave_r", "cleave_pct"},
    "beam": {"splash", "proj", "pierce", "width"},
    "chain": {"jumps", "falloff", "jump_r", "proj"},
    "cone": {"angle", "proj"},
    "heal": {"amount", "radius", "at"},
    "buff": {"as", "ms", "dmg_buff", "t", "at"},
    "spawn": {"role", "n", "at", "radius"},
    "zone": {"zone", "r", "t", "dps", "at"},
    "shield": {"amount", "pct", "mode"},
}


def _validate_on_hit(src, where, E):
    if src is None:
        return None
    if not isinstance(src, dict):
        E.append(f"{where}：应为对象（stun/knock/root/slow/burn）")
        return None
    _unknown(src, {"stun", "knock", "root", "slow", "burn"}, where, E)
    out = {}
    for k, lo, hi in (("stun", 0, 10), ("knock", 0, 500), ("root", 0, 10)):
        if k in src:
            out[k] = _num(src, k, where, E, default=0.0, lo=lo, hi=hi)
    for k in ("slow", "burn"):
        if k in src:
            out[k] = _vec2(src, k, where, E, default=[0.0, 0.0])
    return out or None


def _validate_behavior(src, where, E):
    if not isinstance(src, dict):
        E.append(f"{where}：应为对象（type + 参数）")
        return None
    typ = str(src.get("type", "")).strip()
    if typ not in BEHAVIOR_TYPES:
        E.append(f"{where}.type：「{typ}」不支持（可用：{', '.join(BEHAVIOR_TYPES)}）")
        return None
    _unknown(src, _BEHAVIOR_COMMON | _BEHAVIOR_FIELDS[typ], where, E)
    out = {"type": typ}
    if typ not in ("heal", "buff", "spawn", "zone", "shield"):
        out["dmg"] = _num(src, "dmg", where, E, required=True, lo=0.01, hi=100000) or 1.0
    if typ not in ("spawn", "shield"):
        out["dtype"] = str(src.get("dtype", "phys")).strip() or "phys"
        if out["dtype"] not in ("phys", "magic", "pure"):
            E.append(f"{where}.dtype：应为 phys / magic / pure")
            out["dtype"] = "phys"
    if typ not in ("heal", "buff", "spawn", "zone", "shield"):
        out["siege"] = _num(src, "siege", where, E, default=1.0, lo=0.1, hi=10)
    for k in ("stun", "root"):
        if k in src:
            out[k] = _num(src, k, where, E, default=0.0, lo=0, hi=10)
    if "knock" in src:
        out["knock"] = _num(src, "knock", where, E, default=0.0, lo=0, hi=500)
    for k in ("slow", "burn"):
        if k in src:
            out[k] = _vec2(src, k, where, E, default=[0.0, 0.0])
    if typ == "projectile":
        motion = str(src.get("motion", "homing")).strip()
        if motion not in ("linear", "homing", "ballistic"):
            E.append(f"{where}.motion：应为 linear / homing / ballistic")
            motion = "homing"
        out["motion"] = motion
        out["speed"] = _num(src, "speed", where, E, default=600, lo=40, hi=6000)
        out["splash"] = _num(src, "splash", where, E, default=0, lo=0, hi=1000)
        out["splash_pct"] = _num(src, "splash_pct", where, E, default=0.6, lo=0, hi=2)
        out["flight"] = _num(src, "flight", where, E, default=1.0, lo=0.05, hi=8)
        out["count"] = _num(src, "count", where, E, default=1, lo=1, hi=10, integer=True)
        out["proj"] = str(src.get("proj", "bullet")).strip() or "bullet"
        out["max_targets"] = _num(src, "max_targets", where, E, default=0, lo=0, hi=50, integer=True)
        out["splash_falloff"] = _num(src, "splash_falloff", where, E, default=0.6, lo=0, hi=2)
        oh = _validate_on_hit(src.get("on_hit"), where + ".on_hit", E)
        if oh:
            out["on_hit"] = oh
    elif typ == "hitscan":
        out["count"] = _num(src, "count", where, E, default=1, lo=1, hi=20, integer=True)
        out["proj"] = str(src.get("proj", "bullet")).strip() or "bullet"
    elif typ == "melee":
        out["cleave_r"] = _num(src, "cleave_r", where, E, default=0, lo=0, hi=500)
        out["cleave_pct"] = _num(src, "cleave_pct", where, E, default=0.5, lo=0, hi=2)
    elif typ == "beam":
        out["splash"] = _num(src, "splash", where, E, default=0, lo=0, hi=1000)
        out["proj"] = str(src.get("proj", "beam")).strip() or "beam"
        out["pierce"] = _num(src, "pierce", where, E, default=1, lo=1, hi=20, integer=True)
        out["width"] = _num(src, "width", where, E, default=20, lo=4, hi=200)
    elif typ == "chain":
        out["jumps"] = _num(src, "jumps", where, E, default=2, lo=1, hi=12, integer=True)
        out["falloff"] = _num(src, "falloff", where, E, default=0.8, lo=0, hi=1)
        out["jump_r"] = _num(src, "jump_r", where, E, default=120, lo=10, hi=1000)
        out["proj"] = str(src.get("proj", "tesla")).strip() or "tesla"
    elif typ == "cone":
        out["angle"] = _num(src, "angle", where, E, default=60, lo=5, hi=170)
        out["proj"] = str(src.get("proj", "flame")).strip() or "flame"
    elif typ == "heal":
        out["amount"] = _num(src, "amount", where, E, required=True, lo=0.01, hi=100000)
        out["radius"] = _num(src, "radius", where, E, default=100, lo=10, hi=1000)
        out["at"] = str(src.get("at", "self")).strip()
        if out["at"] not in ("self", "target"):
            E.append(f"{where}.at：应为 self 或 target")
            out["at"] = "self"
    elif typ == "buff":
        out["as"] = _num(src, "as", where, E, default=0.0, lo=0, hi=3)
        out["ms"] = _num(src, "ms", where, E, default=0.0, lo=0, hi=3)
        out["dmg_buff"] = _num(src, "dmg_buff", where, E, default=0.0, lo=0, hi=3)
        out["t"] = _num(src, "t", where, E, default=5.0, lo=0.1, hi=30)
        out["at"] = str(src.get("at", "team")).strip()
        if out["at"] not in ("self", "team"):
            E.append(f"{where}.at：应为 self 或 team")
            out["at"] = "team"
    elif typ == "spawn":
        role = str(src.get("role", "")).strip()
        if role not in ROLES:
            E.append(f"{where}.role：应为 {'/'.join(ROLES)}")
        out["role"] = role
        out["n"] = _num(src, "n", where, E, default=1, lo=1, hi=10, integer=True)
        out["at"] = str(src.get("at", "self")).strip()
        if out["at"] not in ("self", "target"):
            E.append(f"{where}.at：应为 self 或 target")
            out["at"] = "self"
        out["radius"] = _num(src, "radius", where, E, default=40, lo=0, hi=300)
    elif typ == "zone":
        zk = str(src.get("zone", "poison")).strip()
        if zk not in ("poison", "roots", "lava", "rad"):
            E.append(f"{where}.zone：应为 poison / roots / lava / rad")
            zk = "poison"
        out["zone"] = zk
        out["r"] = _num(src, "r", where, E, default=120, lo=10, hi=1000)
        out["t"] = _num(src, "t", where, E, default=4.0, lo=0.1, hi=60)
        out["dps"] = _num(src, "dps", where, E, default=10.0, lo=0, hi=10000)
        out["at"] = str(src.get("at", "target")).strip()
        if out["at"] not in ("self", "target"):
            E.append(f"{where}.at：应为 self 或 target")
            out["at"] = "target"
    elif typ == "shield":
        out["amount"] = _num(src, "amount", where, E, default=0.0, lo=0, hi=1000000)
        out["pct"] = _num(src, "pct", where, E, default=0.75, lo=0, hi=2.0)
        out["mode"] = str(src.get("mode", "restore")).strip()
        if out["mode"] not in ("restore", "add", "set"):
            E.append(f"{where}.mode：应为 restore / add / set")
            out["mode"] = "restore"
    return out


def _validate_attack(src, where, E):
    """支持两种写法：内置 kind 攻击，或可组合的 behaviors 攻击。"""
    if isinstance(src, dict) and isinstance(src.get("behaviors"), list):
        # kind/dmg/proj 是规范化导出时附带的摘要字段，可回读但由 behaviors 重新计算
        _unknown(src, {"behaviors", "range", "cd", "air", "aim", "kind", "dmg", "proj", "heal_pulse",
                       "unlock"}, where, E)
        rng = _num(src, "range", where, E, required=True, lo=0, hi=5000, integer=True)
        cd = _num(src, "cd", where, E, default=1.0, lo=0.05, hi=60)
        air = _bool(src, "air", where, E, default=True)
        aim = str(src.get("aim", "")).strip()
        if aim and aim not in ATTACK_AIMS:
            E.append(f"{where}.aim：「{aim}」不支持（可用：{', '.join(ATTACK_AIMS)}）")
            aim = ""
        raw = src.get("behaviors")
        if not (1 <= len(raw) <= 12):
            E.append(f"{where}.behaviors：应为 1~12 个行为")
        behaviors = []
        for i, b in enumerate(raw[:12]):
            bb = _validate_behavior(b, f"{where}.behaviors[{i}]", E)
            if bb:
                behaviors.append(bb)
        if not behaviors:
            E.append(f"{where}.behaviors：至少需要一个有效行为")
            behaviors = [{"type": "hitscan", "dmg": 1.0, "dtype": "phys", "siege": 1.0, "count": 1,
                          "proj": "bullet"}]
        dmg = max((b.get("dmg", 0) for b in behaviors), default=0) or 1.0
        proj = next((b.get("proj") for b in behaviors if b.get("proj")), "bullet")
        out = {"kind": "composite", "dmg": dmg, "cd": cd, "range": rng, "air": air,
               "behaviors": behaviors, "proj": proj}
        if aim:
            out["aim"] = aim
        if "heal_pulse" in src:
            out["heal_pulse"] = _num(src, "heal_pulse", where, E, default=0, lo=0, hi=10000)
        if "unlock" in src:
            out["unlock"] = _num(src, "unlock", where, E, default=0, lo=0, hi=100000)
        return out
    return _validate_atk(src, where, E)
# 这些技能参数必须是整数（用于 range() 或数量判断）
_SKILL_INT_KEYS = {"n", "jumps", "multishot", "warriors", "archers", "aboms", "wyrms", "wolves", "taurens",
                   "revive_max", "rangers", "bears", "stars", "arrows", "turrets", "tanks", "flamers",
                   "warheads", "bless_lv", "raise_max", "seraphs", "paladins"}


def _validate_atk(src, where, E):
    if not isinstance(src, dict):
        E.append(f"{where}：应为对象（包含 kind/dmg/cd/range 等）")
        src = {}
    _unknown(src, _ATK_KEYS, where, E)
    kind = src.get("kind", "melee")
    if kind not in ATK_KINDS:
        E.append(f"{where}.kind：「{kind}」不支持（可用：{', '.join(ATK_KINDS)}）")
        kind = "melee"
    dmg = _num(src, "dmg", where, E, required=True, lo=0.01, hi=100000)
    cd = _num(src, "cd", where, E, default=1.0, lo=0.05, hi=60)
    rng = _num(src, "range", where, E, required=True, lo=0, hi=5000, integer=True)
    atk = {"kind": kind, "dmg": dmg or 1.0, "cd": cd, "range": rng or 0.0}
    proj = src.get("proj", "arrow" if kind in ("proj", "chain", "cone", "artillery", "beam") else None)
    if proj is not None:
        if not isinstance(proj, str) or not proj.strip():
            E.append(f"{where}.proj：应为字符串（程序化弹道名，例如 arrow / holy / rocket）")
            proj = "arrow"
        atk["proj"] = proj.strip()
    atk["dtype"] = str(src.get("dtype", "phys")).strip() or "phys"
    if atk["dtype"] not in ("phys", "magic", "pure"):
        E.append(f"{where}.dtype：应为 phys / magic / pure")
        atk["dtype"] = "phys"
    atk["air"] = _bool(src, "air", where, E, default=kind != "melee")
    for k, lo, hi, integer in (
            ("pspeed", 40, 6000, False), ("splash", 0, 1000, False), ("multishot", 1, 20, True),
            ("jumps", 1, 12, True), ("falloff", 0, 1, False), ("jump_r", 10, 1000, False),
            ("angle", 5, 170, False), ("cleave_r", 0, 500, False), ("cleave_pct", 0, 2, False),
            ("first", 1, 20, False), ("flight", 0.05, 8, False), ("siege", 0.1, 10, False),
            ("struct", 0, 2, False), ("splash_pct", 0, 2, False), ("heal_pulse", 0, 10000, False)):
        if k in src:
            atk[k] = _num(src, k, where, E, lo=lo, hi=hi, integer=integer)
    for k in ("slow", "burn"):
        if k in src:
            atk[k] = _vec2(src, k, where, E, default=[0.0, 0.0])
    aim = str(src.get("aim", "")).strip()
    if aim:
        if aim not in ATTACK_AIMS:
            E.append(f"{where}.aim：「{aim}」不支持（可用：{', '.join(ATTACK_AIMS)}）")
        else:
            atk["aim"] = aim
    if "unlock" in src:
        atk["unlock"] = _num(src, "unlock", where, E, default=0, lo=0, hi=100000)
    return atk


def _draw_color(v, where, E, default="p"):
    if v is None:
        return default
    if isinstance(v, str):
        s = v.strip()
        if s in DRAW_COLORS:
            return s
        if re.fullmatch(r"#[0-9a-fA-F]{6}", s):
            return s.lower()
        E.append(f"{where}：颜色「{s}」未知（可用 p/s/a/d/l/pd、材质色名或 \"#RRGGBB\"）")
        return default
    if isinstance(v, (list, tuple)) and len(v) == 3:
        try:
            return [max(0, min(255, int(round(float(x))))) for x in v]
        except (TypeError, ValueError):
            pass
    E.append(f"{where}：颜色应为调色板名、材质色名、[R,G,B] 或 \"#RRGGBB\"")
    return default


def _draw_shape(src, where, E, max_coord=200.0, max_size=200.0):
    if not isinstance(src, dict):
        E.append(f"{where}：应为对象（kind + 坐标/颜色，见阵营JSON说明）")
        return None
    kind = str(src.get("kind", ""))
    if kind not in DRAW_KINDS:
        E.append(f"{where}.kind：「{kind}」不支持（可用：{', '.join(DRAW_KINDS)}）")
        return None
    allowed = {"kind", "color", "alpha", "mirror"} | set(_DRAW_REQ[kind])
    if kind == "rect":
        allowed.add("rad")
    elif kind == "ellipse":
        allowed.add("width")
    elif kind == "star":
        allowed.update(("points", "inner"))
    _unknown(src, allowed, where, E)
    sh = {"kind": kind}
    if kind == "poly":
        pts = src.get("pts")
        if not isinstance(pts, list) or len(pts) < 3:
            E.append(f"{where}.pts：至少需要 3 个 [x,y] 点")
            return None
        out = []
        for i, p in enumerate(pts):
            if not isinstance(p, (list, tuple)) or len(p) != 2 or \
                    not all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in p):
                E.append(f"{where}.pts[{i}]：应为 [x, y]")
                continue
            out.append([max(-200.0, min(200.0, float(p[0]))), max(-200.0, min(200.0, float(p[1])))])
        if len(out) < 3:
            return None
        sh["pts"] = out
    else:
        for k in _DRAW_REQ[kind]:
            if k in ("x", "y", "x1", "y1", "x2", "y2", "rx", "ry"):
                lo, hi = -max_coord, max_coord
            elif k in ("a0", "a1"):
                lo, hi = -36000.0, 36000.0
            elif k in ("w", "h", "r", "width"):
                lo, hi = 0.0, max_size
            else:
                lo, hi = -max_coord, max_coord
            v = _num(src, k, where, E, default=0.0, lo=lo, hi=hi, required=True)
            sh[k] = v
        if kind in ("ellipse",):
            if sh.get("w", 0) <= 0 or sh.get("h", 0) <= 0:
                E.append(f"{where}：ellipse 的 w/h 必须大于 0")
        if kind in ("circle", "ring", "shade", "star") and sh.get("r", 0) <= 0:
            E.append(f"{where}：r 必须大于 0")
        if kind in ("line", "bar", "ring", "arc") and sh.get("w", 0) <= 0:
            E.append(f"{where}：w 必须大于 0")
        if kind == "rect":
            if sh.get("w", 0) <= 0 or sh.get("h", 0) <= 0:
                E.append(f"{where}：rect 的 w/h 必须大于 0")
            sh["rad"] = _num(src, "rad", where, E, default=0.0, lo=0.0, hi=20.0)
        if kind == "ellipse":
            sh["width"] = _num(src, "width", where, E, default=0.0, lo=0.0, hi=20.0)
        if kind == "star":
            sh["points"] = _num(src, "points", where, E, default=5, lo=3, hi=24, integer=True)
            sh["inner"] = _num(src, "inner", where, E, default=0.45, lo=0.05, hi=0.98)
    sh["color"] = _draw_color(src.get("color", "p"), where + ".color", E)
    sh["alpha"] = _num(src, "alpha", where, E, default=255, lo=0, hi=255, integer=True)
    if src.get("mirror"):
        sh["mirror"] = True
    return sh


def _shape_bounds(sh):
    k = sh["kind"]
    if k in ("circle", "ring", "shade", "star"):
        r = sh["r"] + (sh["w"] / 2 if k == "ring" else 0.0)
        return sh["x"] - r, sh["y"] - r, sh["x"] + r, sh["y"] + r
    if k == "ellipse":
        return sh["x"] - sh["w"] / 2, sh["y"] - sh["h"] / 2, sh["x"] + sh["w"] / 2, sh["y"] + sh["h"] / 2
    if k == "rect":
        return sh["x"], sh["y"], sh["x"] + sh["w"], sh["y"] + sh["h"]
    if k == "poly":
        xs = [p[0] for p in sh["pts"]]
        ys = [p[1] for p in sh["pts"]]
        return min(xs), min(ys), max(xs), max(ys)
    if k in ("line", "bar"):
        hw = sh["w"] / 2
        xs = [sh["x1"], sh["x2"]]
        ys = [sh["y1"], sh["y2"]]
        return min(xs) - hw, min(ys) - hw, max(xs) + hw, max(ys) + hw
    if k == "arc":
        return sh["x"] - sh["rx"] - sh["w"], sh["y"] - sh["ry"] - sh["w"], \
               sh["x"] + sh["rx"] + sh["w"], sh["y"] + sh["ry"] + sh["w"]
    return -1.0, -1.0, 1.0, 1.0


def _auto_draw_box(shapes):
    minx = miny = 1e9
    maxx = maxy = -1e9
    for sh in shapes:
        bounds = [_shape_bounds(sh)]
        if sh.get("mirror"):
            x0, y0, x1, y1 = bounds[0]
            bounds.append((-x1, y0, -x0, y1))
        for x0, y0, x1, y1 in bounds:
            minx, miny = min(minx, x0), min(miny, y0)
            maxx, maxy = max(maxx, x1), max(maxy, y1)
    m = 0.30
    w = max(0.8, maxx - minx + 2 * m)
    h = max(0.8, maxy - miny + 2 * m)
    ox = -minx + m
    oy = -miny + m
    return [round(w, 2), round(h, 2), round(ox, 2), round(oy, 2)]


def _validate_draw(src, where, E, max_coord=200.0, max_box=80.0):
    if not isinstance(src, dict):
        E.append(f"{where}：应为对象（box/outline/shapes）")
        return None
    _unknown(src, {"box", "outline", "outline_w", "shapes"}, where, E)
    raw_shapes = src.get("shapes")
    if not isinstance(raw_shapes, list) or not (1 <= len(raw_shapes) <= 160):
        E.append(f"{where}.shapes：应为 1~160 个图元组成的数组")
        raw_shapes = []
    shapes = []
    for i, s in enumerate(raw_shapes):
        sh = _draw_shape(s, f"{where}.shapes[{i}]", E, max_coord, max_box)
        if sh:
            shapes.append(sh)
    if not shapes:
        return None
    out = {"shapes": shapes}
    box = src.get("box")
    if box is not None:
        if not isinstance(box, (list, tuple)) or len(box) != 4 or \
                not all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in box):
            E.append(f"{where}.box：应为 [宽, 高, 原点x, 原点y]")
        else:
            bw, bh, ox, oy = (float(x) for x in box)
            if bw <= 0 or bh <= 0:
                E.append(f"{where}.box：宽高必须大于 0")
            elif bw > max_box or bh > max_box:
                E.append(f"{where}.box：画布过大（上限 {max_box:g}）")
            elif not (0 <= ox <= bw and 0 <= oy <= bh):
                E.append(f"{where}.box：原点必须在画布内（0 ≤ x ≤ 宽，0 ≤ y ≤ 高）")
            else:
                out["box"] = [round(bw, 2), round(bh, 2), round(ox, 2), round(oy, 2)]
    if "box" not in out:
        out["box"] = _auto_draw_box(shapes)
        if out["box"][0] > max_box or out["box"][1] > max_box:
            E.append(f"{where}：绘制范围太大（{out['box'][0]}×{out['box'][1]}），请用 box 指定画布")
    if "outline" in src:
        out["outline"] = _draw_color(src.get("outline"), where + ".outline", E, default="#100c16")
    if "outline_w" in src:
        out["outline_w"] = _num(src, "outline_w", where, E, default=0.07, lo=0.0, hi=0.5)
    return out


def _validate_tower_draw(src, where, E):
    """防御塔绘制：{guard: draw, core: draw}；只写 shapes 时两者共用。"""
    if not isinstance(src, dict):
        E.append(f"{where}：应为对象（guard/core 各一份绘制，或直接写 shapes）")
        return None
    if "shapes" in src:
        d = _validate_draw(src, where, E, max_coord=1000.0, max_box=600.0)
        if d is None:
            return None
        return {"guard": copy.deepcopy(d), "core": copy.deepcopy(d)}
    _unknown(src, {"guard", "core"}, where, E)
    out = {}
    for k in ("guard", "core"):
        if k in src:
            d = _validate_draw(src[k], where + "." + k, E, max_coord=1000.0, max_box=600.0)
            if d is not None:
                out[k] = d
    if not out:
        E.append(f"{where}：至少需要 guard 或 core 的绘制")
        return None
    if "guard" not in out:
        out["guard"] = copy.deepcopy(out["core"])
    if "core" not in out:
        out["core"] = copy.deepcopy(out["guard"])
    return out


def _validate_aura(src, where, E):
    if not isinstance(src, dict):
        E.append(f"{where}：应为对象（kind/r/val）")
        return None
    _unknown(src, {"kind", "r", "val", "hp_mult", "dmg_mult", "exclude_tier"}, where, E)
    kind = str(src.get("kind", ""))
    if kind not in AURA_KINDS:
        E.append(f"{where}.kind：「{kind}」不支持（可用：{', '.join(AURA_KINDS)}）")
        return None
    out = {"kind": kind, "r": _num(src, "r", where, E, default=100, lo=10, hi=2000)}
    if kind == "command":
        out["hp_mult"] = _num(src, "hp_mult", where, E, default=2.0, lo=0.1, hi=10)
        out["dmg_mult"] = _num(src, "dmg_mult", where, E, default=2.0, lo=0.1, hi=10)
        out["exclude_tier"] = _num(src, "exclude_tier", where, E, default=4, lo=0, hi=5, integer=True)
    else:
        out["val"] = _num(src, "val", where, E, default=0.1, lo=0, hi=100)
    return out


def _validate_skills(src, where, E):
    if src is None:
        return None
    if not isinstance(src, list):
        E.append(f"{where}：应为数组")
        return None
    out = []
    for i, sk in enumerate(src):
        w = f"{where}[{i}]"
        if not isinstance(sk, dict):
            E.append(f"{w}：应为对象")
            continue
        name = str(sk.get("name", ""))
        if name not in SKILL_NAMES:
            E.append(f"{w}.name：「{name}」不支持（可用：{', '.join(SKILL_NAMES)}）")
            continue
        d = dict(sk)
        d["name"] = name
        if "cd" not in d:
            E.append(f"{w}：缺少 cd（技能冷却秒数）")
            d["cd"] = 5.0
        for k in SKILL_REQUIRED.get(name, ()):
            if k not in d:
                E.append(f"{w}：技能「{name}」缺少参数 {k}")
        # 参数统一转成数字（cd 至少 0.05）
        for k, v in list(d.items()):
            if k == "name":
                continue
            if isinstance(v, bool) or not isinstance(v, (int, float)):
                E.append(f"{w}.{k}：应为数字")
                d[k] = 0.0
            elif k in _SKILL_INT_KEYS:
                d[k] = int(round(v))
            else:
                d[k] = float(v)
        d["cd"] = max(0.05, d.get("cd", 5.0))
        out.append(d)
    return out or None


def _fx_color(v, where, E, default="a"):
    """大招演出配色：a/b/c 三个别名，或 "#RRGGBB" / [R,G,B]。"""
    if isinstance(v, str):
        s = v.strip()
        if s in ("a", "b", "c"):
            return s
        if re.fullmatch(r"#[0-9a-fA-F]{6}", s):
            return s.lower()
    elif isinstance(v, (list, tuple)) and len(v) == 3:
        try:
            return [max(0, min(255, int(round(float(x))))) for x in v]
        except (TypeError, ValueError):
            pass
    E.append(f"{where}：颜色应为 a/b/c、\"#RRGGBB\" 或 [R,G,B]")
    return default


def _validate_ult_fx(src, where, E):
    """大招自定义演出脚本：{replace, colors, timeline, strike, shake, duration, zoom}。"""
    if src is None:
        return None
    if not isinstance(src, dict):
        E.append(f"{where}：应为对象（replace/colors/timeline/strike）")
        return None
    _unknown(src, {"replace", "colors", "timeline", "strike", "shake", "duration", "zoom", "tint"},
             where, E)
    out = {"replace": _bool(src, "replace", where, E, default=True)}
    tint = src.get("tint")
    if tint is not None:
        if not isinstance(tint, dict):
            E.append(f"{where}.tint：应为对象（color/alpha/t0/t1）")
        else:
            _unknown(tint, {"color", "alpha", "t0", "t1"}, where + ".tint", E)
            out["tint"] = {"color": _fx_color(tint.get("color", "#ffffff"), where + ".tint.color", E),
                           "alpha": _num(tint, "alpha", where + ".tint", E, default=60, lo=0, hi=200),
                           "t0": _num(tint, "t0", where + ".tint", E, default=0.25, lo=0, hi=10),
                           "t1": _num(tint, "t1", where + ".tint", E, default=2.2, lo=0, hi=30)}
    cols = src.get("colors")
    if cols is not None:
        if not isinstance(cols, list) or not (1 <= len(cols) <= 4):
            E.append(f"{where}.colors：应为 1~4 个颜色的数组")
        else:
            out["colors"] = [_fx_color(c, f"{where}.colors[{i}]", E) for i, c in enumerate(cols)]
    for key, lim in (("timeline", 16), ("strike", 10)):
        ops = src.get(key)
        if ops is None:
            continue
        if not isinstance(ops, list) or len(ops) > lim:
            E.append(f"{where}.{key}：应为最多 {lim} 条特效的数组")
            continue
        clean = []
        for i, op in enumerate(ops):
            w2 = f"{where}.{key}[{i}]"
            if not isinstance(op, dict):
                E.append(f"{w2}：应为对象")
                continue
            kind = str(op.get("do", "")).strip()
            if kind not in ULT_FX_OPS:
                E.append(f"{w2}.do：「{kind}」不支持（可用：{', '.join(ULT_FX_OPS)}）")
                continue
            allowed = {"do", "at", "color"} | set(ULT_FX_NUM)
            if kind == "sound":
                allowed.add("name")
            _unknown(op, allowed, w2, E)
            item = {"do": kind}
            at = str(op.get("at", "")).strip()
            if at:
                if at not in ULT_FX_ANCHORS:
                    E.append(f"{w2}.at：应为 {' / '.join(ULT_FX_ANCHORS)}")
                else:
                    item["at"] = at
            if "color" in op:
                item["color"] = _fx_color(op.get("color"), w2 + ".color", E)
            if kind == "sound":
                item["name"] = str(op.get("name", "holy")).strip() or "holy"
            for k in ULT_FX_NUM:
                if k in op:
                    item[k] = _num(op, k, w2, E, default=0.0)
            clean.append(item)
        if clean:
            out[key] = clean
    if "shake" in src:
        out["shake"] = _num(src, "shake", where, E, default=6.0, lo=0, hi=60)
    if "duration" in src:
        out["duration"] = _num(src, "duration", where, E, default=6.0, lo=0.5, hi=30)
    if "zoom" in src:
        out["zoom"] = _num(src, "zoom", where, E, default=0.9, lo=0.3, hi=1.5)
    return out


def _validate_progression(src, where, E):
    if not isinstance(src, dict):
        E.append(f"{where}：应为对象（name/points_per_cost/hp_per_pct...）")
        return None
    _unknown(src, {"name", "points_per_cost", "pct_per_point", "initial_pct", "trigger_every",
                   "hp_per_pct", "shield_per_pct", "cast_all"}, where, E)
    out = {"name": str(src.get("name", "") or "").strip()[:MAX_NAME],
           "points_per_cost": _num(src, "points_per_cost", where, E, default=1.0, lo=0, hi=1000),
           "pct_per_point": _num(src, "pct_per_point", where, E, default=1.0, lo=0, hi=1000),
           "initial_pct": _num(src, "initial_pct", where, E, default=0.0, lo=0, hi=100000),
           "trigger_every": _num(src, "trigger_every", where, E, default=10.0, lo=0, hi=100000),
           "cast_all": _bool(src, "cast_all", where, E, default=True)}
    for key in ("hp_per_pct", "shield_per_pct"):
        raw = src.get(key, {})
        if not isinstance(raw, dict):
            E.append(f"{where}.{key}：应为 {{1:..., 2:...}} 对象")
            raw = {}
        table = {}
        _unknown(raw, {"1", "2", "3", "4", "5"}, where + "." + key, E)
        for lv in ("1", "2", "3", "4", "5"):
            if lv in raw:
                table[lv] = _num(raw, lv, where + "." + key, E, default=0, lo=0, hi=100000)
        out[key] = table
    return out


def _validate_weapons(src, where, E):
    if src is None:
        return None
    if not isinstance(src, list) or not (1 <= len(src) <= 8):
        E.append(f"{where}：应为 1~8 个武器对象的数组")
        return None
    out = []
    for i, w in enumerate(src):
        a = _validate_attack(w, f"{where}[{i}]", E)
        if a:
            out.append(a)
    return out or None


def _validate_abilities(src, where, E):
    if src is None:
        return None
    if not isinstance(src, list) or not (1 <= len(src) <= 8):
        E.append(f"{where}：应为 1~8 个技能对象的数组")
        return None
    out = []
    for i, sk in enumerate(src):
        w = f"{where}[{i}]"
        if not isinstance(sk, dict):
            E.append(f"{w}：应为对象")
            continue
        _unknown(sk, {"name", "cd", "range", "target", "unlock", "behaviors"}, w, E)
        name = str(sk.get("name", "") or "").strip()[:MAX_NAME]
        cd = _num(sk, "cd", w, E, default=8.0, lo=0.2, hi=600)
        rng = _num(sk, "range", w, E, default=300, lo=0, hi=3000)
        target = str(sk.get("target", "enemy")).strip()
        if target not in ("self", "enemy", "ally", "none"):
            E.append(f"{w}.target：应为 self / enemy / ally / none")
            target = "enemy"
        unlock = _num(sk, "unlock", w, E, default=0, lo=0, hi=100000)
        rawb = sk.get("behaviors")
        if not isinstance(rawb, list) or not (1 <= len(rawb) <= 8):
            E.append(f"{w}.behaviors：应为 1~8 个行为")
            rawb = []
        bs = []
        for j, b in enumerate(rawb):
            bb = _validate_behavior(b, f"{w}.behaviors[{j}]", E)
            if bb:
                bs.append(bb)
        if not bs:
            E.append(f"{w}.behaviors：至少需要一个有效行为")
            continue
        out.append({"name": name or "技能", "cd": cd, "range": rng, "target": target,
                    "unlock": unlock, "behaviors": bs})
    return out or None


def _validate_unit(src, where, E, role=None, mythic=False):
    if not isinstance(src, dict):
        E.append(f"{where}：应为对象")
        return None
    _unknown(src, _UNIT_KEYS, where, E)
    if mythic:
        role = "giant"
        tier = 5
    else:
        tier = ROLE_TIER[role]
    name = _txt(src, "name", where, E, limit=MAX_NAME)
    draw = None
    if src.get("draw") is not None:
        draw = _validate_draw(src.get("draw"), where + ".draw", E)
    art = str(src.get("art", "")).strip()
    if draw is not None:
        # JSON 自带矢量绘制：走与内置兵种相同的 Pen 绘制流程，art 仅作为内部标记
        art = "custom"
    elif art not in UNIT_ARTS:
        where_art = f"{where}.art" if art else f"{where}.draw"
        E.append(f"{where_art}：需要一个外观 art（可用：{', '.join(UNIT_ARTS)}）或自定义绘制 draw")
        art = UNIT_ARTS[0] if UNIT_ARTS else "footman"
    u = {
        "name": name or "无名单位", "art": art, "tier": tier, "role": role,
        "hp": _num(src, "hp", where, E, required=True, lo=1, hi=200000),
        "armor": _num(src, "armor", where, E, default=0.0, lo=0.0, hi=0.95),
        "speed": _num(src, "speed", where, E, required=True, lo=0, hi=1000, integer=True),
        "r": _num(src, "r", where, E, required=True, lo=3, hi=60, integer=True),
        "squad": _num(src, "squad", where, E, default=1, lo=1, hi=20, integer=True),
        "weight": _num(src, "weight", where, E,
                       default={1: 1, 2: 3, 3: 8, 4: 16, 5: 24}.get(tier, 1.0),
                       lo=0.1, hi=10000),
        "flying": _bool(src, "flying", where, E),
        "mech": _bool(src, "mech", where, E),
        "undead": _bool(src, "undead", where, E),
        "berserk": _bool(src, "berserk", where, E),
        "evasion": _num(src, "evasion", where, E, default=0.0, lo=0.0, hi=0.95),
        "regen": _num(src, "regen", where, E, default=0.0, lo=0.0, hi=10000),
        "thorns": _num(src, "thorns", where, E, default=0.0, lo=0.0, hi=3.0),
        "reassemble": _num(src, "reassemble", where, E, default=0.0, lo=0.0, hi=1.0),
        "atk": _validate_attack(src.get("atk"), where + ".atk", E),
        "desc": _txt(src, "desc", where, E, required=False, default=""),
    }
    if draw is not None:
        u["draw"] = draw
    if "atk2" in src and src["atk2"] is not None:
        atk2 = _validate_attack(src["atk2"], where + ".atk2", E)
        if atk2:
            u["atk2"] = atk2
    wl = _validate_weapons(src.get("weapons"), where + ".weapons", E)
    if wl:
        u["weapons"] = wl
    ab = _validate_abilities(src.get("abilities"), where + ".abilities", E)
    if ab:
        u["abilities"] = ab
    u["cost"] = _num(src, "cost", where, E, default=0.0, lo=0, hi=100000)
    if "shield" in src:
        u["shield"] = _num(src, "shield", where, E, default=0.0, lo=0, hi=1000000)
    if "shield_period" in src:
        u["shield_period"] = _num(src, "shield_period", where, E, default=0.0, lo=0, hi=3600)
    if "shield_regen" in src:
        u["shield_regen"] = _bool(src, "shield_regen", where, E)
    deploy = src.get("deploy")
    if deploy:
        if isinstance(deploy, str):
            mode = deploy.strip()
            if mode not in ("front", "mid", "base"):
                E.append(f"{where}.deploy：\"{mode}\" 不支持（可用 front / mid / base，"
                         f"或写成 {{\"mode\":\"mid\",\"ratio\":0.5}}）")
            else:
                u["deploy"] = {"mode": mode, "ratio": 0.5}
        elif isinstance(deploy, dict):
            w = where + ".deploy"
            _unknown(deploy, {"mode", "ratio"}, w, E)
            mode = str(deploy.get("mode", "front") or "front").strip()
            if mode not in ("front", "mid", "base"):
                E.append(f"{w}.mode：应为 front / mid / base")
                mode = "front"
            ratio = _num(deploy, "ratio", w, E, default=0.5, lo=0.0, hi=1.0)
            u["deploy"] = {"mode": mode, "ratio": ratio}
        else:
            E.append(f"{where}.deploy：应为字符串（front / mid / base）或对象 {{mode, ratio}}")
    for k in ("fly_z", "hover"):
        if k in src:
            u[k] = _num(src, k, where, E, default=0.0, lo=0.0, hi=2000)
    prefer = str(src.get("prefer", "") or "").strip()
    if prefer:
        if prefer not in ("backline", "struct"):
            E.append(f"{where}.prefer：应为 backline（优先后排）或 struct（优先建筑）")
        else:
            u["prefer"] = prefer
    if "aura" in src and src["aura"] is not None:
        a = _validate_aura(src["aura"], where + ".aura", E)
        if a:
            u["aura"] = a
    od = src.get("on_death")
    if od is not None:
        w = where + ".on_death"
        if not isinstance(od, dict):
            E.append(f"{w}：应为对象")
        else:
            _unknown(od, {"kind", "r", "dps", "t"}, w, E)
            kind = str(od.get("kind", "poison"))
            if kind != "poison":
                E.append(f"{w}.kind：目前只支持 poison（死亡毒云）")
            else:
                u["on_death"] = {"kind": "poison", "r": _num(od, "r", w, E, default=90, lo=10, hi=500),
                                 "dps": _num(od, "dps", w, E, default=20, lo=0, hi=10000),
                                 "t": _num(od, "t", w, E, default=4.0, lo=0.1, hi=60)}
    sk = _validate_skills(src.get("skills"), where + ".skills", E)
    if sk:
        u["skills"] = sk
    if mythic:
        u.update(dict(summon_only=True, unstoppable=True))
    return u


# ---------------------------------------------------------------- 法术校验
def _validate_spell_object(src, where, E, allow_switch=True):
    """校验一个法术对象（name/desc/template/params，可选 switch）。"""
    if not isinstance(src, dict):
        E.append(f"{where}：应为对象 {{name, desc, template, params}}")
        return None
    allowed = {"name", "desc", "template", "params"}
    if allow_switch:
        allowed.add("switch")
    _unknown(src, allowed, where, E)
    name = _txt(src, "name", where, E, required=False, default="", limit=MAX_NAME) or "法术"
    desc = _txt(src, "desc", where, E, required=False, default="", limit=MAX_DESC)
    tpl = str(src.get("template", "light")).strip()
    if tpl not in SPELL_TEMPLATES:
        E.append(f"{where}.template：「{tpl}」不支持（可用：{', '.join(SPELL_TEMPLATES)}）")
        tpl = "light"
    params = dict(_defs().SPELL_DEFAULTS[tpl])
    raw_params = src.get("params", {})
    if not isinstance(raw_params, dict):
        E.append(f"{where}.params：应为对象")
        raw_params = {}
    _unknown(raw_params, set(params.keys()), where + ".params", E)
    for k in params:
        if k in raw_params:
            lo = 0.0
            hi = 100000.0
            integer = isinstance(params[k], int) and not isinstance(params[k], bool)
            params[k] = _num(raw_params, k, where + ".params", E, default=params[k],
                             lo=lo, hi=hi, integer=integer)
    out = dict(name=name, desc=desc, template=tpl, params=params)
    if allow_switch and src.get("switch") is not None:
        sw = _validate_spell_switch(src.get("switch"), where + ".switch", E)
        if sw is not None:
            out["switch"] = sw
    return out


def _validate_spell_switch(src, where, E):
    """法术切换条件：on=ult/time/progression/core_hp，to=另一套法术对象。"""
    if not isinstance(src, dict):
        E.append(f"{where}：应为对象 {{on, ..., to}}")
        return None
    on = str(src.get("on", "") or "").strip()
    allowed = {"on", "to"}
    if on == "ult":
        allowed |= {"template", "cat"}
    elif on == "time":
        allowed.add("at")
    elif on == "progression":
        allowed.add("pct")
    elif on == "core_hp":
        allowed.add("hp")
    else:
        E.append(f"{where}.on：「{on}」不支持（可用：ult / time / progression / core_hp）")
        return None
    _unknown(src, allowed, where, E)
    out = {"on": on}
    if on == "ult":
        tpl = str(src.get("template", "") or "").strip()
        if tpl:
            if tpl not in ULT_TEMPLATES_HINT:
                E.append(f"{where}.template：「{tpl}」不是可用的大招模板")
            else:
                out["template"] = tpl
        cat = str(src.get("cat", "") or "").strip()
        if cat:
            if cat not in ULT_CATS:
                E.append(f"{where}.cat：「{cat}」不支持（可用：{' / '.join(ULT_CATS)}）")
            else:
                out["cat"] = cat
        # template / cat 都不写 = 任意大招后切换
    elif on == "time":
        out["at"] = _num(src, "at", where, E, required=True, lo=0.0, hi=100000)
    elif on == "progression":
        out["pct"] = _num(src, "pct", where, E, required=True, lo=0.0, hi=100000)
    elif on == "core_hp":
        out["hp"] = _num(src, "hp", where, E, default=0.5, lo=0.0, hi=1.0)
    to = _validate_spell_object(src.get("to"), where + ".to", E, allow_switch=False)
    if to is None:
        E.append(f"{where}.to：切换后的法术对象不能为空")
    else:
        out["to"] = to
    return out


# ---------------------------------------------------------------- 顶层校验
def validate_spec(data, source=""):
    """校验并规范化一个阵营 JSON；返回可直接注册的 spec 字典。"""
    E = []
    name0 = os.path.basename(source) if source else "阵营 JSON"
    if not isinstance(data, dict):
        raise FactionError(["JSON 顶层必须是一个对象 { ... }"], source)
    _unknown(data, {"format", "version", "id", "name", "short", "motto", "desc", "color", "color2",
                    "accent", "dark", "emblem", "emblem_draw", "tower", "passive", "spell", "units",
                    "mythic", "ults", "progression", "comment"}, "顶层", E)

    fmt = data.get("format")
    if fmt not in (None, _SPEC_FORMAT):
        E.append(f"format：应为 \"{_SPEC_FORMAT}\"（或省略）")
    fac = str(data.get("id", "")).strip().lower()
    if not re.fullmatch(r"[a-z][a-z0-9_]{1,23}", fac):
        E.append("id：应为 2~24 个小写字母/数字/下划线，并以字母开头（例如 example）")
    elif fac in RESERVED_IDS:
        E.append(f"id：「{fac}」是内置/保留名称，请换一个")
    name = _txt(data, "name", "阵营", E, limit=MAX_NAME)
    short = _txt(data, "short", "阵营", E, limit=MAX_SHORT)
    motto = _txt(data, "motto", "阵营", E, required=False, default="", limit=MAX_MOTTO)
    desc = _txt(data, "desc", "阵营", E, required=False, default="", limit=MAX_DESC)
    emblem = str(data.get("emblem", "rune") or "rune").strip()
    if emblem not in EMBLEMS:
        E.append(f"emblem：「{emblem}」不支持（可用：{', '.join(EMBLEMS)}）")
        emblem = "rune"
    emblem_draw = None
    if data.get("emblem_draw") is not None:
        emblem_draw = _validate_draw(data.get("emblem_draw"), "emblem_draw", E,
                                     max_coord=8.0, max_box=8.0)
    colors = {k: _color(data, k, "阵营", E) for k in ("color", "color2", "accent", "dark")}

    # ---- 防御塔
    tw = data.get("tower", {"base": "holy"})
    tower_name = ""
    if isinstance(tw, str):
        tw = {"base": tw}
    if not isinstance(tw, dict):
        E.append("tower：应为字符串（塔型）或对象 {base: ..., dmg: ...}")
        tw = {"base": "holy"}
    base = str(tw.get("base", "holy")).strip()
    if base not in TOWER_BASES:
        E.append(f"tower.base：「{base}」不支持（可用：{', '.join(TOWER_BASES)}）")
        base = "holy"
    _unknown(tw, {"base", "name", "draw", "attack"} | set(_defs().TOWER_ATK.get(base, {}).keys()), "tower", E)
    tower_name = str(tw.get("name", "") or "").strip()[:MAX_NAME]
    tower_over = {}
    template = _defs().TOWER_ATK.get(base, {})
    tower_draw = None
    if tw.get("draw") is not None:
        tower_draw = _validate_tower_draw(tw.get("draw"), "tower.draw", E)
    tower_attack = None
    if tw.get("attack") is not None:
        tower_attack = _validate_attack(tw.get("attack"), "tower.attack", E)
        if tower_attack:
            kinds = [tower_attack.get("kind")] + [b.get("type") for b in tower_attack.get("behaviors", [])]
            if "melee" in kinds:
                E.append("tower.attack：防御塔不能使用 melee（近战）")
    for k, v in tw.items():
        if k in ("base", "name", "draw", "attack"):
            continue
        if tower_attack is not None:
            E.append(f"tower.{k}：使用 attack 完整定义攻击时，不要再写平铺数值字段（把 {k} 写进 attack）")
            continue
        if isinstance(v, (list, tuple)):
            tower_over[k] = _vec2(tw, k, "tower", E)
        elif isinstance(v, bool):
            tower_over[k] = v
        elif not isinstance(v, (int, float)):
            E.append(f"tower.{k}：应为数字")
        elif isinstance(template.get(k), int) and not isinstance(template.get(k), bool):
            tower_over[k] = int(round(v))
        else:
            tower_over[k] = float(v)

    # ---- 被动
    pv = data.get("passive", {})
    if not isinstance(pv, dict):
        E.append("passive：应为对象 {name, desc, traits}")
        pv = {}
    _unknown(pv, {"name", "desc", "traits"}, "passive", E)
    p_name = _txt(pv, "name", "passive", E, required=False, default="", limit=MAX_NAME) or "无被动"
    p_desc = _txt(pv, "desc", "passive", E, required=False, default="", limit=MAX_DESC)
    traits = {}
    tr = pv.get("traits", {})
    if not isinstance(tr, dict):
        E.append("passive.traits：应为对象")
        tr = {}
    _unknown(tr, set(TRAIT_KEYS), "passive.traits", E)
    for k in TRAIT_KEYS:
        if k in tr:
            hi = 1.0 if k in FRACTION_TRAITS else 100.0
            traits[k] = _num(tr, k, "passive.traits", E, default=0.0, lo=0.0, hi=hi)

    # ---- 法术（支持 switch：在指定时点切换为另一套法术）
    spell = _validate_spell_object(data.get("spell", {}), "spell", E, allow_switch=True)

    # ---- 兵种
    units = data.get("units")
    norm_units = {}
    if not isinstance(units, list):
        E.append("units：应为包含 6 个兵种的数组（role 分别为 m1 r1 t2a t2b t3 t4）")
        units = []
    seen_roles = set()
    for i, u in enumerate(units):
        w = f"units[{i}]"
        if not isinstance(u, dict):
            E.append(f"{w}：应为对象")
            continue
        role = str(u.get("role", "")).strip()
        if role not in ROLES:
            E.append(f"{w}.role：「{role}」不支持（可用：{', '.join(ROLES)}）")
            continue
        if role in seen_roles:
            E.append(f"{w}.role：重复的 {role}")
            continue
        seen_roles.add(role)
        uu = _validate_unit(u, w, E, role=role)
        if uu:
            norm_units[role] = uu
    for role in ROLES:
        if role not in seen_roles and units:
            E.append(f"units：缺少 {role} 兵种（6 个 role 必须齐全）")

    # ---- 神话单位
    mythic = None
    mv = data.get("mythic")
    if mv is not None:
        mythic = _validate_unit(mv, "mythic", E, mythic=True)

    # ---- 危机大招
    ults = data.get("ults")
    norm_ults = []
    if not isinstance(ults, list) or len(ults) != 3:
        E.append("ults：应为正好 3 个危机大招组成的数组（与内置阵营一致）")
        ults = ults if isinstance(ults, list) else []
    base_ults = _defs().ULTS
    seen_default = 0
    for i, u in enumerate(ults):
        w = f"ults[{i}]"
        if not isinstance(u, dict):
            E.append(f"{w}：应为对象")
            continue
        _unknown(u, {"name", "cat", "short", "template", "default", "power", "crisis_power", "overrides",
                     "fx"}, w, E)
        tpl = str(u.get("template", "")).strip()
        # 只允许使用 15 个内置实现作为模板，避免“模板套模板”无法解析
        if tpl not in ULT_TEMPLATES_HINT or tpl not in base_ults:
            E.append(f"{w}.template：「{tpl}」不支持（可用内置大招模板，例如 light_oracle / mech_nuke / elf_tree）")
            continue
        if tpl in MYTHIC_ULT_TEMPLATES and mythic is None:
            E.append(f"{w}：大招模板「{tpl}」会召唤本阵营的神话单位，请提供 mythic 字段（或换一个不召唤神话单位的大招模板）")
        uname = _txt(u, "name", w, E, required=True, limit=MAX_NAME)
        cat = _txt(u, "cat", w, E, required=True, limit=8)
        if cat and cat not in ULT_CATS:
            E.append(f"{w}.cat：「{cat}」不支持（必须是 {' / '.join(ULT_CATS)} 之一）")
        ushort = _txt(u, "short", w, E, required=False, default="", limit=MAX_DESC)
        is_default = _bool(u, "default", w, E)
        if is_default:
            seen_default += 1
        power = _num(u, "power", w, E, default=float(base_ults[tpl].get("power", 1.0)), lo=0.01, hi=1000)
        cpower = _num(u, "crisis_power", w, E, default=float(base_ults[tpl].get("crisis_power", 1.0)),
                      lo=0.01, hi=1000)
        ov = u.get("overrides", {})
        if not isinstance(ov, dict):
            E.append(f"{w}.overrides：应为对象")
            ov = {}
        internal = {"key", "faction", "template", "power", "crisis_power"}
        _unknown(ov, set(base_ults[tpl].keys()) - internal, w + ".overrides", E)
        clean_ov = {}
        for k, v in ov.items():
            if k in internal:
                continue
            if isinstance(v, bool) or not isinstance(v, (int, float)):
                E.append(f"{w}.overrides.{k}：应为数字")
                continue
            clean_ov[k] = float(v)
        norm_ults.append(dict(name=uname, cat=cat, short=ushort, template=tpl, default=is_default,
                              power=power, crisis_power=cpower, overrides=clean_ov,
                              fx=_validate_ult_fx(u.get("fx"), w + ".fx", E)))
    if len(norm_ults) > 1 and seen_default > 1:
        E.append("ults：最多只能有一个 default=true 的大招")
    cats = [x["cat"] for x in norm_ults]
    if len(cats) > 1 and len(set(cats)) != len(cats):
        E.append(f"ults：三个大招的类别必须互不相同（当前：{' / '.join(cats)}），"
                 f"例如各选 清场 / 召唤 / 增益 / 控制 中的一种")
    if norm_ults and not any(x["default"] for x in norm_ults):
        norm_ults[0]["default"] = True

    progression = _validate_progression(data.get("progression"), "progression", E)
    if E:
        raise FactionError(E, source)
    tower_out = dict(base=base, name=tower_name)
    tower_out.update(tower_over)
    if tower_attack is not None:
        tower_out["attack"] = tower_attack
    if tower_draw is not None:
        tower_out["draw"] = tower_draw
    spec = dict(id=fac, name=name, short=short, motto=motto, desc=desc,
                color=list(colors["color"]), color2=list(colors["color2"]),
                accent=list(colors["accent"]), dark=list(colors["dark"]), emblem=emblem,
                tower=tower_out,
                passive=dict(name=p_name, desc=p_desc, traits=traits),
                spell=spell,
                units=[dict(norm_units[r], role=r) for r in ROLES if r in norm_units],
                ults=norm_ults)
    if progression is not None:
        spec["progression"] = progression
    if mythic is not None:
        spec["mythic"] = mythic
    if emblem_draw is not None:
        spec["emblem_draw"] = emblem_draw
    return spec


# 用于错误提示的内置大招模板（避免与 REGISTRY 判断发生顺序依赖）
ULT_TEMPLATES_HINT = {
    "light_oracle", "light_legion", "light_revive", "undead_army", "undead_blight", "undead_frost",
    "orc_ancestor", "orc_bloodrage", "orc_rift", "mech_nuke", "mech_frigate", "mech_bastion",
    "elf_tree", "elf_starfall", "elf_volley", "tower_barrage",
}


# ---------------------------------------------------------------- 读取 / 注册
def read_json(path):
    try:
        size = os.path.getsize(path)
    except OSError as e:
        raise FactionError([f"无法读取文件：{e}"], path)
    if size > MAX_FILE_BYTES:
        raise FactionError([f"文件太大（{size / 1024 / 1024:.1f} MB，上限 2 MB）"], path)
    try:
        with open(path, "r", encoding="utf-8-sig") as f:
            return json.load(f)
    except UnicodeDecodeError:
        raise FactionError(["文件不是 UTF-8 编码，请另存为 UTF-8"], path)
    except json.JSONDecodeError as e:
        raise FactionError([f"JSON 语法错误：第 {e.lineno} 行第 {e.colno} 列：{e.msg}"], path)
    except OSError as e:
        raise FactionError([f"无法读取文件：{e}"], path)


def load_spec(path):
    """读取并校验 JSON，返回 spec（不注册）。"""
    return validate_spec(read_json(path), path)


def inspect(path):
    """返回 (spec, error_string)；用于文件选择界面的预览。"""
    try:
        return load_spec(path), ""
    except FactionError as e:
        return None, e.short(2)
    except Exception as e:  # pragma: no cover
        return None, str(e)


def _unit_dict(spec_unit, fac, role):
    u = copy.deepcopy(spec_unit)
    u["key"] = f"{fac}_{role}"
    u["faction"] = fac
    u["role"] = role
    u["tier"] = int(u.get("tier", ROLE_TIER.get(role, 5)))
    return u


def register(spec, source_file=None):
    """把 spec 注册进 defs（同 id 会替换旧版本）。返回结果摘要。"""
    d = _defs()
    fac = spec["id"]
    replaced = fac in REGISTRY
    if replaced:
        unregister(fac, remove_file=False, notify=False)

    # ---- 基础信息
    info = dict(
        name=spec["name"], short=spec["short"], motto=spec["motto"],
        color=tuple(spec["color"]), color2=tuple(spec["color2"]),
        accent=tuple(spec["accent"]), dark=tuple(spec["dark"]),
        emblem=spec.get("emblem", "rune"),
        emblem_draw=spec.get("emblem_draw"),
        tower=f"{fac}_tower", tower_base=spec["tower"]["base"],
        tower_name=spec["tower"].get("name") or f"{spec['short']}塔",
        desc=spec["desc"],
        passive=(spec["passive"]["name"], spec["passive"]["desc"]),
        spell=(spec["spell"]["name"], spec["spell"]["desc"]),
        spell_effect=dict(spec["spell"]["params"], template=spec["spell"]["template"]),
        spell_switch=copy.deepcopy(spec["spell"].get("switch")),
        traits=dict(spec["passive"].get("traits") or {}),
        progression=spec.get("progression"),
        roles={}, builtin=False, custom=True, spec_id=fac,
    )
    d.FACTIONS[fac] = info
    if fac not in d.FACTION_ORDER:
        d.FACTION_ORDER.append(fac)
    if fac not in ORDER:
        ORDER.append(fac)

    # ---- 防御塔：attack 完整定义攻击；否则复制模板数值再套用平铺覆盖
    tkey = info["tower"]
    base = spec["tower"]["base"]
    if spec["tower"].get("attack"):
        tw = copy.deepcopy(spec["tower"]["attack"])
    else:
        tw = copy.deepcopy(d.TOWER_ATK[base])
        for k, v in spec["tower"].items():
            if k in ("base", "name", "draw", "attack"):
                continue
            if isinstance(tw.get(k), int) and not isinstance(tw.get(k), bool) and isinstance(v, (int, float)) \
                    and float(v).is_integer():
                tw[k] = int(v)
            elif k in tw and isinstance(tw[k], (list, tuple)):
                tw[k] = list(v)
            else:
                tw[k] = v
    d.TOWER_ATK[tkey] = tw
    d.DEFAULT_TOWER_ATK[tkey] = copy.deepcopy(tw)
    d.TOWER_ART[tkey] = base
    d.TOWER_DRAW[tkey] = copy.deepcopy(spec["tower"].get("draw"))
    d.TOWER_NAMES[tkey] = info["tower_name"]

    # ---- 兵种
    units = []
    for su in spec["units"]:
        role = su["role"]
        u = _unit_dict(su, fac, role)
        d.UNITS[u["key"]] = u
        d.DEFAULT_UNITS[u["key"]] = copy.deepcopy(u)
        info["roles"][role] = u["key"]
        units.append(u["key"])

    # ---- 神话单位
    mythic_key = None
    if spec.get("mythic"):
        m = _unit_dict(spec["mythic"], fac, "mythic")
        m.update(dict(role="giant", tier=5, summon_only=True, unstoppable=True))
        mythic_key = m["key"]
        d.UNITS[mythic_key] = m
        d.DEFAULT_UNITS[mythic_key] = copy.deepcopy(m)
        units.append(mythic_key)
        info["mythic_key"] = mythic_key

    # ---- 危机大招
    ult_keys = []
    for i, su in enumerate(spec["ults"]):
        key = f"{fac}_ult{i + 1}"
        p = copy.deepcopy(d.ULTS[su["template"]])
        p.update(su.get("overrides") or {})
        p.update(dict(key=key, faction=fac, template=su["template"], default=bool(su["default"]),
                      power=float(su["power"]), crisis_power=float(su["crisis_power"]),
                      name=su["name"], cat=su["cat"], short=su["short"]))
        if su.get("fx"):
            p["fx"] = copy.deepcopy(su["fx"])     # JSON 自定义演出脚本（gfx/ultfx.py 读取）
        else:
            p.pop("fx", None)
        d.ULTS[key] = p
        d.DEFAULT_ULTS[key] = copy.deepcopy(p)
        ult_keys.append(key)
    info["ults"] = ult_keys

    REGISTRY[fac] = dict(spec=copy.deepcopy(spec), units=units, ults=ult_keys, tower=tkey,
                         mythic=mythic_key, file=source_file)
    _notify("import", fac)
    return dict(id=fac, name=info["name"], short=info["short"], replaced=replaced,
                units=len(units), ults=len(ult_keys), tower=info["tower_name"],
                mythic=mythic_key is not None)


def unregister(fac, remove_file=False, notify=True):
    """移除一个导入阵营；内置阵营不可移除。"""
    d = _defs()
    rec = REGISTRY.get(fac)
    if rec is None or fac in BUILTIN_IDS:
        return False
    for key in rec.get("units") or []:
        d.UNITS.pop(key, None)
        d.DEFAULT_UNITS.pop(key, None)
    for key in rec.get("ults") or []:
        d.ULTS.pop(key, None)
        d.DEFAULT_ULTS.pop(key, None)
    tkey = rec.get("tower")
    if tkey:
        d.TOWER_ATK.pop(tkey, None)
        d.DEFAULT_TOWER_ATK.pop(tkey, None)
        d.TOWER_ART.pop(tkey, None)
        d.TOWER_DRAW.pop(tkey, None)
        d.TOWER_NAMES.pop(tkey, None)
    d.FACTIONS.pop(fac, None)
    if fac in d.FACTION_ORDER:
        d.FACTION_ORDER.remove(fac)
    if fac in ORDER:
        ORDER.remove(fac)
    REGISTRY.pop(fac, None)
    if remove_file:
        path = rec.get("file")
        # 只删除用户阵营目录里的副本；环境变量/分发的只读文件不碰
        try:
            inside = path and os.path.commonpath([os.path.abspath(path), os.path.abspath(faction_dir())]) == \
                     os.path.abspath(faction_dir())
        except ValueError:
            inside = False
        if inside and os.path.isfile(path):
            try:
                os.remove(path)
            except OSError:
                pass
    if notify:
        _notify("remove", fac)
    return True


def import_file(path, persist=True):
    """导入一个阵营 JSON 文件。persist=True 时复制到用户阵营目录（下次启动自动加载）。"""
    path = os.path.abspath(path)
    spec = load_spec(path)
    dest = None
    if persist:
        dest = os.path.join(faction_dir(), f"{spec['id']}.json")
        try:
            _write_spec(spec, dest)
        except OSError as e:
            raise FactionError([f"无法写入阵营目录：{e}"], path)
    res = register(spec, source_file=dest or path)
    res["path"] = dest or path
    res["persist_ok"] = dest is not None
    return res


def _write_spec(spec, path):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    data = dict(spec)
    data.setdefault("format", _SPEC_FORMAT)
    data.setdefault("version", _SPEC_VERSION)
    # 保持固定键顺序，便于人工阅读
    order = ["format", "version", "id", "name", "short", "motto", "desc", "emblem", "emblem_draw",
             "color", "color2", "accent", "dark", "passive", "spell", "progression", "tower", "units",
             "mythic", "ults"]
    out = {k: data[k] for k in order if k in data}
    for k in data:
        if k not in out and k != "comment":
            out[k] = data[k]
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)
        f.write("\n")
    os.replace(tmp, path)


def clear_overrides(overrides, fac):
    """从 settings.overrides 中删除某阵营的兵种/大招/防御塔覆盖（就地修改）。"""
    d = _defs()
    rec = REGISTRY.get(fac)
    if not rec:
        return
    for key in rec.get("units") or []:
        overrides.get("units", {}).pop(key, None)
    for key in rec.get("ults") or []:
        overrides.get("ults", {}).pop(key, None)
    if rec.get("tower"):
        overrides.get("towers", {}).pop(rec["tower"], None)
    for section in ("units", "ults", "towers"):
        if section in overrides and not overrides[section]:
            overrides.pop(section, None)


# ---------------------------------------------------------------- 自动加载
def bootstrap():
    """启动时加载用户目录与随程序分发的阵营 JSON（每个 id 以先找到的为准）。"""
    global _BOOTED
    if _BOOTED:
        return
    _BOOTED = True
    if os.environ.get("TW_NO_FACTIONS"):
        return
    for d in search_dirs():
        if not os.path.isdir(d):
            continue
        try:
            names = sorted(os.listdir(d))
        except OSError:
            continue
        for fn in names:
            if not fn.lower().endswith(".json"):
                continue
            path = os.path.join(d, fn)
            if not os.path.isfile(path):
                continue
            try:
                spec = load_spec(path)
            except FactionError as e:
                LOAD_ERRORS.append((path, e.short(2)))
                continue
            except Exception as e:  # pragma: no cover
                LOAD_ERRORS.append((path, str(e)))
                continue
            if spec["id"] in REGISTRY:
                continue
            try:
                register(spec, source_file=os.path.abspath(path))
            except Exception as e:  # pragma: no cover
                LOAD_ERRORS.append((path, str(e)))


# ---------------------------------------------------------------- 导出
_UNIT_EXPORT_KEYS = ("name", "art", "draw", "hp", "armor", "speed", "r", "squad", "flying", "fly_z", "hover",
                     "mech", "undead", "berserk", "evasion", "regen", "thorns", "reassemble", "prefer",
                     "atk", "atk2", "weapons", "abilities", "shield", "shield_period", "shield_regen",
                     "deploy", "aura", "on_death", "skills", "desc", "cost", "weight")


def export_spec(fac):
    """把当前阵营（内置或导入）导出为 JSON 可用的 spec，便于改数值后重新导入。"""
    d = _defs()
    if fac in REGISTRY:
        return copy.deepcopy(REGISTRY[fac]["spec"])
    info = d.FACTIONS.get(fac)
    if info is None:
        raise FactionError([f"阵营「{fac}」不存在"])
    units = []
    for role in ROLES:
        key = info["roles"][role]
        u = d.UNITS[key]
        out = {"role": role}
        for k in _UNIT_EXPORT_KEYS:
            if k == "art" and u.get("draw"):
                continue
            if k in u:
                v = copy.deepcopy(u[k])
                if k == "atk":
                    if v.get("kind") == "melee":
                        v.pop("proj", None)
                    for kk in ("slow", "burn"):
                        if kk in v:
                            v[kk] = _pair_default(v[kk])
                out[k] = v
        units.append(out)
    mythic = None
    mk = info.get("mythic_key")
    if not mk:
        # 内置阵营没有记录 mythic_key，按 summon_only 单位反查（5 个神话单位各属于一个阵营）
        for k, u in d.UNITS.items():
            if u.get("faction") == fac and u.get("summon_only"):
                mk = k
                break
    if mk and mk in d.UNITS:
        u = d.UNITS[mk]
        mythic = {}
        for k in _UNIT_EXPORT_KEYS:
            if k == "art" and u.get("draw"):
                continue
            if k in u:
                v = copy.deepcopy(u[k])
                for kk in ("slow", "burn"):
                    if isinstance(v, dict) and kk in v:
                        v[kk] = _pair_default(v[kk])
                mythic[k] = v
    tw = dict(base=info.get("tower_base") or info["tower"])
    tw["name"] = info.get("tower_name") or ""
    for k, v in d.TOWER_ATK[info["tower"]].items():
        # 只导出可覆盖的数值；kind/proj/dtype/air 由 base 塔型决定
        if isinstance(v, bool) or isinstance(v, (int, float)):
            tw[k] = _pair_default(v) if isinstance(v, (list, tuple)) else v
        elif isinstance(v, (list, tuple)):
            tw[k] = _pair_default(v)
    ults = []
    for key in d.ults_of(fac):
        u = d.ULTS[key]
        ov = {}
        tpl = u.get("template", key)
        base = d.ULTS[tpl]
        for k, v in u.items():
            if k in ("key", "faction", "template", "power", "crisis_power", "name", "cat", "short",
                     "default", "fx"):
                continue
            if k in base and base[k] != v:
                ov[k] = v
            elif k not in base:
                ov[k] = v
        item = dict(name=u["name"], cat=u["cat"], short=u.get("short", ""), template=tpl,
                    default=bool(u.get("default")), power=u.get("power", 1.0),
                    crisis_power=u.get("crisis_power", 1.0), overrides=ov)
        if u.get("fx"):
            item["fx"] = copy.deepcopy(u["fx"])
        ults.append(item)
    spell_out = dict(name=info["spell"][0], desc=info["spell"][1],
                     template=info.get("spell_effect", {}).get("template", fac),
                     params={k: v for k, v in info.get("spell_effect", {}).items() if k != "template"})
    if info.get("spell_switch"):
        spell_out["switch"] = copy.deepcopy(info["spell_switch"])
    spec = dict(
        format=_SPEC_FORMAT, version=_SPEC_VERSION,
        id=fac, name=info["name"], short=info["short"], motto=info.get("motto", ""),
        desc=info.get("desc", ""), emblem=info.get("emblem", fac),
        emblem_draw=copy.deepcopy(info.get("emblem_draw")),
        color=list(info["color"]), color2=list(info["color2"]), accent=list(info["accent"]),
        dark=list(info["dark"]),
        passive=dict(name=info["passive"][0], desc=info["passive"][1],
                     traits=d.faction_traits(fac)),
        spell=spell_out,
        tower=tw, units=units, ults=ults,
    )
    if mythic:
        spec["mythic"] = mythic
    # 把内置阵营导出成可导入模板时，id 需要换一个
    if fac in BUILTIN_IDS:
        spec["id"] = fac + "_copy"
    return spec


def export_file(fac, path=None):
    """导出阵营 JSON 到文件，返回路径。内置阵营会导出为 <id>_copy 模板。"""
    spec = export_spec(fac)
    if path is None:
        path = os.path.join(export_dir(), f"{spec['id']}.json")
    _write_spec(spec, path)
    return path
