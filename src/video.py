"""视频工坊：多进程并行跑完多场战斗，并逐场渲染为 MP4（含配乐与音效）。"""
import os
import sys
import time
import shutil
import subprocess
import threading
import traceback

_Q = None
_PROCS = set()
_PROCS_LOCK = threading.Lock()


def find_ffmpeg():
    cands = []
    if getattr(sys, "frozen", False):
        cands.append(os.path.join(os.path.dirname(sys.executable), "ffmpeg.exe"))
        mp = getattr(sys, "_MEIPASS", None)
        if mp:
            cands.append(os.path.join(mp, "ffmpeg.exe"))
    here = os.path.dirname(os.path.abspath(__file__))
    cands.append(os.path.join(here, "ffmpeg.exe"))
    cands.append(os.path.join(here, "..", "ffmpeg.exe"))
    for c in cands:
        if os.path.exists(c):
            return c
    try:
        import imageio_ffmpeg
        p = imageio_ffmpeg.get_ffmpeg_exe()
        if p and os.path.exists(p):
            return p
    except Exception:
        pass
    p = shutil.which("ffmpeg")
    return p


def _popen_flags():
    if sys.platform == "win32":
        return dict(creationflags=0x08000000)   # CREATE_NO_WINDOW
    return {}


def _register(proc):
    with _PROCS_LOCK:
        _PROCS.add(proc)


def _unregister(proc):
    with _PROCS_LOCK:
        _PROCS.discard(proc)


def _kill_proc(proc):
    """结束一个 ffmpeg 及其可能的子进程；已经在退出时忽略。"""
    try:
        if proc.poll() is not None:
            return
    except Exception:
        pass
    try:
        if sys.platform == "win32":
            subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                           timeout=5, **_popen_flags())
        else:
            proc.terminate()
    except Exception:
        try:
            proc.kill()
        except Exception:
            pass


def _run_ff(cmd, timeout=None):
    """运行一次 ffmpeg（探测/合成音轨）并登记，保证退出时能被一起结束。返回 (rc, out, err)。"""
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, **_popen_flags())
    _register(proc)
    try:
        try:
            out, err = proc.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            _kill_proc(proc)
            try:
                proc.communicate(timeout=5)
            except Exception:
                pass
            raise
        return proc.returncode, out, err
    finally:
        _unregister(proc)


def shutdown_all():
    """结束本进程中所有仍在运行的 ffmpeg（关闭窗口/退出程序时调用）。"""
    with _PROCS_LOCK:
        procs = list(_PROCS)
    for p in procs:
        _kill_proc(p)
    for p in procs:
        try:
            p.wait(timeout=2)
        except Exception:
            pass
        _unregister(p)


def nvenc_available(ff):
    try:
        rc, _, _ = _run_ff([ff, "-hide_banner", "-loglevel", "error", "-f", "lavfi",
                            "-i", "color=c=black:s=256x256:d=0.2",
                            "-c:v", "h264_nvenc", "-f", "null", "-"], timeout=20)
        return rc == 0
    except Exception:
        return False


class _Settings(dict):
    def save(self):
        pass

    def save_overrides(self):
        pass


class _FakeApp:
    def __init__(self, st, audio):
        self.settings = _Settings(st)
        self.audio = audio
        self.headless = True
        self.running = True

    def switch(self, s):
        pass

    def click(self):
        pass

    def apply_volumes(self):
        pass


def _init(q):
    global _Q
    _Q = q


def _send(*msg):
    if _Q is not None:
        try:
            _Q.put(msg)
        except Exception:
            pass


def run_job(job):
    """在子进程中执行一场战斗。"""
    try:
        return _run(job)
    except Exception:
        err = traceback.format_exc()
        _send(job["idx"], "error", err[-600:])
        return dict(idx=job["idx"], ok=False, error=err[-600:])


