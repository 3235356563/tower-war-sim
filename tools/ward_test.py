"""卫盾（ward）机制测试：成长、二分之一处部署、永久重铸、法术切换、三个危机大招、防御塔、导出。

用法：python tools/ward_test.py
使用临时 APPDATA，不会影响真实存档；截图输出到 tools/shots/。
"""
import os
import sys
import tempfile

os.environ["SDL_VIDEODRIVER"] = "dummy"
os.environ["SDL_AUDIODRIVER"] = "dummy"
ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, os.path.join(ROOT, "src"))
TMP = tempfile.mkdtemp(prefix="tw_ward_test_")
os.environ["TW_TEST_APPDATA"] = TMP
os.environ["APPDATA"] = TMP
os.environ["LOCALAPPDATA"] = TMP
OUT = os.path.join(ROOT, "tools", "shots")
os.makedirs(OUT, exist_ok=True)

import pygame  # noqa: E402
from main import App  # noqa: E402
from sim import defs, factions  # noqa: E402
from sim.match import VersusMatch  # noqa: E402


def ult_by_template(fac, tpl):
    for key in defs.ults_of(fac):
        if defs.ULTS[key].get("template") == tpl:
            return key
    raise AssertionError(f"缺少 {tpl} 大招")


def test_spec():
    factions.import_file(os.path.join(ROOT, "factions", "卫盾.json"))
    info = defs.FACTIONS["ward"]
    assert info["roles"] and len(info["roles"]) == 6
    assert info.get("mythic_key") == "ward_mythic"
    assert defs.UNITS["ward_t4"]["deploy"] == {"mode": "mid", "ratio": 0.5}
    assert info["spell_effect"]["template"] == "convert"
    assert info["spell_effect"]["budget"] == 6
    assert info["spell_effect"]["n"] == 0
    assert info["spell_effect"]["max_tier"] == 2
    assert [defs.UNITS[k]["weight"] for k in ("ward_m1", "ward_r1", "ward_t2a", "ward_t2b", "ward_t3", "ward_t4")] == [1, 1, 3, 3, 8, 16]
    assert defs.UNITS["ward_mythic"]["weight"] == 24
    assert info["spell_switch"]["on"] == "ult"
    assert "template" not in info["spell_switch"]
    assert "cat" not in info["spell_switch"]
    assert info["spell_switch"]["to"]["template"] == "turret"
    assert set(defs.ULTS[k]["cat"] for k in defs.ults_of("ward")) == {"清场", "召唤", "增益"}
    print("spec ok", info["name"], info["roles"], defs.UNITS["ward_mythic"]["name"])


def test_progression_and_deploy():
    m = VersusMatch(("ward", "undead"), seed=31, headless=True)
    w = m.world
    a = m.spawn_role(0, "m1", 1)[0]
    assert abs(w.teams[0].faction_pct - 0.25) < 1e-6
    assert abs(a.max_hp - (defs.UNITS["ward_m1"]["hp"] + 0.075)) < 1e-6, a.max_hp
    b = m.spawn_role(0, "t2a", 1)[0]
    assert abs(w.teams[0].faction_pct - 0.75) < 1e-6
    assert abs(b.max_hp - (defs.UNITS["ward_t2a"]["hp"] + 0.225)) < 1e-6, b.max_hp
    assert abs(b.eshield_max - (defs.UNITS["ward_t2a"]["shield"] + 0.45)) < 1e-6, b.eshield_max
    c = m.spawn_role(0, "t3", 1)[0]
    assert abs(w.teams[0].faction_pct - 2.0) < 1e-6
    assert abs(c.max_hp - (defs.UNITS["ward_t3"]["hp"] + 1.2)) < 1e-6, c.max_hp

    # 把一个前排单位放远，t4 应生成在“核心—前线”的二分之一处
    a.x, a.y = 900, 550
    t4 = m.spawn_role(0, "t4", 1)[0]
    mid = (w.teams[0].core.x + 900) / 2
    assert abs(t4.x - mid) < 40, (t4.x, mid)
    assert abs(w.teams[0].faction_pct - 7.0) < 1e-6
    assert abs(t4.max_hp - (defs.UNITS["ward_t4"]["hp"] + w.teams[0].faction_pct * 1.2)) < 1e-6, t4.max_hp
    assert w.teams[0].faction_buffs == 0, w.teams[0].faction_buffs
    w.add_faction_cost(0, 12)
    assert abs(w.teams[0].faction_pct - 10.0) < 1e-6
    assert w.teams[0].faction_buffs == 1, w.teams[0].faction_buffs
    print("progress/deploy ok", round(t4.x), round(w.teams[0].faction_pct), t4.max_hp)


