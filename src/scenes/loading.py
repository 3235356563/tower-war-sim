"""启动加载：后台合成音频、预生成精灵。"""
import math
import threading

import pygame

from gfx import common as C
from gfx import dd
from gfx.common import SW, SH, blit_text, glow, mul
from gfx.sprites import bank
from sim import defs
from .base import Scene


class LoadingScene(Scene):
    def __init__(self, app):
        super().__init__(app)
        self.progress = 0.0
        self.msg = "准备中…"
        self.done = False
        self.t = 0.0
        self.err = None
        self.warm = list(defs.FACTION_ORDER)
        self.steps = None
        self.data = None

    def _step_audio(self, budget=0.025):
        """在主线程中分片合成音频（避免线程争抢 GIL 导致卡顿）。"""
        import time
        if self.steps is None:
            try:
                from audio import SoundData
                from settings import cache_dir
                self.data = SoundData()
                self.steps = self.data.build_steps(cache_dir())
            except Exception as e:
                self.err = str(e)
                self.done = True
                return
        t0 = time.perf_counter()
        try:
            while time.perf_counter() - t0 < budget:
                p, msg = next(self.steps)
                self.progress = p
                self.msg = msg
        except StopIteration:
            self.app.sound_data = self.data
            self.done = True
        except Exception as e:  # 音频失败不影响游戏
            self.err = str(e)
            self.app.sound_data = None
            self.done = True

    def update(self, dt):
        self.t += dt
        if not self.done and not self.warm:
            self._step_audio()
        if self.warm:
            fac = self.warm.pop(0)
            b = bank()
            for role, key in defs.FACTIONS[fac]["roles"].items():
                b.unit(key, (fac, False), 1.0)
            b.emblem(fac, 58)
            self.msg = "绘制兵种…"
        if self.done and not self.warm:
            from audio import AudioManager
            app = self.app
            if app.sound_data is not None:
                app.audio = AudioManager(app.sound_data, enabled=not app.headless)
                app.apply_volumes()
            from .menu import MenuScene
            app.switch(MenuScene(app))

    def draw(self, screen):
        screen.fill((10, 11, 16))
        cx, cy = SW // 2, SH // 2
        g = glow(mul((255, 190, 90), 0.5 + 0.2 * math.sin(self.t * 3)), C.px(260))
        dd.blit_center(screen, g, (cx, cy - 60), pygame.BLEND_ADD)
        blit_text(screen, "塔 战 模 拟 器", 64, (255, 228, 170), (cx, cy - 60), "center", bold=True, outline=3)
        w = 520
        dd.rect(screen, (30, 32, 44), (cx - w // 2, cy + 40, w, 12), border_radius=6)
        f = max(self.progress, 0.05 + 0.1 * (len(defs.FACTION_ORDER) - len(self.warm)))
        dd.rect(screen, (255, 200, 90), (cx - w // 2, cy + 40, w * min(1, f), 12), border_radius=6)
        blit_text(screen, self.msg, 18, (200, 205, 220), (cx, cy + 76), "center")
        blit_text(screen, "首次启动需要合成全部音乐与音效，之后将直接读取缓存", 14, (130, 136, 150), (cx, cy + 104), "center")
