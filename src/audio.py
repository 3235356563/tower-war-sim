"""程序化音频：numpy 合成全部音效与配乐（含自适应战斗双层配乐），
实时播放管理（音乐/音效独立音量），以及离线录制混音（用于导出视频）。"""
import math
import os
import wave

import numpy as np

SR = 44100
VERSION = "v4"


# ================================================================ 合成基础
def _n(d):
    return max(1, int(d * SR))


def _t(n):
    return np.arange(n, dtype=np.float32) / SR


def env_exp(n, decay):
    return np.exp(-np.arange(n, dtype=np.float32) / (decay * SR)).astype(np.float32)


def adsr(n, a, d, s, r):
    e = np.full(n, s, np.float32)
    na = min(n, _n(a))
    nd = min(n - na, _n(d))
    e[:na] = np.linspace(0, 1, na, endpoint=False)
    if nd > 0:
        e[na:na + nd] = np.linspace(1, s, nd, endpoint=False)
    nr = min(n, _n(r))
    if nr > 0:
        e[-nr:] *= np.linspace(1, 0, nr)
    return e


def _filt(x, H):
    X = np.fft.rfft(x)
    return np.fft.irfft(X * H, len(x)).astype(np.float32)


def lowpass(x, fc, order=2):
    f = np.fft.rfftfreq(len(x), 1 / SR)
    return _filt(x, 1 / (1 + (f / fc) ** (2 * order)))


def highpass(x, fc, order=2):
    f = np.fft.rfftfreq(len(x), 1 / SR)
    r = (f / fc) ** (2 * order)
    return _filt(x, r / (1 + r))


def bandpass(x, lo, hi):
    return highpass(lowpass(x, hi), lo)


_RNG = np.random.default_rng(12345)


def noise(n):
    return _RNG.uniform(-1, 1, n).astype(np.float32)


def sine(freq, n, phase=0.0):
    return np.sin(2 * np.pi * freq * _t(n) + phase).astype(np.float32)


def sweep(f0, f1, n, curve=1.0):
    k = np.linspace(0, 1, n, dtype=np.float32) ** curve
    f = f0 + (f1 - f0) * k
    ph = 2 * np.pi * np.cumsum(f) / SR
    return np.sin(ph).astype(np.float32)


def sweep_exp(f0, f1, n):
    k = np.linspace(0, 1, n, dtype=np.float32)
    f = f0 * (f1 / f0) ** k
    return np.sin(2 * np.pi * np.cumsum(f) / SR).astype(np.float32)


def saw(freq, n, H=14, roll=1.0, detune=0.0):
    t = _t(n)
    out = np.zeros(n, np.float32)
    f = freq * (2 ** (detune / 1200))
    ph = _RNG.uniform(0, 6.28)
    for k in range(1, H + 1):
        if k * f > SR / 2 - 2000:
            break
        out += np.sin(2 * np.pi * k * f * t + ph * k) / (k ** roll)
    return out * 0.55


def square(freq, n, H=9):
    t = _t(n)
    out = np.zeros(n, np.float32)
    for k in range(1, H * 2, 2):
        if k * freq > SR / 2 - 2000:
            break
        out += np.sin(2 * np.pi * k * freq * t) / k
    return out * 0.7


def midi(m):
    return 440.0 * 2 ** ((m - 69) / 12)


def norm(x, peak=0.9):
    m = float(np.max(np.abs(x))) or 1.0
    return (x / m * peak).astype(np.float32)


def stereo(x, pan=0.0):
    a = (pan + 1) * math.pi / 4
    return np.stack([x * math.cos(a) * 1.414, x * math.sin(a) * 1.414], axis=1).astype(np.float32)


# ================================================================ 乐器
def i_pluck(freq, dur):
    n = _n(dur)
    t = _t(n)
    out = np.zeros(n, np.float32)
    for k in range(1, 9):
        if k * freq > SR / 2 - 1000:
            break
        out += np.sin(2 * np.pi * k * freq * t) * np.exp(-t * (2.5 + 2.2 * k)) / k
    out *= adsr(n, 0.004, 0.0, 1.0, 0.05)
    return out


def i_pad(freq, dur):
    n = _n(dur)
    x = saw(freq, n, 9, 1.35, -8) + saw(freq, n, 9, 1.35, 8) + 0.6 * saw(freq * 0.5, n, 6, 1.5)
    return x * adsr(n, min(0.35, dur * 0.3), 0.2, 0.85, min(0.5, dur * 0.4)) * 0.4


def i_bass(freq, dur):
    n = _n(dur)
    x = sine(freq, n) + 0.35 * saw(freq, n, 6, 1.2) + 0.25 * sine(freq * 2, n)
    return x * adsr(n, 0.006, 0.12, 0.6, 0.06)


def i_brass(freq, dur):
    n = _n(dur)
    dark = saw(freq, n, 4, 1.0) + saw(freq * 1.003, n, 4, 1.0)
    bright = saw(freq, n, 14, 1.0) + saw(freq * 0.997, n, 14, 1.0)
    e = adsr(n, 0.03, 0.15, 0.7, 0.12)
    br = adsr(n, 0.05, 0.25, 0.35, 0.1)
    return (dark * (1 - br) + bright * br) * e * 0.5


def i_stacc(freq, dur):
    n = _n(dur)
    x = saw(freq, n, 10, 1.1) + saw(freq * 1.004, n, 10, 1.1)
    return x * adsr(n, 0.005, 0.08, 0.3, 0.04) * 0.45


def i_choir(freq, dur):
    n = _n(dur)
    t = _t(n)
    vib = 1 + 0.004 * np.sin(2 * np.pi * 5.2 * t)
    ph = 2 * np.pi * np.cumsum(freq * vib) / SR
    out = np.zeros(n, np.float32)
    for k, a in ((1, 1.0), (2, 0.5), (3, 0.35), (4, 0.25), (5, 0.12), (6, 0.08)):
        hf = k * freq
        form = math.exp(-((hf - 750) / 500) ** 2) + 0.6 * math.exp(-((hf - 1150) / 400) ** 2) + 0.4
        out += np.sin(ph * k).astype(np.float32) * a * form
    return out * adsr(n, 0.4, 0.3, 0.8, 0.5) * 0.35


