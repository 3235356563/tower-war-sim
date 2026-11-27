"""纯数据：阵营、兵种、防御塔、阶段与弹珠槽位定义。

所有数值集中在这里，便于平衡调整（开发侧用批量对战工具回归验证）。
"""

import math as _math

WORLD_W, WORLD_H = 3200, 1100
WALK_Y0, WALK_Y1 = 120, 980
MID_Y = 550

# ---------------------------------------------------------------- 阶段（对战模式）
STAGES = [
    # (开始时间秒, 名称, 副标题, 掉球间隔)
    (0,   "第一阶段", "初战 · 基础兵种", 2.4),
    (45,  "第二阶段", "精锐登场 · 精英兵种解锁", 2.2),
    (105, "第三阶段", "战争机器 · 重装兵种解锁", 2.0),
    (170, "第四阶段", "传奇降临 · 传奇英雄解锁", 1.8),
    (250, "第五阶段", "终焉之战 · 全军狂热", 1.5),
]
SUDDEN_DEATH_T = 390   # 6:30 后核心开始衰减

# 阵营被动（可在数值控制台调整）
PASSIVES = {
    "light_ooc_regen": 0.012,     # 圣光：脱战每秒回复比例
    "light_ooc_delay": 3.0,       # 圣光：脱战判定秒数
    "elf_evasion": 0.10,          # 精灵：基础闪避
    "orc_berserk_hp": 0.5,        # 兽人：狂怒生命阈值
    "orc_berserk_as": 0.35,       # 兽人：狂怒攻速加成
    "orc_berserk_ms": 0.10,       # 兽人：狂怒移速加成
    "mech_shield": 0.18,          # 机械：护盾占最大生命比例
    "mech_shield_delay": 4.0,     # 机械：护盾回复延迟
}

# ---------------------------------------------------------------- 弹珠槽位
# role: m1 基础近战, r1 基础远程, t2a/t2b 精英, t3 重装, t4 传奇
SLOTS = [
    dict(kind="unit", units=[("t4", 1)], unlock=4, fb=[("m1", 1)], label="传奇"),
    dict(kind="unit", units=[("t3", 1)], unlock=3, fb=[("r1", 1)], label="重装"),
    dict(kind="unit", units=[("t2a", 1)], unlock=2, fb=[("m1", 1)], label="精英"),
    dict(kind="unit", units=[("m1", 2)], unlock=1, label="步兵"),
    dict(kind="unit", units=[("m1", 1), ("r1", 1)], unlock=1, label="混编"),
    dict(kind="unit", units=[("r1", 2)], unlock=1, label="射手"),
    dict(kind="unit", units=[("t2b", 1)], unlock=2, fb=[("r1", 1)], label="精英"),
    dict(kind="spell", unlock=2, fb=[("m1", 1)], label="法术"),
    dict(kind="upgrade", unlock=1, label="强化"),
    dict(kind="multi", n=2, unlock=1, label="分裂"),
]
UNIT_CAP = 90

# ---------------------------------------------------------------- 强化规则（数值控制台「对局规则」中可调）
# 每次强化提高全军生命与伤害；加成按对数曲线增长：越往后每级收益越少，默认没有等级上限。
RULES = {
    "upg_cap_on": False,     # 强化等级上限开关
    "upg_cap": 30,           # 强化等级上限（开关打开时生效；到达上限后“强化”槽改为派出基础兵种）
    "upg_a": 0.45,           # 收益曲线：总加成 = 强度 × ln(1 + 等级 ÷ 平缓度)
    "upg_k": 8.0,            # 平缓度：越大前期越接近线性、后期衰减越慢
    "upg_overflow_n": 3,     # 兵力满员时，每 N 次被挡下的出兵折算 1 级强化
}


def upgrade_bonus(level):
    """强化等级 → 全军生命 / 伤害加成比例（0.31 即 +31%）。"""
    if level <= 0:
        return 0.0
    return max(0.0, RULES["upg_a"]) * _math.log(1.0 + level / max(0.5, RULES["upg_k"]))


def upgrade_cap():
    """当前强化等级上限；None 表示无上限。"""
    return max(1, int(RULES["upg_cap"])) if RULES["upg_cap_on"] else None

# ---------------------------------------------------------------- 防御塔
STRUCT_BASE = {
    "guard": dict(hp=2800, armor=0.30, r=34),
    "core": dict(hp=6000, armor=0.35, r=50),
}
CORE_SHIELD = 0.75          # 护卫塔存活时核心减伤
CRISIS_THRESHOLD = 0.35     # 核心血量低于此比例触发危机
CRISIS_ULT_CD = 120.0       # 危机模式中危机大招的冷却（秒）
CRISIS_ADAPT = 0.7          # 虚空适应：守方强化加成超过 Lv8 的部分，虚空单位按此比例同步增强
CRISIS_REPAIR = 0.5         # 对战：危机爆发时核心紧急修复到的生命比例
CRISIS_SURGE_T = 45.0       # 对战：危机爆发后“反攻号角”持续时间（秒）
CRISIS_SURGE_IV = 0.5       # 反攻号角期间弹珠掉落间隔倍率（0.5 = 出兵速度翻倍）

# 各阵营防御塔攻击方式（护卫塔数值；核心伤害×1.4，射程+30）
TOWER_ATK = {
    "holy":    dict(kind="proj", proj="holy", dmg=48, cd=1.3, range=270, dtype="magic", pspeed=520, air=True,
                    splash=45, heal_pulse=15),
    "shadow":  dict(kind="proj", proj="shadow", dmg=44, cd=1.2, range=270, dtype="magic", pspeed=480, air=True,
                    slow=(0.30, 1.5)),
    "boulder": dict(kind="artillery", proj="boulder", dmg=74, cd=2.2, range=280, dtype="phys", splash=70, air=True,
                    flight=0.9),
    "tesla":   dict(kind="chain", proj="tesla", dmg=38, cd=1.5, range=260, dtype="magic", jumps=3, falloff=0.8,
                    jump_r=130, air=True),
    "volley":  dict(kind="proj", proj="arrow", dmg=25, cd=1.3, range=300, dtype="phys", pspeed=640, air=True,
                    multishot=3),
    "void":    dict(kind="proj", proj="acid", dmg=40, cd=1.4, range=260, dtype="magic", pspeed=420, air=True),
}
# 导入阵营的防御塔使用独立数值键（tower 字段）：
#   TOWER_ART 记录它沿用的“行为/特效模板”塔型（用于攻击方式参考与顶部光效风格）；
#   TOWER_DRAW 记录 JSON 自绘的 guard/core 图元（为空则退回模板塔型的外观）。
TOWER_ART = {}
TOWER_DRAW = {}
TOWER_NAMES = {"holy": "圣光塔（圣光王国）", "shadow": "通灵塔（亡灵天灾）", "boulder": "投石战塔（兽人部落）",
               "tesla": "特斯拉塔（机械联邦）", "volley": "古树哨塔（精灵森林）"}

