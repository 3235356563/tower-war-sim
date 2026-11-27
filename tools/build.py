"""打包为 Windows 完整目录版：python tools/build.py

输出 dist/塔战模拟器/（塔战模拟器.exe + _internal/ + ffmpeg + 文档 + factions）。
默认使用 onedir，避免单文件自解压在中文/长路径下无法创建临时目录的问题。
"""
import os
import shutil
import subprocess
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
SRC = os.path.join(ROOT, "src")
BUILD = os.path.join(ROOT, "build")
NAME = "塔战模拟器"
DIST_ROOT = os.path.join(ROOT, "dist")
DIST = os.path.join(DIST_ROOT, NAME)
ICON = os.path.join(ROOT, "assets", "icon.ico")

HIDDEN = ["scenes.loading", "scenes.menu", "scenes.select", "scenes.battle", "scenes.settings_scene",
          "scenes.console", "scenes.video_scene", "scenes.faction_import", "video", "audio", "settings",
          "sim.arena", "sim.tune", "sim.factions",
          "sim.match", "sim.world", "sim.plinko", "sim.defs", "gfx.renderer", "gfx.hud", "gfx.camera", "gfx.fx",
          "gfx.art", "gfx.sprites", "gfx.ui", "gfx.common", "gfx.dd", "pygame._sdl2", "pygame._sdl2.video",
          "sim.ults", "gfx.ultfx"]
EXCLUDE = ["tkinter", "PIL", "imageio", "imageio_ffmpeg", "av", "matplotlib", "scipy", "pandas", "IPython",
           "pytest", "setuptools", "pkg_resources", "unittest", "pydoc", "lib2to3"]


def main():
    ico = ICON
    if not os.path.exists(ico):
        subprocess.check_call([sys.executable, os.path.join(ROOT, "tools", "make_icon.py")])
    os.makedirs(DIST_ROOT, exist_ok=True)
    os.makedirs(BUILD, exist_ok=True)
    cmd = [sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--onedir", "--windowed",
           "--name", NAME, "--icon", ico, "--paths", SRC,
           "--distpath", DIST_ROOT, "--workpath", os.path.join(BUILD, "pyi"), "--specpath", BUILD]
    for h in HIDDEN:
        cmd += ["--hidden-import", h]
    for e in EXCLUDE:
        cmd += ["--exclude-module", e]
    cmd.append(os.path.join(SRC, "main.py"))
    print(" ".join(cmd))
    subprocess.check_call(cmd, cwd=ROOT)
    # 视频导出所需的 ffmpeg
    try:
        import imageio_ffmpeg
        ff = imageio_ffmpeg.get_ffmpeg_exe()
        shutil.copyfile(ff, os.path.join(DIST, "ffmpeg.exe"))
        print("ffmpeg copied")
    except Exception as e:
        print("ffmpeg copy failed:", e)
    shutil.copyfile(os.path.join(ROOT, "使用说明.txt"), os.path.join(DIST, "使用说明.txt"))
    for doc in ("AGENTS.md", "LICENSE"):
        p = os.path.join(ROOT, doc)
        if os.path.exists(p):
            shutil.copyfile(p, os.path.join(DIST, doc))
    # 阵营 JSON 规范与示例：放在 exe 同级的 factions/，「示例模板」按钮直接指向这里
    src_fac = os.path.join(ROOT, "factions")
    if os.path.isdir(src_fac):
        dst_fac = os.path.join(DIST, "factions")
        if os.path.isdir(dst_fac):
            shutil.rmtree(dst_fac)   # 清掉上次构建残留，保证只带上本分发保留的阵营
        shutil.copytree(src_fac, dst_fac)
        print("factions copied")
    print("done ->", DIST)


if __name__ == "__main__":
    main()