def i_bell(freq, dur):
    n = _n(dur)
    t = _t(n)
    out = np.zeros(n, np.float32)
    for r, a, d in ((1.0, 1.0, 1.4), (2.0, 0.5, 0.9), (2.76, 0.35, 0.6), (5.4, 0.2, 0.3), (8.93, 0.1, 0.15)):
        out += np.sin(2 * np.pi * freq * r * t) * a * np.exp(-t / d)
    return out * adsr(n, 0.002, 0, 1, 0.05) * 0.5


def d_taiko(n_dur=0.9, f0=95, f1=42):
    n = _n(n_dur)
    x = sweep_exp(f0, f1, n) * env_exp(n, 0.28)
    x += lowpass(noise(n), 900) * env_exp(n, 0.04) * 0.9
    return x


def d_kick():
    n = _n(0.4)
    return sweep_exp(140, 42, n) * env_exp(n, 0.12) + lowpass(noise(n), 2000) * env_exp(n, 0.01) * 0.4


def d_snare():
    n = _n(0.3)
    return bandpass(noise(n), 900, 7000) * env_exp(n, 0.07) * 0.9 + sine(190, n) * env_exp(n, 0.05) * 0.6


def d_hat():
    n = _n(0.08)
    return highpass(noise(n), 6000) * env_exp(n, 0.018) * 0.6


def i_gong(freq=110, dur=4.0):
    n = _n(dur)
    t = _t(n)
    out = np.zeros(n, np.float32)
    for r, a, d in ((1.0, 1.0, 2.6), (1.48, 0.7, 2.0), (1.93, 0.6, 1.6), (2.47, 0.45, 1.2), (3.1, 0.3, 0.9),
                    (4.2, 0.2, 0.6)):
        out += np.sin(2 * np.pi * freq * r * t + 0.3 * np.sin(2 * np.pi * 1.3 * r * t)) * a * np.exp(-t / d)
    out += lowpass(noise(n), 3000) * env_exp(n, 0.05) * 0.3
    return out * adsr(n, 0.01, 0, 1, 0.3)


def reverb(st, seconds=1.8, wet=0.28, circular=False, seed=7):
    n = len(st)
    m = _n(seconds)
    rng = np.random.default_rng(seed)
    decay = np.exp(-np.arange(m) / SR * (6.9 / seconds)).astype(np.float32)
    out = np.empty_like(st)
    for ch in range(2):
        ir = (rng.standard_normal(m).astype(np.float32) * decay)
        ir = lowpass(ir, 4500)
        ir /= math.sqrt(float(np.sum(ir ** 2))) or 1.0
        if circular:
            N = n
            irp = np.zeros(N, np.float32)
            irp[:min(m, N)] = ir[:min(m, N)]
            y = np.fft.irfft(np.fft.rfft(st[:, ch]) * np.fft.rfft(irp), N)
        else:
            N = 1 << int(math.ceil(math.log2(n + m)))
            y = np.fft.irfft(np.fft.rfft(st[:, ch], N) * np.fft.rfft(ir, N), N)[:n]
        out[:, ch] = st[:, ch] * (1 - wet * 0.5) + y.astype(np.float32) * wet
    return out


class Seq:
    """简易音序器（循环轨道，超出尾部自动回卷）。"""

    def __init__(self, dur):
        self.n = _n(dur)
        self.buf = np.zeros((self.n, 2), np.float32)

    def add(self, sig, t, gain=1.0, pan=0.0):
        i = int(t * SR) % self.n
        a = (pan + 1) * math.pi / 4
        gl = gain * math.cos(a) * 1.414
        gr = gain * math.sin(a) * 1.414
        L = len(sig)
        first = min(L, self.n - i)
        self.buf[i:i + first, 0] += sig[:first] * gl
        self.buf[i:i + first, 1] += sig[:first] * gr
        rest = L - first
        if rest > 0:
            rest = min(rest, self.n)
            self.buf[:rest, 0] += sig[first:first + rest] * gl
            self.buf[:rest, 1] += sig[first:first + rest] * gr


def chord_notes(root, minor, base=50):
    r = root
    while r < base:
        r += 12
    while r >= base + 12:
        r -= 12
    third = 3 if minor else 4
    return [r, r + third, r + 7]


# ================================================================ 配乐
def build_battle():
    """生成器：逐小节合成，最后 return (a, b)。"""
    bpm = 112
    beat = 60 / bpm
    bar = beat * 4
    prog = [(2, True), (10, False), (5, False), (0, False), (2, True), (10, False), (7, True), (9, False)] * 2
    dur = bar * len(prog)
    A = Seq(dur)
    B = Seq(dur)
    for bi, (root, minor) in enumerate(prog):
        yield bi / len(prog)
        t0 = bi * bar
        notes = chord_notes(root, minor, 50)
        # ---- A 层：铺底弦乐、贝斯、琶音、轻打击
        for k, m in enumerate(notes):
            A.add(i_pad(midi(m), bar + 0.3), t0, 0.16, pan=(k - 1) * 0.35)
        bass = chord_notes(root, minor, 38)[0]
        for e in range(8):
            m = bass + (12 if e % 4 == 3 else 0)
            A.add(i_bass(midi(m), beat * 0.48), t0 + e * beat / 2, 0.42)
        arp = notes + [notes[0] + 12, notes[1] + 12, notes[2] + 12]
        pattern = [0, 1, 2, 3, 4, 3, 2, 1, 0, 2, 4, 5, 4, 2, 1, 2]
        for s, idx in enumerate(pattern):
            A.add(i_pluck(midi(arp[idx] + 12), 0.45), t0 + s * beat / 4, 0.12, pan=-0.5 + (s % 4) * 0.33)
        for e in range(8):
            A.add(d_hat(), t0 + e * beat / 2 + (beat / 4 if e % 2 else 0) * 0, 0.18 if e % 2 else 0.1, pan=0.3)
        # ---- B 层：太鼓、军鼓、铜管、断奏弦乐、合唱
        for pos, g in ((0, 1.0), (1.5, 0.6), (2, 0.85), (3, 0.6), (3.5, 0.5)):
            B.add(d_taiko(), t0 + pos * beat, 0.55 * g)
        for pos in (1, 3):
            B.add(d_snare(), t0 + pos * beat, 0.32, pan=0.1)
        if bi % 2 == 1:
            for k in range(4):
                B.add(d_snare(), t0 + 3 * beat + k * beat / 4, 0.12 + 0.05 * k, pan=-0.1)
        for pos, ln in ((0, 0.42), (2.5, 0.3), (3.0, 0.3)):
            for k, m in enumerate(notes):
                B.add(i_brass(midi(m + 12 if k == 0 else m), beat * ln * 2), t0 + pos * beat, 0.13,
                      pan=(k - 1) * 0.4)
        for s in range(16):
            m = notes[0] + (7 if s % 4 == 2 else 0) + 12
            B.add(i_stacc(midi(m), beat * 0.22), t0 + s * beat / 4, 0.085 if s % 4 else 0.12, pan=0.4)
        for k, m in enumerate(notes):
            B.add(i_choir(midi(m + 12), bar + 0.4), t0, 0.07, pan=(k - 1) * 0.5)
    yield 1.0
    a = reverb(A.buf, 1.6, 0.22, circular=True)
    yield 1.0
    b = reverb(B.buf, 1.4, 0.18, circular=True, seed=9)
    peak = max(float(np.max(np.abs(a + b))), 1e-3)
    return (a / peak * 0.85).astype(np.float32), (b / peak * 0.85).astype(np.float32)