def test_convert_spell():
    m = VersusMatch(("ward", "light"), seed=7, headless=True)
    w = m.world
    ally = w.spawn("ward_m1", 0, 1050, 550)
    # 前排一坨敌人：两个精英 + 一个普通；重装/传奇/神话都不应被重铸
    enemies = [
        w.spawn("light_t4", 1, 1400, 550),
        w.spawn("light_t3", 1, 1380, 560),
        w.spawn("light_t2a", 1, 1420, 530),
        w.spawn("light_t2a", 1, 1440, 570),
        w.spawn("light_m1", 1, 1460, 550),
        w.spawn("undead_bonedragon", 1, 1430, 590),
    ]
    ally.target = enemies[2]
    w._index()
    before = w.counts[1]
    w.cast_spell(0)
    # budget 6：两个精英各 3，正好 6；普通 1 放不进
    assert w.counts[0] == 1 + 2, w.counts
    assert w.counts[1] == before - 2, w.counts
    assert w.teams[0].stats["converted"] == 2, w.teams[0].stats
    assert w.teams[1].stats["lost"] == 2, w.teams[1].stats
    assert not enemies[2].alive and not enemies[3].alive
    assert enemies[0].alive and enemies[1].alive and enemies[4].alive and enemies[5].alive,         "重装/传奇/神话/未进预算的单位不应被重铸"
    assert ally.target is None, "旧目标引用没有被清理"
    ward_units = [u for u in w.units if u.alive and u.team == 0 and u is not ally]
    assert len(ward_units) == 2
    for u in ward_units:
        assert u.key.startswith("ward_"), u.key
        assert abs(u.hp / u.max_hp - 0.6) < 1e-6, (u.key, u.hp, u.max_hp)
    # 重铸是永久的，并且没有每局次数上限：补两个普通，再施放一次
    for i in range(2):
        w.spawn("light_m1", 1, 1380 + i * 16, 560 + i * 6)
    w._index()
    w.cast_spell(0)
    assert w.teams[0].stats["converted"] == 5, w.teams[0].stats
    for _ in range(30):
        m.update(1 / 30)
    assert any(u.alive and u.team == 0 and u.key.startswith("ward_") for u in w.units)
    print("convert ok", [u.key for u in ward_units], "lost", w.teams[1].stats["lost"])