def _run(job):
    os.environ["SDL_VIDEODRIVER"] = "dummy"
    os.environ["SDL_AUDIODRIVER"] = "dummy"
    here = os.path.dirname(os.path.abspath(__file__))
    if here not in sys.path:
        sys.path.insert(0, here)
    from sim import defs
    defs.apply_overrides(job.get("overrides") or {})
    idx = job["idx"]
    f0, f1 = job["f0"], job["f1"]
    if job.get("stats_only"):
        from sim.match import VersusMatch
        m = VersusMatch((f0, f1), seed=job["seed"], headless=True, ults=(job.get("u0"), job.get("u1")))
        last = 0
        while m.phase != "over" and m.t < 1500:
            m.update(1 / 30)
            if m.t - last > 30:
                last = m.t
                _send(idx, "progress", m.t, 0)
        return _result(job, m, None)
    import pygame
    pygame.init()
    pygame.display.set_mode((1, 1))
    from gfx import common as C
    from gfx import art, sprites
    res = job.get("res", "1080p")
    out_w, out_h = C.RES_PRESETS.get(res, (1920, 1080))
    # 按输出分辨率原生渲染（4K 即 3840x2160 逐像素绘制），不做任何放大
    scale = out_h / C.SH
    C.set_scale(scale)
    art.configure(scale)
    sprites.reset_bank()
    screen = pygame.Surface(C.screen_size())
    audio = None
    if job.get("audio"):
        from audio import SoundData, Recorder
        from settings import cache_dir
        data = SoundData()
        data.build(cache_dir())
        audio = Recorder(data, job.get("music_vol", 0.55), job.get("sfx_vol", 0.75))
    st = dict(quality=job.get("quality", "high"), show_numbers=job.get("numbers", True), speed=job.get("speed", 1.0),
              auto_next=False, best_waves={}, music_vol=job.get("music_vol", 0.55), sfx_vol=job.get("sfx_vol", 0.75))
    app = _FakeApp(st, audio)
    from scenes.battle import BattleScene
    scene = BattleScene(app, dict(mode="versus", f0=f0, f1=f1, u0=job.get("u0"), u1=job.get("u1"), seed=job["seed"],
                                  video=True, hud=job.get("hud", True)))
    scene.speed = job.get("speed", 1.0)
    scene.renderer.force_bloom = True          # 离线渲染：始终开启全屏泛光
    fps = job.get("fps", 30)
    w, h = screen.get_size()
    ff = job["ffmpeg"]
    out_dir = job["out_dir"]
    tmp_v = os.path.join(out_dir, f".tmp_{idx:03d}_v.mp4")
    crf = {"720p": 21, "1080p": 21, "1440p": 22, "4k": 23}.get(res, 21)
    if job.get("nvenc"):
        venc = ["-c:v", "h264_nvenc", "-preset", "p4", "-cq", str(crf + 2), "-b:v", "0"]
    else:
        venc = ["-c:v", "libx264", "-preset", "veryfast", "-crf", str(crf), "-threads", str(job.get("threads", 2))]
    # 逐帧送编码器：4K 下 pygame.image.tobytes(RGB) 每帧要额外转换约 12ms；
    # 屏幕本来就是 32 位 XRGB（内存字节序 B,G,R,0），直接把内部缓冲交给 ffmpeg 的 bgr0 输入，
    # 省掉每帧一次 33MB 的格式转换与临时对象。送进去的 RGB 像素与原来完全一致，
    # ffmpeg 解码出的画面逐字节相同（已对比验证）。
    masks = screen.get_masks()
    bpp = screen.get_bytesize()
    try:
        raw_ok = (screen.get_bitsize() == 32 and bpp == 4 and masks[:3] == (0x00FF0000, 0x0000FF00, 0x000000FF)
                  and screen.get_buffer().length == w * h * 4)
    except Exception:
        raw_ok = False
    pix_in = "bgr0" if raw_ok else "rgb24"
    cmd = [ff, "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", pix_in, "-s", f"{w}x{h}", "-r", str(fps),
           "-i", "-"] + venc + ["-pix_fmt", "yuv420p", "-movflags", "+faststart", tmp_v]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                            **_popen_flags())
    _register(proc)
    dt = 1.0 / fps
    frames = 0
    m = scene.match
    tail = 0.0
    max_frames = int(fps * 60 * 25)
    t0 = time.time()
    # 双缓冲 + 后台写帧：渲染下一帧的同时把上一帧交给 ffmpeg（管道写入/格式转换约占 4K 每帧 9ms）。
    # 两帧交替使用独立画面，写入线程只读取已完成的那一帧，帧顺序与单线程完全一致。
    import threading
    import queue as _queue
    import sys as _sys
    screen_b = pygame.Surface(screen.get_size()) if isinstance(screen, pygame.Surface) else None
    surfaces = [screen, screen_b] if screen_b is not None else [screen]
    events = [None] * len(surfaces)
    frames_q = _queue.Queue(maxsize=len(surfaces))
    write_err = []

    def _writer():
        while True:
            item = frames_q.get()
            if item is None:
                break
            surf, ev = item
            try:
                if raw_ok:
                    proc.stdin.write(surf.get_buffer())
                else:
                    proc.stdin.write(pygame.image.tobytes(surf, "RGB"))
            except Exception:
                write_err.append(_sys.exc_info()[1])
                ev.set()
                # 唤醒后续排队帧，避免主线程无限等待
                while True:
                    try:
                        it = frames_q.get_nowait()
                    except Exception:
                        break
                    if it is not None:
                        it[1].set()
                return
            ev.set()

    wt = threading.Thread(target=_writer, daemon=True)
    wt.start()
    try:
        while frames < max_frames:
            si = frames % len(surfaces)
            ev = events[si]
            if ev is not None:
                ev.wait(120.0)
                if not ev.is_set():
                    raise RuntimeError("等待编码器超时")
            if write_err:
                raise RuntimeError("ffmpeg 写入失败: " + str(write_err[0]))
            surf = surfaces[si]
            scene.update(dt)
            scene.draw(surf)
            ev = threading.Event()
            events[si] = ev
            try:
                frames_q.put((surf, ev), timeout=120.0)
            except Exception:
                raise RuntimeError("等待编码器超时")
            frames += 1
            if frames % (fps * 2) == 0:
                _send(idx, "progress", m.t, frames)
            if m.phase == "over":
                tail += dt
                if tail > 9.0:
                    break
        for _ in range(12000):
            if not frames_q.full():
                break
            time.sleep(0.01)
        try:
            frames_q.put(None, timeout=5.0)
        except Exception:
            pass
        wt.join(30.0)
        if write_err:
            raise RuntimeError("ffmpeg 写入失败: " + str(write_err[0]))
    finally:
        try:
            frames_q.put_nowait(None)
        except Exception:
            pass
        try:
            proc.stdin.close()
        except Exception:
            pass
        try:
            proc.wait()
        finally:
            _unregister(proc)
    if proc.returncode != 0:
        err = proc.stderr.read().decode("utf-8", "ignore")[-500:] if proc.stderr else ""
        raise RuntimeError("ffmpeg 编码失败: " + err)
    duration = frames / fps
    final = os.path.join(out_dir, _name(job, m, defs))
    if audio is not None:
        _send(idx, "mux", m.t, frames)
        wav = os.path.join(out_dir, f".tmp_{idx:03d}_a.wav")
        audio.render(duration, wav)
        cmd2 = [ff, "-y", "-loglevel", "error", "-i", tmp_v, "-i", wav, "-c:v", "copy", "-c:a", "aac", "-b:a", "160k",
                "-shortest", "-movflags", "+faststart", final]
        rc, _, _ = _run_ff(cmd2)
        try:
            os.remove(wav)
        except Exception:
            pass
        if rc != 0:
            os.replace(tmp_v, final)
        else:
            os.remove(tmp_v)
    else:
        os.replace(tmp_v, final)
    res = _result(job, m, final)
    res["render_s"] = time.time() - t0
    return res