def build_menu():
    bpm = 72
    beat = 60 / bpm
    bar = beat * 4
    prog = [(2, True), (5, False), (0, False), (7, True), (2, True), (10, False), (0, False), (9, False)]
    dur = bar * len(prog)
    S = Seq(dur)
    melody = [69, 72, 74, 76, 74, 72, 69, 67, 65, 67, 69, 72, 74, 72, 69, None]
    for bi, (root, minor) in enumerate(prog):
        yield bi / len(prog)
        t0 = bi * bar
        notes = chord_notes(root, minor, 50)
        for k, m in enumerate(notes):
            S.add(i_pad(midi(m), bar + 0.6), t0, 0.14, pan=(k - 1) * 0.5)
        S.add(i_pad(midi(notes[0] - 12), bar + 0.6), t0, 0.12)
        arp = [notes[0], notes[1], notes[2], notes[0] + 12, notes[2], notes[1], notes[0] + 12, notes[1] + 12]
        for s, m in enumerate(arp):
            S.add(i_pluck(midi(m + 12), 0.9), t0 + s * beat / 2, 0.1, pan=-0.6 + s * 0.17)
        for half in range(2):
            m = melody[(bi * 2 + half) % len(melody)]
            if m is not None:
                S.add(i_bell(midi(m + 12), 2.2), t0 + half * beat * 2, 0.11, pan=0.2)
    out = reverb(S.buf, 2.6, 0.38, circular=True)
    return norm(out, 0.8)


def build_victory():
    dur = 4.2
    S = Seq(dur + 3)
    beat = 0.16
    for i, m in enumerate((62, 66, 69, 74)):
        S.add(i_brass(midi(m), 0.25), i * beat, 0.3)
    for m in (62, 66, 69, 74, 78):
        S.add(i_brass(midi(m), 2.6), 4 * beat, 0.2)
        S.add(i_choir(midi(m), 3.2), 4 * beat, 0.12)
    for k in range(10):
        S.add(d_taiko(0.6, 120, 60), 4 * beat + k * 0.06, 0.12 + k * 0.03)
    S.add(i_gong(140, 3.0), 4 * beat, 0.25)
    out = reverb(S.buf[:_n(dur)], 2.0, 0.3)
    return norm(out, 0.85)


def build_defeat():
    dur = 4.5
    S = Seq(dur + 2)
    for i, m in enumerate((69, 65, 62, 61)):
        S.add(i_pad(midi(m), 1.4), i * 0.7, 0.3)
    S.add(i_pad(midi(38), 4.0), 0, 0.3)
    S.add(i_gong(70, 4.0), 0.0, 0.35)
    out = reverb(S.buf[:_n(dur)], 2.5, 0.35)
    return norm(out, 0.8)


