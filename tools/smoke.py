"""遍历所有场景做冒烟测试并截图。"""
import os
import sys
import time

os.environ["SDL_VIDEODRIVER"] = "dummy"
os.environ["SDL_AUDIODRIVER"] = "dummy"
ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src")
sys.path.insert(0, ROOT)

import pygame  # noqa: E402
from main import App  # noqa: E402

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "shots")
os.makedirs(OUT, exist_ok=True)


def run(app, frames, name=None, events=()):
    for i in range(frames):
        for e in events if i == 0 else ():
            app.scene.handle(e)
        app.scene.update(1 / 60)
        app.scene.draw(app.screen)
    if name:
        pygame.image.save(app.screen, os.path.join(OUT, name + ".png"))
        print("shot", name, type(app.scene).__name__)


if __name__ == "__main__":
    import multiprocessing
    multiprocessing.freeze_support()
    which = sys.argv[1:] or ["loading", "menu", "select", "crisis_select", "settings", "console", "video", "crisis"]
    app = App(headless=True, scale=float(os.environ.get("TW_SCALE", "1")))
    from scenes.loading import LoadingScene
    app.switch(LoadingScene(app))
    run(app, 2, "loading" if "loading" in which else None)
    t0 = time.time()
    while type(app.scene).__name__ == "LoadingScene" and time.time() - t0 < 60:
        run(app, 1)
    print("loaded audio:", app.audio is not None)
    if "menu" in which:
        run(app, 240, "menu")
    if "select" in which:
        from scenes.select import SelectScene
        app.switch(SelectScene(app, "versus"))
        run(app, 30, "select", [pygame.event.Event(pygame.MOUSEMOTION, pos=(200, 420), rel=(0, 0), buttons=(0, 0, 0))])
    if "crisis_select" in which:
        from scenes.select import SelectScene
        app.switch(SelectScene(app, "crisis"))
        run(app, 30, "crisis_select")
    if "settings" in which:
        from scenes.settings_scene import SettingsScene
        app.switch(SettingsScene(app))
        run(app, 30, "settings")
    if "console" in which:
        from scenes.console import ConsoleScene
        app.switch(ConsoleScene(app))
        sc = app.scene
        sc._select_cat("orc")
        sc._select_entry(("unit", "orc_t4"))
        run(app, 10)
        sc._quick_test()
        t0 = time.time()
        while sc.futures and time.time() - t0 < 120:
            run(app, 5)
        run(app, 10, "console")
        sc._stop_pool()
    if "console_rules" in which:
        from scenes.console import ConsoleScene
        from sim import defs
        saved = dict(app.settings.overrides)
        app.switch(ConsoleScene(app))
        sc = app.scene
        sc._select_cat("rules")
        run(app, 5, "console_rules_off")
        sc._set("upg_cap_on", True)
        sc._set("upg_cap", 20)
        print("rules after toggle:", defs.RULES, "cap ->", defs.upgrade_cap(), "overrides:", app.settings.overrides.get("rules"))
        run(app, 5, "console_rules_on")
        sc._reset_entry()
        print("after reset:", defs.upgrade_cap(), "overrides has rules:", "rules" in app.settings.overrides)
        app.settings.overrides = saved
        app.settings.save_overrides()
        defs.apply_overrides(saved)
    if "console_ult" in which:
        from scenes.console import ConsoleScene
        app.switch(ConsoleScene(app))
        sc = app.scene
        sc._select_cat("ults")
        sc._select_entry(("ult", "mech_nuke"))
        run(app, 10, "console_ult")
    if "video" in which:
        from scenes.video_scene import VideoScene
        app.switch(VideoScene(app))
        sc = app.scene
        sc.v["stats_only"] = True
        sc.v["count"] = 12
        sc._start()
        t0 = time.time()
        while not sc.runner.done and time.time() - t0 < 300:
            run(app, 10)
        run(app, 10, "video")
        print("video results", {k: (v.get("winner"), round(v.get("t", 0))) for k, v in sc.runner.results.items()})
    if "results" in which:
        from scenes.battle import BattleScene
        app.switch(BattleScene(app, dict(mode="versus", f0="light", f1="orc", seed=21)))
        sc = app.scene
        m = sc.match
        while m.phase != "over":
            m.update(1 / 30)
            sc.renderer.handle_events(m.world.events, sc.cam)
            m.world.events.clear()
            sc.renderer.announce.clear()
        for b in sc.hud.boards:
            b.board.lands.clear()
            b.board.drops.clear()
        run(app, 60 * 5, "results")
    if "videoui" in which:
        from scenes.video_scene import VideoScene
        app.switch(VideoScene(app))
        sc = app.scene
        sc.v["stats_only"] = True
        sc.v["count"] = 10
        sc.v["f0"] = "mech"
        sc.v["f1"] = "random"
        sc.v["u0"] = "mech_frigate"
        sc.v["u1"] = "random"
        sc._sync_ults()
        sc._start()
        t0 = time.time()
        while not sc.runner.done and time.time() - t0 < 300:
            run(app, 10)
            time.sleep(0.05)
        run(app, 10, "videoui")
    if "crisis" in which:
        from scenes.battle import BattleScene
        app.switch(BattleScene(app, dict(mode="crisis", faction="elf", difficulty="normal", seed=5)))
        sc = app.scene
        m = sc.match
        while m.t < 250 and m.phase != "over":
            m.update(1 / 30)
            sc.renderer.handle_events(m.world.events, sc.cam)
            m.world.events.clear()
            sc.renderer.announce.clear()
        for b in sc.hud.boards:
            b.board.lands.clear()
            b.board.drops.clear()
        run(app, 240, "crisis")