# ---------------------------------------------------------------- 阵营
FACTIONS = {
    "light": dict(
        name="圣光王国", short="圣光", motto="以圣光之名，守护王座",
        color=(255, 210, 96), color2=(255, 246, 214), accent=(120, 190, 255), dark=(84, 62, 22),
        tower="holy",
        desc="均衡而坚韧。拥有治疗、护盾与神圣惩击，越战越稳。",
        passive=("圣光庇佑", "脱战3秒后，每秒恢复1.2%最大生命。"),
        spell=("神圣之光", "治疗全军30%生命并附加护盾，惩击三处敌群。"),
        roles=dict(m1="light_m1", r1="light_r1", t2a="light_t2a", t2b="light_t2b", t3="light_t3", t4="light_t4"),
    ),
    "undead": dict(
        name="亡灵天灾", short="亡灵", motto="死亡只是开始",
        color=(120, 255, 150), color2=(196, 140, 255), accent=(230, 230, 205), dark=(30, 60, 40),
        tower="shadow",
        desc="数量压制与消耗战。骷髅会重组，亡者会再起。",
        passive=("不死之躯", "骷髅单位阵亡时有25%几率重组复活。"),
        spell=("亡者复苏", "在前线唤起8名骷髅战士。"),
        roles=dict(m1="undead_m1", r1="undead_r1", t2a="undead_t2a", t2b="undead_t2b", t3="undead_t3", t4="undead_t4"),
    ),
    "orc": dict(
        name="兽人部落", short="兽人", motto="为了部落！",
        color=(255, 92, 60), color2=(255, 176, 80), accent=(255, 230, 160), dark=(90, 36, 20),
        tower="boulder",
        desc="血厚力大，正面冲锋。负伤后进入狂怒，越打越凶。",
        passive=("嗜血狂怒", "单位生命低于50%时攻速+35%，移速+10%。"),
        spell=("嗜血术", "全军攻速+40%、移速+25%，持续8秒，并恢复20%生命。"),
        roles=dict(m1="orc_m1", r1="orc_r1", t2a="orc_t2a", t2b="orc_t2b", t3="orc_t3", t4="orc_t4"),
    ),
    "mech": dict(
        name="机械联邦", short="机械", motto="钢铁与雷霆",
        color=(80, 214, 255), color2=(205, 236, 255), accent=(255, 214, 80), dark=(20, 50, 80),
        tower="tesla",
        desc="远程火力与攻城利器。能量护盾让阵线更持久。",
        passive=("能量护盾", "单位拥有相当于18%生命的护盾，脱战4秒后充满。"),
        spell=("轨道打击", "锁定五处敌群，降下轨道炮击。"),
        roles=dict(m1="mech_m1", r1="mech_r1", t2a="mech_t2a", t2b="mech_t2b", t3="mech_t3", t4="mech_t4"),
    ),
    "elf": dict(
        name="精灵森林", short="精灵", motto="森林永不沉睡",
        color=(96, 255, 176), color2=(200, 255, 236), accent=(255, 236, 140), dark=(20, 70, 50),
        tower="volley",
        desc="超远射程与灵巧闪避，自然之力缠绕敌人。",
        passive=("林地之魂", "全体单位拥有10%物理闪避。"),
        spell=("自然之握", "最密集的敌群被根须缠绕3秒，范围内友军恢复生命。"),
        roles=dict(m1="elf_m1", r1="elf_r1", t2a="elf_t2a", t2b="elf_t2b", t3="elf_t3", t4="elf_t4"),
    ),
}
FACTION_ORDER = ["light", "undead", "orc", "mech", "elf"]
for _f in FACTION_ORDER:
    FACTIONS[_f]["builtin"] = True

# 法术模板参数（导入阵营的 spell.params 以此为默认值；内置阵营也使用同一套结算代码）
SPELL_DEFAULTS = {
    # 圣光：全军治疗 + 护盾，三处敌群遭到惩击
    "light": dict(heal=0.30, shield=0.15, shield_t=6.0, strikes=3, search_r=90, strike_r=80,
                  strike_dmg=100, delay=0.7),
    # 亡灵：前线唤起骷髅
    "undead": dict(n=8, radius=70, radius_y=60),
    # 兽人：全军攻速/移速与治疗
    "orc": dict(heal=0.2, as_buff=0.4, as_t=8.0, ms_buff=0.25, ms_t=8.0),
    # 机械：五处轨道打击
    "mech": dict(strikes=5, search_r=85, strike_r=85, strike_dmg=160, delay=1.1, gap=0.25),
    # 精灵：缠绕一片敌群并治疗范围内友军
    "elf": dict(search_r=200, root_r=250, root_t=3.0, dps=25, heal=0.2),
    # 重铸：拆除敌群中的单位，并在原处重构为本阵营同兵种（永久转化，不是限时魅惑）
    "convert": dict(n=0, search_r=260, r=340, hp_pct=0.8, max_tier=4, air=1, total_cap=0, budget=10),
    # 炮台齐射：对最密集敌群打出数发重弹（切换后的第二套法术）
    "turret": dict(shells=3, search_r=260, r=180, dmg=240, splash=100, flight=0.45, stun=0.8),
}
for _f in FACTION_ORDER:
    FACTIONS[_f]["spell_effect"] = dict(SPELL_DEFAULTS[_f], template=_f)