# ================================================================ 音效
def build_sfx():
    S = {}

    def add(k, x, peak=0.9):
        S.setdefault(k, []).append(norm(x, peak))

    for m in (84, 86, 88, 91, 93, 96):
        n = _n(0.09)
        add("peg", (sine(midi(m), n) + 0.3 * sine(midi(m) * 2.01, n)) * env_exp(n, 0.025), 0.5)
    for ms in ((76, 81), (79, 84), (74, 79)):
        n = _n(0.5)
        x = sum(i_bell(midi(m), 0.5) * 0.6 for m in ms)
        add("land", x, 0.55)
    n = _n(1.2)
    x = np.zeros(n, np.float32)
    for i, m in enumerate((72, 76, 79, 84, 88)):
        b = i_bell(midi(m), 1.2 - i * 0.08)
        x[_n(i * 0.07):_n(i * 0.07) + len(b)] += b[:n - _n(i * 0.07)]
    add("land_rare", x, 0.7)
    n = _n(0.25)
    add("locked", sweep_exp(220, 90, n) * env_exp(n, 0.05) + lowpass(noise(n), 1500) * env_exp(n, 0.01) * 0.6, 0.5)
    n = _n(0.45)
    add("spawn", (sweep_exp(260, 880, n) * 0.5 + bandpass(noise(n), 2000, 8000) * 0.3) * adsr(n, 0.05, 0.1, 0.5, 0.25), 0.4)
    n = _n(2.5)
    x = d_taiko(1.5, 70, 30)
    y = np.zeros(n, np.float32)
    y[:len(x)] += x * 0.9
    for m in (50, 57, 62, 66, 69):
        y += i_choir(midi(m), 2.5)[:n] * 0.5
    add("legend", y, 0.85)
    for base in (2100, 2500, 1800):
        n = _n(0.22)
        t = _t(n)
        x = sum(np.sin(2 * np.pi * base * r * t) * a for r, a in ((1, 1), (1.53, 0.6), (2.31, 0.4), (3.07, 0.3)))
        x = x * env_exp(n, 0.06) + highpass(noise(n), 3000) * env_exp(n, 0.012) * 1.2
        add("sword", x, 0.45)
    for f in (130, 95):
        n = _n(0.18)
        add("hit", sweep_exp(f, f * 0.5, n) * env_exp(n, 0.05) + lowpass(noise(n), 1200) * env_exp(n, 0.02), 0.5)
    n = _n(0.3)
    add("bow", sweep_exp(330, 260, n) * env_exp(n, 0.06) * 0.5 + bandpass(noise(n), 1500, 6000) *
        adsr(n, 0.02, 0.05, 0.3, 0.2) * 0.5, 0.35)
    n = _n(0.25)
    add("whoosh", bandpass(noise(n), 400, 2500) * adsr(n, 0.08, 0.05, 0.6, 0.1), 0.35)
    for b in (1800, 2400):
        n = _n(0.35)
        x = np.zeros(n, np.float32)
        for k in range(6):
            f = b * (1 + 0.25 * k)
            s = _n(k * 0.035)
            bl = sine(f, n - s) * env_exp(n - s, 0.05)
            x[s:] += bl
        add("magic", x, 0.35)
    n = _n(0.6)
    add("holy", (sum(i_bell(midi(m), 0.6) for m in (81, 88, 93)) + highpass(noise(n), 5000) * env_exp(n, 0.2) * 0.2), 0.45)
    n = _n(0.45)
    add("shadow", lowpass(noise(n), 900) * adsr(n, 0.05, 0.1, 0.5, 0.25) + sweep_exp(180, 70, n) * env_exp(n, 0.2) * 0.5, 0.4)
    n = _n(0.12)
    add("gun", highpass(noise(n), 800) * env_exp(n, 0.02) + sweep_exp(400, 120, n) * env_exp(n, 0.02) * 0.6, 0.32)
    n = _n(0.6)
    add("rocket", bandpass(noise(n), 300, 3000) * adsr(n, 0.02, 0.1, 0.6, 0.35), 0.4)
    n = _n(0.7)
    add("cannon", sweep_exp(120, 40, n) * env_exp(n, 0.15) + lowpass(noise(n), 1500) * env_exp(n, 0.06), 0.6)
    for lp in (1800, 1200):
        n = _n(1.1)
        add("explosion", lowpass(noise(n), lp) * env_exp(n, 0.22) + sweep_exp(90, 30, n) * env_exp(n, 0.25) * 0.8, 0.7)
    n = _n(2.6)
    add("big_boom", lowpass(noise(n), 900) * env_exp(n, 0.6) + sweep_exp(70, 25, n) * env_exp(n, 0.7) +
        lowpass(noise(n), 4000) * env_exp(n, 0.05) * 0.6, 0.9)
    n = _n(0.4)
    x = np.zeros(n, np.float32)
    for k in range(14):
        s = int(_RNG.uniform(0, n - 2000))
        L = int(_RNG.uniform(200, 1800))
        x[s:s + L] += highpass(noise(L), 2500) * env_exp(L, 0.006)
    add("zap", x + sweep_exp(1200, 300, n) * env_exp(n, 0.05) * 0.4, 0.42)
    n = _n(0.35)
    add("flame", bandpass(noise(n), 300, 4000) * adsr(n, 0.04, 0.05, 0.7, 0.15), 0.25)
    n = _n(0.6)
    add("frost", sum(i_bell(midi(m), 0.6) for m in (96, 100, 103)) * 0.5 + highpass(noise(n), 4000) *
        adsr(n, 0.05, 0.1, 0.5, 0.3) * 0.5, 0.4)
    n = _n(0.8)
    add("heal", sum(np.roll(i_bell(midi(m), 0.8), _n(i * 0.08)) for i, m in enumerate((79, 83, 86, 91))), 0.35)
    n = _n(1.0)
    add("nova", (bandpass(noise(n), 500, 5000) * adsr(n, 0.15, 0.2, 0.4, 0.5) +
                 sum(i_pad(midi(m), 1.0) for m in (62, 66, 69)) * 0.8), 0.6)
    n = _n(1.0)
    add("stomp", sweep_exp(80, 28, n) * env_exp(n, 0.3) + lowpass(noise(n), 600) * env_exp(n, 0.25) * 1.2, 0.8)
    n = _n(1.6)
    x = saw(110, n, 12) * 0.3 + saw(165, n, 12) * 0.2
    x = (x + sweep_exp(300, 1400, n) * 0.4) * adsr(n, 0.1, 0.2, 0.7, 0.4)
    add("laser", x + highpass(noise(n), 2000) * adsr(n, 0.05, 0.1, 0.3, 0.4) * 0.3, 0.55)
    n = _n(1.2)
    t = _t(n)
    add("roar", (saw(85, n, 10) * (1 + 0.6 * np.sin(2 * np.pi * 18 * t)) + lowpass(noise(n), 700)) *
        adsr(n, 0.08, 0.3, 0.6, 0.5), 0.7)
    n = _n(0.25)
    add("death", lowpass(noise(n), 2500) * env_exp(n, 0.05) + sweep_exp(300, 120, n) * env_exp(n, 0.06) * 0.4, 0.3)
    n = _n(0.35)
    add("death_mech", highpass(noise(n), 1500) * env_exp(n, 0.08) + sweep_exp(900, 200, n) * env_exp(n, 0.1) * 0.5, 0.35)
    n = _n(0.3)
    x = np.zeros(n, np.float32)
    for k in range(6):
        s = int(_RNG.uniform(0, n - 1500))
        x[s:s + 1200] += bandpass(noise(1200), 1500, 6000) * env_exp(1200, 0.004)
    add("bones", x, 0.35)
    n = _n(0.4)
    add("struct_hit", lowpass(noise(n), 2500) * env_exp(n, 0.06) + sweep_exp(160, 70, n) * env_exp(n, 0.08) * 0.5, 0.45)
    n = _n(3.5)
    x = lowpass(noise(n), 700) * env_exp(n, 0.9) + sweep_exp(60, 22, n) * env_exp(n, 1.0) * 0.9
    for k in range(20):
        s = int(_RNG.uniform(0, n * 0.7))
        L = _n(0.12)
        x[s:s + L] += bandpass(noise(L), 800, 4000) * env_exp(L, 0.03) * 0.5
    add("collapse", x, 0.95)
    n = _n(4.0)
    g = i_gong(98, 4.0)
    for m in (50, 57, 62, 65):
        b = i_brass(midi(m), 2.2)
        g[:len(b)] += b * 0.5
    add("stage", g, 0.85)
    n = _n(1.6)
    t = _t(n)
    f = np.where((t * 2.5).astype(int) % 2 == 0, 880, 660)
    x = np.sin(2 * np.pi * np.cumsum(f) / SR) * 0.6 + np.sin(2 * np.pi * np.cumsum(f * 1.5) / SR) * 0.25
    add("crisis", x * adsr(n, 0.02, 0.1, 0.8, 0.3), 0.55)
    n = _n(2.2)
    add("horn", (i_brass(midi(38), 2.2) + i_brass(midi(45), 2.2) * 0.7) * adsr(n, 0.25, 0.3, 0.8, 0.6), 0.75)
    n = _n(0.06)
    add("click", sine(1400, n) * env_exp(n, 0.012), 0.3)
    n = _n(0.05)
    add("hover", sine(2200, n) * env_exp(n, 0.008), 0.12)
    n = _n(1.3)
    w = sweep_exp(1800, 300, _n(0.8)) * 0.4
    x = np.zeros(n, np.float32)
    x[:len(w)] += w * adsr(len(w), 0.05, 0.1, 0.8, 0.1)
    e = lowpass(noise(_n(0.5)), 1400) * env_exp(_n(0.5), 0.15) + sweep_exp(90, 30, _n(0.5)) * env_exp(_n(0.5), 0.2)
    x[_n(0.8):_n(0.8) + len(e)] += e[:n - _n(0.8)]
    add("meteor", x, 0.7)
    n = _n(1.4)
    x = sweep_exp(200, 2400, n) * adsr(n, 0.6, 0.0, 1.0, 0.05) * 0.3
    zap = highpass(noise(_n(0.5)), 1000) * env_exp(_n(0.5), 0.12) + sweep_exp(1500, 80, _n(0.5)) * env_exp(_n(0.5), 0.15)
    x[_n(0.9):_n(0.9) + len(zap)] += zap[:n - _n(0.9)]
    add("orbital", x, 0.7)
    n = _n(1.2)
    x = np.zeros(n, np.float32)
    for k in range(8):
        s = _n(k * 0.12)
        b = i_bell(midi(int(_RNG.integers(84, 100))), 0.5)
        L = min(len(b), n - s)
        x[s:s + L] += b[:L] * 0.6
    add("starfall", x, 0.45)
    n = _n(1.4)
    t = _t(n)
    add("raise", (np.sin(2 * np.pi * np.cumsum(220 + 30 * np.sin(2 * np.pi * 3 * t)) / SR) * 0.5 +
                  lowpass(noise(n), 1200) * 0.4) * adsr(n, 0.3, 0.2, 0.6, 0.6), 0.45)
    n = _n(0.7)
    x = np.zeros(n, np.float32)
    for i, m in enumerate((72, 76, 79, 84)):
        s = _n(i * 0.07)
        b = square(midi(m), _n(0.2)) * env_exp(_n(0.2), 0.08)
        x[s:s + len(b)] += b[:n - s]
    add("upgrade", x, 0.4)
    n = _n(0.4)
    add("multi", sweep_exp(500, 1500, n) * env_exp(n, 0.1) * 0.5 + i_bell(midi(91), 0.4)[:n] * 0.5, 0.35)
    n = _n(0.9)
    add("nature", bandpass(noise(n), 1500, 6000) * adsr(n, 0.2, 0.2, 0.4, 0.4) * 0.6 +
        sum(i_bell(midi(m), 0.9) for m in (74, 78, 81)) * 0.4, 0.45)
    n = _n(0.5)
    add("bladestorm", bandpass(noise(n), 600, 3500) * (0.6 + 0.4 * np.sin(2 * np.pi * 12 * _t(n))) *
        adsr(n, 0.05, 0.1, 0.8, 0.15), 0.4)
    _build_ult_sfx(add)
    return S


