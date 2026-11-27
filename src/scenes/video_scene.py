"""视频工坊：设置双方阵营，多进程并行跑完多场战斗并导出视频。"""
import os
import random
import time

import pygame

from sim import defs
from gfx import common as C
from gfx import dd
from gfx.common import SW, SH, blit_text, mix, lighten, fmt_time
from gfx.ui import Button, draw_panel
from gfx.sprites import bank
from .base import Scene

TILE_Y = (142, 278)        # 左/右方阵营图标行
ULT_Y = (212, 348)         # 左/右方危机大招按钮行
PAGE = 6                   # 每页显示的阵营图标数（导入阵营后数量可能超过一屏）


def faction_opts():
    """阵营图标列表：内置 + 导入 + 随机（动态读取，导入后无需重启）。"""
    return list(defs.FACTION_ORDER) + ["random"]


def resolve_choice(fac, choice):
    """把界面上的大招选择解析为具体大招（随机在此处决定，便于战报记录）。"""
    if choice == "random":
        return random.choice(defs.ults_of(fac))
    return defs.resolve_ult(fac, choice)


class UltRow:
    """单行危机大招选择：三个大招 + 随机（阵营随机时为 默认/随机）。"""

    def __init__(self, x, y):
        self.x = x
        self.y = y
        self.fac = None
        self.buttons = []

    def sync(self, fac, choice):
        if fac != self.fac:
            self.fac = fac
            opts = (defs.ults_of(fac) + ["random"]) if fac in defs.FACTIONS else ["default", "random"]
            self.buttons = []
            for i, k in enumerate(opts):
                if k == "random":
                    lab = "随机"
                elif k == "default":
                    lab = "默认★"
                else:
                    lab = ("★" if defs.ULTS[k]["default"] else "") + defs.ULTS[k]["name"]
                self.buttons.append(Button((self.x + i * 104, self.y, 100, 28), lab, None,
                                           (110, 90, 140) if k == "random" else (90, 80, 60), 14, key=k))
        if fac in defs.FACTIONS and choice not in ("default", "random") and choice not in defs.ults_of(fac):
            choice = "default"
        dk = defs.default_ult(fac) if fac in defs.FACTIONS else None
        for b in self.buttons:
            if b.key == "random":
                b.active = choice == "random"
            elif b.key == "default":
                b.active = choice != "random"
            else:
                b.active = choice == b.key or (choice == "default" and b.key == dk)
        return choice