# 内置阵营被动 → PASSIVES 参数的映射（导入阵营直接在 f["traits"] 中写数值）
TRAIT_KEYS = {
    "light": {"ooc_regen": "light_ooc_regen", "ooc_delay": "light_ooc_delay"},
    "elf": {"evasion": "elf_evasion"},
    "orc": {"berserk_hp": "orc_berserk_hp", "berserk_as": "orc_berserk_as", "berserk_ms": "orc_berserk_ms"},
    "mech": {"shield": "mech_shield", "shield_delay": "mech_shield_delay"},
}


def faction_traits(fac):
    """阵营被动的数值：内置阵营实时读取 PASSIVES（控制台可调），导入阵营读取 JSON 中的 traits。"""
    keys = TRAIT_KEYS.get(fac)
    if keys:
        return {name: PASSIVES.get(pkey, 0.0) for name, pkey in keys.items()}
    f = FACTIONS.get(fac)
    return dict((f or {}).get("traits") or {})


def faction_role(fac, role):
    """阵营角色 → 兵种 key；未知阵营返回 None。"""
    f = FACTIONS.get(fac) or {}
    return (f.get("roles") or {}).get(role)


VOID = dict(
    name="虚空天灾", short="虚空", motto="吞噬一切",
    color=(226, 84, 255), color2=(255, 150, 230), accent=(140, 255, 240), dark=(50, 16, 70),
    tower="void",
)

# ---------------------------------------------------------------- 兵种
# atk.kind: melee / proj / hitscan / beam / chain / cone / artillery
UNITS = {}


def U(key, **kw):
    kw["key"] = key
    kw.setdefault("squad", 1)
    kw.setdefault("armor", 0.0)
    kw.setdefault("flying", False)
    UNITS[key] = kw


# ---- 圣光王国
U("light_m1", name="王国卫兵", faction="light", tier=1, role="m1", hp=255, armor=0.25, speed=50, r=11,
  atk=dict(kind="melee", dmg=17, cd=1.0, range=14), art="footman",
  desc="持盾步兵，护甲坚实，阵线的基石。")
U("light_r1", name="长弓手", faction="light", tier=1, role="r1", hp=150, armor=0.05, speed=52, r=10,
  atk=dict(kind="proj", proj="arrow", dmg=21, cd=1.25, range=220, pspeed=560, air=True), art="longbow",
  desc="远程弓手，稳定输出。")
U("light_t2a", name="圣骑士", faction="light", tier=2, role="t2a", hp=720, armor=0.35, speed=50, r=15,
  atk=dict(kind="melee", dmg=34, cd=1.1, range=16, cleave_r=45, cleave_pct=0.5), art="paladin",
  aura=dict(kind="devotion", r=130, val=0.15),
  desc="圣锤横扫身旁敌人；虔诚光环使周围友军受伤降低15%。")
U("light_t2b", name="牧师", faction="light", tier=2, role="t2b", hp=280, armor=0.05, speed=50, r=11,
  atk=dict(kind="proj", proj="holy", dmg=14, cd=1.6, range=200, dtype="magic", pspeed=420, air=True), art="cleric",
  skills=[dict(name="heal", cd=2.0, amount=40, range=220)],
  desc="持续治疗生命最低的友军。")
U("light_t3", name="狮鹫骑士", faction="light", tier=3, role="t3", hp=1050, armor=0.2, speed=88, r=18, flying=True,
  atk=dict(kind="melee", dmg=56, cd=1.2, range=22, air=True), art="gryphon", prefer="backline",
  skills=[dict(name="charge", cd=6.0, dmg=60, knock=120)],
  desc="飞行单位。俯冲突袭敌方后排，造成击退。")
U("light_t4", name="炽天使", faction="light", tier=4, role="t4", hp=2600, armor=0.25, speed=58, r=24, flying=True,
  atk=dict(kind="beam", proj="holybeam", dmg=60, cd=1.0, range=230, dtype="magic", splash=45, air=True), art="seraph",
  skills=[dict(name="holy_nova", cd=9.0, r=240, heal=220, dmg=140)],
  desc="传奇飞行英雄。圣光新星：治疗友军并灼烧周围敌人。")

# ---- 亡灵天灾
U("undead_m1", name="骷髅战士", faction="undead", tier=1, role="m1", hp=135, speed=56, r=9, squad=2,
  atk=dict(kind="melee", dmg=12, cd=1.0, range=12), art="skeleton", reassemble=0.25, undead=True,
  desc="成对出现，阵亡后可能重组。")
U("undead_r1", name="骷髅弓手", faction="undead", tier=1, role="r1", hp=92, speed=52, r=9, squad=2,
  atk=dict(kind="proj", proj="bone", dmg=14, cd=1.35, range=200, pspeed=520, air=True), art="skelarcher",
  reassemble=0.25, undead=True,
  desc="成对出现的骨箭射手。")
U("undead_t2a", name="憎恶", faction="undead", tier=2, role="t2a", hp=980, armor=0.15, speed=42, r=18,
  atk=dict(kind="melee", dmg=30, cd=1.3, range=16, cleave_r=50, cleave_pct=0.5), art="abomination",
  aura=dict(kind="plague", r=80, val=9), on_death=dict(kind="poison", r=90, dps=20, t=4.0), undead=True,
  desc="瘟疫光环持续伤害周围敌人，死亡时爆出毒云。")
U("undead_t2b", name="死灵法师", faction="undead", tier=2, role="t2b", hp=250, speed=50, r=11,
  atk=dict(kind="proj", proj="shadow", dmg=24, cd=1.6, range=200, dtype="magic", pspeed=420, air=True), art="necro",
  skills=[dict(name="raise", cd=4.5, range=260)], undead=True,
  desc="从附近的尸体中唤起骷髅战士。")
U("undead_t3", name="冰霜巨龙", faction="undead", tier=3, role="t3", hp=1150, armor=0.2, speed=62, r=22, flying=True,
  atk=dict(kind="cone", proj="frost", dmg=44, cd=1.9, range=170, dtype="magic", angle=32, air=True,
           slow=(0.4, 2.0)), art="wyrm", undead=True,
  desc="飞行单位。冰霜吐息范围伤害并减速。")
U("undead_t4", name="巫妖王", faction="undead", tier=4, role="t4", hp=2900, armor=0.3, speed=52, r=22,
  atk=dict(kind="melee", dmg=72, cd=1.2, range=18, cleave_r=60, cleave_pct=0.6), art="lichking",
  aura=dict(kind="chill", r=160, val=0.2), skills=[dict(name="army", cd=11.0, n=5)], undead=True,
  desc="传奇英雄。寒冰光环减速敌人，周期性召唤亡者大军。")

