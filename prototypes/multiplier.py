"""BALL MULTIPLIER prototype (2026-12-25): a moving spout drops a few balls through rows of gates (green x2 / x3 /
+N multiply, red -N / half remove), then the swarm hits a thick brick wall: every ball does 1 damage and is used
up. Break a hole all the way through -> BROKE THROUGH! Run out of balls -> SO CLOSE. Live ball counter on top.
Seeds probed for a near thing either way.

  python3 prototypes/multiplier.py out.mp4 [seed] [win|lose]
"""
import math
import os
import random
import sys

import numpy as np
from PIL import Image, ImageDraw

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import brick_breaker_gen as gen  # noqa: E402
from sfx import SR, Encoder, add, bell, mux, noise_burst, win_chime, write_wav  # noqa: E402

W, H, FPS = 1080, 1920, 30
L, RT = 130, 950
G = 650.0
BR = 9
GATE_Y = [560, 820, 1080]
GH = 56
WALL_Y, BS, WCOLS, WROWS = 1250, 40, 20, 9
CAP = 1200
BG = (14, 14, 20)


def gate_rows(rng):
    good = [("x2", "mul", 2), ("x3", "mul", 3), ("+10", "add", 10), ("+20", "add", 20), ("x2", "mul", 2)]
    bad = [("-10", "sub", 10), ("÷2", "div", 2)]
    rows = []
    for k in range(len(GATE_Y)):
        n = rng.choice([2, 3])
        items = [rng.choice(good) for _ in range(n)]
        if rng.random() < 0.75:
            items[rng.randrange(n)] = rng.choice(bad)
        edges = np.linspace(L, RT, n + 1)
        rows.append([(edges[i], edges[i + 1], *items[i]) for i in range(n)])
    return rows


