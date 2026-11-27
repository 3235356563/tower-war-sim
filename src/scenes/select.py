"""阵营选择：对战模式（左右两方）与危机模式（单阵营 + 难度），以及每方的危机大招选择。

阵营列表支持滚动（导入阵营后数量会超过一屏），并提供「导入阵营 JSON」入口：
点击按钮打开文件选择界面，或直接把 .json 文件拖进窗口。导入的阵营会立即出现在列表里。
"""
import math
import os
import random

import pygame

from sim import defs
from sim import factions
from gfx import common as C
from gfx import dd
from gfx.common import SW, SH, blit_text, glow, mul, lighten, mix
from gfx.ui import Button, draw_panel
from gfx.sprites import bank, reset_bank
from .base import Scene
from .faction_import import ImportOverlay

TIER_NAME = {1: "基础", 2: "精英", 3: "重装", 4: "传奇", 5: "神话"}
ROW_H = 78
LIST_Y = 112
VISIBLE = 6


def wrap(s, n):
    out = []
    while len(s) > n:
        out.append(s[:n])
        s = s[n:]
    if s:
        out.append(s)
    return out


def clip(s, n):
    s = str(s)
    return s if len(s) <= n else s[:max(1, n - 1)] + "…"


def ult_label(key):
    u = defs.ULTS[key]
    return ("★" if u["default"] else "") + u["name"]


def ult_desc(fac, choice):
    """大招选择的说明文字。"""
    if choice == "random":
        return "每场从该阵营的危机大招中随机选择一个。"
    if fac not in defs.FACTIONS:
        return "使用所选阵营的默认（★）危机大招。"
    key = defs.resolve_ult(fac, choice)
    u = defs.ULTS[key]
    return f"〔{u['cat']}〕{u['short']}"