# ---- 兽人部落
U("orc_m1", name="兽人步兵", faction="orc", tier=1, role="m1", hp=300, armor=0.1, speed=48, r=12,
  atk=dict(kind="melee", dmg=24, cd=1.25, range=14), art="grunt", berserk=True,
  desc="皮糙肉厚的近战主力。")
U("orc_r1", name="巨魔投斧手", faction="orc", tier=1, role="r1", hp=170, armor=0.05, speed=50, r=10,
  atk=dict(kind="proj", proj="axe", dmg=26, cd=1.5, range=185, pspeed=430, air=True), art="axethrower", berserk=True,
  desc="投掷旋转飞斧。")
U("orc_t2a", name="狼骑兵", faction="orc", tier=2, role="t2a", hp=520, armor=0.1, speed=86, r=15,
  atk=dict(kind="melee", dmg=30, cd=0.95, range=16, first=2.0), art="wolfrider", berserk=True, prefer="backline",
  desc="高速突袭后排，首击造成双倍伤害。")
U("orc_t2b", name="萨满", faction="orc", tier=2, role="t2b", hp=300, armor=0.05, speed=50, r=11,
  atk=dict(kind="chain", proj="lightning", dmg=30, cd=2.0, range=190, dtype="magic", jumps=3, falloff=0.8,
           jump_r=120, air=True), art="shaman", berserk=True,
  skills=[dict(name="bloodlust", cd=6.0, range=200)],
  desc="闪电链弹射多个目标，并为友军施加嗜血术。")
U("orc_t3", name="牛头人酋长", faction="orc", tier=3, role="t3", hp=1550, armor=0.2, speed=44, r=20,
  atk=dict(kind="melee", dmg=62, cd=1.5, range=18, cleave_r=55, cleave_pct=0.5), art="tauren", berserk=True,
  skills=[dict(name="stomp", cd=7.0, r=110, dmg=70, stun=1.2)],
  desc="战争践踏：震晕周围的敌人。")
U("orc_t4", name="部落大酋长", faction="orc", tier=4, role="t4", hp=3300, armor=0.25, speed=56, r=23,
  atk=dict(kind="melee", dmg=92, cd=1.1, range=20, cleave_r=70, cleave_pct=0.6), art="warchief", berserk=True,
  skills=[dict(name="bladestorm", cd=12.0, dur=3.0, r=95, tick=0.4, dmg=45)],
  desc="传奇英雄。剑刃风暴：旋转绞杀周围一切。")

# ---- 机械联邦
U("mech_m1", name="盾卫机器人", faction="mech", tier=1, role="m1", hp=220, armor=0.3, speed=46, r=11,
  atk=dict(kind="melee", dmg=14, cd=0.9, range=14), art="droid", mech=True,
  desc="高护甲的机械前卫。")
U("mech_r1", name="突击步兵", faction="mech", tier=1, role="r1", hp=135, armor=0.05, speed=50, r=10,
  atk=dict(kind="hitscan", proj="bullet", dmg=8, cd=0.42, range=205, air=True), art="rifleman", mech=True,
  desc="高射速步枪手。")
U("mech_t2a", name="喷火机甲", faction="mech", tier=2, role="t2a", hp=640, armor=0.3, speed=44, r=16,
  atk=dict(kind="cone", proj="flame", dmg=11, cd=0.25, range=95, dtype="magic", angle=36, burn=(6, 2.0)),
  art="flamewalker", mech=True,
  desc="近距离火焰喷射，点燃成片敌人。")
U("mech_t2b", name="火箭兵", faction="mech", tier=2, role="t2b", hp=230, armor=0.05, speed=48, r=11,
  atk=dict(kind="proj", proj="rocket", dmg=42, cd=2.2, range=235, pspeed=380, splash=55, siege=1.5, air=True),
  art="rocketeer", mech=True,
  desc="火箭弹范围伤害，对建筑伤害+50%。")
U("mech_t3", name="重炮坦克", faction="mech", tier=3, role="t3", hp=1350, armor=0.35, speed=40, r=21,
  atk=dict(kind="artillery", proj="shell", dmg=85, cd=3.0, range=330, splash=80, siege=1.4, flight=1.0),
  art="tank", mech=True, prefer="struct",
  desc="超远程炮击，攻城利器。无法攻击空中单位。")
U("mech_t4", name="泰坦机甲", faction="mech", tier=4, role="t4", hp=3000, armor=0.35, speed=40, r=26,
  atk=dict(kind="proj", proj="cannon", dmg=46, cd=0.6, range=240, pspeed=620, splash=25, air=True),
  art="titan", mech=True,
  skills=[dict(name="laser", cd=10.0, length=480, dmg=220, dur=1.5)],
  desc="传奇英雄。湮灭激光横扫整条战线。")

# ---- 精灵森林
U("elf_m1", name="剑舞者", faction="elf", tier=1, role="m1", hp=200, armor=0.05, speed=62, r=10,
  atk=dict(kind="melee", dmg=11, cd=0.55, range=14, cleave_r=40, cleave_pct=0.45), art="bladedancer", evasion=0.18,
  desc="灵动的双刃战士，刃舞波及身旁敌人，闪避率18%。")
U("elf_r1", name="精灵游侠", faction="elf", tier=1, role="r1", hp=135, speed=56, r=10,
  atk=dict(kind="proj", proj="arrow", dmg=21, cd=1.2, range=245, pspeed=640, air=True), art="ranger",
  desc="射程最远的基础射手。")
U("elf_t2a", name="熊德", faction="elf", tier=2, role="t2a", hp=760, armor=0.2, speed=50, r=16,
  atk=dict(kind="melee", dmg=32, cd=1.15, range=16), art="bear", regen=12,
  desc="化身巨熊的德鲁伊，快速再生。")
U("elf_t2b", name="德鲁伊", faction="elf", tier=2, role="t2b", hp=280, armor=0.05, speed=50, r=11,
  atk=dict(kind="proj", proj="thorn", dmg=22, cd=1.4, range=200, dtype="magic", pspeed=480, air=True), art="druid",
  skills=[dict(name="entangle", cd=6.0, range=220, t=2.5, dps=18, r=55),
          dict(name="rejuv", cd=5.0, range=220, amount=90)],
  desc="根须缠绕一小片区域的敌人，回春术治疗友军。")
