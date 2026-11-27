"""战斗场景：对战/危机/连续观战。"""
import math
import random
import time

import pygame

from sim import defs
from sim.match import VersusMatch, CrisisMatch
from gfx import common as C
from gfx import dd
from gfx.common import SW, SH, TOP_H, VIEW, blit_text, text, fmt_time, mix, lighten, glow, mul
from gfx.renderer import Renderer
from gfx.camera import Camera
from gfx.hud import TopHUD, Minimap, Banners, draw_feed, draw_unit_card, fac_info
from gfx.ui import Button, Slider, draw_panel
from gfx.sprites import bank, palk_for
from .base import Scene

SPEEDS = [0.5, 1.0, 2.0, 4.0, 8.0]


def make_match(cfg):
    if cfg["mode"] == "crisis":
        return CrisisMatch(cfg["faction"], cfg.get("difficulty", "normal"), seed=cfg.get("seed"), ult=cfg.get("ult"))
    return VersusMatch((cfg["f0"], cfg["f1"]), seed=cfg.get("seed"), ults=(cfg.get("u0"), cfg.get("u1")))


def random_cfg():
    """连续观战：随机阵营 + 随机危机大招，挂机观看时能看到各种大招。"""
    a, b = random.sample(defs.FACTION_ORDER, 2)
    return dict(mode="versus", f0=a, f1=b, u0="random", u1="random", spectate=True)