class VideoScene(Scene):
    def __init__(self, app):
        super().__init__(app)
        self.t = 0.0
        self.bg = C.screen_gradient((14, 16, 24), (6, 7, 10))
        v = app.settings["video"]
        self.v = v
        # 存档里可能还留着已被移除的导入阵营，回退到内置阵营
        for k, fb in (("f0", "light"), ("f1", "undead")):
            if v.get(k) != "random" and v.get(k) not in defs.FACTIONS:
                v[k] = fb
        self.cpu = os.cpu_count() or 4
        self.runner = None
        self.jobs = []
        self.msg = ""
        self.msg_t = 0.0
        self.out_dir = None
        self.summary_written = False
        self.ffmpeg = None
        self.nvenc_ok = None
        self.scroll = 0
        x = 60
        self.btns = []

        def add(rect, label, cb, col=(70, 80, 120), size=16, key=None):
            b = Button(rect, label, cb, col, size, key=key)
            self.btns.append(b)
            return b
        self.ult_rows = [UltRow(x, ULT_Y[0]), UltRow(x, ULT_Y[1])]
        self.page = [0, 0]
        self._sync_ults()
        y = 398
        add((x + 150, y, 40, 36), "－", lambda: self._adj("count", -1))
        add((x + 290, y, 40, 36), "＋", lambda: self._adj("count", 1))
        add((x + 340, y, 70, 36), "×10", lambda: self._adj("count", 10))
        y += 44
        add((x + 150, y, 40, 36), "－", lambda: self._adj("workers", -1))
        add((x + 290, y, 40, 36), "＋", lambda: self._adj("workers", 1))
        y += 44
        self.res_btns = [add((x + 150 + i * 82, y, 76, 36), C.RES_NAMES[r], (lambda rr=r: self._set("res", rr)),
                             key=r)
                         for i, r in enumerate(("720p", "1080p", "1440p", "4k"))]
        if self.v.get("res") not in ("720p", "1080p", "1440p", "4k"):
            self.v["res"] = "1080p"
        y += 44
        self.fps_btns = [add((x + 150 + i * 96, y, 90, 36), f"{f}帧", (lambda ff=f: self._set("fps", ff)), key=f)
                         for i, f in enumerate((30, 60))]
        y += 44
        self.spd_btns = [add((x + 150 + i * 120, y, 114, 36), lab, (lambda s=s: self._set("speed", s)), key=s)
                         for i, (s, lab) in enumerate(((1.0, "1倍 实时"), (2.0, "2倍 快放")))]
        y += 46
        self.tog_audio = add((x, y, 200, 38), "配乐与音效", lambda: self._toggle("audio"), key="audio")
        self.tog_gpu = add((x + 210, y, 200, 38), "GPU加速编码", self._toggle_gpu, key="gpu")
        y += 44
        self.tog_stats = add((x, y, 410, 38), "仅模拟统计胜率（不渲染视频，极快）", lambda: self._toggle("stats_only"), key="stats")
        self.start_btn = add((60, SH - 78, 160, 50), "开始", self._start, (170, 120, 50), 20)
        self.cancel_btn = add((230, SH - 78, 120, 50), "取消", self._cancel, (130, 60, 60), 18)
        self.open_btn = add((360, SH - 78, 140, 50), "打开文件夹", self._open, (60, 100, 140), 16)
        self.back_btn = add((SW - 220, SH - 78, 180, 50), "返回", self._back, (80, 80, 100), 18)
        for side in (0, 1):
            add((500, TILE_Y[side] + 18, 26, 28), "<", (lambda s=side: self._page(s, -1)), (80, 100, 150), 16)
            add((530, TILE_Y[side] + 18, 26, 28), ">", (lambda s=side: self._page(s, 1)), (80, 100, 150), 16)
        # 打开界面时把当前选择所在的页翻出来
        opts = faction_opts()
        for side, key in ((0, "f0"), (1, "f1")):
            if v.get(key) in opts:
                self.page[side] = opts.index(v[key]) // PAGE

    # ------------------------------------------------------------ 配置
    def _sync_ults(self):
        for side in (0, 1):
            k = "u0" if side == 0 else "u1"
            self.v[k] = self.ult_rows[side].sync(self.v["f0" if side == 0 else "f1"], self.v.get(k, "default"))

    def _adj(self, k, d):
        if self.runner:
            return
        v = self.v
        if k == "count":
            v["count"] = max(1, min(500, v["count"] + d))
        else:
            v["workers"] = max(1, min(max(1, self.cpu - 1), v["workers"] + d))

    def _set(self, k, val):
        if self.runner:
            return
        self.v[k] = val

    def _page(self, side, d):
        if self.runner:
            return
        n = max(1, (len(faction_opts()) + PAGE - 1) // PAGE)
        self.page[side] = (self.page[side] + d) % n
        self.app.click()

    def _toggle(self, k):
        if self.runner:
            return
        self.v[k] = not self.v.get(k, False)

    def _toggle_gpu(self):
        if self.runner:
            return
        if not self.v.get("gpu"):
            ff = self._ff()
            if ff is None:
                self._flash("未找到 ffmpeg")
                return
            if self.nvenc_ok is None:
                from video import nvenc_available
                self.nvenc_ok = nvenc_available(ff)
            if not self.nvenc_ok:
                self._flash("当前显卡/驱动不支持 NVENC 硬件编码，将使用 CPU 编码")
                return
        self.v["gpu"] = not self.v.get("gpu", False)

    def _ff(self):
        if self.ffmpeg is None:
            from video import find_ffmpeg
            self.ffmpeg = find_ffmpeg() or ""
        return self.ffmpeg or None

    def _flash(self, s):
        self.msg = s
        self.msg_t = 4.0

    def _back(self):
        if self.runner and not self.runner.done:
            self._flash("任务进行中，请先取消或等待完成")
            return
        self.app.settings.save()
        from .menu import MenuScene
        self.app.switch(MenuScene(self.app))

    def _open(self):
        d = self.out_dir or self.app.settings["video"].get("out_dir") or None
        if not d:
            from settings import default_video_dir
            d = default_video_dir()
        try:
            os.startfile(d)
        except Exception:
            self._flash(d)

    def _cancel(self):
        if self.runner and not self.runner.done:
            self.runner.cancel()
            self._flash("已取消")

    def _start(self):
        if self.runner and not self.runner.done:
            return
        v = self.v
        stats = v.get("stats_only", False)
        ff = self._ff()
        if not stats and ff is None:
            self._flash("未找到 ffmpeg，无法导出视频（可改用“仅模拟统计”）")
            return
        from settings import default_video_dir
        base = v.get("out_dir") or default_video_dir()
        a = v["f0"]
        b = v["f1"]
        na = defs.FACTIONS[a]["short"] if a in defs.FACTIONS else "随机"
        nb = defs.FACTIONS[b]["short"] if b in defs.FACTIONS else "随机"
        stamp = time.strftime("%Y%m%d_%H%M%S")
        self.out_dir = os.path.join(base, f"{stamp}_{na}vs{nb}" + ("_统计" if stats else ""))
        os.makedirs(self.out_dir, exist_ok=True)
        self.jobs = []
        st = self.app.settings
        workers = v["workers"] if not stats else max(1, self.cpu - 1)
        for i in range(v["count"]):
            f0 = a if a != "random" else random.choice(defs.FACTION_ORDER)
            f1 = b if b != "random" else random.choice([f for f in defs.FACTION_ORDER if f != f0])
            u0 = resolve_choice(f0, v.get("u0", "default"))
            u1 = resolve_choice(f1, v.get("u1", "default"))
            self.jobs.append(dict(idx=i + 1, f0=f0, f1=f1, u0=u0, u1=u1, seed=random.randrange(1 << 30),
                                  out_dir=self.out_dir,
                                  res=v["res"], fps=v["fps"], speed=v["speed"], audio=v.get("audio", True),
                                  stats_only=stats, ffmpeg=ff, nvenc=bool(v.get("gpu")),
                                  music_vol=st["music_vol"], sfx_vol=st["sfx_vol"], quality=st["quality"],
                                  numbers=st["show_numbers"], overrides=st.overrides,
                                  threads=max(1, min(4, self.cpu // max(1, workers)))))
        from video import BatchRunner
        self.runner = BatchRunner(self.jobs, min(workers, len(self.jobs)))
        self.summary_written = False
        self.scroll = 0
        st.save()
        self._flash("已开始：" + ("统计模式" if stats else "渲染视频") + f"，共 {len(self.jobs)} 场，{workers} 个进程并行")

    def leave(self):
        self.shutdown()

    def shutdown(self):
        """关闭窗口 / 退出程序：立即停掉进程池与 ffmpeg，并清掉未完成的临时文件。"""
        if self.runner is not None:
            try:
                self.runner.shutdown()
            except Exception:
                pass
        self._cleanup_temps()

    def _cleanup_temps(self):
        if not self.out_dir:
            return
        try:
            for name in os.listdir(self.out_dir):
                if name.startswith(".tmp_"):
                    try:
                        os.remove(os.path.join(self.out_dir, name))
                    except Exception:
                        pass
        except Exception:
            pass

    # ------------------------------------------------------------ 输入/更新
    def handle(self, ev):
        for b in self.btns:
            if b.handle(ev):
                self.app.click()
                return
        busy = self.runner is not None and not self.runner.done
        if not busy:
            for side in (0, 1):
                for b in self.ult_rows[side].buttons:
                    if b.handle(ev):
                        self.app.click()
                        self.v["u0" if side == 0 else "u1"] = b.key
                        self._sync_ults()
                        return
        if ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1 and not busy:
            opts = faction_opts()
            for side in (0, 1):
                for i in range(PAGE):
                    idx = self.page[side] * PAGE + i
                    if idx >= len(opts):
                        break
                    r = pygame.Rect(60 + i * 72, TILE_Y[side], 64, 64)
                    if r.collidepoint(ev.pos):
                        self.v["f0" if side == 0 else "f1"] = opts[idx]
                        self._sync_ults()
                        self.app.click()
                        return
        if ev.type == pygame.MOUSEWHEEL:
            pos = C.mouse_design()
            for side in (0, 1):
                r = pygame.Rect(60, TILE_Y[side], PAGE * 72, 64)
                if r.collidepoint(pos):
                    self._page(side, 1 if ev.y < 0 else -1)
                    return
            self.scroll = max(0, min(max(0, len(self.jobs) - 14), self.scroll - ev.y))
        if ev.type == pygame.KEYDOWN and ev.key == pygame.K_ESCAPE:
            self._back()

    def update(self, dt):
        self.t += dt
        if self.msg_t > 0:
            self.msg_t -= dt
        if self.runner:
            self.runner.poll()
            if self.runner.done and not self.summary_written:
                self.summary_written = True
                self._write_summary()
        for b in self.res_btns:
            b.active = self.v["res"] == b.key
        for b in self.fps_btns:
            b.active = self.v["fps"] == b.key
        for b in self.spd_btns:
            b.active = self.v["speed"] == b.key
        self.tog_audio.active = self.v.get("audio", True)
        self.tog_gpu.active = bool(self.v.get("gpu"))
        self.tog_stats.active = bool(self.v.get("stats_only"))
        if self.app.audio:
            self.app.audio.update(dt)

    def _write_summary(self):
        r = self.runner
        if not self.out_dir:
            return
        try:
            lines = ["场次,左方,左方大招,右方,右方大招,胜方,时长(秒),阶段,左方击杀,右方击杀,左方发动大招,右方发动大招,文件"]
            for j in self.jobs:
                res = r.results.get(j["idx"])
                n0 = defs.ULTS[j["u0"]]["name"] if j.get("u0") in defs.ULTS else ""
                n1 = defs.ULTS[j["u1"]]["name"] if j.get("u1") in defs.ULTS else ""
                if not res or not res.get("ok"):
                    lines.append(f"{j['idx']},{j['f0']},{n0},{j['f1']},{n1},失败,,,,,,,")
                    continue
                wn = defs.FACTIONS[res["winner"]]["name"] if res.get("winner") else "平局"
                fired = res.get("fired", (False, False))
                lines.append(f"{j['idx']},{defs.FACTIONS[j['f0']]['name']},{n0},{defs.FACTIONS[j['f1']]['name']},{n1},"
                             f"{wn},{res['t']:.0f},{res['stage']},{res['kills'][0]},{res['kills'][1]},"
                             f"{'是' if fired[0] else '否'},{'是' if fired[1] else '否'},"
                             f"{os.path.basename(res['path']) if res.get('path') else ''}")
            with open(os.path.join(self.out_dir, "战报汇总.csv"), "w", encoding="utf-8-sig") as f:
                f.write("\n".join(lines))
        except Exception:
            pass

    # ------------------------------------------------------------ 绘制
    def draw(self, screen):
        screen.blit(self.bg, (0, 0))
        blit_text(screen, "视频工坊", 34, (255, 226, 160), (60, 30), bold=True, outline=2)
        blit_text(screen, "设定对战双方 → 多进程并行跑完多场战斗 → 每场自动导出为带配乐与音效的 MP4 视频（自动导播镜头）", 15,
                  (170, 176, 192), (62, 78))
        v = self.v
        busy = self.runner is not None and not self.runner.done
        opts = faction_opts()
        npages = max(1, (len(opts) + PAGE - 1) // PAGE)
        for side in (0, 1):
            key = "f0" if side == 0 else "f1"
            tag = f"  （第 {min(self.page[side] + 1, npages)}/{npages} 页 · 滚轮翻页）" if npages > 1 else ""
            blit_text(screen, ("左方阵营 · 危机大招" if side == 0 else "右方阵营 · 危机大招") + tag, 18,
                      (220, 224, 234), (60, TILE_Y[side] - 26), bold=True)
            for b in self.ult_rows[side].buttons:
                b.enabled = not busy
                b.draw(screen, self.t)
            for i in range(PAGE):
                idx = self.page[side] * PAGE + i
                if idx >= len(opts):
                    break
                f = opts[idx]
                r = pygame.Rect(60 + i * 72, TILE_Y[side], 64, 64)
                sel = v[key] == f
                col = defs.FACTIONS[f]["color"] if f in defs.FACTIONS else (180, 180, 200)
                draw_panel(screen, r, mix((20, 22, 30), col, 0.25 if sel else 0.06), lighten(col, 0.3) if sel else (60, 62, 74),
                           235, 10)
                if f in defs.FACTIONS:
                    em = bank().emblem(f, 52)
                    dd.blit(screen, em, (r.x + 6, r.y + 6))
                    if defs.FACTIONS[f].get("custom"):
                        dd.circle(screen, (150, 220, 255), (r.right - 6, r.y + 6), 3)
                else:
                    blit_text(screen, "随机", 16, col, r.center, "center", bold=True)
        x = 60
        y = 398
        rows = [("战斗场数", f"{v['count']}"), ("并行进程", f"{v['workers']}"), ("分辨率", ""),
                ("帧率", ""), ("视频节奏", "")]
        for i, (k, val) in enumerate(rows):
            blit_text(screen, k, 18, (220, 224, 234), (x, y + i * 44 + 18), "midleft", bold=True)
            if val:
                blit_text(screen, val, 20, (255, 236, 190), (x + 240, y + i * 44 + 18), "center", bold=True)
        blit_text(screen, f"CPU 线程 {self.cpu}", 14, (150, 156, 172), (x + 342, y + 44 + 18), "midleft")
        for b in self.btns:
            b.enabled = not busy or b in (self.cancel_btn, self.open_btn, self.back_btn)
            b.draw(screen, self.t)
        from settings import default_video_dir
        od = self.out_dir or (v.get("out_dir") or default_video_dir())
        blit_text(screen, "输出目录：", 14, (170, 176, 192), (60, SH - 128))
        blit_text(screen, od[-60:], 14, (210, 214, 226), (60, SH - 108))
        if v.get("stats_only"):
            est = "统计模式：不输出视频，仅给出胜负与时长汇总（含 CSV 战报）。"
        else:
            # 实测单进程 30 帧渲染速度（相对实时）：720p≈2.9x、1080p≈1.5x、1440p≈1.0x、4K≈0.46x
            spd = {"720p": 2.9, "1080p": 1.5, "1440p": 1.0, "4k": 0.46}.get(v.get("res"), 1.5)
            if v.get("fps", 30) >= 60:
                spd /= 2
            est = f"预计每 1 分钟视频需渲染约 {60 / spd:.0f} 秒（单进程，视 CPU 而定）；“仅统计”模式每场只需数秒"
            if v.get("res") in ("1440p", "4k") and not v.get("gpu"):
                est = f"预计每 1 分钟视频需渲染约 {60 / spd:.0f} 秒（单进程）；高分辨率建议开启“GPU加速编码”"
        blit_text(screen, est, 14, (150, 156, 172), (60, SH - 150))
        self._draw_jobs(screen)
        if self.msg_t > 0:
            blit_text(screen, self.msg, 17, (255, 230, 160), (SW // 2 + 250, SH - 54), "center", bold=True, outline=1)

    def _draw_jobs(self, screen):
        r = pygame.Rect(560, 110, SW - 600, SH - 210)
        draw_panel(screen, r, (16, 18, 26), (110, 100, 80), 235, 14)
        blit_text(screen, "任务进度", 20, (255, 226, 160), (r.x + 16, r.y + 12), bold=True)
        if not self.jobs:
            blit_text(screen, "尚未开始。设置左侧参数后点击“开始”。", 16, (150, 156, 172), (r.x + 16, r.y + 52))
            return
        run = self.runner
        y = r.y + 50
        for j in self.jobs[self.scroll:self.scroll + 14]:
            idx = j["idx"]
            st, gt, frames = run.progress.get(idx, ("waiting", 0, 0)) if run else ("waiting", 0, 0)
            res = run.results.get(idx) if run else None
            a = defs.FACTIONS[j["f0"]]
            b = defs.FACTIONS[j["f1"]]
            row = pygame.Rect(r.x + 12, y, r.w - 24, 40)
            dd.rect(screen, (24, 26, 36), row, border_radius=8)
            blit_text(screen, f"第{idx:02d}场", 16, (220, 224, 234), (row.x + 10, row.centery), "midleft", bold=True)
            n0 = defs.ULTS[j["u0"]]["name"] if j.get("u0") in defs.ULTS else ""
            n1 = defs.ULTS[j["u1"]]["name"] if j.get("u1") in defs.ULTS else ""
            q = blit_text(screen, a["short"], 16, a["color"], (row.x + 80, row.centery), "midleft", bold=True)
            q = blit_text(screen, n0, 13, (190, 186, 170), (q.right + 4, row.centery + 1), "midleft")
            q = blit_text(screen, "vs", 14, (180, 180, 190), (q.right + 8, row.centery), "midleft")
            q = blit_text(screen, b["short"], 16, b["color"], (q.right + 8, row.centery), "midleft", bold=True)
            blit_text(screen, n1, 13, (190, 186, 170), (q.right + 4, row.centery + 1), "midleft")
            bar = pygame.Rect(row.x + 330, row.centery - 6, 250, 12)
            dd.rect(screen, (40, 42, 54), bar, border_radius=6)
            if res is not None and res.get("ok"):
                f = 1.0
                wn = defs.FACTIONS[res["winner"]] if res.get("winner") else None
                s = f"完成 · {wn['short'] + '胜' if wn else '平局'} · {fmt_time(res['t'])}"
                col = wn["color"] if wn else (200, 200, 200)
            elif st == "error" or (res is not None and not res.get("ok")):
                f = 0.0
                s = "失败"
                col = (255, 100, 90)
            elif st == "running":
                f = min(0.95, gt / 420.0)
                s = f"进行中 · 战斗时间 {fmt_time(gt)}"
                col = (140, 220, 255)
            elif st == "mux":
                f = 0.97
                s = "合成音轨…"
                col = (140, 220, 255)
            else:
                f = 0.0
                s = "排队中"
                col = (150, 150, 160)
            if f > 0:
                dd.rect(screen, col, (bar.x, bar.y, bar.w * f, bar.h), border_radius=6)
            blit_text(screen, s, 15, col, (bar.right + 16, row.centery), "midleft", bold=True)
            y += 46
        if len(self.jobs) > 14:
            blit_text(screen, f"滚轮查看更多（{self.scroll + 1}-{min(len(self.jobs), self.scroll + 14)}/{len(self.jobs)}）",
                      13, (150, 156, 170), (r.right - 16, r.y + 16), "topright")
        if run:
            done = [x for x in run.results.values() if x.get("ok")]
            wins = {}
            for x in done:
                k = x.get("winner")
                wins[k] = wins.get(k, 0) + 1
            el = time.time() - run.t0
            parts = [f"已完成 {len(done)}/{len(self.jobs)}"]
            for k, n in sorted(wins.items(), key=lambda kv: -kv[1]):
                nm = defs.FACTIONS[k]["short"] if k else "平局"
                parts.append(f"{nm}胜 {n} ({n / max(1, len(done)) * 100:.0f}%)")
            if done:
                parts.append(f"平均时长 {fmt_time(sum(x['t'] for x in done) / len(done))}")
            parts.append(f"用时 {fmt_time(el)}")
            blit_text(screen, "   ".join(parts), 17, (255, 236, 190), (r.x + 16, r.bottom - 30), "midleft", bold=True)