U("elf_t3", name="远古树人", faction="elf", tier=3, role="t3", hp=1900, armor=0.3, speed=34, r=22,
  atk=dict(kind="melee", dmg=52, cd=1.6, range=18), art="treant", regen=14, thorns=0.25,
  desc="缓慢而不可撼动，反弹25%近战伤害。")
U("elf_t4", name="月之女祭司", faction="elf", tier=4, role="t4", hp=2300, armor=0.2, speed=64, r=22,
  atk=dict(kind="proj", proj="moon", dmg=52, cd=0.75, range=270, pspeed=700, multishot=2, air=True),
  art="priestess",
  skills=[dict(name="starfall", cd=10.0, r=320, n=12, dmg=55, splash=50)],
  desc="传奇英雄。双重月箭，星辰坠落覆盖大片区域。")

# ---- 危机大招召唤的神话单位（tier 5，不参与阵营系数，数值在此直接设定）
U("light_archangel", name="大天使·圣裁者", faction="light", tier=5, role="giant", hp=8000, armor=0.3, speed=62, r=30,
  flying=True, fly_z=78, summon_only=True, unstoppable=True,
  atk=dict(kind="beam", proj="holybeam", dmg=110, cd=1.0, range=260, dtype="magic", splash=70, air=True),
  art="archangel", aura=dict(kind="devotion", r=220, val=0.15),
  skills=[dict(name="holy_nova", cd=8.0, r=320, heal=400, dmg=260),
          dict(name="judgment", cd=9.0, r=380, n=10, dmg=180, splash=60)],
  desc="危机大招「天使军团」召唤。圣光新星治疗友军，审判之光轰击敌群，虔诚光环庇护身旁友军。")
U("undead_bonedragon", name="骸骨巨龙", faction="undead", tier=5, role="giant", hp=10000, armor=0.25, speed=68, r=32,
  flying=True, fly_z=74, summon_only=True, unstoppable=True, undead=True,
  atk=dict(kind="cone", proj="frost", dmg=90, cd=1.5, range=230, dtype="magic", angle=50, air=True, slow=(0.5, 2.5)),
  art="bonedragon",
  skills=[dict(name="army", cd=10.0, n=6), dict(name="freeze_nova", cd=12.0, r=220, dmg=220, stun=1.6)],
  desc="危机大招「亡者大军」召唤。冰霜吐息覆盖大片敌人，龙吼唤醒亡者，冰封新星冻结周围敌军。")
U("orc_ancestor", name="先祖蛮王", faction="orc", tier=5, role="giant", hp=12000, armor=0.3, speed=64, r=36,
  summon_only=True, unstoppable=True,
  atk=dict(kind="melee", dmg=160, cd=1.2, range=26, cleave_r=100, cleave_pct=0.7), art="ancestor",
  skills=[dict(name="bladestorm", cd=10.0, dur=4.0, r=150, tick=0.4, dmg=90),
          dict(name="stomp", cd=8.0, r=200, dmg=200, stun=1.6),
          dict(name="warcry", cd=9.0, r=400, val=0.4, t=6.0)],
  desc="危机大招「先祖蛮王」召唤的英灵，持续50秒。巨斧顺劈、剑刃风暴、震地践踏，战吼激励全军。")
U("mech_frigate", name="星际护卫舰·雷霆号", faction="mech", tier=5, role="giant", hp=15000, armor=0.4, speed=34, r=40,
  hover=16, summon_only=True, unstoppable=True, mech=True,
  atk=dict(kind="proj", proj="cannon", dmg=90, cd=0.8, range=340, pspeed=700, splash=50, air=True, multishot=3),
  art="frigate",
  skills=[dict(name="salvo", cd=7.0, r=520, n=12, dmg=160, splash=70),
          dict(name="laser", cd=11.0, length=600, dmg=320, dur=2.0),
          dict(name="deploy", cd=14.0, n=3)],
  desc="危机大招「星际护卫舰」召唤。三联舰炮齐射，导弹覆盖打击，舰载激光横扫战线，并持续投放机器人。")
U("elf_sacredtree", name="远古圣木", faction="elf", tier=5, role="giant", hp=14000, armor=0.2, speed=24, r=42,
  summon_only=True, unstoppable=True, regen=30, thorns=0.3,
  atk=dict(kind="melee", dmg=170, cd=1.6, range=30, cleave_r=110, cleave_pct=0.6), art="sacredtree",
  skills=[dict(name="rootwave", cd=9.0, length=520, dmg=220, stun=0.6, w=70),
          dict(name="grove", cd=6.0, r=380, pct=0.12)],
  desc="危机大招「圣木苏醒」召唤。根须穿刺沿直线定身敌人，林地之息治疗周围友军，反弹30%近战伤害。")

# ---- 虚空天灾（危机模式敌人）
U("void_larva", name="虚空幼虫", faction="void", tier=1, role="larva", hp=70, speed=74, r=8, squad=3,
  atk=dict(kind="melee", dmg=8, cd=0.8, range=11), art="larva", cost=1.4,
  desc="成群涌来的虚空生物。")
U("void_spitter", name="酸液刺蛇", faction="void", tier=1, role="spitter", hp=140, speed=48, r=11,
  atk=dict(kind="proj", proj="acid", dmg=18, cd=1.4, range=190, dtype="magic", pspeed=420, air=True,
           slow=(0.15, 1.5)), art="spitter", cost=1.2,
  desc="喷吐腐蚀酸液。")
U("void_carapace", name="甲壳巨兽", faction="void", tier=2, role="carapace", hp=820, armor=0.4, speed=38, r=18,
  atk=dict(kind="melee", dmg=34, cd=1.4, range=16), art="carapace", cost=4.5,
  desc="厚重甲壳的冲锋兽。")
U("void_flyer", name="虚空飞蝠", faction="void", tier=2, role="flyer", hp=220, speed=92, r=12, flying=True,
  atk=dict(kind="melee", dmg=16, cd=0.9, range=14, air=True), art="flyer", cost=1.6, prefer="backline",
  desc="俯冲袭击后排的飞行生物。")
