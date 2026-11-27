"""设置：音乐/音效音量、画面分辨率、画质、显示与观战选项。"""
import pygame

from gfx import common as C
from gfx.common import SW, SH, blit_text
from gfx.ui import Button, Slider, draw_panel
from .base import Scene

RES_KEYS = ["auto", "900p", "1080p", "1440p", "4k"]


class SettingsScene(Scene):
    def __init__(self, app):
        super().__init__(app)
        st = app.settings
        self.t = 0.0
        self.bg = C.screen_gradient((14, 16, 24), (6, 7, 10))
        cx = SW // 2
        self.sliders = [
            Slider((cx - 300, 200, 600, 40), "音乐音量", st["music_vol"], self._music),
            Slider((cx - 300, 256, 600, 40), "音效音量", st["sfx_vol"], self._sfx),
        ]
        cur = st.data.get("render_res", "auto")
        self.res_btns = []
        for i, k in enumerate(RES_KEYS):
            b = Button((cx - 300 + 150 + i * 92, 318, 86, 40), C.RES_NAMES[k], (lambda kk=k: self._res(kk)),
                       (70, 80, 120), 17, key=k)
            b.active = k == cur
            self.res_btns.append(b)
        self.toggles = [
            Button((cx - 300, 392, 290, 46), "显示伤害数字", self._t_num, (70, 80, 120), 18, toggle=True,
                   active=st["show_numbers"]),
            Button((cx + 10, 392, 290, 46), "高画质（泛光）", self._t_quality, (70, 80, 120), 18, toggle=True,
                   active=st["quality"] == "high"),
            Button((cx - 300, 452, 290, 46), "全屏 (F11)", self._t_full, (70, 80, 120), 18, toggle=True,
                   active=st["fullscreen"]),
            Button((cx + 10, 452, 290, 46), "对局结束自动连播", self._t_auto, (70, 80, 120), 18, toggle=True,
                   active=st["auto_next"]),
        ]
        self.buttons = [
            Button((cx - 300, 540, 290, 46), "试听音效", self._test, (60, 110, 80), 18),
            Button((cx + 10, 540, 290, 46), "恢复默认设置", self._reset, (120, 90, 60), 18),
            Button((cx - 140, SH - 120, 280, 54), "返回", self._back, (110, 70, 70), 22),
        ]

    def _music(self, v):
        self.app.settings["music_vol"] = v
        self.app.apply_volumes()

    def _sfx(self, v):
        self.app.settings["sfx_vol"] = v
        self.app.apply_volumes()

    def _res(self, key):
        if key == self.app.settings.data.get("render_res", "auto"):
            return
        self.app.settings["render_res"] = key
        self.app.settings.save()
        self.app.apply_resolution()
        self.app.switch(SettingsScene(self.app))

    def _t_num(self):
        self.app.settings["show_numbers"] = not self.app.settings["show_numbers"]

    def _t_quality(self):
        st = self.app.settings
        st["quality"] = "medium" if st["quality"] == "high" else "high"

    def _t_full(self):
        self.app.toggle_fullscreen()

    def _t_auto(self):
        self.app.settings["auto_next"] = not self.app.settings["auto_next"]

    def _test(self):
        if self.app.audio:
            self.app.audio.play("legend", 1.0)

    def _reset(self):
        from settings import DEFAULTS
        st = self.app.settings
        for k in ("music_vol", "sfx_vol", "show_numbers", "quality", "auto_next", "speed"):
            st[k] = DEFAULTS[k]
        self.app.apply_volumes()
        self.app.switch(SettingsScene(self.app))

    def _back(self):
        self.app.settings.save()
        from .menu import MenuScene
        self.app.switch(MenuScene(self.app))

    def handle(self, ev):
        for b in self.toggles + self.buttons + self.res_btns:
            if b.handle(ev):
                self.app.click()
                return
        for s in self.sliders:
            if s.handle(ev):
                return
        if ev.type == pygame.KEYDOWN and ev.key == pygame.K_ESCAPE:
            self._back()

    def update(self, dt):
        self.t += dt
        if self.app.audio:
            self.app.audio.update(dt)

    def draw(self, screen):
        screen.blit(self.bg, (0, 0))
        r = pygame.Rect(SW // 2 - 360, 120, 720, 520)
        draw_panel(screen, r, (18, 20, 30), (140, 120, 80), 235, 16)
        blit_text(screen, "设 置", 36, (255, 226, 160), (SW // 2, 70), "center", bold=True, outline=2)
        for s in self.sliders:
            s.draw(screen, self.t)
        blit_text(screen, "画面分辨率", 18, (225, 230, 240), (SW // 2 - 300, 338), "midleft", bold=True)
        for b in self.res_btns:
            b.draw(screen, self.t)
        w, h = C.screen_size()
        cur = self.app.settings.data.get("render_res", "auto")
        try:
            dw, dh = pygame.display.get_desktop_sizes()[0]
            mon = f" · 显示器 {dw}×{dh}"
        except Exception:
            mon = ""
        hint = f"当前渲染 {w}×{h}" + ("（自动匹配窗口/全屏）" if cur == "auto" else "") + mon + \
               " · 4K 原生渲染对 CPU 要求较高，帧率不足时可选 1440p"
        blit_text(screen, hint, 13, (160, 166, 182), (SW // 2, 372), "center")
        for b in self.toggles + self.buttons:
            b.draw(screen, self.t)
        blit_text(screen, "提示：战斗中按 Esc 也可随时调节音乐与音效音量；M 键快速静音。", 15, (160, 166, 182),
                  (SW // 2, 620), "center")