def _name(job, m, defs):
    w = m.world
    a = defs.FACTIONS[job["f0"]]["short"]
    b = defs.FACTIONS[job["f1"]]["short"]
    ua = defs.ULTS[w.teams[0].ult]["name"] if w.teams[0].ult in defs.ULTS else ""
    ub = defs.ULTS[w.teams[1].ult]["name"] if w.teams[1].ult in defs.ULTS else ""
    if ua and ub:
        a = f"{a}({ua})"
        b = f"{b}({ub})"
    win = (job["f0"], job["f1"])[m.winner] if m.winner is not None else None
    wn = defs.FACTIONS[win]["short"] if win else "平局"
    t = int(m.t)
    return f"第{job['idx']:02d}场_{a}vs{b}_{wn}胜_{t // 60}分{t % 60:02d}秒.mp4"


def _result(job, m, path):
    w = m.world
    win = (job["f0"], job["f1"])[m.winner] if m.winner is not None else None
    return dict(idx=job["idx"], ok=True, winner=win, winner_side=m.winner, t=m.t, stage=m.stage,
                kills=(w.teams[0].stats["kills"], w.teams[1].stats["kills"]), path=path,
                fired=(w.teams[0].crisis_used, w.teams[1].crisis_used), ults=(w.teams[0].ult, w.teams[1].ult))