def _place(x, sig, t, gain=1.0):
    s = _n(t)
    if s >= len(x):
        return
    L = min(len(sig), len(x) - s)
    x[s:s + L] += sig[:L] * gain


def _build_ult_sfx(add):
    """危机大招专用音效。"""
    # 圣光：唱诗班和弦渐强 + 钟声 + 高频光辉
    n = _n(3.4)
    x = np.zeros(n, np.float32)
    for m in (62, 66, 69, 74, 78):
        x += i_choir(midi(m), 3.4) * 0.45
    x *= adsr(n, 0.6, 0.4, 0.9, 1.2)
    for i, m in enumerate((86, 90, 93, 98)):
        _place(x, i_bell(midi(m), 1.8), 0.3 + i * 0.16, 0.35)
    x += highpass(noise(n), 6000) * adsr(n, 0.9, 0.5, 0.3, 1.0) * 0.12
    add("ult_holy", x, 0.8)
    # 亡灵：低沉合唱 + 次低频嗡鸣 + 隆隆声
    n = _n(3.2)
    x = np.zeros(n, np.float32)
    for m in (38, 45, 50, 53):
        x += i_choir(midi(m), 3.2) * 0.5
    x += sweep_exp(55, 32, n) * 0.6 + lowpass(noise(n), 300) * 0.5
    x *= adsr(n, 0.4, 0.6, 0.8, 1.2)
    add("ult_dark", x, 0.85)
    n = _n(1.8)
    t = _t(n)
    x = bandpass(noise(n), 200, 2200) * adsr(n, 0.5, 0.3, 0.7, 0.7)
    x += sweep_exp(90, 45, n) * 0.4 * adsr(n, 0.3, 0.3, 0.6, 0.8)
    add("plague", x * (0.7 + 0.3 * np.sin(2 * np.pi * 3 * t)), 0.6)
    # 冰封：呼啸寒风；碎冰
    n = _n(3.2)
    t = _t(n)
    x = bandpass(noise(n), 400, 2600) * (0.55 + 0.45 * np.sin(2 * np.pi * 0.7 * t) * np.sin(2 * np.pi * 0.23 * t))
    x += sweep(900, 600, n) * 0.08
    add("blizzard", x * adsr(n, 0.5, 0.3, 0.8, 1.0), 0.6)
    n = _n(1.0)
    x = highpass(noise(n), 3500) * env_exp(n, 0.08) * 0.8
    for k in range(12):
        _place(x, i_bell(float(_RNG.uniform(2500, 6000)), 0.5), float(_RNG.uniform(0.0, 0.35)), 0.3)
    add("shatter", x, 0.7)
    # 兽人：战鼓
    n = _n(3.0)
    x = np.zeros(n, np.float32)
    for i, (tt, g) in enumerate(((0.0, 0.8), (0.32, 0.6), (0.64, 0.8), (1.0, 1.0), (1.5, 0.8), (1.82, 0.6),
                                 (2.14, 1.0))):
        _place(x, d_taiko(0.9, 100 if g < 1 else 80, 40), tt, g)
    x += (i_brass(midi(38), 3.0) + i_brass(midi(45), 3.0) * 0.6) * adsr(n, 0.8, 0.3, 0.7, 0.8) * 0.5
    add("drums", x, 0.9)
    n = _n(2.8)
    x = highpass(noise(n), 1200) * env_exp(n, 0.05) * 1.2
    x += lowpass(noise(n), 400) * env_exp(n, 0.9) * 0.9 + sweep_exp(80, 30, n) * env_exp(n, 0.6) * 0.5
    add("thunder", x, 0.85)
    n = _n(3.4)
    t = _t(n)
    x = lowpass(noise(n), 140) * (0.7 + 0.3 * np.sin(2 * np.pi * 6 * t)) + sine(34, n) * 0.6
    x += lowpass(noise(n), 900) * env_exp(n, 0.4) * 0.6
    add("quake", x * adsr(n, 0.05, 0.4, 0.8, 1.4), 0.9)
    # 机械：核弹警报、核爆、引擎、充能、电磁脉冲
    n = _n(3.0)
    t = _t(n)
    f = 780 + 320 * np.sin(2 * np.pi * 0.9 * t - 1.57)
    ph = 2 * np.pi * np.cumsum(f) / SR
    x = (np.sin(ph) + 0.4 * np.sin(ph * 3) + 0.2 * np.sin(ph * 5)).astype(np.float32)
    add("siren", x * adsr(n, 0.05, 0.1, 0.9, 0.3), 0.55)
    n = _n(6.0)
    x = highpass(noise(n), 2000) * env_exp(n, 0.06) * 1.4
    x += lowpass(noise(n), 500) * env_exp(n, 1.8) * 1.2 + sweep_exp(70, 18, n) * env_exp(n, 2.2) * 1.1
    for k in range(40):
        _place(x, bandpass(noise(_n(0.08)), 600, 3000) * env_exp(_n(0.08), 0.02), float(_RNG.uniform(0.2, 3.5)), 0.4)
    add("nuke", x, 1.0)
    n = _n(3.8)
    t = _t(n)
    k = np.linspace(0, 1, n, dtype=np.float32)
    x = bandpass(noise(n), 150, 3000) * (0.3 + 0.7 * k) + saw(60, n, 10) * 0.25 * (0.4 + 0.6 * k)
    x += sweep(1600, 400, n) * 0.12
    x *= adsr(n, 1.2, 0.2, 1.0, 0.25)
    _place(x, lowpass(noise(_n(0.8)), 600) * env_exp(_n(0.8), 0.2), 3.55, 1.2)
    add("engine", x, 0.85)
    n = _n(1.8)
    x = sweep_exp(90, 900, n) * adsr(n, 1.0, 0.1, 0.9, 0.2) * 0.4 + saw(55, n, 8) * 0.25 * adsr(n, 0.3, 0.3, 0.6, 0.6)
    _place(x, highpass(noise(_n(0.5)), 1500) * env_exp(_n(0.5), 0.1), 1.25, 0.9)
    add("ult_mech", x, 0.7)
    n = _n(1.6)
    x = np.zeros(n, np.float32)
    for k in range(30):
        s = int(_RNG.uniform(0, n * 0.5))
        L = int(_RNG.uniform(300, 2500))
        x[s:s + L] += highpass(noise(L), 2000) * env_exp(L, 0.006)
    x += sweep_exp(1800, 60, n) * env_exp(n, 0.3) * 0.6 + lowpass(noise(n), 300) * env_exp(n, 0.35) * 0.8
    add("emp", x, 0.8)
    # 精灵：古树苏醒、夜幕、自然号角、箭雨
    n = _n(3.2)
    t = _t(n)
    f = 70 + 25 * np.sin(2 * np.pi * 1.7 * t) + 10 * np.sin(2 * np.pi * 7.3 * t)
    ph = 2 * np.pi * np.cumsum(f) / SR
    x = lowpass((np.sin(ph) + 0.5 * np.sin(ph * 2.01) + 0.3 * np.sin(ph * 3.02)).astype(np.float32), 900) * 0.5
    x += lowpass(noise(n), 160) * 0.6 + bandpass(noise(n), 2500, 7000) * adsr(n, 1.0, 0.5, 0.5, 1.0) * 0.25
    add("tree", x * adsr(n, 0.4, 0.4, 0.8, 1.0), 0.85)
    n = _n(3.4)
    x = np.zeros(n, np.float32)
    for m in (57, 64, 67, 71, 74):
        x += i_pad(midi(m), 3.4) * 0.5
    x *= adsr(n, 0.8, 0.3, 0.8, 1.2)
    for i in range(10):
        _place(x, i_bell(midi(int(_RNG.integers(86, 100))), 1.0), 0.4 + i * 0.25, 0.25)
    add("night", x, 0.7)
    n = _n(2.6)
    x = (i_brass(midi(50), 2.6) + i_brass(midi(57), 2.6) * 0.7 + i_brass(midi(62), 2.6) * 0.5) * adsr(n, 0.4, 0.3,
                                                                                                      0.8, 0.9)
    x += bandpass(noise(n), 1500, 6000) * adsr(n, 0.6, 0.4, 0.4, 0.8) * 0.3
    for i, m in enumerate((81, 86, 88)):
        _place(x, i_bell(midi(m), 1.2), 0.5 + i * 0.2, 0.3)
    add("ult_nature", x, 0.8)
    n = _n(1.2)
    x = np.zeros(n, np.float32)
    for k in range(26):
        L = _n(0.22)
        w = bandpass(noise(L), 700, 4000) * adsr(L, 0.08, 0.05, 0.6, 0.08)
        _place(x, w, float(_RNG.uniform(0.0, 0.9)), float(_RNG.uniform(0.3, 0.7)))
    add("volley", x, 0.6)
    n = _n(2.4)
    t = _t(n)
    ph = 2 * np.pi * np.cumsum(330 + 40 * np.sin(2 * np.pi * 4.5 * t)) / SR
    x = np.sin(ph).astype(np.float32) * 0.3 + lowpass(noise(n), 1200) * 0.5
    add("spirit", x * adsr(n, 0.5, 0.4, 0.6, 1.2), 0.6)


