"""弹珠台物理：小球从顶部发射器落下，碰撞钉子，落入底部槽位决定出兵。"""
import math

W, H = 448, 256
NSLOTS = 10
SLOT_W = W / NSLOTS
BALL_R = 5.5
PEG_R = 3.6
ROWS = 8
ROW_Y0 = 50
ROW_DY = 17.5
PEG_DX = 32.0
DIV_TOP = 196
LAND_Y = H - 13
GRAVITY = 560.0
REST = 0.52
EMIT_Y = 18
EMIT_AMP = 150.0
EMIT_W = 1.71
WALL = 2.0
# 边缘钉子与墙的缝隙必须明显大于小球直径，否则小球会卡在墙和钉子之间
EDGE_MIN = WALL + 2 * BALL_R + 5.0 + PEG_R
# 防卡死：小球连续 STUCK_TIME 秒都停留在 STUCK_RADIUS 像素范围内，才判定为卡住，
# 此时向上施加带随机小角度的冲量；若始终无法落槽，超过 MAX_AGE 秒强制落入当前位置下方的槽
STUCK_RADIUS = 6.0
STUCK_TIME = 3.0
MAX_AGE = 15.0


def _build_pegs():
    pegs = []
    rows = []
    for r in range(ROWS):
        y = ROW_Y0 + r * ROW_DY
        off = 16.0 if r % 2 == 0 else 32.0
        start = len(pegs)
        x = off
        while x <= W - 15:
            px = min(max(x, EDGE_MIN), W - EDGE_MIN)
            pegs.append((px, y))
            x += PEG_DX
        rows.append((y, off, start, len(pegs) - start))
    return pegs, rows


PEGS, PEG_ROWS = _build_pegs()


class Ball:
    __slots__ = ("x", "y", "vx", "vy", "alive", "age", "trail", "spin", "extra", "uid", "still", "px", "py")

    def __init__(self, x, y, vx, vy, uid, extra=False):
        self.x = x
        self.y = y
        self.vx = vx
        self.vy = vy
        self.alive = True
        self.age = 0.0
        self.trail = []
        self.spin = 0.0
        self.extra = extra
        self.uid = uid
        self.still = 0.0
        self.px = x
        self.py = y