U("void_brood", name="孵化母巢", faction="void", tier=3, role="brood", hp=1300, armor=0.2, speed=30, r=24,
  atk=dict(kind="melee", dmg=20, cd=1.5, range=16), art="brood", cost=7.0,
  skills=[dict(name="spawn_larva", cd=6.0, n=3)],
  desc="不断孵化虚空幼虫。")
U("void_behemoth", name="虚空巨像", faction="void", tier=4, role="behemoth", hp=6000, armor=0.35, speed=32, r=34,
  atk=dict(kind="melee", dmg=120, cd=1.6, range=22, cleave_r=80, cleave_pct=0.6, siege=2.0), art="behemoth",
  cost=30, skills=[dict(name="stomp", cd=8.0, r=140, dmg=90, stun=1.0)],
  desc="首领。毁灭性的震地重击。")
U("void_lord", name="虚空之主", faction="void", tier=4, role="lord", hp=12000, armor=0.3, speed=36, r=36,
  flying=True,
  atk=dict(kind="beam", proj="voidbeam", dmg=90, cd=1.0, range=260, dtype="magic", splash=60, air=True, siege=1.5),
  art="voidlord", cost=60,
  skills=[dict(name="spawn_larva", cd=7.0, n=4), dict(name="starfall", cd=11.0, r=320, n=10, dmg=70, splash=55)],
  desc="终极首领。虚空光束与陨星雨。")

# ---- 中立单位（仅用于平衡测试的对照护卫）
U("neutral_m1", name="中立步兵", faction="neutral", tier=1, role="m1", hp=250, armor=0.15, speed=50, r=11,
  atk=dict(kind="melee", dmg=18, cd=1.0, range=14), art="footman", desc="")
U("neutral_r1", name="中立射手", faction="neutral", tier=1, role="r1", hp=140, armor=0.05, speed=52, r=10,
  atk=dict(kind="proj", proj="arrow", dmg=19, cd=1.25, range=215, pspeed=560, air=True), art="longbow", desc="")

# 危机大招会召唤的神话单位（导入阵营的模板大招会把这些引用映射到自己的神话单位）
MYTHIC_UNIT_KEYS = ("light_archangel", "undead_bonedragon", "orc_ancestor", "mech_frigate", "elf_sacredtree")


def summon_ref(fac, ref):
    """把内置大招模板里的兵种引用映射到实际阵营：
    内置阵营原样返回；导入阵营按 role 后缀（m1/r1/t2a/t2b/t3/t4）或神话单位映射。"""
    f = FACTIONS.get(fac)
    if not f or f.get("builtin"):
        return ref
    roles = f.get("roles") or {}
    if ref in roles.values() or ref == f.get("mythic_key"):
        return ref
    suffix = ref.split("_", 1)[1] if "_" in ref else ref
    if suffix in roles:
        return roles[suffix]
    if ref in MYTHIC_UNIT_KEYS or suffix in ("mythic", "giant"):
        return f.get("mythic_key") or roles.get("t4") or ref
    return roles.get("m1") or ref

# 精英强化（危机模式变异）
ELITE_HP = 2.2
ELITE_DMG = 1.5

# ---------------------------------------------------------------- 危机模式
CRISIS_DIFFICULTY = {
    "normal": dict(name="普通", hp=1.0, budget=1.0),
    "hard": dict(name="困难", hp=1.3, budget=1.2),
    "nightmare": dict(name="噩梦", hp=1.7, budget=1.45),
}
CALAMITY_SLOTS = [
    dict(kind="boss", label="首领"),
    dict(kind="meteor", label="陨石"),
    dict(kind="frenzy", label="狂暴"),
    dict(kind="swift", label="疾行"),
    dict(kind="calm", label="平静"),
    dict(kind="calm", label="平静"),
    dict(kind="armor", label="坚甲"),
    dict(kind="swarm", label="增殖"),
    dict(kind="corrode", label="腐蚀"),
    dict(kind="elite", label="精英"),
]
CALAMITY_DESC = {
    "boss": "额外的精英甲壳巨兽", "meteor": "陨石轰击防线", "frenzy": "攻速+35%",
    "swift": "移速+30%", "calm": "无变异", "armor": "护甲+15%", "swarm": "数量+40%",
    "corrode": "防御塔受伤+30%", "elite": "四分之一单位精英化",
}

# ---------------------------------------------------------------- 危机大招（红线反击）
# 每个阵营三个终极效果，开场前选择；未选择时使用最符合阵营印象的默认效果（default=True）。
# 数值字段均可在数值控制台调整；range / *_r 为距离，*_t 为秒，dmg 为伤害，*_buff 为加成比例。
ULTS = {}


def ULT(key, **kw):
    kw["key"] = key
    kw.setdefault("default", False)
    kw.setdefault("power", 1.0)        # 强度倍率：缩放该大招的全部伤害、召唤单位属性、增益与护盾
    kw.setdefault("crisis_power", 1.0)  # 危机模式下额外的强度倍率（危机模式大招可反复发动，单独平衡）
    ULTS[key] = kw


ULT("light_oracle", faction="light", name="圣光神谕", cat="清场", default=True,
    short="神谕之眼注视整个战场，三轮审判之光落在每一个敌人头顶，最后以神谕之剑贯穿敌阵。",
    invuln=5.0, heal=1.0, range=3300, waves=3, wave_dmg=280, wave_gap=1.0, stun=1.5, sword_dmg=900, sword_r=200)
ULT("light_legion", faction="light", name="天使军团", cat="召唤",
    short="天穹开启，大天使·圣裁者率炽天使与圣骑士从天而降。",
    invuln=4.0, seraphs=1, paladins=2, land_dmg=400, land_r=260)
ULT("light_revive", faction="light", name="神圣复苏", cat="增益",
    short="核心圣盾庇护10秒并恢复生命，近期阵亡的将士从光中复活，全军获得护盾与狂热。",
    invuln=10.0, core_heal=0.15, window=40.0, revive_max=40, revive_hp=1.0, shield=0.4, shield_t=15.0,
    dmg_buff=0.4, as_buff=0.4, buff_t=20.0, nova_dmg=300, nova_r=500)