# ================================================================ 资源构建与缓存
class SoundData:
    def __init__(self):
        self.sfx = {}
        self.music = {}

    def build(self, cache_dir=None, progress=None):
        for p, msg in self.build_steps(cache_dir):
            if progress:
                progress(p, msg)

    def build_steps(self, cache_dir=None):
        """生成器版本：每次 next() 只做一小段工作，便于加载界面保持流畅。"""
        path = None
        if cache_dir:
            os.makedirs(cache_dir, exist_ok=True)
            path = os.path.join(cache_dir, f"audio_{VERSION}.npz")
            if os.path.exists(path):
                try:
                    data = np.load(path, allow_pickle=False)
                    for k in data.files:
                        kind, name = k.split("__", 1)
                        if kind == "m":
                            self.music[name] = data[k]
                        else:
                            base, idx = name.rsplit("__", 1)
                            self.sfx.setdefault(base, []).append((int(idx), data[k]))
                    for k in self.sfx:
                        self.sfx[k] = [a for _, a in sorted(self.sfx[k])]
                    if self.music and self.sfx:
                        return
                except Exception:
                    self.sfx.clear()
                    self.music.clear()
        yield 0.05, "合成音效…"
        self.sfx = build_sfx()
        gen = build_battle()
        while True:
            try:
                p = next(gen)
                yield 0.2 + 0.45 * p, "谱写战斗配乐…"
            except StopIteration as e:
                a, b = e.value
                break
        self.music["battle_a"] = a
        self.music["battle_b"] = b
        gen = build_menu()
        while True:
            try:
                p = next(gen)
                yield 0.68 + 0.22 * p, "谱写主题曲…"
            except StopIteration as e:
                self.music["menu"] = e.value
                break
        yield 0.92, "谱写胜负乐章…"
        self.music["victory"] = build_victory()
        self.music["defeat"] = build_defeat()
        yield 0.98, "写入缓存…"
        if path:
            try:
                arrs = {}
                for k, v in self.music.items():
                    arrs[f"m__{k}"] = v
                for k, lst in self.sfx.items():
                    for i, v in enumerate(lst):
                        arrs[f"s__{k}__{i}"] = v
                np.savez(path, **arrs)
                for fn in os.listdir(cache_dir):
                    if fn.startswith("audio_") and fn.endswith(".npz") and fn != os.path.basename(path):
                        try:
                            os.remove(os.path.join(cache_dir, fn))
                        except OSError:
                            pass
            except Exception:
                pass


