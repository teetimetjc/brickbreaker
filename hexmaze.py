"""SPINNING HEX MAZE prototype (2026-12-25): a ball with gravity is trapped in 5 nested hexagons made of bricks.
Each hexagon spins (alternating directions, different speeds) and has a small gap; bricks crack and break when
hit (hp 1-3), so new ways out open up. Ball must get out of all 5. Live "LAYER 3/5" counter. ESCAPED! in Xs.

  python3 prototypes/hexmaze.py out.mp4 [seed]
"""
import math
import os
import random
import sys

import numpy as np
from PIL import Image, ImageDraw

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import brick_breaker_gen as gen  # noqa: E402
from sfx import SR, Encoder, add, bell, mux, noise_burst, win_chime, write_wav  # noqa: E402

W, H, FPS, SUB = 1080, 1920, 30, 8
CX, CY = W / 2, 1000
G = 1300.0
BR = 15
HALF_T = 11
APOS = [85, 155, 225, 295, 365]
PER_SIDE = [2, 3, 4, 5, 6]
BG = (14, 14, 20)
LAYER_COLS = [(255, 90, 120), (255, 160, 70), (250, 220, 70), (90, 220, 130), (80, 170, 255)]


class Maze:
    def __init__(self, seed):
        rng = random.Random(seed)
        self.rng = rng
        self.layers = []
        for k, a in enumerate(APOS):
            rc = a / math.cos(math.pi / 6)                      # corner radius
            corners = [(rc * math.cos(math.pi / 6 + i * math.pi / 3), rc * math.sin(math.pi / 6 + i * math.pi / 3))
                       for i in range(6)]
            bricks = []
            m = PER_SIDE[k]
            for i in range(6):
                p, q = corners[i], corners[(i + 1) % 6]
                for j in range(m):
                    t0, t1 = j / m, (j + 1) / m
                    a0 = (p[0] + (q[0] - p[0]) * t0, p[1] + (q[1] - p[1]) * t0)
                    a1 = (p[0] + (q[0] - p[0]) * t1, p[1] + (q[1] - p[1]) * t1)
                    bricks.append(dict(a=a0, b=a1, hp=rng.choice([1, 2, 2, 3]), hp0=0))
            gap = rng.randrange(len(bricks))
            bricks[gap]["hp"] = 0
            for b in bricks:
                b["hp0"] = b["hp"]
            om = rng.uniform(0.5, 1.1) * (1 if k % 2 == 0 else -1)
            self.layers.append(dict(bricks=bricks, th=rng.uniform(0, 6.28), om=om, a=a, rc=rc))
        self.x, self.y = CX + rng.uniform(-10, 10), CY - 20
        self.vx, self.vy = rng.uniform(-200, 200), 0.0
        self.frame, self.events, self.end, self.out_at = 0, [], None, []

    def layer_out(self):
        d = math.hypot(self.x - CX, self.y - CY)
        return sum(1 for L in self.layers if d > L["rc"] + HALF_T + BR)

    def step(self):
        dt = 1 / FPS / SUB
        for _ in range(SUB):
            self.vy += G * dt
            self.x += self.vx * dt
            self.y += self.vy * dt
            for L in self.layers:
                L["th"] += L["om"] * dt
            lx, ly = self.x - CX, self.y - CY
            d = math.hypot(lx, ly)
            for k, L in enumerate(self.layers):
                if abs(d - L["a"]) > L["rc"] - L["a"] + BR + HALF_T + 4:
                    continue
                c, s = math.cos(-L["th"]), math.sin(-L["th"])
                px, py = lx * c - ly * s, lx * s + ly * c          # ball in layer coords
                for b in L["bricks"]:
                    if b["hp"] <= 0:
                        continue
                    (ax, ay), (bx, by) = b["a"], b["b"]
                    ex, ey = bx - ax, by - ay
                    t = max(0.0, min(1.0, ((px - ax) * ex + (py - ay) * ey) / (ex * ex + ey * ey)))
                    qx, qy = ax + ex * t, ay + ey * t
                    dx, dy = px - qx, py - qy
                    dd = math.hypot(dx, dy)
                    if dd >= BR + HALF_T or dd == 0:
                        continue
                    nlx, nly = dx / dd, dy / dd
                    cb, sb = math.cos(L["th"]), math.sin(L["th"])
                    nx, ny = nlx * cb - nly * sb, nlx * sb + nly * cb  # normal in world
                    # wall velocity at the contact point (rotation)
                    wx_, wy_ = qx * cb - qy * sb, qx * sb + qy * cb
                    wvx, wvy = -L["om"] * wy_, L["om"] * wx_
                    rvx, rvy = self.vx - wvx, self.vy - wvy
                    vn = rvx * nx + rvy * ny
                    push = BR + HALF_T - dd
                    self.x += nx * push
                    self.y += ny * push
                    if vn < 0:
                        e = 0.92
                        self.vx -= (1 + e) * vn * nx
                        self.vy -= (1 + e) * vn * ny
                        sp = math.hypot(self.vx, self.vy)
                        if sp < 520:                        # keep it lively
                            self.vx *= 520 / sp
                            self.vy *= 520 / sp
                        if -vn > 150:
                            b["hp"] -= 1
                            self.events.append((self.frame, "break" if b["hp"] == 0 else "hit", k))
                    lx, ly = self.x - CX, self.y - CY
                    px, py = lx * c - ly * s, lx * s + ly * c
            sp = math.hypot(self.vx, self.vy)
            if sp > 1300:
                self.vx *= 1300 / sp
                self.vy *= 1300 / sp
        self.frame += 1
        n = self.layer_out()
        while len(self.out_at) < n:
            self.out_at.append(self.frame)
            self.events.append((self.frame, "layer", len(self.out_at)))
        if self.end is None and n == len(self.layers):
            self.end = self.frame