class UltPicker:
    """某一方的危机大招选择按钮组（随阵营切换而重建）。"""

    def __init__(self, x, y, w):
        self.x = x
        self.y = y
        self.w = w
        self.fac = None
        self.choice = "default"
        self.buttons = []

    def sync(self, fac, choice):
        if fac != self.fac:
            self.fac = fac
            bw = (self.w - 8) // 2
            opts = (defs.ults_of(fac) + ["random"]) if fac in defs.FACTIONS else ["default", "random"]
            self.buttons = []
            for i, k in enumerate(opts):
                lab = "随机" if k == "random" else "默认（★）" if k == "default" else ult_label(k)
                col = (110, 90, 140) if k == "random" else (90, 80, 60)
                b = Button((self.x + (i % 2) * (bw + 8), self.y + (i // 2) * 44, bw, 38), ult_label(k) if k not in
                           ("random", "default") else lab, None, col, 16, key=k)
                if k not in ("random", "default"):
                    b.label = clip(ult_label(k), 8)
                self.buttons.append(b)
        if fac in defs.FACTIONS and choice not in ("default", "random") and choice not in defs.ults_of(fac):
            choice = "default"
        self.choice = choice
        dk = defs.default_ult(fac) if fac in defs.FACTIONS else None
        for b in self.buttons:
            if b.key == "random":
                b.active = choice == "random"
            elif b.key == "default":
                b.active = choice != "random"
            else:
                b.active = choice == b.key or (choice == "default" and b.key == dk)
        return choice

    def handle(self, ev):
        for b in self.buttons:
            if b.handle(ev):
                return b.key
        return None

    def draw(self, screen, t):
        blit_text(screen, "危机大招（血量跌破红线时发动）", 15, (255, 210, 140), (self.x, self.y - 22), bold=True)
        for b in self.buttons:
            b.draw(screen, t)
        y = self.y + 44 * ((len(self.buttons) + 1) // 2) + 2
        for i, line in enumerate(wrap(ult_desc(self.fac, self.choice), 21)[:3]):
            blit_text(screen, line, 14, (196, 200, 214), (self.x + 2, y + i * 19))


class SelectScene(Scene):
    def __init__(self, app, mode="versus"):
        super().__init__(app)
        self.mode = mode
        self.t = 0.0
        last = app.settings["last"]
        self.sel = [last.get("f0", "light"), last.get("f1", "undead")]
        for i in range(2):
            if self.sel[i] not in defs.FACTIONS:
                self.sel[i] = ("light", "undead")[i]
        self.ults = [last.get("u0", "default"), last.get("u1", "default")]
        self.cfac = last.get("crisis_fac", "light")
        if self.cfac not in defs.FACTIONS:
            self.cfac = "light"
        self.cult = last.get("crisis_ult", "default")
        self.diff = last.get("difficulty", "normal")
        self.focus = self.sel[0] if mode == "versus" else self.cfac
        self.bg = C.screen_gradient((14, 16, 24), (6, 7, 10))
        self.cards = []
        self.scroll = [0, 0]
        self.overlay = None
        self.text_input = False
        self.flash = ""
        self.flash_t = 0.0
        self.flash_col = (255, 226, 160)
        self.remove_confirm = 0.0
        self.hover = None
        self.pickers = [UltPicker(40, 616, 300), UltPicker(SW - 340, 616, 300)]
        self.import_btn = Button((40, SH - 76, 270, 50), "导入阵营 JSON…", self._open_import, (60, 100, 150), 18)
        self.buttons = [
            self.import_btn,
            Button((SW // 2 - 330, SH - 76, 200, 50), "返回", self._back, (110, 70, 70), 20),
            Button((SW // 2 + 130, SH - 76, 200, 50), "开 战", self._start, (170, 120, 50), 22),
        ]
        # 预览面板右上角的两个小按钮（导出模板 / 移除导入阵营）
        self.exp_btn = Button((SW - 580, 124, 100, 30), "导出模板", self._export_focus, (70, 100, 130), 14)
        self.rem_btn = Button((SW - 472, 124, 100, 30), "移除阵营", self._remove_focus, (130, 66, 66), 14)
        if mode == "crisis":
            self.diff_btns = []
            for i, (k, d) in enumerate(defs.CRISIS_DIFFICULTY.items()):
                b = Button((SW - 330, 170 + i * 64, 280, 50), d["name"], (lambda kk=k: self._set_diff(kk)),
                           [(60, 110, 80), (150, 110, 50), (140, 50, 60)][i], 20, key=k)
                self.diff_btns.append(b)
        else:
            self.diff_btns = []
            self.buttons.append(Button((SW // 2 - 100, SH - 76, 200, 50), "随机对决", self._random, (70, 90, 140), 20))
        defs_facs = list(defs.FACTION_ORDER)
        self._ensure_row(0, defs_facs.index(self.sel[0]) if self.sel[0] in defs_facs else 0)
        if self.mode == "versus":
            self._ensure_row(1, defs_facs.index(self.sel[1]) if self.sel[1] in defs_facs else 1)
        else:
            self._ensure_row(0, defs_facs.index(self.cfac) if self.cfac in defs_facs else 0)
        self._rebuild_cards()
        self._sync()

    # ------------------------------------------------------------ 列表
    def _options(self):
        return list(defs.FACTION_ORDER) + ["random"]

    def _max_scroll(self):
        return max(0, len(self._options()) - VISIBLE)

    def _ensure_row(self, side, idx):
        if side not in (0, 1):
            return
        if idx < self.scroll[side]:
            self.scroll[side] = idx
        elif idx >= self.scroll[side] + VISIBLE:
            self.scroll[side] = idx - VISIBLE + 1
        self.scroll[side] = max(0, min(self._max_scroll(), self.scroll[side]))

    def _rebuild_cards(self):
        sides = (0, 1) if self.mode == "versus" else (0,)
        self.cards = []
        for side in sides:
            self.scroll[side] = max(0, min(self._max_scroll(), self.scroll[side]))
            x = 40 if side == 0 else SW - 340
            for i, f in enumerate(self._options()):
                if i < self.scroll[side] or i >= self.scroll[side] + VISIBLE:
                    continue
                y = LIST_Y + (i - self.scroll[side]) * ROW_H
                self.cards.append((side, f, pygame.Rect(x, y, 300, 72)))

    def _side_at(self, pos):
        x, y = pos
        if not (LIST_Y - 6 <= y <= LIST_Y + VISIBLE * ROW_H + 4):
            return None
        if self.mode == "crisis":
            return 0 if x < 360 else None
        if x < 360:
            return 0
        if x > SW - 360:
            return 1
        return None

    def _scroll_side(self, side, dy):
        if side is None:
            return
        self.scroll[side] = max(0, min(self._max_scroll(), self.scroll[side] - dy))
        self._rebuild_cards()

    # ------------------------------------------------------------ 状态
    def _sync(self):
        if self.mode == "versus":
            for side in (0, 1):
                self.ults[side] = self.pickers[side].sync(self.sel[side], self.ults[side])
        else:
            self.cult = self.pickers[0].sync(self.cfac, self.cult)

    def _set_diff(self, k):
        self.diff = k

    def _flash(self, s, col=(255, 226, 160), t=5.0):
        self.flash = s
        self.flash_col = col
        self.flash_t = t

    def _random(self):
        a, b = random.sample(defs.FACTION_ORDER, 2)
        self.sel = [a, b]
        self.ults = ["random", "random"]
        self.focus = a
        self._ensure_row(0, self._options().index(a))
        self._ensure_row(1, self._options().index(b))
        self._rebuild_cards()
        self._sync()

    def _back(self):
        from .menu import MenuScene
        self.app.switch(MenuScene(self.app))

    def _start(self):
        from .battle import BattleScene
        st = self.app.settings
        if self.mode == "versus":
            f0, f1 = self.sel
            if f0 == "random":
                f0 = random.choice(defs.FACTION_ORDER)
            if f1 == "random":
                pool = [f for f in defs.FACTION_ORDER if f != f0]
                f1 = random.choice(pool or defs.FACTION_ORDER)
            last = st["last"]
            last["f0"], last["f1"] = self.sel
            last["u0"], last["u1"] = self.ults
            st.save()
            self.app.switch(BattleScene(self.app, dict(mode="versus", f0=f0, f1=f1, u0=self.ults[0], u1=self.ults[1])))
        else:
            fac = self.cfac if self.cfac != "random" else random.choice(defs.FACTION_ORDER)
            st["last"]["crisis_fac"] = self.cfac
            st["last"]["crisis_ult"] = self.cult
            st["last"]["difficulty"] = self.diff
            st.save()
            self.app.switch(BattleScene(self.app, dict(mode="crisis", faction=fac, difficulty=self.diff,
                                                       ult=self.cult)))

    # ------------------------------------------------------------ 导入 / 导出 / 移除
    def _open_import(self):
        if self.overlay is not None:
            return
        self.overlay = ImportOverlay(self._on_imported, self._close_import)
        self.text_input = True

    def _close_import(self):
        self.overlay = None
        self.text_input = False
        self._rebuild_cards()

    def _on_imported(self, res, path):
        """导入成功：清掉该阵营的旧数值覆盖、刷新贴图与列表，并选中新阵营。"""
        ov = self.app.settings.overrides
        factions.clear_overrides(ov, res["id"])
        defs.apply_overrides(ov)
        self.app.settings.save_overrides()
        reset_bank()
        fac = res["id"]
        if self.mode == "versus":
            self.sel[0] = fac
            self.ults[0] = "default"
        else:
            self.cfac = fac
            self.cult = "default"
        self.focus = fac
        self.remove_confirm = 0.0
        self._rebuild_cards()
        try:
            self._ensure_row(0, self._options().index(fac))
        except ValueError:
            pass
        self._rebuild_cards()
        self._sync()
        self._flash(f"已导入阵营「{res['name']}」：{res['units']} 兵种 · {res['ults']} 个大招"
                    + (" · 已替换同名阵营" if res.get("replaced") else ""), (150, 235, 170), 7.0)

    def _on_drop(self, path):
        if not path.lower().endswith(".json"):
            self._flash("请拖入 .json 阵营文件", (255, 150, 120))
            return
        try:
            res = factions.import_file(path, persist=True)
        except factions.FactionError as e:
            self._flash(e.short(3), (255, 130, 110), 8.0)
            return
        except Exception as e:  # pragma: no cover
            self._flash(f"导入失败：{e}", (255, 130, 110), 8.0)
            return
        if self.overlay is not None:
            self._close_import()
        self._on_imported(res, path)

    def _export_focus(self):
        fac = self.focus
        if fac not in defs.FACTIONS:
            return
        try:
            path = factions.export_file(fac)
        except Exception as e:
            self._flash(f"导出失败：{e}", (255, 130, 110))
            return
        self._flash(f"已导出到 factions\\exports\\{os.path.basename(path)}（可直接修改后重新导入）",
                    (170, 220, 255), 7.0)

    def _remove_focus(self):
        fac = self.focus
        info = defs.FACTIONS.get(fac)
        if not info or not info.get("custom"):
            return
        if self.remove_confirm <= 0:
            self.remove_confirm = 2.5
            self._flash(f"再次点击「移除阵营」以确认移除「{info['name']}」（只删除导入数据与存档 JSON）",
                        (255, 190, 140), 4.0)
            return
        self.remove_confirm = 0.0
        ov = self.app.settings.overrides
        factions.clear_overrides(ov, fac)
        ok = factions.unregister(fac, remove_file=True)
        defs.apply_overrides(ov)
        self.app.settings.save_overrides()
        reset_bank()
        if self.mode == "versus":
            for i in range(2):
                if self.sel[i] == fac:
                    self.sel[i] = "light" if i == 0 else "undead"
        if self.cfac == fac:
            self.cfac = "light"
        self.focus = self.sel[0] if self.mode == "versus" else self.cfac
        self.ults = ["default", "default"]
        self.cult = "default"
        self._rebuild_cards()
        self._sync()
        if ok:
            self._flash(f"已移除阵营「{info['name']}」", (255, 190, 140), 5.0)

    # ------------------------------------------------------------ 输入
    def handle(self, ev):
        if ev.type == pygame.DROPFILE:
            self._on_drop(getattr(ev, "file", ""))
            return
        if self.overlay is not None:
            self.overlay.handle(ev)
            return
        for b in self.buttons:
            if b.handle(ev):
                self.app.click()
                return
        for b in self.diff_btns:
            if b.handle(ev):
                self.app.click()
                return
        if self.focus in defs.FACTIONS:
            info = defs.FACTIONS[self.focus]
            if self.exp_btn.handle(ev):
                self.app.click()
                return
            if info.get("custom") and self.rem_btn.handle(ev):
                self.app.click()
                return
        sides = (0, 1) if self.mode == "versus" else (0,)
        for side in sides:
            k = self.pickers[side].handle(ev)
            if k is not None:
                self.app.click()
                if self.mode == "versus":
                    self.ults[side] = k
                else:
                    self.cult = k
                self._sync()
                return
        if ev.type == pygame.MOUSEMOTION:
            self.hover = None
            for side, f, r in self.cards:
                if r.collidepoint(ev.pos):
                    self.hover = (side, f)
                    if f != "random":
                        self.focus = f
        elif ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1:
            for side, f, r in self.cards:
                if r.collidepoint(ev.pos):
                    self.app.click()
                    self.remove_confirm = 0.0
                    if self.mode == "versus":
                        self.sel[side] = f
                    else:
                        self.cfac = f
                    if f != "random":
                        self.focus = f
                    self._sync()
                    return
        elif ev.type == pygame.MOUSEWHEEL:
            side = self._side_at(C.mouse_design())
            if side is None:
                # 指针在别处时也允许滚动当前唯一/默认一侧，操作更顺手
                side = 0 if self.mode == "crisis" else None
            if side is not None:
                self._scroll_side(side, ev.y)
            return
        elif ev.type == pygame.KEYDOWN:
            if ev.key == pygame.K_ESCAPE:
                self._back()
            elif ev.key == pygame.K_RETURN:
                self._start()
            elif ev.key == pygame.K_i:
                self._open_import()
            elif ev.key in (pygame.K_DOWN, pygame.K_UP):
                side = 0 if self.mode == "crisis" else 0
                cur = self.sel[side] if self.mode == "versus" else self.cfac
                opts = self._options()
                idx = (opts.index(cur) if cur in opts else 0) + (1 if ev.key == pygame.K_DOWN else -1)
                idx = max(0, min(len(opts) - 1, idx))
                if self.mode == "versus":
                    self.sel[side] = opts[idx]
                else:
                    self.cfac = opts[idx]
                if opts[idx] != "random":
                    self.focus = opts[idx]
                self._ensure_row(side, idx)
                self._rebuild_cards()
                self._sync()

    def update(self, dt):
        self.t += dt
        if self.flash_t > 0:
            self.flash_t -= dt
        if self.remove_confirm > 0:
            self.remove_confirm -= dt
        if self.overlay is not None:
            self.overlay.update(dt)
        if self.app.audio:
            self.app.audio.update(dt)
        for b in self.diff_btns:
            b.active = b.key == self.diff

    # ------------------------------------------------------------ 绘制
    def draw(self, screen):
        screen.blit(self.bg, (0, 0))
        title = "对战模式 · 选择双方阵营与危机大招" if self.mode == "versus" else "危机模式 · 选择坚守阵营与危机大招"
        blit_text(screen, title, 34, (255, 226, 160), (SW // 2, 50), "center", bold=True, outline=2)
        if self.mode == "versus":
            blit_text(screen, "左方", 22, (220, 220, 230), (190, 94), "center", bold=True)
            blit_text(screen, "右方", 22, (220, 220, 230), (SW - 190, 94), "center", bold=True)
        for side, f, r in self.cards:
            selected = (self.sel[side] == f) if self.mode == "versus" else (self.cfac == f)
            hov = self.hover == (side, f)
            if f == "random":
                col = (170, 170, 190)
                name, motto = "随机阵营", "交给命运"
            else:
                info = defs.FACTIONS[f]
                col = info["color"]
                name, motto = info["name"], info["motto"]
            draw_panel(screen, r, mix((20, 22, 30), col, 0.12 if not selected else 0.3),
                       lighten(col, 0.3) if selected else mix((70, 70, 80), col, 0.4), 235, 12)
            if selected:
                g = glow(mul(col, 0.35 + 0.1 * math.sin(self.t * 4)), C.px(60))
                dd.blit(screen, g, (r.x - 16, r.centery - 60), pygame.BLEND_ADD)
            if f != "random":
                em = bank().emblem(f, 54)
                dd.blit(screen, em, (r.x + 12, r.centery - 27))
                if info.get("custom"):
                    blit_text(screen, "导入", 12, (150, 220, 255), (r.right - 8, r.y + 6), "topright", bold=True)
            else:
                blit_text(screen, "?", 42, col, (r.x + 40, r.centery), "center", bold=True)
            blit_text(screen, clip(name, 9), 22 if not hov else 24, lighten(col, 0.3), (r.x + 80, r.y + 10),
                      bold=True, shadow=True)
            blit_text(screen, clip(motto, 16), 14, (170, 176, 190), (r.x + 82, r.y + 44))
        self._draw_list_hints(screen)
        sides = (0, 1) if self.mode == "versus" else (0,)
        for side in sides:
            self.pickers[side].draw(screen, self.t)
        self._draw_preview(screen)
        if self.mode == "versus":
            a, b = self.sel
            na = defs.FACTIONS[a]["short"] if a in defs.FACTIONS else "随机"
            nb = defs.FACTIONS[b]["short"] if b in defs.FACTIONS else "随机"
            blit_text(screen, f"{clip(na, 8)}  VS  {clip(nb, 8)}", 26, (255, 230, 170), (SW // 2, SH - 104),
                      "center", bold=True, outline=2)
        else:
            r = pygame.Rect(SW - 340, 110, 300, 680)
            blit_text(screen, "难度", 22, (220, 220, 230), (r.centerx, 140), "center", bold=True)
            for b in self.diff_btns:
                b.draw(screen, self.t)
            y = 380
            blit_text(screen, "最佳纪录", 20, (255, 210, 120), (r.x + 10, y), bold=True)
            bw = self.app.settings["best_waves"]
            f = self.cfac if self.cfac != "random" else None
            for i, (k, d) in enumerate(defs.CRISIS_DIFFICULTY.items()):
                v = bw.get(f"{f}_{k}", 0) if f else "-"
                blit_text(screen, f"{d['name']}：{v} 波", 18, (210, 214, 226), (r.x + 20, y + 34 + i * 28))
            rules = ["虚空天灾从右侧裂隙无尽涌出，", "每波开始时灾厄之盘决定变异，", "每5波出现首领，每10波虚空之主降临。",
                     "核心被摧毁即失败。", "核心危急时可反复发动危机大招", f"（冷却{int(defs.CRISIS_ULT_CD)}秒）。"]
            for i, s in enumerate(rules):
                blit_text(screen, s, 15, (170, 176, 190), (r.x + 10, y + 140 + i * 24))
        for b in self.buttons:
            b.draw(screen, self.t)
        lae = factions.load_errors()
        if lae and self.overlay is None:
            blit_text(screen, f"注意：{len(lae)} 个阵营 JSON 加载失败（按 I 打开导入界面查看目录）", 13,
                      (255, 170, 130), (40, SH - 20))
        if self.flash_t > 0:
            box = pygame.Rect(40, SH - 118, SW - 80, 34)
            draw_panel(screen, box, (18, 20, 28), mix((70, 70, 80), self.flash_col, 0.4), 235, 8)
            blit_text(screen, clip(self.flash, 78), 15, self.flash_col, (box.centerx, box.centery), "center",
                      bold=True, outline=1)
        if self.overlay is not None:
            self.overlay.draw(screen)

    def _draw_list_hints(self, screen):
        sides = (0, 1) if self.mode == "versus" else (0,)
        n = len(self._options())
        for side in sides:
            x = 40 if side == 0 else SW - 340
            if self.scroll[side] > 0:
                blit_text(screen, "▲", 12, (210, 200, 160), (x + 290, LIST_Y - 10), "topright")
            if self.scroll[side] + VISIBLE < n:
                blit_text(screen, "▼", 12, (210, 200, 160), (x + 290, LIST_Y + VISIBLE * ROW_H - 6), "topright")
            if n > VISIBLE:
                blit_text(screen, f"阵营 {self.scroll[side] + 1}-{min(n, self.scroll[side] + VISIBLE)}/{n}",
                          12, (150, 156, 172), (x + 300, 578), "topright")

    def _draw_preview(self, screen):
        f = self.focus
        if f not in defs.FACTIONS:
            return
        info = defs.FACTIONS[f]
        col = info["color"]
        x0 = 370
        w = SW - 740
        r = pygame.Rect(x0, 110, w, 624)
        draw_panel(screen, r, (16, 18, 26), mix((70, 70, 80), col, 0.5), 230, 14)
        em = bank().emblem(f, 90)
        dd.blit(screen, em, (r.x + 20, r.y + 16))
        blit_text(screen, clip(info["name"], 10), 34, lighten(col, 0.3), (r.x + 126, r.y + 20), bold=True, shadow=True)
        blit_text(screen, clip(info["desc"], 46), 16, (210, 214, 226), (r.x + 128, r.y + 68))
        if info.get("custom"):
            blit_text(screen, "导入阵营", 13, (140, 210, 255), (r.x + 128, r.y + 92), bold=True)
        # 导出/移除按钮
        if info.get("custom"):
            self.exp_btn.label = "导出 JSON"
            self.rem_btn.label = "移除阵营"
            self.exp_btn.draw(screen, self.t)
            self.rem_btn.draw(screen, self.t)
        else:
            self.exp_btn.label = "导出模板"
            self.exp_btn.draw(screen, self.t)
        y = r.y + 114
        for label, (nm, desc) in (("被动", info["passive"]), ("法术", info["spell"])):
            lr = blit_text(screen, f"【{label}】{clip(nm, 9)}", 16, lighten(col, 0.4), (r.x + 24, y), bold=True)
            blit_text(screen, clip(desc, 34), 14, (190, 196, 210), (max(r.x + 196, lr.right + 12), y + 2))
            y += 27
        blit_text(screen, "【危机大招】" + ("三选一 · ★ 为未选择时的默认大招" if len(defs.ults_of(f)) > 1
                                       else "该阵营只有一个危机大招"), 16, (255, 200, 120), (r.x + 24, y), bold=True)
        y += 26
        for k in defs.ults_of(f):
            u = defs.ULTS[k]
            lr = blit_text(screen, clip(ult_label(k), 12), 15,
                           (255, 226, 170) if u["default"] else lighten(col, 0.45), (r.x + 36, y), bold=True)
            cr = blit_text(screen, f"〔{u['cat']}〕", 14, (230, 170, 120), (r.x + 190, y + 1), bold=True)
            blit_text(screen, clip(u["short"], 38), 14, (190, 196, 210), (cr.right + 4, y + 1))
            y += 24
        y += 6
        dd.line(screen, mix((60, 60, 70), col, 0.4), (r.x + 20, y), (r.right - 20, y), 1)
        y += 10
        roles = ["m1", "r1", "t2a", "t2b", "t3", "t4"]
        cw = (w - 40) // 2
        for i, role in enumerate(roles):
            key = info["roles"].get(role)
            if key not in defs.UNITS:
                continue
            u = defs.UNITS[key]
            cx = r.x + 20 + (i % 2) * cw
            cy = y + (i // 2) * 104
            box = pygame.Rect(cx, cy, cw - 10, 98)
            dd.rect(screen, (24, 26, 36), box, border_radius=10)
            dd.rect(screen, mix((50, 50, 60), col, 0.3), box, 1, border_radius=10)
            por = bank().portrait(key, (f, False), 70)
            dd.blit_center(screen, por, (cx + 46, cy + 49))
            blit_text(screen, clip(u["name"], 9), 18, lighten(col, 0.4), (cx + 92, cy + 6), bold=True)
            blit_text(screen, f"{TIER_NAME.get(u['tier'], '')} " + "★" * u["tier"], 13, (255, 210, 110),
                      (cx + 92 + 104, cy + 10))
            a = u["atk"]
            stats = f"生命 {u['hp']:.0f}  攻击 {a['dmg']:.0f}/{a['cd']:.2f}s  射程 {a['range']}"
            if u["squad"] > 1:
                stats += f"  ×{u['squad']}"
            blit_text(screen, stats, 13, (200, 204, 216), (cx + 92, cy + 32))
            for j, line in enumerate(wrap(u.get("desc", ""), 21)[:2]):
                blit_text(screen, line, 13, (160, 166, 182), (cx + 92, cy + 54 + j * 18))