def _convert_count(key, n, seed):
    m = VersusMatch(("ward", "light"), seed=seed, headless=True)
    w = m.world
    for i in range(n):
        w.spawn(key, 1, 1400 + (i % 4) * 18, 540 + (i // 4) * 18)
    w.cast_spell(0)
    return w.teams[0].stats["converted"]


def test_convert_weights():
    assert _convert_count("light_m1", 15, 101) == 6, "普通单位应能重铸 6 个"
    assert _convert_count("light_t2a", 5, 102) == 2, "精英单位应能重铸 2 个"
    assert _convert_count("light_t3", 3, 103) == 0, "重装单位不应参与重铸"
    assert _convert_count("light_t4", 1, 104) == 0, "传奇单位权重超出预算，不应被重铸"
    assert _convert_count("undead_bonedragon", 1, 105) == 0, "神话单位不应被重铸"
    # 最前方是放不进预算的传奇时，不能停下；应跳过它，继续重铸后面的普通单位
    m = VersusMatch(("ward", "light"), seed=106, headless=True)
    w = m.world
    front_t4 = w.spawn("light_t4", 1, 900, 550)
    back_m1 = w.spawn("light_m1", 1, 940, 550)
    w.cast_spell(0)
    assert front_t4.alive and not back_m1.alive, "超预算单位应跳过，继续选下一个"
    print("weights ok", [6, 2, 0, 0], "front-skip ok")


def test_tower():
    m = VersusMatch(("ward", "undead"), seed=3, headless=True)
    w = m.world
    tw = w.tstructs[0][0]
    w.spawn("undead_m1", 1, tw.x + 120, tw.y)
    for _ in range(120):
        m.update(1 / 30)
    assert tw.dmg_done > 0, "防御塔没有开火"
    print("tower ok", round(tw.dmg_done))


def test_ults():
    keys = defs.ults_of("ward")
    barrage = ult_by_template("ward", "tower_barrage")
    summon = ult_by_template("ward", "undead_army")
    buff = ult_by_template("ward", "elf_volley")

    # 清场：炮台齐射
    m = VersusMatch(("ward", "undead"), seed=11, headless=True)
    w = m.world
    for i in range(24):
        w.spawn("undead_m1", 1, 1100 + (i % 6) * 30, 450 + (i // 6) * 50)
    w._index()
    hp0 = sum(u.hp for u in w.units if u.team == 1)
    w.teams[0].ult = barrage
    w.cast_ultimate(0)
    assert w.teams[0].spell_name == "要塞炮击", "任意大招都应触发法术切换"
    assert w.teams[0].spell_effect.get("template") == "turret"
    for _ in range(150):
        m.update(1 / 30)
    hp1 = sum(u.hp for u in w.units if u.team == 1)
    assert hp1 < hp0 * 0.5, (hp0, hp1)
    print("ult barrage ok", round(hp0), "->", round(hp1))

    # 清场大招对传奇单位（炽天使）也应有实质伤害，而不是只蹭掉血皮
    m = VersusMatch(("ward", "light"), seed=14, headless=True)
    w = m.world
    seraph = w.spawn("light_t4", 1, 1320, 540)
    w.teams[0].ult = barrage
    w.cast_ultimate(0)
    for _ in range(180):
        m.update(1 / 30)
    frac = seraph.hp / max(1.0, seraph.max_hp)
    assert (not seraph.alive) or frac < 0.5, (seraph.alive, frac)
    print("ult vs seraph ok", "dead" if not seraph.alive else f"{frac:.0%}")

    # 增益：高闪避力场
    m = VersusMatch(("ward", "undead"), seed=12, headless=True)
    w = m.world
    w.teams[0].ult = buff
    w.cast_ultimate(0)
    for _ in range(30):
        m.update(1 / 30)
    ts = w.teams[0]
    assert ts.ev_buff >= 0.7 and ts.ev_t > 0, (ts.ev_buff, ts.ev_t)
    # 任意大招触发后，法术位从重铸切换为炮台齐射
    assert ts.spell_name == "要塞炮击", ts.spell_name
    assert ts.spell_effect.get("template") == "turret", ts.spell_effect
    assert ts.stats["spell_switch"] == 1, ts.stats
    for i in range(6):
        w.spawn("light_m1", 1, 1150 + (i % 3) * 30, 540 + (i // 3) * 30)
    w._index()
    hp0 = sum(u.hp for u in w.units if u.team == 1)
    w.cast_spell(0)
    for _ in range(45):
        m.update(1 / 30)
    hp1 = sum(u.hp for u in w.units if u.team == 1)
    assert hp1 < hp0 * 0.9, (hp0, hp1)
    print("ult buff + spell switch ok", ts.ev_buff, round(ts.ev_t, 1), "turret", round(hp0), "->", round(hp1))

    # 召唤：大量单位 + 神话
    m = VersusMatch(("ward", "undead"), seed=13, headless=True)
    w = m.world
    w.teams[0].ult = summon
    w.cast_ultimate(0)
    for _ in range(150):
        m.update(1 / 30)
    ours = [u for u in w.units if u.alive and u.team == 0]
    assert len(ours) >= 30, len(ours)
    assert any(u.key == "ward_mythic" for u in ours), "召唤大招没有召唤神话单位"
    print("ult summon ok", len(ours), "mythic", sum(1 for u in ours if u.key == "ward_mythic"))


def test_crisis():
    app = App(headless=True, scale=1)
    app.audio = None
    from scenes.battle import BattleScene
    sc = BattleScene(app, dict(mode="crisis", faction="ward", difficulty="normal", seed=5,
                               ult=ult_by_template("ward", "undead_army")))
    app.switch(sc)
    sc.speed = 4.0
    m = sc.match
    for _ in range(300):
        sc.update(1 / 60)
    core = m.world.teams[0].core
    core.hp = core.max_hp * 0.3
    for _ in range(240):
        sc.update(1 / 60)
    assert m.world.teams[0].stats["ults"] > 0, "危机模式没有触发大招"
    assert m.world.counts[0] > 0, "危机模式没有守住"
    print("crisis ok", round(m.t), "wave", m.wave, "ults", m.world.teams[0].stats["ults"])


def test_export():
    path = factions.export_file("ward")
    factions.import_file(path)
    u = defs.UNITS["ward_t4"]
    assert u["deploy"] == {"mode": "mid", "ratio": 0.5}
    assert defs.FACTIONS["ward"]["spell_effect"]["template"] == "convert"
    assert defs.FACTIONS["ward"]["spell_switch"]["to"]["template"] == "turret"
    assert defs.UNITS["ward_t4"]["weight"] == 16
    assert defs.FACTIONS["ward"]["spell_effect"]["budget"] == 6
    assert defs.UNITS["ward_mythic"]["summon_only"]
    print("export ok", path)


def main():
    test_spec()
    test_progression_and_deploy()
    test_convert_spell()
    test_convert_weights()
    test_tower()
    test_ults()
    test_crisis()
    test_export()

    # 渲染一张对战截图，便于人工检查兵种/炮台/特效
    app = App(headless=True, scale=1)
    app.audio = None
    from scenes.battle import BattleScene
    sc = BattleScene(app, dict(mode="versus", f0="ward", f1="undead", seed=21))
    app.switch(sc)
    sc.speed = 1.0
    for _ in range(360):
        sc.update(1 / 60)
    # 强制一次重铸与齐射，截一张机制图
    m = sc.match
    for i in range(10):
        m.world.spawn("undead_m1", 1, 1200 + i * 20, 500 + (i % 3) * 40)
    m.world._index()
    m.world.cast_spell(0)
    m.world.teams[0].ult = ult_by_template("ward", "tower_barrage")
    m.world.cast_ultimate(0)
    for _ in range(90):
        sc.update(1 / 60)
    sc.draw(app.screen)
    pygame.image.save(app.screen, os.path.join(OUT, "ward_test.png"))
    print("ALL OK shot tools/shots/ward_test.png")


if __name__ == "__main__":
    main()
