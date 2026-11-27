"""渲染导入阵营的兵种/神话单位/防御塔，用于检查 JSON draw 图元效果。

用法：
    python tools/faction_draw_sheet.py                 # factions/ 下全部 JSON
    python tools/faction_draw_sheet.py path/to/a.json ...  # 指定文件

输出：
    tools/shots/faction_draw_<id>.png    6 个常规兵种 + 神话单位
    tools/shots/faction_towers_<id>.png  护卫塔 + 核心
使用临时 APPDATA，不会读写真实存档；无界面运行。
"""
import os
import sys
import tempfile

os.environ["SDL_VIDEODRIVER"] = "dummy"
os.environ["SDL_AUDIODRIVER"] = "dummy"
ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
sys.path.insert(0, os.path.join(ROOT, "src"))
os.environ["APPDATA"] = os.environ.get("TW_DRAW_APPDATA") or tempfile.mkdtemp(prefix="tw_draw_")
os.environ["LOCALAPPDATA"] = os.environ["APPDATA"]

import pygame  # noqa: E402
from main import App  # noqa: E402
from sim import defs, factions  # noqa: E402

ROLES = ["m1", "r1", "t2a", "t2b", "t3", "t4"]


def main():
    if len(sys.argv) > 1:
        files = [os.path.abspath(p) for p in sys.argv[1:]]
    else:
        d = os.path.join(ROOT, "factions")
        files = [os.path.join(d, n) for n in sorted(os.listdir(d)) if n.lower().endswith(".json")]
    for p in files:
        try:
            factions.import_file(p)
        except factions.FactionError as e:
            print("跳过", os.path.basename(p), "：", e.short(2))

    app = App(headless=True, scale=1.0)
    app.audio = None
    from gfx.sprites import bank  # noqa: E402
    from gfx.common import blit_text  # noqa: E402

    out_dir = os.environ.get("TW_DRAW_OUT") or os.path.join(ROOT, "tools", "shots")
    os.makedirs(out_dir, exist_ok=True)
    made = 0
    for fac in list(defs.FACTION_ORDER):
        info = defs.FACTIONS.get(fac) or {}
        if not info.get("custom"):
            continue
        keys = [info["roles"][r] for r in ROLES]
        if info.get("mythic_key"):
            keys.append(info["mythic_key"])
        cols, cell_w, cell_h = 4, 300, 330
        rows = (len(keys) + cols - 1) // cols
        surf = pygame.Surface((cols * cell_w, rows * cell_h + 46), pygame.SRCALPHA)
        surf.fill((22, 24, 32, 255))
        blit_text(surf, info["name"], 26, info["color"], (12, 8), bold=True)
        for i, key in enumerate(keys):
            col, row = i % cols, i // cols
            cx = col * cell_w + cell_w // 2
            cy = 46 + row * cell_h + 138
            por = bank().portrait(key, (fac, False), 230)
            surf.blit(por, (cx - por.get_width() // 2, cy - por.get_height() // 2))
            u = defs.UNITS[key]
            blit_text(surf, f"{u['name']}（{u['role']}）", 18, (225, 230, 245),
                      (cx, 46 + row * cell_h + 300), "center", bold=True)
        path = os.path.join(out_dir, f"faction_draw_{fac}.png")
        pygame.image.save(surf, path)
        print("saved", path)
        # 防御塔 guard / core 单独一张
        tkey = info["tower"]
        ts = pygame.Surface((900, 640), pygame.SRCALPHA)
        ts.fill((22, 24, 32, 255))
        blit_text(ts, info["name"] + " · 防御塔", 24, info["color"], (12, 8), bold=True)
        for i, kind in enumerate(("guard", "core")):
            img, ax, ay, _top = bank().struct(tkey, kind, (fac, False), 0, 1.2)
            cx = 230 + i * 390
            ts.blit(img, (cx - ax, 560 - ay))
            blit_text(ts, "护卫塔" if kind == "guard" else "核心", 18, (225, 230, 245),
                      (cx, 600), "center", bold=True)
        tpath = os.path.join(out_dir, f"faction_towers_{fac}.png")
        pygame.image.save(ts, tpath)
        print("saved", tpath)
        made += 1
    if not made:
        print("没有可渲染的导入阵营（JSON 校验失败或目录为空）")


if __name__ == "__main__":
    main()
