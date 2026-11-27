"""塔战模拟器 - 入口。"""
import os
import sys
import multiprocessing


def _dpi_aware():
    if sys.platform == "win32":
        try:
            import ctypes
            try:
                ctypes.windll.shcore.SetProcessDpiAwareness(1)
            except Exception:
                ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


class App:
    def __init__(self, headless=False, scale=None):
        import pygame
        self.pg = pygame
        self.headless = headless
        if headless:
            os.environ["SDL_VIDEODRIVER"] = "dummy"
            os.environ["SDL_AUDIODRIVER"] = "dummy"
        else:
            os.environ.setdefault("SDL_RENDER_SCALE_QUALITY", "1")
            # pygame 的 SCALED 模式读取的是这个（拼写特殊的）环境变量来决定缩放方式：
            # 未设置时为整数倍缩放，窗口与渲染分辨率不一致时画面会留黑边甚至被裁切；设置后为等比平滑缩放
            os.environ.setdefault("SDL_HINT_RENDER_SCALE_QUALITY", "1")
        try:
            pygame.mixer.pre_init(44100, -16, 2, 1024)
        except Exception:
            pass
        pygame.init()
        from settings import Settings
        from sim import defs
        from gfx import common as C
        from gfx import art
        self.settings = Settings().load()
        defs.apply_overrides(self.settings.overrides)
        # 渲染分辨率：界面按 1600x900 设计，按缩放 S 原生渲染（4K 时 S=2.4）
        s = scale if scale is not None else (1.0 if headless else self._choose_scale())
        C.set_scale(s)
        art.configure(s)
        self._win = None
        if headless:
            self.screen = pygame.display.set_mode(C.screen_size())
        else:
            self._create_display()
        self.audio = None
        self.sound_data = None
        self.clock = pygame.time.Clock()
        self.scene = None
        self.running = True
        self.fps = 0.0
        self.show_fps = False

    # ------------------------------------------------------------ 显示与分辨率
    def window(self):
        """当前窗口的 pygame._sdl2 Window 对象。每个窗口只获取一次并一直持有：
        pygame 会把该对象的裸指针写入 SDL 窗口数据，之后每个鼠标/键盘/窗口事件都会引用它（event.window）；
        若对象被回收，后续事件就会访问已释放的内存导致程序崩溃。"""
        if self._win is None:
            from pygame._sdl2.video import Window
            self._win = Window.from_display_module()
        return self._win

    def _create_display(self):
        """按当前渲染分辨率创建窗口：SCALED 逻辑分辨率 = 渲染分辨率，窗口为其他尺寸时由 GPU 等比缩放。"""
        pygame = self.pg
        from gfx import common as C
        size = C.screen_size()
        self.screen = pygame.display.set_mode(size, pygame.SCALED | pygame.RESIZABLE)
        pygame.display.set_caption("塔战模拟器")
        self._relax_min_size()
        self._fit_window(*size)
        try:
            from gfx.art import make_emblem
            pygame.display.set_icon(make_emblem("light", 64))
        except Exception:
            pass
        if self.settings["fullscreen"]:
            try:
                pygame.display.toggle_fullscreen()
            except Exception:
                pass

    def _choose_scale(self):
        """根据设置选择渲染缩放。
        自动：窗口模式与初始窗口 1:1；全屏时与显示器的 16:9 区域 1:1（如 2560x1600 屏渲染 2560x1440）。"""
        from gfx import common as C
        key = self.settings.data.get("render_res", "auto")
        if key in C.RES_PRESETS:
            return C.RES_PRESETS[key][1] / C.SH
        try:
            dw, dh = self.pg.display.get_desktop_sizes()[0]
        except Exception:
            return 1.0
        if self.settings["fullscreen"]:
            k = min(dw / C.SW, dh / C.SH)
        else:
            k = min(dw * 0.92 / C.SW, dh * 0.86 / C.SH)
        return max(0.6, min(2.4, k))

    def apply_resolution(self):
        """按当前设置（渲染分辨率与全屏状态）重新选择缩放。若有变化则重建窗口与全部像素缓存，
        当前场景就地重建贴图（战局不受影响）。返回是否发生了切换。"""
        pygame = self.pg
        from gfx import common as C
        s = self._choose_scale()
        old = C.S
        if abs(s - old) < 1e-6:
            return False
        self._set_scale(s)
        try:
            # pygame 2.6 的 SCALED 窗口无法直接更换逻辑分辨率（failed to create renderer），需重建显示子系统
            pygame.display.quit()
            self._win = None          # 旧窗口已销毁，其 Window 对象不再被任何 SDL 窗口引用
            pygame.display.init()
            self._create_display()
        except Exception:
            _log_crash()
            self._set_scale(old)
            pygame.display.quit()
            self._win = None
            pygame.display.init()
            self._create_display()
            return False
        if self.scene is not None:
            try:
                self.scene.on_rescale(s / old)
            except Exception:
                _log_crash()
                from scenes.menu import MenuScene
                self.switch(MenuScene(self))
        return True

    def _set_scale(self, s):
        from gfx import common as C
        from gfx import art, sprites
        C.set_scale(s)
        art.configure(s)
        sprites.reset_bank()

    def toggle_fullscreen(self):
        """F11 / 设置页切换全屏。自动分辨率下同时重新匹配显示器像素，保持 1:1 原生清晰。"""
        st = self.settings
        st["fullscreen"] = not st["fullscreen"]
        if st.data.get("render_res", "auto") == "auto" and self.apply_resolution():
            return
        try:
            self.pg.display.toggle_fullscreen()
        except Exception:
            st["fullscreen"] = not st["fullscreen"]

    def _relax_min_size(self):
        """pygame 的 SCALED 模式会把窗口最小尺寸锁定为渲染分辨率（4K 渲染时窗口会超出小屏幕），在此解除。"""
        if sys.platform != "win32":
            return
        try:
            import ctypes
            wid = self.window().id
            for name in ("SDL2.dll", os.path.join(os.path.dirname(self.pg.__file__), "SDL2.dll")):
                try:
                    lib = ctypes.CDLL(name)
                except OSError:
                    continue
                lib.SDL_GetWindowFromID.restype = ctypes.c_void_p
                lib.SDL_GetWindowFromID.argtypes = [ctypes.c_uint32]
                wp = lib.SDL_GetWindowFromID(wid)
                if wp:
                    lib.SDL_SetWindowMinimumSize.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int]
                    lib.SDL_SetWindowMinimumSize(wp, 480, 270)
                    return
        except Exception:
            pass

    def _fit_window(self, sw, sh):
        pygame = self.pg
        try:
            win = self.window()
            dw, dh = pygame.display.get_desktop_sizes()[0]
            k = min(dw * 0.92 / sw, dh * 0.86 / sh, 1.0)
            w, h = int(sw * k), int(sh * k)
            win.size = (w, h)
            win.position = ((dw - w) // 2, max(0, (dh - h) // 2 - 20))
        except Exception:
            pass

    def switch(self, scene):
        if self.scene is not None:
            self.scene.leave()
        self.scene = scene
        scene.enter()

    def apply_volumes(self):
        if self.audio:
            self.audio.set_volumes(self.settings["music_vol"], self.settings["sfx_vol"])

    def click(self):
        if self.audio:
            self.audio.play("click", 0.6)

    def run(self):
        pygame = self.pg
        from gfx import common as C
        from scenes.loading import LoadingScene
        self.switch(LoadingScene(self))
        import time as _time
        autoquit = float(os.environ.get("TW_AUTOQUIT", "0") or 0)
        rescycle = os.environ.get("TW_RESCYCLE", "")
        fstest = os.environ.get("TW_FSTEST", "")
        t_start = _time.time()
        jumped = False
        cycled = False
        fs_step = 0
        while self.running:
            if autoquit:
                el = _time.time() - t_start
                if el > autoquit * 0.35 and not jumped and type(self.scene).__name__ == "MenuScene":
                    jumped = True
                    from scenes.battle import BattleScene, random_cfg
                    self.switch(BattleScene(self, random_cfg()))
                if rescycle and el > autoquit * 0.55 and not cycled:
                    # 测试：对局进行中切换渲染分辨率（就地重建当前战斗场景）
                    cycled = True
                    old = self.settings.data.get("render_res", "auto")
                    self.settings["render_res"] = rescycle
                    ok = self.apply_resolution()
                    self.settings["render_res"] = old
                    print("rescycle", rescycle, "ok=", ok, "screen=", self.screen.get_size(), "S=", round(C.S, 3),
                          "scene=", type(self.scene).__name__)
                if fstest and fs_step < 2 and el > autoquit * (0.7 + 0.12 * fs_step):
                    # 测试：自动分辨率下进入/退出全屏
                    fs_step += 1
                    self.toggle_fullscreen()
                    print("fullscreen", self.settings["fullscreen"], "screen=", self.screen.get_size(),
                          "window=", tuple(self.window().size), "S=", round(C.S, 3))
                if el > autoquit:
                    print("autoquit ok, scene=", type(self.scene).__name__, "fps=", round(self.fps),
                          "screen=", self.screen.get_size())
                    self.running = False
            dt = self.clock.tick(60) / 1000.0
            dt = min(dt, 0.05)
            self.fps = self.fps * 0.95 + (1.0 / max(dt, 1e-3)) * 0.05
            for ev in pygame.event.get():
                if ev.type == pygame.QUIT:
                    self.running = False
                elif ev.type == pygame.KEYDOWN and ev.key == pygame.K_F11:
                    self.toggle_fullscreen()
                    continue
                elif ev.type == pygame.KEYDOWN and ev.key == pygame.K_F3:
                    self.show_fps = not self.show_fps
                    continue
                elif ev.type == pygame.KEYDOWN and ev.key == pygame.K_m and not getattr(self.scene, "text_input", False):
                    if self.audio:
                        self.audio.muted = not self.audio.muted
                        self.audio._apply_music()
                    continue
                elif ev.type == pygame.KEYDOWN and ev.key == pygame.K_F12:
                    self.screenshot()
                    continue
                if ev.type in (pygame.MOUSEMOTION, pygame.MOUSEBUTTONDOWN, pygame.MOUSEBUTTONUP):
                    # 鼠标坐标统一换算为设计坐标（1600x900）
                    s = C.S
                    d = dict(ev.dict)
                    d["pos"] = (ev.pos[0] / s, ev.pos[1] / s)
                    if "rel" in d:
                        d["rel"] = (ev.rel[0] / s, ev.rel[1] / s)
                    ev = pygame.event.Event(ev.type, d)
                self.scene.handle(ev)
            self.scene.update(dt)
            self.scene.draw(self.screen)
            if self.show_fps:
                from gfx.common import blit_text
                blit_text(self.screen, f"FPS {self.fps:.0f}", 16, (120, 255, 120), (6, 880), "bottomleft",
                          bold=True, outline=1)
            pygame.display.flip()
        self.settings.save()
        self._shutdown_children()
        pygame.quit()

    def _shutdown_children(self):
        """关闭窗口 / 退出时结束后台子进程（视频渲染 worker 与 ffmpeg），避免残留。"""
        try:
            fn = getattr(self.scene, "shutdown", None)
            if fn is not None:
                fn()
        except Exception:
            _log_crash()
        try:
            import video
            video.shutdown_all()
        except Exception:
            pass

    def screenshot(self):
        import time
        from settings import default_video_dir
        d = default_video_dir()
        p = os.path.join(d, time.strftime("截图_%Y%m%d_%H%M%S.png"))
        try:
            self.pg.image.save(self.screen, p)
        except Exception:
            pass


def _log_crash():
    import traceback
    import time
    try:
        base = os.environ.get("APPDATA") or os.path.expanduser("~")
        d = os.path.join(base, "TowerWarSim")
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, "error.log"), "a", encoding="utf-8") as f:
            f.write(time.strftime("\n==== %Y-%m-%d %H:%M:%S ====\n"))
            f.write(traceback.format_exc())
        return os.path.join(d, "error.log")
    except Exception:
        return None


