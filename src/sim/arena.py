"""兵种竞技场评测（数值控制台的“快速评测”使用，可在子进程中运行）。"""
from . import defs

# 角色 -> (受测出兵次数, 中立近战, 中立远程)
SETUPS = {
    "m1": (6, 0, 3), "r1": (6, 4, 0), "t2a": (2, 2, 3), "t2b": (2, 4, 2), "t3": (1, 4, 3), "t4": (1, 6, 4),
}


def fight(args):
    """args = (key_a, key_b, seed, overrides) -> A方剩余生命比例 - B方剩余生命比例"""
    ka, kb, seed, ov = args
    defs.apply_overrides(ov)
    from .world import World
    ua = defs.UNITS[ka]
    ub = defs.UNITS[kb]
    role = ua["role"] if ua["role"] in SETUPS else "t3"
    n, nm, nr = SETUPS[role]
    fa = ua["faction"] if ua["faction"] in defs.FACTIONS else "light"
    fb = ub["faction"] if ub["faction"] in defs.FACTIONS else "light"
    w = World(seed, "arena", (fa, fb), headless=True)
    init = [0.0, 0.0]
    for team, key in ((0, ka), (1, kb)):
        x = 1250 if team == 0 else 1950
        sq = defs.UNITS[key]["squad"]
        per = 2 if role in ("m1", "r1") else 1
        for i in range(n * per * sq):
            u = w.spawn(key, team, x + w.rng.uniform(-50, 50), 550 + w.rng.uniform(-180, 180))
            init[team] += u.max_hp
        back = -1 if team == 0 else 1
        for i in range(nm):
            u = w.spawn("neutral_m1", team, x + w.rng.uniform(-40, 40), 550 + w.rng.uniform(-180, 180))
            init[team] += u.max_hp
        for i in range(nr):
            u = w.spawn("neutral_r1", team, x + back * 120 + w.rng.uniform(-30, 30), 550 + w.rng.uniform(-180, 180))
            init[team] += u.max_hp
    t = 0.0
    while t < 150:
        w.step(1 / 30)
        t += 1 / 30
        if w.counts[0] == 0 or w.counts[1] == 0:
            break
    rem = [0.0, 0.0]
    for u in w.units:
        if u.alive and not u.summoned:
            rem[u.team] += u.hp
    return ka, kb, rem[0] / init[0] - rem[1] / init[1]
