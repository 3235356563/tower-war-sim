"""界面：弹珠台、顶部战况面板、全局缩略图、横幅、播报与单位信息卡。

全部使用设计坐标（1600x900）布局，经 dd/common 换算后按当前分辨率原生绘制。
"""
import math

import pygame

from sim import defs
from sim import plinko as PK
from sim.defs import WORLD_W, WORLD_H, UNITS
from . import common as C
from . import dd
from .common import (SW, SH, TOP_H, VIEW, glow, text, blit_text, text_size, mix, mul, lighten, darken,
                     fmt_time, ease_out, ease_back, vgradient)
from .sprites import bank, palk_for
from .ui import draw_panel
from .fx import pillar_sprite

ROMAN = ["", "Ⅰ", "Ⅱ", "Ⅲ", "Ⅳ", "Ⅴ"]
ADD = pygame.BLEND_ADD


def fac_info(fac):
    return defs.FACTIONS[fac] if fac in defs.FACTIONS else defs.VOID


def _glow_at(screen, color, radius_d, center_d):
    g = glow(color, max(2, C.px(radius_d)))
    dd.blit_center(screen, g, center_d, ADD)


def _pack_tokens(tokens, size, max_w, bold=True):
    """把若干词组贪心拼成多行：完整显示、绝不省略。

    导入阵营的“成长/大招”名字可能比内置阵营长，双方文字会在中间撞在一起；
    这里按词组断行（不拆开“强化Lv3 +12%”这类数值），单个词组仍超宽时再按字硬切。
    """
    out, cur = [], ""
    for tk in tokens:
        tk = str(tk).strip()
        while tk and text_size(tk, size, bold)[0] > max_w and len(tk) > 1:
            cut = tk
            while len(cut) > 1 and text_size(cut, size, bold)[0] > max_w:
                cut = cut[:-1]
            if cur:
                out.append(cur)
                cur = ""
            out.append(cut)
            tk = tk[len(cut):].strip()
        if not tk:
            continue
        cand = tk if not cur else cur + " " + tk
        if text_size(cand, size, bold)[0] <= max_w:
            cur = cand
        else:
            if cur:
                out.append(cur)
            cur = tk
    if cur:
        out.append(cur)
    return out or [""]


