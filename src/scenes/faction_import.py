"""阵营导入界面：浏览磁盘上的 JSON、预览校验结果并导入。

设计为选择界面上的覆盖层（不是独立场景）：打开时保留背后的阵营选择画面，
导入成功后直接回到选择界面并选中新阵营。支持滚轮浏览、路径输入、双击导入，
以及把 JSON 文件直接拖进窗口。
"""
import os
import time

import pygame

from sim import factions, defs
from gfx import dd
from gfx.common import SW, SH, blit_text, lighten
from gfx.ui import Button, draw_panel

ROW_H = 30
LIST_ROWS = 13


def _clip(s, n):
    s = str(s)
    return s if len(s) <= n else s[:max(1, n - 1)] + "…"


def _wrap(s, n, lines=2):
    out = []
    s = str(s).replace("\r", "").replace("\n", "  ")
    while s and len(out) < lines:
        out.append(s[:n])
        s = s[n:]
    return out


class ImportOverlay:
    def __init__(self, on_import, on_close):
        self.on_import = on_import
        self.on_close = on_close
        self.t = 0.0
        self.msg = ""
        self.msg_col = (255, 210, 140)
        self.msg_t = 0.0
        self.dir = factions.faction_dir()
        self.entries = []
        self.sel = -1
        self.scroll = 0
        self.preview = None          # (spec, error)
        self.preview_path = None
        self.path_edit = False
        self.path_text = ""
        self.text_input = False
        self._last_click = (0.0, -1)
        self._cache = {}
        self.rect = pygame.Rect(SW // 2 - 520, 64, 1040, 772)
        x, y, w, h = self.rect.x, self.rect.y, self.rect.w, self.rect.h
        # 快捷目录
        self.quick = []
        roots = [("阵营目录", factions.faction_dir()),
                 ("示例模板", self._bundled()),
                 ("桌面", os.path.expanduser("~/Desktop")),
                 ("文档", os.path.expanduser("~/Documents")),
                 ("下载", os.path.expanduser("~/Downloads"))]
        bw = 118
        for i, (lab, path) in enumerate(roots):
            b = Button((x + 20 + i * (bw + 8), y + 76, bw, 34), lab,
                       (lambda p=path: self._go(p)), (64, 84, 124), 15)
            self.quick.append(b)
        self.up_btn = Button((x + w - 230, y + 76, 100, 34), "上一级", self._up, (70, 74, 92), 15)
        self.refresh_btn = Button((x + w - 122, y + 76, 102, 34), "刷新", self._refresh, (70, 74, 92), 15)
        # 底部按钮
        self.import_btn = Button((x + w - 440, y + h - 62, 250, 46), "导入选中阵营", self._do_import,
                                 (170, 120, 50), 19, enabled=False)
        self.cancel_btn = Button((x + w - 176, y + h - 62, 156, 46), "取消", self.close, (100, 70, 70), 18)
        self.buttons = self.quick + [self.up_btn, self.refresh_btn, self.import_btn, self.cancel_btn]
        self._refresh()

    # ------------------------------------------------------------ 目录
    def _bundled(self):
        for d in factions.bundled_dirs():
            if os.path.isdir(d):
                return d
        return factions.faction_dir()

    def _go(self, path):
        try:
            path = os.path.abspath(os.path.expanduser(path))
        except Exception:
            self._flash("无效的路径", (255, 130, 110))
            return
        if os.path.isfile(path):
            path = os.path.dirname(path)
        if not os.path.isdir(path):
            self._flash("目录不存在：" + path, (255, 130, 110))
            return
        self.dir = path
        self.path_edit = False
        self.text_input = False
        self.sel = -1
        self.preview = None
        self.preview_path = None
        self.scroll = 0
        self._refresh()

    def _up(self):
        self._go(os.path.dirname(self.dir.rstrip("\\/")))

    def _refresh(self):
        self.entries = []
        try:
            names = sorted(os.listdir(self.dir), key=str.casefold)
        except OSError as e:
            self._flash(f"无法打开目录：{e}", (255, 130, 110))
            names = []
        dirs, files = [], []
        for n in names:
            if n.startswith("."):
                continue
            p = os.path.join(self.dir, n)
            try:
                if os.path.isdir(p):
                    dirs.append(("dir", n, p, 0))
                elif n.lower().endswith(".json") and os.path.isfile(p):
                    files.append(("json", n, p, os.path.getsize(p)))
            except OSError:
                continue
        self.entries = dirs + files
        self.sel = -1 if not self.entries else min(max(self.sel, 0), len(self.entries) - 1)
        self.scroll = max(0, min(self.scroll, max(0, len(self.entries) - LIST_ROWS)))
        self._select(self.sel)

    def _select(self, i):
        if not self.entries:
            self.sel = -1
            self.preview = None
            self.preview_path = None
            self.import_btn.enabled = False
            return
        self.sel = max(0, min(len(self.entries) - 1, i))
        kind, name, path, _size = self.entries[self.sel]
        if self.sel < self.scroll:
            self.scroll = self.sel
        elif self.sel >= self.scroll + LIST_ROWS:
            self.scroll = self.sel - LIST_ROWS + 1
        if kind != "json":
            self.preview = None
            self.preview_path = path
            return
        try:
            mtime = os.path.getmtime(path)
        except OSError:
            mtime = 0
        key = (path, mtime)
        if key not in self._cache:
            self._cache[key] = factions.inspect(path)
            if len(self._cache) > 64:
                self._cache.clear()
                self._cache[key] = self._cache.get(key) or factions.inspect(path)
        self.preview = self._cache[key]
        self.preview_path = path
        self.import_btn.enabled = bool(self.preview and self.preview[0])

    def _flash(self, s, col=(255, 220, 150)):
        self.msg = s
        self.msg_col = col
        self.msg_t = 5.0

    # ------------------------------------------------------------ 导入
    def _do_import(self):
        if not self.entries or self.sel < 0:
            self._flash("请先选择一个 .json 文件", (255, 130, 110))
            return
        kind, name, path, _ = self.entries[self.sel]
        if kind != "json":
            self._flash("请选择 .json 文件", (255, 130, 110))
            return
        try:
            res = factions.import_file(path, persist=True)
        except factions.FactionError as e:
            self.preview = (None, e.short(3))
            self._flash(e.short(3), (255, 120, 100))
            return
        except Exception as e:  # pragma: no cover
            self._flash(f"导入失败：{e}", (255, 120, 100))
            return
        self.on_import(res, path)
        self.close()

    def close(self):
        self.on_close()

    # ------------------------------------------------------------ 事件
    def handle(self, ev):
        for b in self.buttons:
            if b.handle(ev):
                return True
        if ev.type == pygame.KEYDOWN and self.path_edit:
            if ev.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
                self.path_edit = False
                self.text_input = False
                self._go(self.path_text or self.dir)
            elif ev.key == pygame.K_ESCAPE:
                self.path_edit = False
                self.text_input = False
            elif ev.key == pygame.K_BACKSPACE:
                self.path_text = self.path_text[:-1]
            elif ev.key == pygame.K_v and (pygame.key.get_mods() & pygame.KMOD_CTRL):
                try:
                    self.path_text += pygame.scrap.get_text() or ""
                except Exception:
                    pass
            else:
                ch = getattr(ev, "unicode", "") or ""
                if ch and ch.isprintable() and len(self.path_text) < 300:
                    self.path_text += ch
            return True
        if ev.type == pygame.KEYDOWN:
            if ev.key == pygame.K_ESCAPE:
                self.close()
                return True
            if ev.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
                self._do_import()
                return True
            if ev.key in (pygame.K_DOWN, pygame.K_UP) and self.entries:
                self._select(self.sel + (1 if ev.key == pygame.K_DOWN else -1))
                return True
            if ev.key == pygame.K_BACKSPACE:
                self._up()
                return True
            if ev.key == pygame.K_F5:
                self._refresh()
                return True
        if ev.type == pygame.MOUSEWHEEL:
            mx, my = pygame.mouse.get_pos()
            mx, my = mx, my
            try:
                from gfx import common as C
                mx, my = C.mouse_design()
            except Exception:
                pass
            if self._list_rect().collidepoint(mx, my) and len(self.entries) > LIST_ROWS:
                self.scroll = max(0, min(len(self.entries) - LIST_ROWS, self.scroll - ev.y))
                return True
            return False
        if ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1:
            # 路径框
            if self._path_rect().collidepoint(ev.pos):
                self.path_edit = True
                self.text_input = True
                self.path_text = self.dir
                return True
            for i, r in enumerate(self._row_rects()):
                idx = self.scroll + i
                if idx >= len(self.entries):
                    break
                if r.collidepoint(ev.pos):
                    self._select(idx)
                    now = time.monotonic()
                    if self._last_click[1] == idx and now - self._last_click[0] < 0.38:
                        kind = self.entries[idx][0]
                        if kind == "dir":
                            self._go(self.entries[idx][2])
                        else:
                            self._do_import()
                        self._last_click = (0.0, -1)
                    else:
                        self._last_click = (now, idx)
                    return True
        return False

    # ------------------------------------------------------------ 绘制
    def _path_rect(self):
        r = self.rect
        return pygame.Rect(r.x + 20, r.y + 120, r.w - 40, 34)

    def _list_rect(self):
        r = self.rect
        return pygame.Rect(r.x + 20, r.y + 164, r.w - 40, LIST_ROWS * ROW_H + 6)

    def _row_rects(self):
        lr = self._list_rect()
        return [pygame.Rect(lr.x + 4, lr.y + 4 + i * ROW_H, lr.w - 8, ROW_H - 2) for i in range(LIST_ROWS)]

    def update(self, dt):
        self.t += dt
        if self.msg_t > 0:
            self.msg_t -= dt

    def draw(self, screen):
        r = self.rect
        dd.rect(screen, (4, 5, 9, 175), (0, 0, SW, SH))
        draw_panel(screen, r, (18, 20, 30), (150, 128, 90), 246, 16)
        x, y, w, h = r.x, r.y, r.w, r.h
        blit_text(screen, "导入阵营 JSON", 30, (255, 228, 170), (x + 20, y + 12), bold=True, outline=2)
        blit_text(screen, "选择 .json 文件：兵种 / 防御塔 / 被动 / 法术 / 危机大招会全部加入，并保存到阵营目录。",
                  14, (180, 186, 200), (x + 20, y + 52))
        for b in self.quick + [self.up_btn, self.refresh_btn]:
            b.draw(screen, self.t)
        # 路径
        pr = self._path_rect()
        editing = self.path_edit
        dd.rect(screen, (26, 28, 40) if not editing else (44, 40, 30), pr, border_radius=6)
        dd.rect(screen, (110, 100, 70) if editing else (64, 66, 78), pr, 1, border_radius=6)
        blit_text(screen, "目录", 15, (160, 166, 180), (pr.x + 8, pr.centery), "midleft", bold=True)
        shown = self.path_text if editing else self.dir
        avail = (pr.w - 76) // 9
        if len(shown) > avail:
            shown = "…" + shown[-(avail - 1):]
        blit_text(screen, shown + ("｜" if editing and int(self.t * 2) % 2 == 0 else ""), 15,
                  (240, 236, 220) if editing else (210, 214, 226), (pr.x + 50, pr.centery), "midleft")
        # 文件列表
        lr = self._list_rect()
        draw_panel(screen, lr, (14, 16, 23), (60, 64, 80), 240, 10)
        for i, rr in enumerate(self._row_rects()):
            idx = self.scroll + i
            if idx >= len(self.entries):
                break
            kind, name, path, size = self.entries[idx]
            selected = idx == self.sel
            dd.rect(screen, (44, 42, 34) if selected else (22, 24, 33), rr, border_radius=5)
            if selected:
                dd.rect(screen, (190, 160, 90), rr, 1, border_radius=5)
            if kind == "dir":
                blit_text(screen, ">", 16, (140, 190, 255), (rr.x + 8, rr.centery), "midleft", bold=True)
                blit_text(screen, _clip(name + "\\", 32), 16, (160, 205, 255), (rr.x + 30, rr.centery), "midleft",
                          bold=selected)
            else:
                blit_text(screen, "{ }", 14, (230, 190, 110), (rr.x + 8, rr.centery), "midleft", bold=True)
                blit_text(screen, _clip(name, 34), 16, (235, 238, 245) if selected else (205, 210, 224),
                          (rr.x + 38, rr.centery), "midleft", bold=selected)
                blit_text(screen, f"{size / 1024:.1f} KB", 13, (140, 146, 160), (rr.right - 10, rr.centery),
                          "midright")
        if not self.entries:
            blit_text(screen, "（此目录下没有子目录或 .json 文件）", 16, (140, 146, 160), lr.center, "center")
        if len(self.entries) > LIST_ROWS:
            blit_text(screen, f"滚轮浏览  {self.scroll + 1}-{min(len(self.entries), self.scroll + LIST_ROWS)}"
                              f"/{len(self.entries)}", 13, (160, 166, 180), (lr.right - 12, lr.y - 20), "midright")
        # 预览
        py = lr.bottom + 12
        box = pygame.Rect(x + 20, py, w - 40, 112)
        dd.rect(screen, (22, 24, 33), box, border_radius=8)
        dd.rect(screen, (64, 66, 80), box, 1, border_radius=8)
        spec, err = (self.preview or (None, ""))
        if spec:
            col = tuple(spec["color"]) if spec.get("color") else (200, 200, 220)
            dd.rect(screen, col, (box.x + 12, box.y + 14, 8, 84), border_radius=4)
            blit_text(screen, f"阵营：{spec['name']}（{spec['short']}）", 19, lighten(col, 0.3), (box.x + 30, box.y + 10),
                      bold=True)
            tw = spec["tower"]
            tname = tw.get("name") or defs.TOWER_NAMES.get(tw["base"], tw["base"])
            akind = (tw.get("attack") or {}).get("kind")
            tinfo = f"塔：{tname}" + (f"（{akind}）" if akind else "")
            blit_text(screen, f"6 个兵种 · {len(spec['ults'])} 个大招 · {tinfo}"
                              + (" · 含神话单位" if spec.get("mythic") else ""),
                      15, (200, 205, 220), (box.x + 30, box.y + 38))
            blit_text(screen, f"格言：{spec['motto'] or '（无）'}    被动：{spec['passive']['name']}"
                              f"    法术：{spec['spell']['name']}", 14, (170, 176, 192), (box.x + 30, box.y + 60))
            ok = len(spec["ults"]) and any(u["default"] for u in spec["ults"])
            blit_text(screen, "OK · JSON 校验通过，可以导入" if ok else "OK · 校验通过（将自动指定默认大招）", 14,
                      (140, 220, 160), (box.x + 30, box.y + 82), bold=True)
        elif err:
            blit_text(screen, "× 这个文件还不能导入：", 17, (255, 140, 120), (box.x + 16, box.y + 10), bold=True)
            for i, line in enumerate(_wrap(err, 78, 2)):
                blit_text(screen, line, 14, (255, 190, 170), (box.x + 16, box.y + 36 + i * 22))
        else:
            blit_text(screen, "选择左侧的 .json 文件可在此预览；也可以把文件直接拖进窗口。", 15, (150, 156, 172),
                      (box.x + 16, box.y + 16))
            lae = factions.load_errors()
            if lae:
                blit_text(screen, f"注意：启动时有 {len(lae)} 个阵营 JSON 加载失败（打开其所在目录可查看并修正）。",
                          14, (255, 180, 140), (box.x + 16, box.y + 46))
        # 底部
        self.import_btn.draw(screen, self.t)
        self.cancel_btn.draw(screen, self.t)
        if self.msg_t > 0:
            for i, line in enumerate(_wrap(self.msg, 58, 2)):
                blit_text(screen, line, 15, self.msg_col, (x + 20, y + h - 38 + i * 18), bold=True)
        else:
            blit_text(screen, "双击文件直接导入 · 回车导入 · Esc 关闭", 14, (150, 156, 172), (x + 20, y + h - 38))
            blit_text(screen, "导入的阵营会立即出现在阵营列表，并保存到阵营目录。", 13, (130, 136, 150),
                      (x + 20, y + h - 20))