def to_stereo16(x):
    if x.ndim == 1:
        x = np.stack([x, x], axis=1)
    return (np.clip(x, -1, 1) * 32767).astype(np.int16)


# ================================================================ 实时播放
class AudioManager:
    THROTTLE = {"peg": 0.035, "sword": 0.05, "hit": 0.05, "bow": 0.06, "gun": 0.05, "magic": 0.07,
                "flame": 0.12, "death": 0.06, "struct_hit": 0.12, "zap": 0.08, "explosion": 0.06,
                "holy": 0.08, "shadow": 0.08, "whoosh": 0.07, "heal": 0.15, "spawn": 0.1, "land": 0.05}
    MAXPLAY = {"peg": 3, "sword": 4, "hit": 3, "gun": 4, "death": 3}

    def __init__(self, data, enabled=True):
        self.data = data
        self.enabled = enabled
        self.sfx_vol = 0.8
        self.music_vol = 0.6
        self.muted = False
        self.sounds = {}
        self.music = {}
        self.last = {}
        self.t = 0.0
        self.track = None
        self.intensity = 0.0
        self.int_target = 0.0
        self.fade = 1.0
        self.ch_a = self.ch_b = self.ch_j = None
        if not enabled:
            return
        import pygame
        self.pg = pygame
        try:
            pygame.mixer.set_num_channels(40)
            pygame.mixer.set_reserved(3)
            self.ch_a = pygame.mixer.Channel(0)
            self.ch_b = pygame.mixer.Channel(1)
            self.ch_j = pygame.mixer.Channel(2)
            for k, lst in data.sfx.items():
                self.sounds[k] = [pygame.mixer.Sound(buffer=to_stereo16(a).tobytes()) for a in lst]
            for k, a in data.music.items():
                self.music[k] = pygame.mixer.Sound(buffer=to_stereo16(a).tobytes())
        except Exception:
            self.enabled = False

    def set_volumes(self, music, sfx):
        self.music_vol = music
        self.sfx_vol = sfx
        self._apply_music()

    def update(self, dt):
        self.t += dt
        if not self.enabled:
            return
        self.intensity += (self.int_target - self.intensity) * min(1.0, dt * 0.8)
        self._apply_music()

    def _apply_music(self):
        if not self.enabled or self.ch_a is None:
            return
        mv = 0.0 if self.muted else self.music_vol
        if self.track == "battle":
            self.ch_a.set_volume(mv * (1.0 - 0.25 * self.intensity))
            self.ch_b.set_volume(mv * (0.15 + 0.85 * self.intensity))
        elif self.track == "menu":
            self.ch_a.set_volume(mv)
            self.ch_b.set_volume(0)
        self.ch_j.set_volume(mv)

    def play_music(self, name):
        self.track = name
        if not self.enabled:
            return
        self.ch_a.stop()
        self.ch_b.stop()
        if name == "battle":
            self.ch_a.play(self.music["battle_a"], loops=-1, fade_ms=1200)
            self.ch_b.play(self.music["battle_b"], loops=-1, fade_ms=1200)
        elif name == "menu":
            self.ch_a.play(self.music["menu"], loops=-1, fade_ms=1500)
        self._apply_music()

    def stop_music(self, fade=800):
        self.track = None
        if self.enabled:
            self.ch_a.fadeout(fade)
            self.ch_b.fadeout(fade)

    def jingle(self, name):
        if self.enabled and name in self.music:
            self.ch_a.fadeout(600)
            self.ch_b.fadeout(600)
            self.track = None
            self.ch_j.play(self.music[name])
            self.ch_j.set_volume(0 if self.muted else self.music_vol)

    def set_intensity(self, x):
        self.int_target = max(0.0, min(1.0, x))

    def play(self, key, vol=1.0, pan=0.0):
        if not self.enabled or self.muted or vol <= 0.01:
            return
        lst = self.sounds.get(key)
        if not lst:
            return
        th = self.THROTTLE.get(key, 0.03)
        last = self.last.get(key, -9)
        if self.t - last < th:
            return
        self.last[key] = self.t
        s = lst[int(self.t * 1000) % len(lst)]
        ch = s.play()
        if ch is not None:
            v = max(0.0, min(1.0, vol * self.sfx_vol))
            pan = max(-1.0, min(1.0, pan))
            ch.set_volume(v * min(1.0, 1 - pan), v * min(1.0, 1 + pan))