class Board:
    def __init__(self, rng, track=True, phase=None):
        self.rng = rng
        self.track = track            # 记录轨迹/发光（无界面模式可关闭）
        self.balls = []
        self.acc = 0.0
        self.jitter = 1.0
        # 随机初相位 + 抖动掉落间隔，保证两侧弹珠台的期望结果完全一致
        self.phase = rng.uniform(0, math.tau) if phase is None else phase
        self.emit_x = W / 2
        self.peg_glow = [0.0] * len(PEGS)
        self.slot_flash = [0.0] * NSLOTS
        self.hits = []                # [(peg_index, strength)]
        self.lands = []               # [(slot, ball)]
        self.drops = []               # [ball]
        self.pending_extra = []       # 分裂延迟发射
        self._uid = 0
        self.total = 0
        self.counts = [0] * NSLOTS
        self.kicks = 0                # 防卡死脱困次数
        self.forced = 0               # 超时强制落槽次数
        self.kick_fx = []             # [(x, y)] 供界面显示脱困特效

    def drop(self, x=None, extra=False):
        if x is None:
            x = self.emit_x
        self._uid += 1
        b = Ball(x + self.rng.uniform(-3, 3), EMIT_Y + 6, self.rng.uniform(-28, 28), self.rng.uniform(0, 30),
                 self._uid, extra)
        self.balls.append(b)
        if self.track:
            self.drops.append(b)
        return b

    def add_extra(self, n):
        for i in range(n):
            self.pending_extra.append(0.18 + i * 0.22)

    def update(self, dt, interval, active=True):
        self.phase += dt * EMIT_W
        self.emit_x = W / 2 + EMIT_AMP * math.sin(self.phase) * (0.75 + 0.25 * math.sin(self.phase * 0.37))
        if active and interval > 0:
            self.acc += dt
            if self.acc >= interval * self.jitter:
                self.acc -= interval * self.jitter
                self.jitter = self.rng.uniform(0.75, 1.25)
                self.drop(x=self.emit_x + self.rng.uniform(-8, 8))
        if self.pending_extra:
            keep = []
            for t in self.pending_extra:
                t -= dt
                if t <= 0:
                    self.drop(x=self.rng.uniform(80, W - 80), extra=True)
                else:
                    keep.append(t)
            self.pending_extra = keep
        landed = []
        if self.balls:
            sub = 4
            h = dt / sub
            for _ in range(sub):
                self._substep(h, landed)
            self.balls = [b for b in self.balls if b.alive]
            for b in self.balls:
                b.age += dt
                self._unstick(b, dt, landed)
                if self.track:
                    b.trail.append((b.x, b.y))
                    if len(b.trail) > 9:
                        del b.trail[0]
            self.balls = [b for b in self.balls if b.alive]
        if self.track:
            g = self.peg_glow
            k = dt * 2.5
            for i in range(len(g)):
                if g[i] > 0:
                    g[i] -= k
            for i in range(NSLOTS):
                if self.slot_flash[i] > 0:
                    self.slot_flash[i] -= dt
        for s, b in landed:
            self.total += 1
            self.counts[s] += 1
            if self.track:
                self.slot_flash[s] = 1.0
                self.lands.append((s, b))
        return landed

    def _unstick(self, b, dt, landed):
        """小球长时间几乎不动 → 向上施加带随机小角度的冲量；仍然无法落槽则超时强制落槽。

        以“锚点”判定：小球离开锚点 STUCK_RADIUS 像素即重置锚点与计时，
        只有连续 STUCK_TIME 秒都没离开才算卡住，正常弹跳不会误触。"""
        if dt <= 0:
            return
        dx = b.x - b.px
        dy = b.y - b.py
        if dx * dx + dy * dy > STUCK_RADIUS * STUCK_RADIUS or b.y >= LAND_Y - 4:
            b.px = b.x
            b.py = b.y
            b.still = 0.0
        else:
            b.still += dt
            if b.still >= STUCK_TIME:
                b.still = 0.0
                if b.x < WALL + EDGE_MIN + BALL_R:
                    side = 1          # 靠左墙 → 向右上方
                    ang = math.radians(self.rng.uniform(15.0, 30.0))
                elif b.x > W - WALL - EDGE_MIN - BALL_R:
                    side = -1         # 靠右墙 → 向左上方
                    ang = math.radians(self.rng.uniform(15.0, 30.0))
                else:
                    side = 1 if self.rng.random() < 0.5 else -1
                    ang = math.radians(self.rng.uniform(8.0, 25.0))
                spd = self.rng.uniform(170.0, 230.0)
                b.vx = math.sin(ang) * spd * side
                b.vy = -math.cos(ang) * spd
                b.y -= 1.0
                b.px = b.x
                b.py = b.y
                self.kicks += 1
                if self.track:
                    self.kick_fx.append((b.x, b.y))
        if b.age > MAX_AGE and b.alive:
            b.alive = False
            s = min(NSLOTS - 1, max(0, int(b.x // SLOT_W)))
            landed.append((s, b))
            self.forced += 1

    def _substep(self, h, landed):
        rng = self.rng
        balls = self.balls
        for b in balls:
            if not b.alive:
                continue
            b.vy += GRAVITY * h
            b.x += b.vx * h
            b.y += b.vy * h
            b.spin += b.vx * h / BALL_R
            # 侧墙
            if b.x < BALL_R + 2:
                b.x = BALL_R + 2
                b.vx = abs(b.vx) * 0.6
            elif b.x > W - BALL_R - 2:
                b.x = W - BALL_R - 2
                b.vx = -abs(b.vx) * 0.6
            # 钉子
            ri = int(round((b.y - ROW_Y0) / ROW_DY))
            for r in (ri - 1, ri, ri + 1):
                if r < 0 or r >= ROWS:
                    continue
                ry, off, start, cnt = PEG_ROWS[r]
                if abs(b.y - ry) > BALL_R + PEG_R + 1:
                    continue
                ci = int(round((b.x - off) / PEG_DX))
                for c in (ci - 1, ci, ci + 1):
                    if c < 0 or c >= cnt:
                        continue
                    idx = start + c
                    px, py = PEGS[idx]
                    dx = b.x - px
                    dy = b.y - py
                    rr = BALL_R + PEG_R
                    d2 = dx * dx + dy * dy
                    if d2 < rr * rr:
                        d = math.sqrt(d2) or 0.001
                        nx = dx / d
                        ny = dy / d
                        b.x = px + nx * rr
                        b.y = py + ny * rr
                        vn = b.vx * nx + b.vy * ny
                        if vn < 0:
                            b.vx -= (1 + REST) * vn * nx
                            b.vy -= (1 + REST) * vn * ny
                            b.vx += rng.uniform(-14, 14)
                            if self.track:
                                self.peg_glow[idx] = 1.0
                                self.hits.append((idx, -vn))
            # 隔板（竖直胶囊）
            if b.y > DIV_TOP - BALL_R:
                k0 = int(b.x // SLOT_W)
                for k in (k0, k0 + 1):
                    if k <= 0 or k >= NSLOTS:
                        continue
                    bx = k * SLOT_W
                    py = b.y if b.y > DIV_TOP else DIV_TOP
                    dx = b.x - bx
                    dy = b.y - py
                    rr = BALL_R + 1.6
                    d2 = dx * dx + dy * dy
                    if d2 < rr * rr:
                        d = math.sqrt(d2) or 0.001
                        nx = dx / d
                        ny = dy / d
                        b.x = bx + nx * rr
                        b.y = py + ny * rr
                        vn = b.vx * nx + b.vy * ny
                        if vn < 0:
                            b.vx -= 1.4 * vn * nx
                            b.vy -= 1.4 * vn * ny
            if b.y >= LAND_Y:
                b.alive = False
                s = int(b.x // SLOT_W)
                if s < 0:
                    s = 0
                elif s >= NSLOTS:
                    s = NSLOTS - 1
                landed.append((s, b))
        # 小球互撞
        n = len(balls)
        if n > 1:
            for i in range(n):
                a = balls[i]
                if not a.alive:
                    continue
                for j in range(i + 1, n):
                    c = balls[j]
                    if not c.alive:
                        continue
                    dx = c.x - a.x
                    dy = c.y - a.y
                    rr = BALL_R * 2
                    d2 = dx * dx + dy * dy
                    if d2 < rr * rr and d2 > 1e-6:
                        d = math.sqrt(d2)
                        nx = dx / d
                        ny = dy / d
                        ov = (rr - d) * 0.5
                        a.x -= nx * ov
                        a.y -= ny * ov
                        c.x += nx * ov
                        c.y += ny * ov
                        rv = (c.vx - a.vx) * nx + (c.vy - a.vy) * ny
                        if rv < 0:
                            imp = -(1 + 0.7) * rv * 0.5
                            a.vx -= imp * nx
                            a.vy -= imp * ny
                            c.vx += imp * nx
                            c.vy += imp * ny