ULT("undead_army", faction="undead", name="亡者大军", cat="召唤", default=True,
    short="大地龟裂，骸骨巨龙与数十名亡者从地底爬出，将入侵者团团包围。",
    invuln=4.0, range=1300, warriors=40, archers=16, aboms=4, land_dmg=300, land_r=220)
ULT("undead_blight", faction="undead", name="死亡凋零", cat="清场",
    short="瘟疫之潮从核心席卷整个战场，被吞噬的敌人化为骷髅为天灾而战。",
    invuln=4.0, radius=2200, wave_t=3.2, dmg=350, pct=0.10, pct_cap=600, dot=60, dot_t=6.0, field_r=520,
    field_t=10.0, field_dps=80, raise_max=40)
ULT("undead_frost", faction="undead", name="冰封王座", cat="控制",
    short="极寒风暴冰封全场敌军4秒，冰晶碎裂时重创目标，两头冰霜巨龙助战。",
    range=3300, freeze=4.0, frozen_mult=1.5, shatter=300, shatter_pct=0.25, shatter_cap=1000, slow=0.5,
    slow_t=4.0, absorb=3000, wyrms=2, as_buff=0.3, buff_t=12.0)

ULT("orc_ancestor", faction="orc", name="先祖蛮王", cat="召唤", default=True,
    short="先祖蛮王的英灵降世50秒，巨斧横扫敌阵；英灵回归时赐予全军先祖之力（强化+7级）。",
    invuln=4.0, life=50.0, land_dmg=350, land_r=280, land_stun=1.5, dmg_buff=0.2, buff_t=15.0, bless_lv=7)
ULT("orc_bloodrage", faction="orc", name="血怒战鼓", cat="增益",
    short="全军陷入血怒：攻速、伤害、移速暴增，攻击吸血且无视控制；狼骑兵冲杀而出。",
    invuln=4.0, heal=0.5, as_buff=0.7, dmg_buff=0.4, ms_buff=0.3, lifesteal=0.3, buff_t=25.0, wolves=6, taurens=2)
ULT("orc_rift", faction="orc", name="裂地猛击", cat="清场",
    short="一击震裂大地，三道裂谷分别冲向最密集的敌群，掀飞沿途一切，熔岩随后喷涌而出。",
    invuln=4.0, length=2400, width=190, speed=1300, dmg=600, stun=2.0, lava_t=6.0, lava_dps=90, slam_r=560,
    slam_dmg=300, slam_stun=1.5)

ULT("mech_nuke", faction="mech", name="战术核弹", cat="清场", default=True,
    short="锁定敌军最密集处，核弹落地掀起毁灭冲击波，第二枚弹头随即轰向残余敌阵。",
    absorb=2500, search=1100, delay=3.0, warheads=2, gap=1.8, r_in=280, r_out=600, dmg_in=2000, dmg_out=700,
    stun=1.5, rad_r=380, rad_t=8.0, rad_dps=50)
ULT("mech_frigate", faction="mech", name="星际护卫舰", cat="召唤",
    short="护卫舰「雷霆号」从轨道降落，以三联舰炮、导弹与激光在地面作战。",
    absorb=2500, land_dmg=400, land_r=300)
ULT("mech_bastion", faction="mech", name="钢铁壁垒", cat="控制",
    short="电磁脉冲瘫痪敌军，核心展开超级护盾，重型炮台与机甲部队空降就位。",
    absorb=5000, emp_r=1400, emp_stun=3.5, emp_dmg=200, turrets=4, turret_hp=3000, turret_dmg=60, turret_t=45.0,
    tanks=2, flamers=4, shield=0.4, as_buff=0.3, dmg_buff=0.25, buff_t=18.0)

ULT("elf_tree", faction="elf", name="圣木苏醒", cat="召唤", default=True,
    short="根须缠住所有入侵者，远古圣木拔地而起，迈步碾向敌阵。",
    invuln=4.0, root_r=950, root_t=1.5, root_dmg=150, land_dmg=250, land_r=250)
ULT("elf_starfall", faction="elf", name="星辰陨落", cat="清场",
    short="夜幕降临，月神之怒化作流星雨覆盖整个战场，最后以月神之矛贯穿最强之敌。",
    invuln=5.0, range=3300, stars=80, star_dmg=260, star_r=75, dur=3.6, spear_dmg=1600, spear_r=150)
ULT("elf_volley", faction="elf", name="万箭齐发", cat="增益",
    short="根须缠住敌军，漫天箭雨覆盖战场；全军攻速翻倍、闪避大增，游侠从林中驰援。",
    invuln=4.0, root_r=950, root_t=2.5, rain_r=3300, arrows=3, arrow_dmg=110, as_buff=1.0, dmg_buff=0.3,
    ev_buff=0.35, heal=0.3, buff_t=20.0, rangers=12, bears=3)

# 通用模板：不绑定内置阵营。导入阵营可以把它当作“主炮台弹幕”类清场大招的底子。
ULT("tower_barrage", faction="template", name="要塞齐射", cat="清场",
    short="主炮台在数秒内倾泻大量炮弹覆盖敌阵，最后三发重弹贯穿最密集处。",
    invuln=4.0, shells=28, gap=0.12, duration=3.0, dmg=180, splash=70, flight=0.55,
    final_n=3, final_dmg=800, final_r=150, final_stun=1.2)

# 每个大招都记录实现模板（内置指向自己；导入阵营复制模板后仍指向内置实现）
for _k, _u in ULTS.items():
    _u["template"] = _k


def ults_of(fac):
    """阵营的三个大招（默认大招排在第一位）。"""
    ks = [k for k, u in ULTS.items() if u["faction"] == fac]
    ks.sort(key=lambda k: 0 if ULTS[k]["default"] else 1)
    return ks


def default_ult(fac):
    ks = ults_of(fac)
    return ks[0] if ks else None


def resolve_ult(fac, choice, rng=None):
    """choice: None/"default" -> 默认大招；"random" -> 随机；或具体大招 key（不属于该阵营时回退默认）。"""
    ks = ults_of(fac)
    if not ks:
        return None
    if choice == "random":
        import random as _r
        return (rng or _r).choice(ks)
    if choice in ks:
        return choice
    return ks[0]


# ---------------------------------------------------------------- 阵营平衡系数
import copy as _copy  # noqa: E402