class Sim:
    def __init__(self, seed):
        rng = random.Random(seed)
        self.rng = rng
        self.np = np.random.default_rng(seed)
        self.rows = gate_rows(rng)
        self.start = rng.randint(14, 22)
        self.hp = np.zeros((WROWS, WCOLS), np.int16)
        base = rng.choice([1, 1, 2])
        for r in range(WROWS):
            self.hp[r] = base + (1 if r >= WROWS - 2 else 0)
        self.wx = (W - WCOLS * BS) / 2
        self.x = np.zeros(0)
        self.y = np.zeros(0)
        self.vx = np.zeros(0)
        self.vy = np.zeros(0)
        self.passed = np.zeros((0, len(GATE_Y)), bool)
        self.frame, self.spawned, self.events, self.end, self.win = 0, 0, [], None, None
        self.peak, self.counts, self.through = 0, [], 0
        self.spout = W / 2

    def add_balls(self, xs, ys, vxs, vys, passed):
        self.x = np.concatenate([self.x, xs])
        self.y = np.concatenate([self.y, ys])
        self.vx = np.concatenate([self.vx, vxs])
        self.vy = np.concatenate([self.vy, vys])
        self.passed = np.concatenate([self.passed, passed])

    def keep(self, m):
        self.x, self.y, self.vx, self.vy, self.passed = self.x[m], self.y[m], self.vx[m], self.vy[m], self.passed[m]

    def step(self):
        dt = 1 / FPS
        f = self.frame
        self.spout = W / 2 + 300 * math.sin(f / FPS * 1.6)
        if self.spawned < self.start and f % 9 == 0:
            self.add_balls(np.array([self.spout]), np.array([300.0]), np.array([self.rng.uniform(-60, 60)]),
                           np.array([0.0]), np.zeros((1, len(GATE_Y)), bool))
            self.spawned += 1
            self.events.append((f, "spawn", 0))
        n_sub = 3
        for _ in range(n_sub):
            h = dt / n_sub
            self.vy = np.minimum(self.vy + G * h, 520)
            self.x += self.vx * h
            self.y += self.vy * h
            m = self.x < L + BR
            self.x[m], self.vx[m] = L + BR, np.abs(self.vx[m])
            m = self.x > RT - BR
            self.x[m], self.vx[m] = RT - BR, -np.abs(self.vx[m])
            # gates
            for k, gy in enumerate(GATE_Y):
                hit = (~self.passed[:, k]) & (self.y > gy) & (self.y - self.vy * h <= gy)
                if not hit.any():
                    continue
                self.passed[hit, k] = True
                idx = np.where(hit)[0]
                new_x, new_y, new_vx, new_vy, new_p, kill = [], [], [], [], [], []
                for g0, g1, lab, kind, v in self.rows[k]:
                    sel = idx[(self.x[idx] >= g0) & (self.x[idx] < g1)]
                    if len(sel) == 0:
                        continue
                    self.events.append((f, "good" if kind in ("mul", "add") else "bad", len(sel)))
                    if kind == "mul":
                        reps = v - 1
                        src = np.repeat(sel, reps)
                    elif kind == "add":
                        src = self.np.choice(sel, size=v)
                    elif kind == "sub":
                        kill += list(sel[:v])
                        continue
                    else:
                        kill += list(sel[::2])
                        continue
                    room = CAP - len(self.x) - len(new_x)
                    src = src[:max(0, room)]
                    new_x += list(self.x[src] + self.np.uniform(-6, 6, len(src)))
                    new_y += list(self.y[src] + self.np.uniform(0, 8, len(src)))
                    new_vx += list(self.vx[src] + self.np.uniform(-140, 140, len(src)))
                    new_vy += list(self.vy[src] * self.np.uniform(0.85, 1.0, len(src)))
                    new_p += [self.passed[s] for s in src]
                if kill:
                    m = np.ones(len(self.x), bool)
                    m[kill] = False
                    self.keep(m)
                if new_x:
                    self.add_balls(np.array(new_x), np.array(new_y), np.array(new_vx), np.array(new_vy),
                                   np.array(new_p).reshape(-1, len(GATE_Y)))
            # wall: each ball damages the first live brick in its column and is used up
            c = ((self.x - self.wx) // BS).astype(int)
            inwall = (c >= 0) & (c < WCOLS) & (self.y + BR >= WALL_Y)
            used = np.zeros(len(self.x), bool)
            for i in np.where(inwall)[0]:
                col = c[i]
                live = np.where(self.hp[:, col] > 0)[0]
                if len(live) == 0:
                    continue                      # hole: falls through
                r = live[0]
                top = WALL_Y + r * BS
                if self.y[i] + BR >= top:
                    self.hp[r, col] -= 1
                    used[i] = True
                    self.events.append((f, "break" if self.hp[r, col] == 0 else "hit", r))
            outside = (self.x < self.wx) | (self.x > self.wx + WCOLS * BS)
            used |= outside & (self.y > WALL_Y + WROWS * BS)
            if used.any():
                self.keep(~used)
            fell = self.y > WALL_Y + WROWS * BS + 60
            if fell.any():
                self.through += int(fell.sum())
                self.keep(~fell)
        self.frame += 1
        self.peak = max(self.peak, len(self.x))
        self.counts.append(len(self.x))
        if self.end is None:
            if self.spawned >= self.start and len(self.x) == 0:
                self.end, self.win = self.frame, bool((self.hp > 0).sum(0).min() == 0)

    def left_in_best_col(self):
        return int((self.hp > 0).sum(0).min())

    def best_col_hp(self):
        return int(self.hp.sum(0).min())


def probe(seed, max_s=30):
    s = Sim(seed)
    while s.end is None and s.frame < max_s * FPS:
        s.step()
    return s


def choose(seed0, want=None, tries=120):
    best = None
    for sd in range(seed0, seed0 + tries):
        s = probe(sd)
        if s.end is None or (want is not None and s.win != want):
            continue
        close = s.best_col_hp() if not s.win else int(s.hp.sum() / max(1, WCOLS)) * 0  # lose: hp left in the best column
        if not s.win and close > 3:
            continue
        if s.win and s.through > 30:
            continue                              # a win should be a squeaker, not a flood
        sc = s.peak / 10 - close * 5 - (s.through if s.win else 0)
        if best is None or sc > best[0]:
            best = (sc, sd, s.win, s.peak, round(s.end / FPS, 1), close, s.through)
    return best


def end_card(win, extra):
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    bw, bh = W * 0.76, W * 0.3
    x0, y0 = (W - bw) / 2, H * 0.3
    d.rounded_rectangle((x0, y0, x0 + bw, y0 + bh), 36, fill=(20, 20, 28, 235),
                        outline=(80, 230, 130, 255) if win else (255, 90, 90, 255), width=6)
    d.text((W / 2, y0 + bh * 0.15), "BROKE THROUGH!" if win else "SO CLOSE!", font=gen.font(int(W * 0.062)),
           fill=(255, 255, 255), anchor="mt")
    d.text((W / 2, y0 + bh * 0.66), extra, font=gen.font(int(W * 0.05)), fill=(255, 200, 90), anchor="mt")
    a = np.array(img).astype(np.float32)
    return a[..., :3], a[..., 3:] / 255.0


ROW_COLS = [(255, 90, 140), (255, 90, 90), (255, 150, 70), (255, 210, 70), (120, 220, 110), (70, 190, 255), (130, 120, 255), (200, 110, 255)]


def render(seed, out_path):
    s = Sim(seed)
    tmp_v, tmp_a = out_path[:-4] + ".v.tmp.mp4", out_path[:-4] + ".a.tmp.wav"
    enc = Encoder(tmp_v, W, H)
    big, gl = gen.font(64), gen.font(44)
    card, after, shards = None, 0, []
    while s.frame < 40 * FPS:
        ev0 = len(s.events)
        s.step()
        for fr, kind, r in s.events[ev0:]:
            if kind == "break":
                pass
        img = Image.new("RGB", (W, H), BG)
        d = ImageDraw.Draw(img, "RGBA")
        d.rectangle((L - 14, 0, L, H), fill=(50, 50, 60))
        d.rectangle((RT, 0, RT + 14, H), fill=(50, 50, 60))
        # spout
        sx = s.spout
        if s.spawned < s.start:
            d.polygon([(sx - 40, 250), (sx + 40, 250), (sx + 16, 290), (sx - 16, 290)], fill=(200, 200, 210))
        for k, gy in enumerate(GATE_Y):
            for g0, g1, lab, kind, v in s.rows[k]:
                good = kind in ("mul", "add")
                col = (60, 210, 110) if good else (235, 70, 70)
                d.rectangle((g0 + 4, gy - GH / 2, g1 - 4, gy + GH / 2), fill=col + (80,), outline=col + (255,), width=4)
                d.text(((g0 + g1) / 2, gy), lab, font=gl, fill=(255, 255, 255), anchor="mm")
        for r in range(WROWS):
            for c in range(WCOLS):
                hp = s.hp[r, c]
                if hp <= 0:
                    continue
                x, y = s.wx + c * BS, WALL_Y + r * BS
                col = ROW_COLS[r % len(ROW_COLS)]
                d.rectangle((x, y, x + BS - 1, y + BS - 1), fill=tuple(int(v * 0.5) for v in col))
                d.rectangle((x + 3, y + 3, x + BS - 4, y + BS - 4), fill=col)
                if hp >= 2:
                    d.rectangle((x + BS / 2 - 5, y + BS / 2 - 5, x + BS / 2 + 5, y + BS / 2 + 5), fill=(255, 255, 255))
        for x, y in zip(s.x, s.y):
            d.ellipse((x - BR, y - BR, x + BR, y + BR), fill=(255, 255, 255))
        d.text((W / 2, 175), f"{len(s.x)} BALLS", font=big, fill=(255, 255, 255), anchor="mm")
        f = np.array(img)
        if s.end is not None:
            if card is None:
                card = end_card(s.win, f"{s.peak} balls at the peak" if s.win else
                                f"{s.best_col_hp()} hit{'s' if s.best_col_hp() != 1 else ''} short")
            a = min(1.0, max(0, after - 10) / 8)
            f = (f.astype(np.float32) * (1 - card[1] * a) + card[0] * card[1] * a).astype(np.uint8)
            after += 1
            if after > 3.3 * FPS:
                break
        enc.write(f)
    enc.close()
    mix = np.zeros(int(enc.n / FPS * SR) + SR, np.float32)
    last = {}
    for fr, kind, v in s.events:
        i = int(fr / FPS * SR)
        if kind == "good":
            add(mix, i, bell(660, 0.35, 0.18, 6))
            add(mix, i + int(0.07 * SR), bell(990, 0.35, 0.15, 6))
        elif kind == "bad":
            add(mix, i, bell(180, 0.4, 0.22, 6))
        elif kind in ("break", "hit"):
            if fr - last.get(kind, -9) >= 1:
                last[kind] = fr
                add(mix, i, bell(300 * 2 ** ((WROWS - v) * 2 / 12), 0.12, 0.06 if kind == "hit" else 0.1, 25))
        elif kind == "spawn":
            add(mix, i, bell(520, 0.1, 0.08, 20))
    if s.end:
        if s.win:
            win_chime(mix, s.end / FPS)
        else:
            for j, fq in enumerate((330, 294, 262)):
                add(mix, int((s.end / FPS + j * 0.15) * SR), bell(fq, 0.8, 0.22, 4))
    write_wav(tmp_a, mix)
    mux(tmp_v, tmp_a, out_path)
    os.remove(tmp_v)
    os.remove(tmp_a)
    return s.win, s.peak, s.end / FPS if s.end else None


if __name__ == "__main__":
    out = sys.argv[1]
    s0 = int(sys.argv[2]) if len(sys.argv) > 2 else 1
    want = {"win": True, "lose": False}.get(sys.argv[3]) if len(sys.argv) > 3 else None
    b = choose(s0, want)
    print("picked", b)
    print(render(b[1], out))