def selftest():
    """打包后自检：多进程统计 + 一场视频导出。结果写入 %APPDATA%/TowerWarSim/selftest.txt"""
    import time
    try:
        from procguard import install as _install_guard
        _install_guard()
    except Exception:
        pass
    from video import BatchRunner, find_ffmpeg
    from settings import data_dir
    lines = []
    t0 = time.time()
    jobs = [dict(idx=i + 1, f0="light", f1="undead", seed=100 + i, stats_only=True) for i in range(4)]
    r = BatchRunner(jobs, 4)
    while not r.done and time.time() - t0 < 300:
        r.poll()
        time.sleep(0.2)
    lines.append(f"stats: {[(k, v.get('ok'), v.get('winner')) for k, v in sorted(r.results.items())]} "
                 f"{time.time() - t0:.1f}s")
    r.shutdown()
    ff = find_ffmpeg()
    lines.append(f"ffmpeg: {ff}")
    out = os.path.join(data_dir(), "selftest_video")
    os.makedirs(out, exist_ok=True)
    t1 = time.time()
    jobs = [dict(idx=1, f0="mech", f1="elf", seed=7, out_dir=out, res="720p", fps=30, speed=8.0, audio=True,
                 stats_only=False, ffmpeg=ff, nvenc=False, music_vol=0.55, sfx_vol=0.75, quality="high",
                 numbers=True, overrides={}, threads=4)]
    r = BatchRunner(jobs, 1)
    while not r.done and time.time() - t1 < 600:
        r.poll()
        time.sleep(0.2)
    lines.append(f"video: {r.results} {time.time() - t1:.1f}s")
    r.shutdown()
    with open(os.path.join(data_dir(), "selftest.txt"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines))


def main():
    multiprocessing.freeze_support()
    here = os.path.dirname(os.path.abspath(__file__))
    if here not in sys.path:
        sys.path.insert(0, here)
    if "--selftest" in sys.argv:
        selftest()
        return
    _dpi_aware()
    # 放进“句柄关闭即终止”的 Job：正常退出、崩溃或被强制结束时，视频渲染 worker 与
    # ffmpeg 都会随游戏进程一起结束（关闭窗口时另有显式清理）。
    try:
        from procguard import install as _install_guard
        _install_guard()
    except Exception:
        pass
    app = None
    try:
        app = App()
        app.run()
    except Exception:
        path = _log_crash()
        if sys.platform == "win32":
            try:
                import ctypes
                ctypes.windll.user32.MessageBoxW(0, f"程序发生错误，日志已保存到：\n{path}", "塔战模拟器", 0x10)
            except Exception:
                pass
        raise
    finally:
        if app is not None:
            try:
                app._shutdown_children()
            except Exception:
                pass


if __name__ == "__main__":
    main()