class BattleScene(Scene):
    def __init__(self, app, cfg):
        super().__init__(app)
        self.cfg = cfg
        self.spectate = cfg.get("spectate", False)
        self.video = cfg.get("video", False)
        self._setup()

    def _setup(self):
        app = self.app
        st = app.settings
        self.match = make_match(self.cfg)
        self.vpx = C.view_px()          # 战场视口（像素）
        self.renderer = Renderer(self.vpx, audio=app.audio, quality=st["quality"])
        self.renderer.show_numbers = st["show_numbers"]
        self.renderer.setup(self.match)
        self.cam = Camera(self.vpx)
        self.renderer.cam = self.cam
        self._shade_full = None
        self._shade_view = None
        self.hud = TopHUD(self.match, self.renderer)
        self.minimap = Minimap((VIEW.centerx - 200, SH - 141, 400, 137))
        self.minimap.setup(self.renderer)
        self.banners = Banners()
        self.speed = st["speed"] if st["speed"] in SPEEDS else 1.0
        self.paused = False
        self.menu_open = False
        self.hide_ui = False
        self.acc = 0.0
        self.t = 0.0
        self.results = False
        self.result_t = 0.0
        self.drag = None
        self.drag_moved = False
        self.last_click = 0.0
        self.recorded = False
        y = SH - 40
        self.cam_btns = [
            Button((12, y, 100, 30), "自动导播", lambda: self._cam_mode("auto"), (60, 110, 80), 15, key="auto"),
            Button((116, y, 100, 30), "自由镜头", lambda: self._cam_mode("manual"), (70, 90, 140), 15, key="manual"),
            Button((220, y, 80, 30), "全景", lambda: self._cam_mode("overview"), (110, 90, 60), 15, key="overview"),
        ]
        self.speed_btns = []
        x = SW - 12 - 6 * 58
        self.speed_btns.append(Button((x, y, 54, 30), "暂停", self._toggle_pause, (120, 70, 70), 14, key="pause"))
        for i, sp in enumerate(SPEEDS):
            lab = f"{sp:g}x"
            self.speed_btns.append(Button((x + (i + 1) * 58, y, 54, 30), lab, (lambda s=sp: self._set_speed(s)),
                                          (70, 80, 120), 14, key=sp))
        cx = SW // 2
        self.menu_btns = [
            Button((cx - 130, 360, 260, 46), "继续", self._close_menu, (60, 110, 80), 20),
            Button((cx - 130, 590, 260, 46), "重新开始", self._restart, (110, 90, 60), 20),
            Button((cx - 130, 646, 260, 46), "返回主菜单", self._to_menu, (120, 70, 70), 20),
        ]
        self.vol_sliders = [
            Slider((cx - 220, 430, 440, 30), "音乐音量", st["music_vol"], self._set_music),
            Slider((cx - 220, 470, 440, 30), "音效音量", st["sfx_vol"], self._set_sfx),
        ]
        self.toggle_btns = [
            Button((cx - 220, 520, 140, 34), "伤害数字", self._toggle_numbers, (70, 80, 120), 15, toggle=True,
                   active=st["show_numbers"]),
            Button((cx - 70, 520, 140, 34), "高画质泛光", self._toggle_quality, (70, 80, 120), 15, toggle=True,
                   active=st["quality"] == "high"),
            Button((cx + 80, 520, 140, 34), "自动连播", self._toggle_auto, (70, 80, 120), 15, toggle=True,
                   active=st["auto_next"]),
        ]
        self.res_btns = []
        if self.app.audio:
            self.app.audio.play_music("battle")

    def on_rescale(self, ratio):
        """渲染分辨率改变（如自动分辨率下切换全屏）：就地重建像素缓冲，战局、镜头取景与界面状态不变。"""
        self.vpx = C.view_px()
        self.renderer.rescale(self.vpx)
        self.cam.rescale(self.vpx, ratio)
        self.hud.rescale()
        self.minimap.setup(self.renderer)
        self._shade_full = None
        self._shade_view = None

    # ------------------------------------------------------------ 控制
    def _cam_mode(self, m):
        self.cam.set_mode(m)

    def _toggle_pause(self):
        self.paused = not self.paused

    def _set_speed(self, s):
        self.speed = s
        self.paused = False
        self.app.settings["speed"] = s

    def _close_menu(self):
        self.menu_open = False
        self.paused = False
        self.app.settings.save()

    def _restart(self):
        cfg = dict(self.cfg)
        cfg["seed"] = None
        self.app.settings.save()
        self.app.switch(BattleScene(self.app, cfg))

    def _to_menu(self):
        self.app.settings.save()
        from .menu import MenuScene
        self.app.switch(MenuScene(self.app))

    def _set_music(self, v):
        self.app.settings["music_vol"] = v
        self.app.apply_volumes()

    def _set_sfx(self, v):
        self.app.settings["sfx_vol"] = v
        self.app.apply_volumes()

    def _toggle_numbers(self):
        st = self.app.settings
        st["show_numbers"] = not st["show_numbers"]
        self.renderer.show_numbers = st["show_numbers"]

    def _toggle_quality(self):
        st = self.app.settings
        st["quality"] = "medium" if st["quality"] == "high" else "high"
        self.renderer.quality = st["quality"]

    def _toggle_auto(self):
        st = self.app.settings
        st["auto_next"] = not st["auto_next"]

    def _next_match(self, same=False):
        if same:
            cfg = dict(self.cfg)
            cfg["seed"] = None
        else:
            cfg = random_cfg() if self.spectate else dict(self.cfg, seed=None)
        self.app.switch(BattleScene(self.app, cfg))

    # ------------------------------------------------------------ 输入
    def handle(self, ev):
        if self.menu_open:
            for b in self.menu_btns + self.toggle_btns:
                if b.handle(ev):
                    self.app.click()
                    return
            for s in self.vol_sliders:
                if s.handle(ev):
                    return
            if ev.type == pygame.KEYDOWN and ev.key == pygame.K_ESCAPE:
                self._close_menu()
            return
        if self.results:
            for b in self.res_btns:
                if b.handle(ev):
                    self.app.click()
                    return
        if ev.type == pygame.KEYDOWN:
            k = ev.key
            if k == pygame.K_ESCAPE:
                self.menu_open = True
                self.paused = True
            elif k == pygame.K_SPACE:
                self._toggle_pause()
            elif k == pygame.K_c:
                self._cam_mode("auto")
            elif k == pygame.K_v:
                self._cam_mode("overview")
            elif k == pygame.K_f:
                if self.renderer.selected is not None:
                    self.cam.set_mode("follow", self.renderer.selected)
            elif k == pygame.K_h:
                self.hide_ui = not self.hide_ui
            elif k == pygame.K_n:
                self._toggle_numbers()
            elif pygame.K_1 <= k <= pygame.K_5:
                self._set_speed(SPEEDS[k - pygame.K_1])
            elif k in (pygame.K_EQUALS, pygame.K_KP_PLUS):
                i = SPEEDS.index(self.speed) if self.speed in SPEEDS else 1
                self._set_speed(SPEEDS[min(len(SPEEDS) - 1, i + 1)])
            elif k in (pygame.K_MINUS, pygame.K_KP_MINUS):
                i = SPEEDS.index(self.speed) if self.speed in SPEEDS else 1
                self._set_speed(SPEEDS[max(0, i - 1)])
            return
        if not self.hide_ui:
            for b in self.cam_btns + self.speed_btns:
                if b.handle(ev):
                    self.app.click()
                    return
            if self.minimap.handle(ev, self.cam):
                return
        # 事件坐标为设计坐标；镜头工作在像素坐标，需乘以 S
        if ev.type == pygame.MOUSEWHEEL:
            mx, my = C.mouse_design()
            if VIEW.collidepoint(mx, my):
                self.cam.zoom_at(1.12 ** ev.y, mx * C.S, my * C.S)
        elif ev.type == pygame.MOUSEBUTTONDOWN and VIEW.collidepoint(ev.pos):
            if ev.button in (1, 2, 3):
                self.drag = (ev.button, ev.pos)
                self.drag_moved = False
        elif ev.type == pygame.MOUSEMOTION and self.drag is not None:
            b, p0 = self.drag
            dx = ev.pos[0] - p0[0]
            dy = ev.pos[1] - p0[1]
            if self.drag_moved or abs(dx) + abs(dy) > 5:
                self.drag_moved = True
                self.cam.pan(ev.rel[0] * C.S, ev.rel[1] * C.S)
        elif ev.type == pygame.MOUSEBUTTONUP and self.drag is not None:
            b, p0 = self.drag
            self.drag = None
            if b == 1 and not self.drag_moved:
                u = self.renderer.pick(ev.pos[0] * C.S, ev.pos[1] * C.S)
                now = time.time()
                if u is not None and u is self.renderer.selected and now - self.last_click < 0.4:
                    self.cam.set_mode("follow", u)
                self.renderer.selected = u
                self.last_click = now

    # ------------------------------------------------------------ 更新
    def update(self, dt):
        self.t += dt
        app = self.app
        m = self.match
        keys = pygame.key.get_pressed()
        if not self.menu_open:
            pv = 900 * C.S * dt
            dx = (keys[pygame.K_d] or keys[pygame.K_RIGHT]) - (keys[pygame.K_a] or keys[pygame.K_LEFT])
            dy = (keys[pygame.K_s] or keys[pygame.K_DOWN]) - (keys[pygame.K_w] or keys[pygame.K_UP])
            if dx or dy:
                self.cam.pan(-dx * pv, -dy * pv)
        ts = 0.0
        if not self.paused:
            ts = self.speed
            if self.cam.mode == "auto":
                ts *= self.cam.director.timescale()
            step = 1 / 60 if self.speed <= 2 else 1 / 30
            self.acc += dt * ts
            n = 0
            while self.acc >= step and n < 20:
                m.update(step)
                ev = m.world.events
                if ev:
                    self.renderer.handle_events(ev, self.cam)
                    for e in ev:
                        if e[0] in ("destroyed", "legend", "ultimate", "boss"):
                            obj = e[1]
                            if e[0] == "ultimate":
                                obj = m.world.teams[e[1]].core
                            self.minimap.ping(obj.x, obj.y, (255, 220, 150))
                    ev.clear()
                self.acc -= step
                n += 1
            if n >= 20:
                self.acc = 0.0
            self.renderer.update(dt * ts, self.cam)
            self.hud.update(dt * ts)
        self.cam.update(dt, m.world, m)
        for a in self.renderer.announce:
            self.banners.push(a)
        self.renderer.announce.clear()
        self.banners.update(dt)
        self.minimap.update(dt)
        if app.audio:
            app.audio.update(dt)
        for b in self.cam_btns:
            b.active = self.cam.mode == b.key
        for b in self.speed_btns:
            b.active = (b.key == "pause" and self.paused) or (b.key == self.speed and not self.paused)
        if m.phase == "over":
            self.result_t += dt
            if not self.results and m.over_t > 3.5:
                self.results = True
                self._build_results()
                self._record()
            if self.results and (self.spectate or app.settings["auto_next"]) and m.mode == "versus":
                if self.result_t > 14.0:
                    self._next_match()

    def _record(self):
        if self.recorded:
            return
        self.recorded = True
        m = self.match
        if m.mode == "crisis":
            key = f"{m.faction}_{m.difficulty}"
            bw = self.app.settings["best_waves"]
            if m.wave > bw.get(key, 0):
                bw[key] = m.wave
                self.new_record = True
            self.app.settings.save()

    def _build_results(self):
        cx = SW // 2
        y = 778
        self.res_btns = [
            Button((cx - 330, y, 200, 44), "再来一局", lambda: self._next_match(same=True), (60, 110, 80), 18),
            Button((cx - 100, y, 200, 44), "重新选择", self._reselect, (70, 90, 140), 18),
            Button((cx + 130, y, 200, 44), "主菜单", self._to_menu, (120, 70, 70), 18),
        ]

    def _reselect(self):
        from .select import SelectScene
        self.app.switch(SelectScene(self.app, self.match.mode))

    # ------------------------------------------------------------ 绘制
    def draw(self, screen):
        m = self.match
        self.renderer.draw(screen, self.cam, hide_hp=False)
        self.hud.draw(screen, self.t)
        if self.video:
            self.minimap.draw(screen, m, self.cam, self.renderer, self.t)
            draw_feed(screen, self.renderer.feed, VIEW)
        elif not self.hide_ui:
            self.minimap.draw(screen, m, self.cam, self.renderer, self.t)
            for b in self.cam_btns + self.speed_btns:
                b.draw(screen, self.t)
            draw_feed(screen, self.renderer.feed, VIEW)
            sel = self.renderer.selected
            if sel is not None and sel.alive:
                draw_unit_card(screen, sel, self.renderer, (12, SH - 200, 340, 152), self.t)
            hint = "滚轮缩放 · 拖拽平移 · WASD移动 · 点击单位查看/双击跟随 · C导播 V全景 · 空格暂停 · 1-5倍速 · H隐藏 · Esc菜单"
            blit_text(screen, hint, 12, (150, 156, 172), (14, VIEW.y + 6), "topleft", outline=1)
        self.banners.draw(screen, VIEW, self.t)
        if m.phase == "intro":
            n = int(m.intro_t) + 1
            if n <= 3:
                f = m.intro_t - int(m.intro_t)
                s = text(str(n), int(90 + 60 * f), (255, 230, 170), True, outline=4)
                s.set_alpha(int(255 * min(1.0, f * 2 + 0.2)))
                dd.blit_center(screen, s, VIEW.center)
                s.set_alpha(255)
            self._draw_intro_title(screen)
        if self.paused and not self.menu_open and not self.results:
            blit_text(screen, "已暂停（空格继续）", 26, (255, 236, 190), (VIEW.centerx, VIEW.y + 120), "center", bold=True,
                      outline=2)
        if self.results:
            self._draw_results(screen)
        if self.menu_open:
            self._draw_menu(screen)

    def _draw_intro_title(self, screen):
        m = self.match
        w = m.world
        y = VIEW.y + 90
        if m.mode == "crisis":
            s = f"危机模式 · {fac_info(m.faction)['name']} 坚守防线"
            blit_text(screen, s, 30, (230, 160, 255), (VIEW.centerx, y), "center", bold=True, outline=3)
            return
        a = fac_info(w.teams[0].faction)
        b = fac_info(w.teams[1].faction)
        ca = self.renderer.team_col(0)
        cb = self.renderer.team_col(1)
        sa = text(a["name"], 40, lighten(ca, 0.3), True, outline=3)
        sb = text(b["name"], 40, lighten(cb, 0.3), True, outline=3)
        vs = text(" VS ", 34, (255, 230, 170), True, outline=3)
        tw = sa.get_width() + vs.get_width() + sb.get_width()
        x = C.px(VIEW.centerx) - tw // 2
        yp = C.px(y)
        screen.blit(sa, (x, yp - sa.get_height() // 2))
        screen.blit(vs, (x + sa.get_width(), yp - vs.get_height() // 2))
        screen.blit(sb, (x + sa.get_width() + vs.get_width(), yp - sb.get_height() // 2))

    def _shade(self, which, alpha):
        """缓存的半透明遮罩（高分辨率下避免每帧分配整屏大图）。"""
        if which == "full":
            if self._shade_full is None:
                self._shade_full = pygame.Surface(C.screen_size(), pygame.SRCALPHA)
                self._shade_full.fill((0, 0, 0, 255))
            s = self._shade_full
            pos = (0, 0)
        else:
            if self._shade_view is None:
                w, h = C.screen_size()
                self._shade_view = pygame.Surface((w, h - C.px(TOP_H)), pygame.SRCALPHA)
                self._shade_view.fill((0, 0, 0, 255))
            s = self._shade_view
            pos = (0, C.px(TOP_H))
        s.set_alpha(alpha)
        return s, pos

    def _draw_menu(self, screen):
        shade, pos = self._shade("full", 150)
        screen.blit(shade, pos)
        r = pygame.Rect(SW // 2 - 260, 290, 520, 430)
        draw_panel(screen, r, (20, 22, 32), (150, 130, 90), 240, 14)
        blit_text(screen, "暂停菜单", 26, (255, 230, 170), (r.centerx, r.y + 30), "center", bold=True)
        for b in self.menu_btns + self.toggle_btns:
            b.draw(screen, self.t)
        for s in self.vol_sliders:
            s.draw(screen, self.t)

    def _draw_results(self, screen):
        m = self.match
        w = m.world
        f = min(1.0, self.result_t / 0.6)
        shade, pos = self._shade("view", int(150 * f))
        screen.blit(shade, pos)
        r = pygame.Rect(SW // 2 - 470, TOP_H + 30, 940, 590)
        if m.mode == "crisis":
            col = (230, 120, 255)
            title = "防线失守"
            sub = f"坚守 {m.wave} 波 · 历时 {fmt_time(m.t)}"
        else:
            win = m.winner
            col = self.renderer.team_col(win)
            title = f"{fac_info(w.teams[win].faction)['name']} 胜利！"
            sub = f"历时 {fmt_time(m.t)} · 抵达{defs.STAGES[m.stage - 1][1]}"
        draw_panel(screen, r, (16, 18, 26), mix((90, 90, 100), col, 0.6), int(235 * f) // 16 * 16, 16)
        g = glow(mul(col, 0.5 * f), C.px(160))
        gg = pygame.transform.scale(g, (C.px(640), C.px(100)))
        dd.blit(screen, gg, (r.centerx - 320, r.y + 10), pygame.BLEND_ADD)
        blit_text(screen, title, 46, lighten(col, 0.35), (r.centerx, r.y + 58), "center", bold=True, outline=3)
        blit_text(screen, sub, 18, (220, 222, 230), (r.centerx, r.y + 104), "center", bold=True)
        teams = (0,) if m.mode == "crisis" else (0, 1)
        colw = 440 if len(teams) == 2 else 600
        for i, team in enumerate(teams):
            ts = w.teams[team]
            info = fac_info(ts.faction)
            tc = self.renderer.team_col(team)
            x = r.x + 20 + i * (colw + 20) if len(teams) == 2 else r.centerx - colw // 2
            y = r.y + 140
            box = pygame.Rect(x, y, colw, 320)
            draw_panel(screen, box, (22, 24, 34), mix((70, 70, 80), tc, 0.5), 230, 10)
            em = bank().emblem(ts.faction, 48, team == 1 and w.teams[0].faction == ts.faction)
            dd.blit(screen, em, (x + 12, y + 12))
            blit_text(screen, info["name"], 22, lighten(tc, 0.3), (x + 70, y + 22), "topleft", bold=True)
            st = ts.stats
            if ts.ult in defs.ULTS:
                fired = ts.crisis_used
                s = f"危机大招 · {defs.ULTS[ts.ult]['name']}" + \
                    (f" · 已发动 {st['ults']} 次 · 大招击杀 {st['ult_kills']}" if fired else " · 未发动")
                blit_text(screen, s, 14, (255, 200, 140) if fired else (150, 156, 172), (x + 72, y + 54), "topleft",
                          bold=fired)
            rows = [("出兵", st["spawned"]), ("击杀", st["kills"]), ("阵亡", st["deaths"]),
                    ("总伤害", int(st["dmg"])), ("总治疗", int(st["heal"])), ("摧毁建筑", st["structs"]),
                    ("传奇英雄", st["legends"]), ("法术施放", st["spells"]),
                    ("强化等级", f"{ts.level} (+{ts.upg * 100:.0f}%)")]
            for j, (k, v) in enumerate(rows):
                cx = x + 20 + (j % 3) * (colw // 3)
                cy = y + 78 + (j // 3) * 44
                blit_text(screen, k, 13, (160, 166, 182), (cx, cy))
                blit_text(screen, str(v), 20, (255, 240, 210), (cx, cy + 16), bold=True)
            bu = st["by_unit"]
            if bu:
                key = max(bu, key=lambda k: bu[k][2])
                d = defs.UNITS[key]
                pk = palk_for(w, team)
                por = bank().portrait(key, pk, 64)
                dd.blit_center(screen, por, (x + 52, y + 254))
                blit_text(screen, "全场最佳兵种", 13, (255, 200, 110), (x + 96, y + 226), bold=True)
                blit_text(screen, d["name"], 22, lighten(tc, 0.4), (x + 96, y + 244), bold=True)
                blit_text(screen, f"出场 {bu[key][0]} · 击杀 {bu[key][1]} · 伤害 {int(bu[key][2])}", 14,
                          (210, 214, 226), (x + 96, y + 274))
        if m.mode == "crisis":
            best = self.app.settings["best_waves"].get(f"{m.faction}_{m.difficulty}", 0)
            s = f"本阵营此难度最佳纪录：{best} 波" + ("（新纪录！）" if getattr(self, "new_record", False) else "")
            blit_text(screen, s, 18, (255, 220, 140), (r.centerx, r.bottom - 40), "center", bold=True)
        if self.video:
            return
        for b in self.res_btns:
            b.draw(screen, self.t)
        if (self.spectate or self.app.settings["auto_next"]) and m.mode == "versus":
            left = max(0, 14.0 - self.result_t)
            blit_text(screen, f"{left:.0f} 秒后自动开始下一场", 15, (190, 196, 210), (SW // 2, 836), "center")