# ================================================================ 离线录制（视频导出）
class Recorder:
    """与 AudioManager 接口一致，记录事件后离线混音。"""
    THROTTLE = AudioManager.THROTTLE

    def __init__(self, data, music_vol=0.6, sfx_vol=0.8):
        self.data = data
        self.music_vol = music_vol
        self.sfx_vol = sfx_vol
        self.muted = False
        self.enabled = True
        self.t = 0.0
        self.events = []
        self.music_log = []      # (t, name)
        self.int_log = []        # (t, intensity)
        self.intensity = 0.0
        self.int_target = 0.0
        self.last = {}
        self.track = None

    def set_volumes(self, music, sfx):
        self.music_vol = music
        self.sfx_vol = sfx

    def update(self, dt):
        self.t += dt
        self.intensity += (self.int_target - self.intensity) * min(1.0, dt * 0.8)
        self.int_log.append((self.t, self.intensity))

    def play_music(self, name):
        self.track = name
        self.music_log.append((self.t, name))

    def stop_music(self, fade=800):
        self.track = None
        self.music_log.append((self.t, None))

    def jingle(self, name):
        self.track = None
        self.music_log.append((self.t, "jingle:" + name))

    def set_intensity(self, x):
        self.int_target = max(0.0, min(1.0, x))

    def play(self, key, vol=1.0, pan=0.0):
        if vol <= 0.01 or key not in self.data.sfx:
            return
        th = self.THROTTLE.get(key, 0.03)
        if self.t - self.last.get(key, -9) < th:
            return
        self.last[key] = self.t
        idx = int(self.t * 1000) % len(self.data.sfx[key])
        self.events.append((self.t, key, idx, vol, pan))

    def render(self, duration, path):
        n = _n(duration + 0.5)
        out = np.zeros((n, 2), np.float32)
        # ---- 配乐
        log = self.music_log + [(duration + 1, None)]
        int_t = np.array([t for t, _ in self.int_log] or [0.0], np.float32)
        int_v = np.array([v for _, v in self.int_log] or [0.0], np.float32)
        for i in range(len(log) - 1):
            t0, name = log[i]
            t1 = log[i + 1][0]
            if name is None:
                continue
            s0 = _n(t0)
            s1 = min(n, _n(t1))
            if s1 <= s0:
                continue
            L = s1 - s0
            if name.startswith("jingle:"):
                j = self.data.music.get(name[7:])
                if j is not None:
                    m = min(len(j), n - s0)
                    out[s0:s0 + m] += j[:m] * self.music_vol
                continue
            tt = (np.arange(L, dtype=np.float32) / SR) + t0
            fade = np.minimum(1.0, (tt - t0) / 1.2)
            if name == "battle":
                a = self.data.music["battle_a"]
                b = self.data.music["battle_b"]
                idx = np.arange(L) % len(a)
                inten = np.interp(tt, int_t, int_v).astype(np.float32)
                ga = (1.0 - 0.25 * inten) * fade * self.music_vol
                gb = (0.15 + 0.85 * inten) * fade * self.music_vol
                out[s0:s1] += a[idx] * ga[:, None] + b[idx] * gb[:, None]
            else:
                m = self.data.music.get(name)
                if m is not None:
                    idx = np.arange(L) % len(m)
                    out[s0:s1] += m[idx] * (fade * self.music_vol)[:, None]
        # ---- 音效
        for (t, key, idx, vol, pan) in self.events:
            a = self.data.sfx[key][idx]
            s = _n(t)
            if s >= n:
                continue
            m = min(len(a), n - s)
            v = max(0.0, min(1.0, vol * self.sfx_vol))
            pan = max(-1.0, min(1.0, pan))
            out[s:s + m, 0] += a[:m] * v * min(1.0, 1 - pan)
            out[s:s + m, 1] += a[:m] * v * min(1.0, 1 + pan)
        out = np.tanh(out * 0.95).astype(np.float32)
        pcm = (out * 32000).astype(np.int16)
        with wave.open(path, "wb") as w:
            w.setnchannels(2)
            w.setsampwidth(2)
            w.setframerate(SR)
            w.writeframes(pcm.tobytes())
        return path
