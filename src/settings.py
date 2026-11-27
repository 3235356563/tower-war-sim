"""设置与存档：音量、画质、视频工坊参数、危机模式纪录、数值控制台覆盖。"""
import copy
import json
import os

DEFAULTS = {
    "music_vol": 0.55,
    "sfx_vol": 0.75,
    "show_numbers": True,
    "quality": "high",
    "render_res": "auto",
    "fullscreen": False,
    "auto_next": True,
    "speed": 1.0,
    # 危机大招选择："default"（阵营默认）/ "random"（每场随机）/ 具体大招 key
    "last": {"f0": "light", "f1": "undead", "crisis_fac": "light", "difficulty": "normal",
             "u0": "default", "u1": "default", "crisis_ult": "default"},
    "video": {"f0": "light", "f1": "undead", "count": 6, "workers": 4, "res": "720p", "fps": 30,
              "speed": 1.0, "audio": True, "hud": True, "stats_only": False, "out_dir": "",
              "u0": "default", "u1": "default"},
    "best_waves": {},
}


def data_dir():
    base = os.environ.get("APPDATA") or os.path.expanduser("~")
    d = os.path.join(base, "TowerWarSim")
    os.makedirs(d, exist_ok=True)
    return d


def cache_dir():
    base = os.environ.get("LOCALAPPDATA") or data_dir()
    d = os.path.join(base, "TowerWarSim", "cache")
    os.makedirs(d, exist_ok=True)
    return d


def _merge(dst, src):
    for k, v in src.items():
        if isinstance(v, dict) and isinstance(dst.get(k), dict):
            _merge(dst[k], v)
        else:
            dst[k] = v


class Settings:
    def __init__(self):
        self.data = copy.deepcopy(DEFAULTS)
        self.path = os.path.join(data_dir(), "settings.json")
        self.ov_path = os.path.join(data_dir(), "unit_overrides.json")
        self.overrides = {}

    def load(self):
        try:
            with open(self.path, "r", encoding="utf-8") as f:
                _merge(self.data, json.load(f))
        except Exception:
            pass
        try:
            with open(self.ov_path, "r", encoding="utf-8") as f:
                self.overrides = json.load(f)
        except Exception:
            self.overrides = {}
        return self

    def save(self):
        try:
            with open(self.path, "w", encoding="utf-8") as f:
                json.dump(self.data, f, ensure_ascii=False, indent=1)
        except Exception:
            pass

    def save_overrides(self):
        try:
            with open(self.ov_path, "w", encoding="utf-8") as f:
                json.dump(self.overrides, f, ensure_ascii=False, indent=1)
        except Exception:
            pass

    def __getitem__(self, k):
        return self.data[k]

    def __setitem__(self, k, v):
        self.data[k] = v


def default_video_dir():
    for env in ("USERPROFILE",):
        p = os.environ.get(env)
        if p:
            d = os.path.join(p, "Videos", "塔战模拟器")
            try:
                os.makedirs(d, exist_ok=True)
                return d
            except Exception:
                pass
    d = os.path.join(data_dir(), "videos")
    os.makedirs(d, exist_ok=True)
    return d
