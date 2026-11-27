"""主菜单：背景实时演示战斗 + 功能入口。"""
import math
import random

import pygame

from sim import defs
from sim.match import VersusMatch
from gfx import common as C
from gfx import dd
from gfx.common import SW, SH, blit_text, text, glow, mul, lighten
from gfx.renderer import Renderer
from gfx.camera import Camera
from gfx.ui import Button, draw_panel
from gfx.sprites import bank
from .base import Scene


class MenuScene(Scene):
    def __init__(self, app):
        super().__init__(app)
        self.t = 0.0
        self.view = pygame.Rect(0, 0, *C.screen_size())     # 像素视口（全屏演示战斗）
        self._new_demo()
        x = 120
        y = 330
        items = [
            ("对战模式", self._versus, (150, 110, 50)),
            ("危机模式", self._crisis, (140, 60, 150)),
            ("连续观战", self._spectate, (60, 120, 90)),
            ("视频工坊", self._video, (60, 100, 150)),
            ("数值控制台", self._console, (90, 90, 110)),
            ("设置", self._settings, (80, 80, 96)),
            ("退出", self._quit, (120, 60, 60)),
        ]
        self.buttons = [Button((x, y + i * 62, 300, 50), lab, cb, col, 22) for i, (lab, cb, col) in enumerate(items)]
        self._build_overlays()
        if app.audio:
            app.audio.play_music("menu")

    def _build_overlays(self):
        pw, ph = C.screen_size()
        self.shade = pygame.Surface((pw, ph), pygame.SRCALPHA)
        step = max(1, C.px(4))
        for xx in range(0, pw, step):
            a = int(200 * max(0.0, 1 - (xx / C.S) / 900) ** 1.3)
            if a <= 0:
                break
            self.shade.fill((6, 7, 12, a), (xx, 0, step, ph))
        g = glow(mul((255, 180, 80), 0.4), C.px(300))
        self.title_glow = pygame.transform.scale(g, (C.px(760), C.px(260)))

    def on_rescale(self, ratio):
        self.view = pygame.Rect(0, 0, *C.screen_size())
        self._build_overlays()
        self.rend.rescale(self.view)
        self.cam.rescale(self.view, ratio)

    def _new_demo(self):
        a, b = random.sample(defs.FACTION_ORDER, 2)
        self.demo = VersusMatch((a, b), seed=random.randrange(1 << 30), ults=("random", "random"))
        self.demo.intro_t = 0.1
        self.rend = Renderer(self.view, audio=None, quality=self.app.settings["quality"])
        self.rend.show_numbers = False
        self.rend.setup(self.demo)
        self.cam = Camera(self.view)
        self.rend.cam = self.cam
        # 快进到交战阶段
        for _ in range(int(25 / (1 / 30))):
            self.demo.update(1 / 30)
            self.demo.world.events.clear()
        for b in self.demo.boards:
            b.lands.clear()
            b.drops.clear()
            b.hits.clear()
            b.kick_fx.clear()

    def _versus(self):
        from .select import SelectScene
        self.app.switch(SelectScene(self.app, "versus"))

    def _crisis(self):
        from .select import SelectScene
        self.app.switch(SelectScene(self.app, "crisis"))

    def _spectate(self):
        from .battle import BattleScene, random_cfg
        self.app.switch(BattleScene(self.app, random_cfg()))

    def _video(self):
        from .video_scene import VideoScene
        self.app.switch(VideoScene(self.app))

    def _console(self):
        from .console import ConsoleScene
        self.app.switch(ConsoleScene(self.app))

    def _settings(self):
        from .settings_scene import SettingsScene
        self.app.switch(SettingsScene(self.app))

    def _quit(self):
        self.app.running = False

    def handle(self, ev):
        for b in self.buttons:
            if b.handle(ev):
                self.app.click()
                return

    def update(self, dt):
        self.t += dt
        m = self.demo
        steps = 2
        for _ in range(steps):
            m.update(dt / steps)
            ev = m.world.events
            self.rend.handle_events(ev, self.cam)
            ev.clear()
        for b in m.boards:
            b.lands.clear()
            b.drops.clear()
            b.hits.clear()
            b.kick_fx.clear()
        self.rend.announce.clear()
        self.rend.update(dt, self.cam)
        self.cam.update(dt, m.world, m)
        if m.phase == "over" and m.over_t > 6:
            self._new_demo()
        if self.app.audio:
            self.app.audio.update(dt)

    def draw(self, screen):
        self.rend.draw(screen, self.cam, hide_hp=True)
        screen.blit(self.shade, (0, 0))
        dd.blit(screen, self.title_glow, (-60, 40), pygame.BLEND_ADD)
        blit_text(screen, "塔战模拟器", 84, (255, 228, 170), (120, 110), "topleft", bold=True, outline=4,
                  ocolor=(40, 20, 6))
        blit_text(screen, "TOWER  WAR  SIMULATOR", 20, (220, 190, 130), (126, 212), "topleft", bold=True)
        blit_text(screen, "五大阵营 + JSON 导入阵营 · 弹珠决定出兵 · 分阶段解锁 · 危机模式 · 视频批量导出", 16, (190, 196, 210),
                  (126, 246), "topleft")
        for b in self.buttons:
            b.draw(screen, self.t)
        x = 120
        shown = defs.FACTION_ORDER[:12]
        for i, fac in enumerate(shown):
            em = bank().emblem(fac, 48)
            y = SH - 80 + math.sin(self.t * 2 + i) * 3
            dd.blit(screen, em, (x + i * 62, y))
        extra = len(defs.FACTION_ORDER) - len(shown)
        if extra > 0:
            blit_text(screen, f"+{extra}", 20, (200, 205, 220), (x + len(shown) * 62 + 4, SH - 62), bold=True)
        res = C.screen_size()
        blit_text(screen, f"渲染 {res[0]}×{res[1]} · F11 全屏 · M 静音 · F12 截图", 13, (140, 146, 160),
                  (SW - 16, SH - 14), "bottomright")
