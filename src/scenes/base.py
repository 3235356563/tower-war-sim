class Scene:
    def __init__(self, app):
        self.app = app

    def enter(self):
        pass

    def leave(self):
        pass

    def handle(self, ev):
        pass

    def update(self, dt):
        pass

    def draw(self, screen):
        pass

    def on_rescale(self, ratio):
        """渲染分辨率改变后调用（ratio = 新缩放/旧缩放）：重建与像素尺寸相关的贴图。
        默认只重建通用渐变背景；含战场画面的场景自行覆盖。"""
        if getattr(self, "bg", None) is not None:
            from gfx import common as C
            self.bg = C.screen_gradient((14, 16, 24), (6, 7, 10))
