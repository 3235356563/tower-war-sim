import os
import sys
import math

os.environ["SDL_VIDEODRIVER"] = "dummy"
import pygame  # noqa: E402

pygame.init()
pygame.display.set_mode((1, 1))
S = 1024
s = pygame.Surface((S, S), pygame.SRCALPHA)
# 背景圆角方块
for i in range(S // 2):
    f = i / (S / 2)
    c = (int(30 + 40 * (1 - f)), int(26 + 26 * (1 - f)), int(46 + 30 * (1 - f)), 255)
    pygame.draw.rect(s, c, (i // 3, i // 3, S - 2 * (i // 3), S - 2 * (i // 3)), border_radius=max(10, 200 - i // 3))
pygame.draw.rect(s, (255, 200, 90, 255), (8, 8, S - 16, S - 16), 24, border_radius=200)
# 光晕
for r in range(380, 0, -6):
    a = int(110 * (1 - r / 380) ** 2)
    pygame.draw.circle(s, (255, 190, 80, a), (S // 2, S // 2 - 40), r)
# 交叉双剑
for sgn in (-1, 1):
    x0, y0 = S // 2 - sgn * 330, 820
    x1, y1 = S // 2 + sgn * 260, 170
    pygame.draw.line(s, (40, 30, 30, 255), (x0, y0), (x1, y1), 64)
    pygame.draw.line(s, (220, 226, 236, 255), (x0, y0), (x1, y1), 44)
    pygame.draw.line(s, (255, 255, 255, 255), (x0 + sgn * 6, y0 - 6), (x1 + sgn * 6, y1 - 6), 10)
    gx, gy = x0 + (x1 - x0) * 0.18, y0 + (y1 - y0) * 0.18
    pygame.draw.line(s, (200, 150, 50, 255), (gx - 70, gy - sgn * 50), (gx + 70, gy + sgn * 50), 40)
# 塔
tower = [(S // 2 - 150, 860), (S // 2 + 150, 860), (S // 2 + 105, 360), (S // 2 - 105, 360)]
pygame.draw.polygon(s, (40, 30, 26, 255), [(x + 0, y + 14) for x, y in tower])
pygame.draw.polygon(s, (248, 240, 222, 255), tower)
pygame.draw.polygon(s, (214, 204, 186, 255), [(S // 2, 860), (S // 2 + 150, 860), (S // 2 + 105, 360), (S // 2, 360)])
for y in (520, 700):
    pygame.draw.rect(s, (255, 196, 70, 255), (S // 2 - 140, y, 280, 28))
pygame.draw.rect(s, (255, 196, 70, 255), (S // 2 - 150, 330, 300, 40), border_radius=10)
for i in range(5):
    x = S // 2 - 140 + i * 64
    pygame.draw.rect(s, (248, 240, 222, 255), (x, 270, 40, 70))
pygame.draw.polygon(s, (90, 150, 255, 255), [(S // 2 - 40, 610), (S // 2 + 40, 610), (S // 2 + 40, 470), (S // 2, 430),
                                             (S // 2 - 40, 470)])
pygame.draw.circle(s, (255, 230, 140, 255), (S // 2, 200), 70)
pygame.draw.circle(s, (255, 255, 255, 255), (S // 2 - 20, 180), 26)
icon = pygame.transform.smoothscale(s, (256, 256))
root = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
out = os.path.join(root, "assets")
os.makedirs(out, exist_ok=True)
tmp = os.path.join(root, "build")
os.makedirs(tmp, exist_ok=True)
png = os.path.join(tmp, "icon.png")
pygame.image.save(icon, png)
from PIL import Image  # noqa: E402

im = Image.open(png)
im.save(os.path.join(out, "icon.ico"), sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
print("icon ok -> assets/icon.ico")