BASE_UNITS = _copy.deepcopy(UNITS)
_SKILL_DMG_KEYS = ("dmg", "heal", "amount", "dps")


def apply_tune(tune, unit_tune=None):
    """按阵营系数与兵种系数 (生命倍率, 伤害倍率) 重算兵种数值（原地修改，保持字典引用）。"""
    if unit_tune is None:
        unit_tune = UNIT_TUNE
    for key, base in BASE_UNITS.items():
        if base.get("summon_only"):
            continue
        hm, dm = tune.get(base["faction"], (1.0, 1.0))
        uh, ud = unit_tune.get(key, (1.0, 1.0))
        hm *= uh
        dm *= ud
        u = UNITS[key]
        u["hp"] = round(base["hp"] * hm, 1)
        u["atk"]["dmg"] = round(base["atk"]["dmg"] * dm, 2)
        if base.get("skills"):
            for sk, bsk in zip(u["skills"], base["skills"]):
                for k in _SKILL_DMG_KEYS:
                    if k in bsk:
                        sk[k] = round(bsk[k] * dm, 2)
        if base.get("aura") and base["aura"]["kind"] == "plague":
            u["aura"]["val"] = round(base["aura"]["val"] * dm, 2)


try:
    from .tune import FACTION_TUNE, UNIT_TUNE
except ImportError:  # pragma: no cover
    FACTION_TUNE = {}
    UNIT_TUNE = {}
try:
    from .tune import ULT_TUNE
except ImportError:  # pragma: no cover
    ULT_TUNE = {}
try:
    from .tune import CRISIS_ULT_TUNE
except ImportError:  # pragma: no cover
    CRISIS_ULT_TUNE = {}
apply_tune(FACTION_TUNE, UNIT_TUNE)
for _k, _v in ULT_TUNE.items():
    if _k in ULTS:
        ULTS[_k]["power"] = round(float(_v), 3)
for _k, _v in CRISIS_ULT_TUNE.items():
    if _k in ULTS:
        ULTS[_k]["crisis_power"] = round(float(_v), 3)


# ---------------------------------------------------------------- 数值控制台覆盖
DEFAULT_UNITS = _copy.deepcopy(UNITS)
DEFAULT_TOWER_ATK = _copy.deepcopy(TOWER_ATK)
DEFAULT_STRUCT = _copy.deepcopy(STRUCT_BASE)
DEFAULT_PASSIVES = dict(PASSIVES)
DEFAULT_ULTS = _copy.deepcopy(ULTS)
DEFAULT_RULES = dict(RULES)


def get_path(d, path):
    cur = d
    for p in path.split("."):
        if isinstance(cur, (list, tuple)):
            cur = cur[int(p)]
        else:
            cur = cur[p]
    return cur


def set_path(d, path, value):
    parts = path.split(".")
    cur = d
    for i, p in enumerate(parts[:-1]):
        nxt = cur[int(p)] if isinstance(cur, list) else cur[p]
        if isinstance(nxt, tuple):
            nxt = list(nxt)
            if isinstance(cur, list):
                cur[int(p)] = nxt
            else:
                cur[p] = nxt
        cur = nxt
    last = parts[-1]
    if isinstance(cur, list):
        cur[int(last)] = value
    else:
        cur[last] = value


def apply_overrides(ov):
    """恢复默认值后应用控制台覆盖。ov = {units:{key:{path:v}}, towers:{style:{path:v}},
    struct:{kind:{field:v}}, passives:{name:v}}"""
    for k in list(UNITS):
        UNITS[k] = _copy.deepcopy(DEFAULT_UNITS[k])
    for k in list(TOWER_ATK):
        TOWER_ATK[k] = _copy.deepcopy(DEFAULT_TOWER_ATK[k])
    for k in list(STRUCT_BASE):
        STRUCT_BASE[k] = _copy.deepcopy(DEFAULT_STRUCT[k])
    PASSIVES.clear()
    PASSIVES.update(DEFAULT_PASSIVES)
    for k in list(ULTS):
        ULTS[k] = _copy.deepcopy(DEFAULT_ULTS[k])
    RULES.clear()
    RULES.update(DEFAULT_RULES)
    if not ov:
        return
    for key, fields in ov.get("units", {}).items():
        if key in UNITS:
            for path, v in fields.items():
                if path.startswith("draw."):
                    continue
                try:
                    set_path(UNITS[key], path, v)
                except (KeyError, IndexError, ValueError, TypeError):
                    pass
    for style, fields in ov.get("towers", {}).items():
        if style in TOWER_ATK:
            for path, v in fields.items():
                try:
                    set_path(TOWER_ATK[style], path, v)
                except (KeyError, IndexError, ValueError, TypeError):
                    pass
    for kind, fields in ov.get("struct", {}).items():
        if kind in STRUCT_BASE:
            for f, v in fields.items():
                if f in STRUCT_BASE[kind]:
                    STRUCT_BASE[kind][f] = v
    for name, v in ov.get("passives", {}).items():
        if name in PASSIVES:
            PASSIVES[name] = v
    for key, fields in ov.get("ults", {}).items():
        if key in ULTS:
            for f, v in fields.items():
                if f in ULTS[key] and isinstance(ULTS[key][f], (int, float)) and not isinstance(ULTS[key][f], bool):
                    ULTS[key][f] = v
    for name, v in ov.get("rules", {}).items():
        if name not in DEFAULT_RULES:
            continue
        d = DEFAULT_RULES[name]
        if isinstance(d, bool):
            RULES[name] = bool(v)
        elif isinstance(v, (int, float)) and not isinstance(v, bool):
            RULES[name] = int(round(v)) if isinstance(d, int) else float(v)


def unit_power(key):
    """粗略战力估算（用于危机模式预算等）。"""
    u = UNITS[key]
    a = u["atk"]
    dps = a["dmg"] / a["cd"]
    ehp = u["hp"] / (1 - u.get("armor", 0))
    return (dps * ehp) ** 0.5 * u.get("squad", 1)


# ---------------------------------------------------------------- 导入阵营
# 放在最后：此时 UNITS / DEFAULT_* 已经就绪，导入的兵种/大招/防御塔会同时写入默认值表，
# 因而数值控制台的“恢复默认”与 settings 覆盖机制对导入阵营同样有效。
from . import factions as _factions  # noqa: E402

_factions.bootstrap()