# ================================================================ 弹珠台
class BoardView:
    def __init__(self, rect, match, team, calamity=False):
        self.rect = pygame.Rect(rect)
        self.match = match
        self.team = team
        self.board = match.boards[team]
        self.calamity = calamity
        w = match.world
        if calamity:
            self.pal = bank().palette("void")
            self.fac = "void"
            self.palk = ("void", False)
        else:
            pk = palk_for(w, team)
            self.pal = bank().palette(*pk)
            self.palk = pk
            self.fac = w.teams[team].faction
        self.col = self.pal["p"]
        self.static = self._build_static()
        self.slot_key = None
        self.slot_surf = None
        self.popups = []
        self.beams = []
        self.sparkles = []

    def _build_static(self):
        W, H = PK.W, PK.H
        s = dd.surface(W, H)
        top = mix((16, 18, 26), self.col, 0.10)
        s.blit(vgradient(C.px(W), C.px(H), top, (10, 11, 16)), (0, 0))
        for x in range(0, W, 16):
            dd.line(s, (20, 22, 30), (x, 30), (x, PK.DIV_TOP), 1)
        dd.line(s, mul(self.col, 0.45), (40, PK.EMIT_Y), (W - 40, PK.EMIT_Y), 2)
        for px_, py_ in PK.PEGS:
            dd.circle(s, (70, 76, 92), (px_, py_), PK.PEG_R + 1)
            dd.circle(s, (150, 158, 178), (px_ - 1, py_ - 1), 2)
        for k in range(1, PK.NSLOTS):
            x = k * PK.SLOT_W
            dd.line(s, (110, 116, 136), (x, PK.DIV_TOP), (x, H), 3)
            dd.circle(s, (150, 156, 176), (x, PK.DIV_TOP), 2)
        dd.line(s, mul(self.col, 0.6), (0, PK.DIV_TOP - 4), (W, PK.DIV_TOP - 4), 1)
        frame = dd.surface(W, H, pygame.SRCALPHA)
        dd.rect(frame, (*self.col, 255), (0, 0, W, H), 2, border_radius=10)
        dd.rect(frame, (*darken(self.col, 0.5), 255), (3, 3, W - 6, H - 6), 1, border_radius=8)
        s.blit(frame, (0, 0))
        return s

    def _slot_label(self, si):
        m = self.match
        if self.calamity:
            sl = defs.CALAMITY_SLOTS[si]
            return sl["label"], False, sl["kind"]
        sl = defs.SLOTS[si]
        locked = sl["unlock"] > m.stage
        return sl["label"], locked, sl["kind"]

    def _build_slots(self):
        W, H = PK.W, PK.H
        SH_ = H - PK.DIV_TOP
        surf = dd.surface(W, SH_, pygame.SRCALPHA)
        roles = defs.FACTIONS[self.fac]["roles"] if self.fac in defs.FACTIONS else {}
        bk = bank()
        for si in range(PK.NSLOTS):
            x0 = si * PK.SLOT_W
            cx = (si + 0.5) * PK.SLOT_W
            label, locked, kind = self._slot_label(si)
            rect = pygame.Rect(int(x0 + 3), 2, int(PK.SLOT_W) - 5, SH_ - 4)
            rare = si in (0, 9)
            bgc = mix((22, 24, 34), self.col, 0.22 if rare else 0.12)
            dd.rect(surf, (*bgc, 230), rect, border_radius=6)
            icon = None
            if self.calamity:
                icon = bk.icon(kind, 26, (230, 120, 255) if kind != "calm" else (150, 160, 190))
            else:
                sl = defs.SLOTS[si]
                if kind == "unit":
                    items = sl["units"]
                    if len(items) == 1:
                        icon = bk.portrait(roles[items[0][0]], self.palk, 28)
                    else:
                        a = bk.portrait(roles[items[0][0]], self.palk, 22)
                        b = bk.portrait(roles[items[1][0]], self.palk, 22)
                        iw, ih = C.px(36), C.px(28)
                        icon = pygame.Surface((iw, ih), pygame.SRCALPHA)
                        icon.blit(a, (0, ih - a.get_height()))
                        icon.blit(b, (iw - b.get_width(), ih - b.get_height()))
                elif kind == "spell":
                    icon = bk.icon("spell", 26, self.col)
                elif kind == "upgrade":
                    icon = bk.icon("upgrade", 26, (255, 210, 100))
                elif kind == "multi":
                    icon = bk.icon("multi", 26, lighten(self.col, 0.3))
            if icon is not None:
                if locked:
                    icon = icon.copy()
                    icon.fill((90, 90, 90, 255), special_flags=pygame.BLEND_RGBA_MULT)
                dd.blit_anchor(surf, icon, (cx, 30), "midbottom")
            if not self.calamity:
                sl = defs.SLOTS[si]
                if kind == "unit":
                    tot = sum(n for _, n in sl["units"])
                    if tot > 1 and len(sl["units"]) == 1:
                        blit_text(surf, f"×{tot}", 11, (255, 236, 170), (cx + 14, 30), "bottomright", bold=True,
                                  outline=1)
            col = (150, 150, 160) if locked else (lighten(self.col, 0.55) if rare else (225, 228, 236))
            blit_text(surf, label, 12, col, (cx, 46), "center", bold=True)
            if locked:
                lk = bk.icon("lock", 14, (200, 200, 210))
                dd.blit(surf, lk, (rect.right - 15, rect.y + 1))
                blit_text(surf, ROMAN[defs.SLOTS[si]['unlock']], 11, (255, 200, 110), (rect.x + 3, rect.y + 1),
                          "topleft", bold=True, outline=1)
        return surf

    def outcome_text(self, si, locked):
        if self.calamity:
            return defs.CALAMITY_SLOTS[si]["label"] + "！", (230, 120, 255)
        sl = defs.SLOTS[si]
        roles = defs.FACTIONS[self.fac]["roles"]
        f = defs.FACTIONS[self.fac]
        if locked:
            items = sl.get("fb", [("m1", 1)])
            names = "、".join(UNITS[roles[r]]["name"] for r, n in items)
            return f"未解锁 → {names}", (180, 180, 190)
        k = sl["kind"]
        if k == "unit":
            parts = []
            for r, n in sl["units"]:
                u = UNITS[roles[r]]
                c = n * u["squad"]
                parts.append(u["name"] + (f"×{c}" if c > 1 else ""))
            tier = max(UNITS[roles[r]]["tier"] for r, n in sl["units"])
            col = (255, 220, 120) if tier >= 4 else (200, 230, 255) if tier >= 3 else (235, 238, 245)
            return " ".join(parts), col
        if k == "spell":
            ts = self.match.world.teams[self.team]
            nm = getattr(ts, "spell_name", "") or f["spell"][0]
            return nm + "！", lighten(self.col, 0.4)
        if k == "upgrade":
            if not self.match.upgrade_ok[self.team]:
                return f"强化已满 → {UNITS[roles['m1']]['name']}", (196, 190, 170)
            lv = self.match.world.teams[self.team].level
            gain = (defs.upgrade_bonus(lv) - defs.upgrade_bonus(lv - 1)) * 100
            return f"强化 Lv{lv} +{gain:.1f}%", (255, 215, 110)
        if k == "multi":
            return "分裂 +2", lighten(self.col, 0.5)
        return "", (255, 255, 255)

    def update(self, dt):
        b = self.board
        for si, ball in b.lands:
            locked = (not self.calamity) and defs.SLOTS[si]["unlock"] > self.match.stage
            s, col = self.outcome_text(si, locked)
            self.popups.append([si, s, col, 0.0])
            self.beams.append([si, 0.0, col])
        b.lands.clear()
        for ball in b.drops:
            self.sparkles.append([ball.x, PK.EMIT_Y, 0.0])
        b.drops.clear()
        for x, y in b.kick_fx:
            self.sparkles.append([x, y, 0.0])
        b.kick_fx.clear()
        b.hits.clear()
        for p in self.popups:
            p[3] += dt
        self.popups = [p for p in self.popups if p[3] < 1.6]
        if len(self.popups) > 4:
            self.popups = self.popups[-4:]
        for p in self.beams:
            p[1] += dt
        self.beams = [p for p in self.beams if p[1] < 0.7]
        for p in self.sparkles:
            p[2] += dt
        self.sparkles = [p for p in self.sparkles if p[2] < 0.5]

    def draw(self, screen, t, skip_static=False):
        r = self.rect
        b = self.board
        ox, oy = r.topleft
        if not skip_static:
            dd.blit(screen, self.static, (ox, oy))
            key = (self.match.stage, self.match.world.teams[self.team].level if not self.calamity else 0, C.S)
            if key != self.slot_key:
                self.slot_key = key
                self.slot_surf = self._build_slots()
            dd.blit(screen, self.slot_surf, (ox, oy + PK.DIV_TOP))
        col = self.col
        # 槽位闪光与落槽光柱
        for si in range(PK.NSLOTS):
            f = b.slot_flash[si]
            if f > 0:
                _glow_at(screen, mul(col, f * 0.9), 30, (ox + (si + 0.5) * PK.SLOT_W, oy + PK.H - 12))
        for si, bt, c in self.beams:
            f = 1 - bt / 0.7
            beam = pillar_sprite(mul(c, 0.55 * f), C.px(PK.SLOT_W * 1.3), C.px(PK.H - 30))
            bx, by = C.pt(ox + (si + 0.5) * PK.SLOT_W, oy + PK.H)
            screen.blit(beam, (bx - beam.get_width() // 2, by - beam.get_height()), special_flags=ADD)
        # 钉子发光
        g = b.peg_glow
        seq = []
        gc = lighten(col, 0.2)
        gr = max(2, C.px(10))
        for i, v in enumerate(g):
            if v > 0.05:
                px_, py_ = PK.PEGS[i]
                gs = glow(mul(gc, min(1.0, v)), gr)
                cx, cy = C.pt(ox + px_, oy + py_)
                seq.append((gs, (cx - gs.get_width() // 2, cy - gs.get_height() // 2), None, ADD))
        if seq:
            screen.blits(seq, doreturn=False)
        # 发射器
        ex = ox + b.emit_x
        ey = oy + PK.EMIT_Y
        _glow_at(screen, mul(col, 0.8 + 0.2 * math.sin(t * 6)), 18, (ex, ey))
        dd.polygon(screen, lighten(col, 0.3), [(ex - 9, ey - 6), (ex + 9, ey - 6), (ex, ey + 7)])
        dd.circle(screen, (255, 255, 255), (ex, ey - 4), 3)
        for sx, sy, st in self.sparkles:
            f = 1 - st / 0.5
            _glow_at(screen, mul((255, 255, 255), f), 14 * f + 3, (ox + sx, oy + sy))
        # 小球
        bc = lighten(col, 0.35)
        for ball in b.balls:
            tr = ball.trail
            n = len(tr)
            for i in range(1, n):
                k = i / n
                dd.line(screen, mul(bc, 0.25 + 0.5 * k), (ox + tr[i - 1][0], oy + tr[i - 1][1]),
                        (ox + tr[i][0], oy + tr[i][1]), max(0.6, 4 * k))
            bx = ox + ball.x
            by = oy + ball.y
            _glow_at(screen, mul(bc, 0.75), 16, (bx, by))
            dd.circle(screen, bc, (bx, by), PK.BALL_R)
            dd.circle(screen, (255, 255, 255), (bx - 1.5, by - 1.5), 2)
            if ball.extra:
                dd.circle(screen, (255, 230, 120), (bx, by), PK.BALL_R + 2, 1)
        # 弹出文字（新的在下，旧的被顶上去）
        n = len(self.popups)
        for i, (si, s, c, pt_) in enumerate(self.popups):
            f = pt_ / 1.6
            y = oy + PK.DIV_TOP - 8 - ease_out(min(1.0, pt_ * 2)) * 30 - f * 12 - (n - 1 - i) * 22
            x = ox + (si + 0.5) * PK.SLOT_W
            x = max(ox + 60, min(ox + PK.W - 60, x))
            surf = text(s, 16 if len(s) < 8 else 14, c, True, outline=2, ocolor=(8, 8, 12))
            surf.set_alpha(int(255 * min(1.0, (1 - f) * 3)))
            dd.blit_center(screen, surf, (x, y))
            surf.set_alpha(255)
        # 标题
        info = fac_info(self.fac)
        name = ("灾厄之盘" if self.calamity else info["short"] + " · 出兵台")
        em = bank().emblem(self.fac, 22, self.palk[1] if not self.calamity else False)
        if self.team == 0:
            dd.blit(screen, em, (ox + 8, oy + 30))
            blit_text(screen, name, 13, lighten(col, 0.4), (ox + 34, oy + 41), "midleft", bold=True, outline=1)
        else:
            dd.blit(screen, em, (ox + PK.W - 30, oy + 30))
            blit_text(screen, name, 13, lighten(col, 0.4), (ox + PK.W - 36, oy + 41), "midright", bold=True, outline=1)
        surge = getattr(self.match, "surge_t", None)
        if surge is not None and not self.calamity and surge[self.team] > 0:
            k = 0.5 + 0.5 * math.sin(t * 8)
            s = f"反攻号角 · 出兵×2 · {int(surge[self.team]) + 1}s"
            c2 = (255, int(120 + 80 * k), 80)
            if self.team == 0:
                blit_text(screen, s, 13, c2, (ox + PK.W - 12, oy + 41), "midright", bold=True, outline=1)
            else:
                blit_text(screen, s, 13, c2, (ox + 12, oy + 41), "midleft", bold=True, outline=1)


# ================================================================ 顶部面板
class TopHUD:
    def __init__(self, match, renderer):
        self.match = match
        self.renderer = renderer
        self.crisis = match.mode == "crisis"
        self.boards = [BoardView((8, 6, PK.W, PK.H), match, 0),
                       BoardView((SW - 8 - PK.W, 6, PK.W, PK.H), match, 1, calamity=self.crisis)]
        self.center = pygame.Rect(8 + PK.W + 8, 6, SW - 2 * (16 + PK.W), PK.H)
        self.bg = self._build_bg()
        self._comp = None            # 顶栏静态合成（渐变底 + 两块弹珠台底图 + 槽位面板）
        self._comp_key = None
        self.hp_disp = [1.0, 1.0]
        self.hp_lag = [1.0, 1.0]

    def rescale(self):
        """渲染分辨率改变：重建预渲染的面板与弹珠台底图（弹珠、弹出文字等状态保留）。"""
        self.bg = self._build_bg()
        for b in self.boards:
            b.static = b._build_static()
            b.slot_key = None
        self._comp = None
        self._comp_key = None

    def _build_bg(self):
        s = vgradient(C.px(SW), C.px(TOP_H), (16, 18, 26), (8, 9, 13))
        for i in range(3):
            dd.rect(s, mix((60, 50, 30), (200, 170, 100), i / 2), (0, TOP_H - 1 - i, SW, 1))
        return s

    def update(self, dt):
        for b in self.boards:
            b.update(dt)
        w = self.match.world
        for team in (0, 1):
            c = w.teams[team].core
            f = max(0.0, c.hp / c.max_hp) if c and c.alive else 0.0
            if self.crisis and team == 1:
                f = 1.0
            self.hp_disp[team] = f
            # 白色拖尾：显示刚刚损失的血量，随后缓慢收回到真实血量
            if self.hp_lag[team] > f:
                self.hp_lag[team] = max(f, self.hp_lag[team] - dt * 0.3)
            else:
                self.hp_lag[team] = f

    def _slot_key(self, b):
        return (self.match.stage, self.match.world.teams[b.team].level if not b.calamity else 0, C.S)

    def _composite_bg(self):
        """顶栏静态部分合成到一张图：每帧只贴一次，而不是逐块贴 5 次（像素完全相同）。"""
        keys = tuple(self._slot_key(b) for b in self.boards)
        key = (keys, id(self.bg))
        if self._comp is not None and key == self._comp_key:
            return self._comp
        for b in self.boards:
            k = self._slot_key(b)
            if k != b.slot_key or b.slot_surf is None:
                b.slot_key = k
                b.slot_surf = b._build_slots()
        comp = self.bg.copy()
        for b in self.boards:
            dd.blit(comp, b.static, b.rect.topleft)
            dd.blit(comp, b.slot_surf, (b.rect.x, b.rect.y + PK.DIV_TOP))
        self._comp = comp
        self._comp_key = key
        return comp

    def draw(self, screen, t):
        screen.blit(self._composite_bg(), (0, 0))
        for b in self.boards:
            b.draw(screen, t, skip_static=True)
        self._draw_center(screen, t)

    def _team_block(self, screen, team, rect, t):
        m = self.match
        w = m.world
        ts = w.teams[team]
        fac = ts.faction
        info = fac_info(fac)
        alt = team == 1 and w.teams[0].faction == fac
        pal = bank().palette(fac, alt)
        col = pal["p"]
        right = team == 1
        x0, y0, ww, hh = rect
        em = bank().emblem(fac, 58, alt)
        ex = x0 + 4 if not right else x0 + ww - 62
        if ts.crisis_t > 0:
            _glow_at(screen, mul((255, 60, 40), 0.6 + 0.4 * math.sin(t * 8)), 44, (ex + 29, y0 + 29))
        dd.blit(screen, em, (ex, y0))
        nx = ex + 68 if not right else ex - 8
        anc = "topleft" if not right else "topright"
        blit_text(screen, info["name"], 22, lighten(col, 0.3), (nx, y0 - 2), anc, bold=True, shadow=True)
        blit_text(screen, info["motto"], 12, (150, 156, 170), (nx, y0 + 28), anc)
        # 核心血条：填充使用真实血量（与危机判定完全一致），白色拖尾仅表示刚损失的血量
        bw = ww - 8
        bx = x0 + 4
        by = y0 + 66
        bh = 18
        rift = self.crisis and team == 1
        core = ts.core
        thr = defs.CRISIS_THRESHOLD
        dd.rect(screen, (8, 8, 12), (bx - 2, by - 2, bw + 4, bh + 4), border_radius=5)
        dd.rect(screen, (40, 36, 40), (bx, by, bw, bh), border_radius=4)
        if rift:
            f = 1.0
        else:
            f = max(0.0, core.hp / core.max_hp) if core.alive else 0.0
        lag = max(f, self.hp_lag[team])
        wf = bw * f
        wl = bw * lag
        if right:
            lr = (bx + bw - wl, by, wl, bh)
            fr = (bx + bw - wf, by, wf, bh)
        else:
            lr = (bx, by, wl, bh)
            fr = (bx, by, wf, bh)
        if wl - wf > 0.5:
            dd.rect(screen, (226, 226, 234), lr, border_radius=4)
        hc = col if (rift or f >= thr) else mix((255, 60, 40), col, 0.3 + 0.3 * math.sin(t * 8))
        if wf > 0.5:
            dd.rect(screen, hc, fr, border_radius=4)
            dd.rect(screen, lighten(hc, 0.4), (fr[0], fr[1], fr[2], bh / 3), border_radius=4)
        # 文字避开红线：左方靠右显示，右方靠左显示
        if rift:
            label = "裂隙 · 不可摧毁"
            lx = bx + bw / 2
        else:
            label = f"{int(max(0, core.hp))}/{int(core.max_hp)}  {f * 100:.0f}%"
            lx = bx + bw * (0.68 if not right else 0.32)
        blit_text(screen, label, 13, (255, 255, 255), (lx, by + bh / 2), "center", bold=True, outline=1)
        # 危机红线：画在最上层；就绪=亮红，已触发/冷却中=灰色
        if not rift:
            mk = bx + bw * thr if not right else bx + bw - bw * thr
            armed = (ts.ult_cd <= 0) if self.crisis else (not ts.crisis_used)
            if armed:
                k = 0.75 + 0.25 * math.sin(t * 5)
                lc = (255, int(70 + 50 * k), int(60 + 30 * k))
            else:
                lc = (120, 120, 128)
            dd.line(screen, (10, 8, 10), (mk, by - 6), (mk, by + bh + 5), 4)
            dd.line(screen, lc, (mk, by - 6), (mk, by + bh + 5), 2)
            dd.polygon(screen, lc, [(mk - 5, by - 9), (mk + 5, by - 9), (mk, by - 3)])
            dd.polygon(screen, lc, [(mk - 5, by + bh + 8), (mk + 5, by + bh + 8), (mk, by + bh + 2)])
            # 核心状态标签（护盾/无敌/能量护盾）放在血条上方，避免遮挡红线
            tags = []
            if core.alive and w.core_shielded(team):
                tags.append(("◆护卫塔护盾", (140, 200, 255)))
            if core.invuln_t > 0:
                tags.append(("★无敌", (255, 220, 120)))
            if core.absorb > 0:
                tags.append((f"能量护盾 {int(core.absorb)}", (120, 230, 255)))
            tx = bx + bw if not right else bx
            for s, c in tags:
                rr = blit_text(screen, s, 12, c, (tx, by - 12), "midright" if not right else "midleft", bold=True,
                               outline=1)
                tx = rr.left - 10 if not right else rr.right + 10
        # 护卫塔与统计
        sy = by + bh + 8
        if not rift:
            gx = bx if not right else bx + bw
            for i, g in enumerate(ts.guards):
                gr = pygame.Rect(0, 0, 20, 22)
                if right:
                    gr.topright = (gx - i * 26, sy)
                else:
                    gr.topleft = (gx + i * 26, sy)
                c = col if g.alive else (70, 70, 74)
                dd.polygon(screen, c, [(gr.centerx - 6, gr.bottom), (gr.centerx + 6, gr.bottom),
                                       (gr.centerx + 4, gr.top + 6), (gr.centerx - 4, gr.top + 6)])
                dd.polygon(screen, lighten(c, 0.3), [(gr.centerx - 6, gr.top + 7), (gr.centerx + 6, gr.top + 7),
                                                     (gr.centerx, gr.top)])
                if not g.alive:
                    dd.line(screen, (255, 80, 60), gr.topleft, gr.bottomright, 3)
                    dd.line(screen, (255, 80, 60), gr.topright, gr.bottomleft, 3)
                else:
                    pf = g.hp / g.max_hp
                    dd.rect(screen, (20, 20, 24), (gr.x, gr.bottom + 2, gr.w, 3))
                    dd.rect(screen, c, (gr.x, gr.bottom + 2, gr.w * pf, 3))
        toks = [f"兵力 {w.counts[team]}", f"击杀 {ts.stats['kills']}"]
        if ts.progression:
            pname = ts.progression.get("name") or "成长"
            toks.append(f"{pname} {ts.faction_pct:.0f}%")
        if not rift:
            cap = defs.upgrade_cap()
            full = "(满)" if cap is not None and ts.level >= cap else ""
            toks.append(f"强化Lv{ts.level} +{ts.upg * 100:.0f}%{full}")
        elif hasattr(m, "void_adapt"):
            adapt = m.void_adapt()
            if adapt > 1.005:
                toks.append(f"虚空适应 +{(adapt - 1) * 100:.0f}%")
        sx = bx + (54 if not right else bw - 54)
        if rift:
            sx = bx + (0 if not right else bw)
        badge, bcol = "", (0, 0, 0)
        if not rift:
            un = defs.ULTS[ts.ult]["name"] if ts.ult in defs.ULTS else "危机大招"
            if ts.crisis_t > 0:
                badge, bcol = f"危机爆发中 · {un}！", (255, 110, 90)
            elif self.crisis:
                if ts.ult_cd > 0:
                    badge, bcol = f"「{un}」冷却中 {int(ts.ult_cd) + 1}秒（红线暂不生效）", (170, 160, 160)
                else:
                    badge, bcol = f"「{un}」就绪：血量跌破红线即发动", (255, 170, 140)
            elif ts.crisis_used:
                badge, bcol = f"已发动「{un}」（每局一次）", (170, 130, 120)
            else:
                badge, bcol = f"红线大招 · {un}", (235, 214, 170)
        # 战况完整显示：按各自区块宽度折行（必要时缩字号），绝不用省略号
        bw_ = bx + (0 if not right else bw)
        stats_w = max(96, ww - 62)
        badge_w = max(96, ww - 12)
        y0s = sy + 4
        bottom = self.center.bottom - 6
        rows, lh = [], 16
        for sz in (13, 12, 11):
            lh = sz + 3
            rws = [(ln, (215, 220, 232), sz, sx, False) for ln in _pack_tokens(toks, sz, stats_w)]
            if badge:
                rws += [(ln, bcol, sz, bw_, True)
                        for ln in _pack_tokens(badge.split(" "), sz, badge_w)]
            rows = rws
            if y0s + len(rws) * lh <= bottom or sz == 11:
                break
        for i, (ln, colr, sz, lx, is_badge) in enumerate(rows):
            blit_text(screen, ln, sz, colr, (lx, y0s + i * lh),
                      "topleft" if not right else "topright", bold=True, outline=1 if is_badge else 0)

    def _draw_center(self, screen, t):
        m = self.match
        r = self.center
        draw_panel(screen, r, (18, 20, 30), (90, 84, 64), 245, 12)
        cx = r.centerx
        if self.crisis:
            title = f"危机模式 · {defs.CRISIS_DIFFICULTY[m.difficulty]['name']}"
            blit_text(screen, title, 15, (230, 150, 255), (cx, r.y + 8), "midtop", bold=True)
            blit_text(screen, f"第 {m.wave} 波", 30, (255, 236, 200), (cx, r.y + 26), "midtop", bold=True, shadow=True)
            nxt = max(0.0, m.next_wave - m.t) if m.phase == "battle" else 0
            blit_text(screen, f"下一波 {fmt_time(nxt)}   坚守 {fmt_time(m.t)}", 14, (200, 205, 220), (cx, r.y + 66),
                      "midtop", bold=True)
            if m.wave_mods:
                xs = cx - (len(m.wave_mods) * 30) // 2
                for i, k in enumerate(sorted(m.wave_mods)):
                    ic = bank().icon(k, 24, (230, 120, 255))
                    dd.blit(screen, ic, (xs + i * 30, r.y + 88))
        else:
            info = defs.STAGES[m.stage - 1]
            blit_text(screen, fmt_time(m.t), 30, (255, 240, 210), (cx, r.y + 4), "midtop", bold=True, shadow=True)
            blit_text(screen, f"{info[1]} · {info[2]}", 15, (255, 210, 120), (cx, r.y + 42), "midtop", bold=True)
            pw = 300
            px_ = cx - pw // 2
            py_ = r.y + 66
            dd.rect(screen, (30, 30, 40), (px_, py_, pw, 8), border_radius=4)
            total = defs.STAGES[-1][0] + 60
            f = min(1.0, m.t / total)
            if f > 0:
                dd.rect(screen, (255, 200, 90), (px_, py_, pw * f, 8), border_radius=4)
            for i, st in enumerate(defs.STAGES):
                mx = px_ + pw * st[0] / total
                reached = m.stage > i
                dd.circle(screen, (255, 220, 120) if reached else (90, 90, 100), (mx, py_ + 4), 6)
                blit_text(screen, ROMAN[i + 1], 10, (20, 20, 20) if reached else (200, 200, 200), (mx, py_ + 4),
                          "center", bold=True)
            nt = m.next_stage_t()
            if nt is not None:
                blit_text(screen, f"下一阶段 {fmt_time(nt - m.t)}", 12, (170, 175, 190), (cx, py_ + 14), "midtop")
            elif m.t > defs.SUDDEN_DEATH_T:
                blit_text(screen, "终焉：核心正在崩解", 12, (255, 110, 90), (cx, py_ + 14), "midtop", bold=True)
            else:
                blit_text(screen, f"终焉倒计时 {fmt_time(defs.SUDDEN_DEATH_T - m.t)}", 12, (255, 160, 120),
                          (cx, py_ + 14), "midtop")
        bw = (r.w - 40) // 2 - 70
        self._team_block(screen, 0, (r.x + 12, r.y + 104, bw + 40, 140), t)
        self._team_block(screen, 1, (r.right - 12 - bw - 40, r.y + 104, bw + 40, 140), t)
        _glow_at(screen, (90, 60, 20), 40, (cx, r.y + 150))
        vs = text("VS", 26, (255, 220, 140), True, outline=2, ocolor=(60, 30, 10))
        dd.blit_center(screen, vs, (cx, r.y + 150))


# ================================================================ 缩略图
class Minimap:
    def __init__(self, rect):
        self.rect = pygame.Rect(rect)
        self.bg = None
        self.drag = False
        self.pings = []

    def setup(self, renderer):
        src = getattr(renderer, "minimap_bg", renderer.bg_half)
        self.bg = pygame.transform.smoothscale(src, C.R(self.rect).size)
        dark = pygame.Surface(self.bg.get_size())
        dark.fill((150, 150, 150))
        self.bg.blit(dark, (0, 0), special_flags=pygame.BLEND_MULT)

    def ping(self, x, y, col):
        self.pings.append([x, y, col, 0.0])

    def update(self, dt):
        for p in self.pings:
            p[3] += dt
        self.pings = [p for p in self.pings if p[3] < 1.5]

    def w2m(self, x, y):
        r = self.rect
        return r.x + x / WORLD_W * r.w, r.y + y / WORLD_H * r.h

    def draw(self, screen, match, cam, renderer, t):
        r = self.rect
        dd.rect(screen, (6, 6, 10), r.inflate(6, 6), border_radius=6)
        screen.blit(self.bg, C.R(r).topleft)
        w = match.world
        cols = [renderer.team_col(0), renderer.team_col(1)]
        for s in w.structs:
            mx, my = self.w2m(s.x, s.y)
            if s.kind == "rift":
                dd.circle(screen, (230, 90, 255), (mx, my), 6 + 2 * math.sin(t * 4), 2)
                continue
            sz = 9 if s.kind == "core" else 6 if s.kind == "guard" else 4
            c = cols[s.team] if s.alive else (70, 70, 70)
            dd.rect(screen, (0, 0, 0), (mx - sz / 2 - 1, my - sz / 2 - 1, sz + 2, sz + 2))
            dd.rect(screen, c, (mx - sz / 2, my - sz / 2, sz, sz))
            if s.alive and w.time - s.last_hit_t < 0.5:
                dd.rect(screen, (255, 255, 255), (mx - sz / 2 - 2, my - sz / 2 - 2, sz + 4, sz + 4), 1)
        dot = max(2, C.px(2))
        for u in w.units:
            if u.alive:
                mx, my = self.w2m(u.x, u.y)
                c = cols[u.team]
                if u.tier >= 3:
                    dd.circle(screen, lighten(c, 0.5), (mx, my), 3)
                else:
                    qx, qy = C.pt(mx, my)
                    screen.fill(c, (qx - dot // 2, qy - dot // 2, dot, dot))
        for x, y, c, pt_ in self.pings:
            mx, my = self.w2m(x, y)
            dd.circle(screen, mul(c, 1 - pt_ / 1.5), (mx, my), 4 + pt_ * 14, 2)
        x0, y0, vw, vh = cam.visible_world_rect(0)
        a = self.w2m(max(0, x0), max(0, y0))
        b = self.w2m(min(WORLD_W, x0 + vw), min(WORLD_H, y0 + vh))
        cr = pygame.Rect(int(a[0]), int(a[1]), max(4, int(b[0] - a[0])), max(4, int(b[1] - a[1]))).clip(r)
        dd.rect(screen, (255, 255, 255), cr, 1)
        dd.rect(screen, (120, 110, 80), r.inflate(6, 6), 2, border_radius=6)
        blit_text(screen, "全局缩略图", 11, (180, 180, 190), (r.x + 4, r.y + 2), "topleft", outline=1)

    def handle(self, ev, cam):
        r = self.rect
        if ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1 and r.collidepoint(ev.pos):
            self.drag = True
            self._jump(ev.pos, cam)
            return True
        if ev.type == pygame.MOUSEBUTTONUP and ev.button == 1 and self.drag:
            self.drag = False
            return True
        if ev.type == pygame.MOUSEMOTION and self.drag:
            self._jump(ev.pos, cam)
            return True
        return False

    def _jump(self, pos, cam):
        r = self.rect
        x = (pos[0] - r.x) / r.w * WORLD_W
        y = (pos[1] - r.y) / r.h * WORLD_H
        cam.jump(max(0, min(WORLD_W, x)), max(0, min(WORLD_H, y)))


# ================================================================ 横幅与播报
class Banners:
    def __init__(self):
        self.queue = []
        self.cur = None
        self.toasts = []
        self._band = {}

    def push(self, item):
        kind = item[0]
        if kind in ("spell",):
            self.toasts.append([item, 0.0])
            if len(self.toasts) > 4:
                del self.toasts[0]
            return
        if kind in ("destroyed", "ultimate", "legend", "boss"):
            self.queue.insert(0, item)
        else:
            self.queue.append(item)
        if len(self.queue) > 4:
            self.queue = self.queue[:4]

    def update(self, dt):
        if self.cur is not None:
            self.cur[1] += dt
            if self.cur[1] > self.cur[2]:
                self.cur = None
        if self.cur is None and self.queue:
            item = self.queue.pop(0)
            dur = 2.6 if item[0] in ("stage", "destroyed", "legend", "boss", "wave", "sudden") else 1.6
            if item[0] == "ultimate":
                dur = 3.8
            self.cur = [item, 0.0, dur]
        for t in self.toasts:
            t[1] += dt
        self.toasts = [t for t in self.toasts if t[1] < 2.6]

    def _band_surf(self, w, h):
        k = (w, h, C.S)
        s = self._band.get(k)
        if s is None:
            s = pygame.Surface((w, h), pygame.SRCALPHA)
            step = max(4, C.px(8))
            for x in range(0, w, step):
                e = 1 - abs(x - w / 2) / (w / 2)
                s.fill((0, 0, 0, int(170 * max(0.0, e) ** 0.6)), (x, 0, step, h))
            self._band[k] = s
        return s

    def draw(self, screen, view, t):
        vr = C.R(view)
        if self.cur is not None:
            item, bt, dur = self.cur
            kind = item[0]
            title = item[2]
            col = item[3]
            sub = item[4] if len(item) > 4 else ""
            fi = min(1.0, bt / 0.35)
            fo = min(1.0, (dur - bt) / 0.4)
            a = min(fi, fo)
            cy = vr.y + int(vr.h * 0.30)
            h = C.px(96 if sub else 74)
            band = self._band_surf(vr.w, h)
            band.set_alpha(int(255 * a))
            screen.blit(band, (vr.x, cy - h // 2))
            band.set_alpha(255)
            lw_ = int(vr.w * 0.5 * ease_out(fi))
            pygame.draw.line(screen, mul(col, a), (vr.centerx - lw_, cy - h // 2), (vr.centerx + lw_, cy - h // 2),
                             C.lw(2))
            pygame.draw.line(screen, mul(col, a), (vr.centerx - lw_, cy + h // 2), (vr.centerx + lw_, cy + h // 2),
                             C.lw(2))
            size = 44 if kind in ("stage", "start", "sudden") else 36
            sc = ease_back(fi) if fi < 1 else 1.0
            surf = text(title, max(10, int(size * (0.6 + 0.4 * sc))), lighten(col, 0.25), True, outline=3,
                        ocolor=(10, 6, 4))
            g = glow(mul(col, 0.45 * a), int(surf.get_width() * 0.42) + 4)
            gg = pygame.transform.scale(g, (g.get_width(), max(4, g.get_height() // 3)))
            ty = cy - C.px(12 if sub else 0)
            screen.blit(gg, (vr.centerx - gg.get_width() // 2, ty - gg.get_height() // 2), special_flags=ADD)
            surf.set_alpha(int(255 * a))
            screen.blit(surf, (vr.centerx - surf.get_width() // 2, cy - C.px(14 if sub else 0) - surf.get_height() // 2))
            surf.set_alpha(255)
            if sub:
                s2 = text(sub, 18, (230, 230, 240), True, outline=2)
                s2.set_alpha(int(255 * a))
                screen.blit(s2, (vr.centerx - s2.get_width() // 2, cy + C.px(22) - s2.get_height() // 2))
                s2.set_alpha(255)
        y = vr.y + C.px(150)        # 放在右上角播报列表下方，避免与播报文字重叠
        for item, tt in self.toasts:
            team = item[1]
            f = min(1.0, tt / 0.25) * min(1.0, (2.6 - tt) / 0.4)
            surf = text(f"◆ {item[2]}", 20, lighten(item[3], 0.3), True, outline=2)
            surf.set_alpha(int(255 * f))
            x = vr.x + C.px(40) if team == 0 else vr.right - C.px(40) - surf.get_width()
            dx = int((1 - min(1.0, tt / 0.25)) * C.px(60)) * (-1 if team == 0 else 1)
            screen.blit(surf, (x + dx, y))
            surf.set_alpha(255)
            y += C.px(30)


def draw_feed(screen, feed, view):
    vr = C.R(view)
    y = vr.y + C.px(12)
    for s, col, t in reversed(feed[-5:]):
        a = 1.0 if t < 7 else max(0.0, (9 - t) / 2)
        surf = text(s, 14, col, True, outline=1)
        surf.set_alpha(int(255 * a))
        screen.blit(surf, (vr.right - C.px(16) - surf.get_width(), y))
        surf.set_alpha(255)
        y += C.px(22)


def draw_unit_card(screen, u, renderer, rect, t):
    if u is None:
        return
    r = pygame.Rect(rect)
    w = renderer.match.world
    col = renderer.team_col(u.team)
    draw_panel(screen, r, (16, 18, 26), mix((80, 80, 90), col, 0.5), 235, 10)
    pk = palk_for(w, u.team) if u.faction != "void" else ("void", False)
    por = bank().portrait(u.key, pk, 72)
    dd.blit_center(screen, por, (r.x + 46, r.y + 48))
    x = r.x + 92
    blit_text(screen, u.name[:12], 20, lighten(col, 0.4), (x, r.y + 8), bold=True, shadow=True)
    tier = "★" * u.tier
    blit_text(screen, tier + ("  精英" if u.elite else "") + ("  召唤" if u.summoned else ""), 13, (255, 210, 110),
              (x, r.y + 34), bold=True)
    f = max(0, u.hp / u.max_hp)
    dd.rect(screen, (30, 30, 36), (x, r.y + 54, r.w - 104, 10), border_radius=3)
    if f > 0:
        dd.rect(screen, col, (x, r.y + 54, (r.w - 104) * f, 10), border_radius=3)
    blit_text(screen, f"{int(u.hp)}/{int(u.max_hp)}", 11, (255, 255, 255), (x + (r.w - 104) / 2, r.y + 59), "center",
              bold=True, outline=1)
    a = u.atk
    dps = a["dmg"] * w.dmg_mult(u) / a["cd"]
    lines = [f"攻击 {a['dmg'] * w.dmg_mult(u):.0f} / {a['cd']:.2f}秒  秒伤 {dps:.0f}"]
    if u.atk2:
        a2 = u.atk2
        dps2 = a2["dmg"] * w.dmg_mult(u) / a2["cd"]
        lines.append(f"副武器 {a2['dmg'] * w.dmg_mult(u):.0f} / {a2['cd']:.2f}秒  秒伤 {dps2:.0f}")
    lines += [f"射程 {a['range']}  护甲 {int(u.armor * 100)}%  移速 {int(u.speed)}",
              f"击杀 {u.kills}  造成伤害 {int(u.dmg_done)}"]
    for i, s in enumerate(lines):
        blit_text(screen, s, 13, (205, 210, 222), (x, r.y + 70 + i * 18))
    if not u.atk2:
        desc = u.d.get("desc", "")
        blit_text(screen, desc[:26], 12, (160, 168, 186), (r.x + 12, r.bottom - 22))