class BatchRunner:
    """在后台线程中驱动进程池，主线程轮询进度。"""

    def __init__(self, jobs, workers):
        import multiprocessing as mp
        import threading
        self.jobs = jobs
        self.ctx = mp.get_context("spawn")
        self.q = self.ctx.Queue()
        self.pool = self.ctx.Pool(processes=workers, initializer=_init, initargs=(self.q,))
        self.results = {}
        self.progress = {j["idx"]: ("waiting", 0.0, 0) for j in jobs}
        self.done = False
        self.cancelled = False
        self.t0 = time.time()
        self.thread = threading.Thread(target=self._drive, daemon=True)
        self.thread.start()

    def _drive(self):
        try:
            for res in self.pool.imap_unordered(run_job, self.jobs):
                self.results[res["idx"]] = res
                self.progress[res["idx"]] = ("done" if res.get("ok") else "error", res.get("t", 0.0), 0)
        except Exception:
            pass
        self.done = True
        try:
            self.pool.close()
            self.pool.join()
        except Exception:
            pass

    def poll(self):
        while True:
            try:
                msg = self.q.get_nowait()
            except Exception:
                break
            idx, kind = msg[0], msg[1]
            if idx in self.results:
                continue
            if kind == "progress":
                self.progress[idx] = ("running", msg[2], msg[3])
            elif kind == "mux":
                self.progress[idx] = ("mux", msg[2], msg[3])
            elif kind == "error":
                self.progress[idx] = ("error", 0.0, 0)

    def cancel(self):
        self.shutdown()

    def shutdown(self):
        """立即停止整个进程池以及每个 worker 下面的 ffmpeg（关闭窗口 / 退出程序时调用）。

        只 terminate worker 时，worker 正在写入的 ffmpeg 有可能变成孤儿继续跑；因此在
        Windows 上先按进程树结束每个 worker（/T 会连同它的 ffmpeg 一起结束），再收掉进程池。
        """
        if getattr(self, "_shutdown_done", False):
            return
        self._shutdown_done = True
        self.cancelled = True
        pids = []
        try:
            for p in self.pool._pool:
                try:
                    if p.is_alive() and p.pid:
                        pids.append(p.pid)
                except Exception:
                    pass
        except Exception:
            pass
        if sys.platform == "win32":
            for pid in pids:
                try:
                    subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"],
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                   timeout=5, **_popen_flags())
                except Exception:
                    pass
        try:
            self.pool.terminate()
        except Exception:
            pass
        try:
            t = threading.Thread(target=self.pool.join, daemon=True)
            t.start()
            t.join(5.0)
        except Exception:
            pass
        try:
            self.q.close()
            self.q.join_thread()
        except Exception:
            pass
        self.done = True