def probe(seed, max_s=45):
    m = Maze(seed)
    while m.end is None and m.frame < max_s * FPS:
        m.step()
    return m


def choose(seed0, lo=13, hi=26, tries=60):
    best = None
    for s in range(seed0, seed0 + tries):
        m = probe(s)
        if m.end is None:
            continue
        secs = m.end / FPS
        if not lo <= secs <= hi:
            continue
        gaps = np.diff([0] + m.out_at) / FPS
        sc = -np.std(gaps)                                   # layers escaped at a steady pace, not 4 at once
        if best is None or sc > best[0]:
            best = (round(sc, 2), s, round(secs, 1), [round(g, 1) for g in gaps])
    return best


def end_card(secs, extras=None):
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    bw, bh = W * 0.76, W * 0.3
    x0, y0 = (W - bw) / 2, H * 0.36
    d.rounded_rectangle((x0, y0, x0 + bw, y0 + bh), 36, fill=(20, 20, 28, 235), outline=(80, 230, 130, 255), width=6)
    d.text((W / 2, y0 + bh * 0.15), "ESCAPED!", font=gen.font(int(W * 0.11)), fill=(255, 255, 255), anchor="mt")
    d.text((W / 2, y0 + bh * 0.66), f"in {secs:.1f}s", font=gen.font(int(W * 0.05)), fill=(255, 200, 90), anchor="mt")
    gen.draw_card_extras(d, W, int(y0 + bh + W * 0.035), extras)
    a = np.array(img).astype(np.float32)
    return a[..., :3], a[..., 3:] / 255.0


def render(seed, out_path, extras=None):
    m = Maze(seed)
    tmp_v, tmp_a = out_path[:-4] + ".v.tmp.mp4", out_path[:-4] + ".a.tmp.wav"
    enc = Encoder(tmp_v, W, H)
    big = gen.font(60)
    card, after, trail = None, 0, []
    while m.frame < 45 * FPS:
        if m.end is None:
            m.step()
        else:
            m.vy += G / FPS
            m.x += m.vx / FPS
            m.y += m.vy / FPS
            for L in m.layers:
                L["th"] += L["om"] / FPS
        img = Image.new("RGB", (W, H), BG)
        d = ImageDraw.Draw(img)
        for k, L in enumerate(m.layers):
            cb, sb = math.cos(L["th"]), math.sin(L["th"])
            for b in L["bricks"]:
                if b["hp"] <= 0:
                    continue
                (ax, ay), (bx, by) = b["a"], b["b"]
                ex, ey = bx - ax, by - ay
                ln = math.hypot(ex, ey)
                ux, uy = ex / ln, ey / ln
                nx, ny = -uy, ux
                g = 3
                pts = [(ax + ux * g + nx * HALF_T, ay + uy * g + ny * HALF_T), (bx - ux * g + nx * HALF_T, by - uy * g + ny * HALF_T),
                       (bx - ux * g - nx * HALF_T, by - uy * g - ny * HALF_T), (ax + ux * g - nx * HALF_T, ay + uy * g - ny * HALF_T)]
                pts = [(CX + px * cb - py * sb, CY + px * sb + py * cb) for px, py in pts]
                col = LAYER_COLS[k]
                f = 0.55 + 0.45 * b["hp"] / max(1, b["hp0"])
                d.polygon(pts, fill=tuple(int(v * f) for v in col))
        trail.append((m.x, m.y))
        trail = trail[-8:]
        for i, (tx, ty) in enumerate(trail[:-1]):
            rr = BR * (i + 1) / len(trail) * 0.8
            d.ellipse((tx - rr, ty - rr, tx + rr, ty + rr), fill=(90, 90, 110))
        d.ellipse((m.x - BR, m.y - BR, m.x + BR, m.y + BR), fill=(255, 255, 255))
        done = len(m.out_at)
        d.text((W / 2, 330), f"LAYER {min(done + 1, 5)}/5" if m.end is None else "OUT!", font=big, fill=(255, 255, 255),
               anchor="mm")
        f = np.array(img)
        if m.end is not None:
            if card is None:
                card = end_card(m.end / FPS, extras)
            al = min(1.0, max(0, after - 8) / 8)
            f = (f.astype(np.float32) * (1 - card[1] * al) + card[0] * card[1] * al).astype(np.uint8)
            after += 1
            if after > 3.2 * FPS:
                break
        enc.write(f)
    enc.close()
    mix = np.zeros(int(enc.n / FPS * SR) + SR, np.float32)
    scale = [0, 3, 5, 7, 10]
    for fr, kind, k in m.events:
        i = int(fr / FPS * SR)
        if kind == "hit":
            add(mix, i, bell(330 * 2 ** (scale[k] / 12), 0.2, 0.08, 18))
        elif kind == "break":
            add(mix, i, bell(660 * 2 ** (scale[k] / 12), 0.35, 0.14, 9))
            add(mix, i, noise_burst(0.08, 0.05, 30, fr))
        elif kind == "layer":
            add(mix, i, bell(523 * 2 ** ((k - 1) * 2 / 12), 0.6, 0.18, 5))
    if m.end:
        win_chime(mix, m.end / FPS)
    write_wav(tmp_a, mix)
    mux(tmp_v, tmp_a, out_path)
    os.remove(tmp_v)
    os.remove(tmp_a)
    return dict(frames=enc.n, end=round(m.end / FPS, 1) if m.end else None,
                bricks=sum(len(L['bricks']) for L in m.layers))


if __name__ == "__main__":
    out = sys.argv[1]
    s0 = int(sys.argv[2]) if len(sys.argv) > 2 else 1
    b = choose(s0)
    print("picked", b)
    print(render(b[1], out))
