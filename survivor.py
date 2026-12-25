"""LAST BALL STANDING prototype (2026-12-25): 8 colored balls bounce inside a round arena whose wall is made of
brick segments (2-3 layers). Every hit cracks/breaks a brick; a ball that finds a hole flies out and is ELIMINATED.
The last ball left inside wins. Balls bump each other. Seeds probed for 15-26 s and a late, close final duel.

  python3 prototypes/survivor.py out.mp4 [seed]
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

W, H, FPS, SUB = 1080, 1920, 30, 6
CX, CY = W / 2, 1010
R0, TH, NSEG = 330, 34, 30
BR = 22
TEAMS = [("RED", (255, 70, 70)), ("ORANGE", (255, 150, 50)), ("YELLOW", (255, 225, 60)), ("GREEN", (70, 220, 110)),
         ("CYAN", (60, 220, 230)), ("BLUE", (70, 130, 255)), ("PURPLE", (175, 100, 255)), ("PINK", (255, 110, 200))]
BG = (14, 14, 20)


class Arena:
    def __init__(self, seed, layers=2):
        rng = random.Random(seed)
        self.rng = rng
        self.layers = layers
        self.hp = np.array([[rng.choice([1, 2, 2]) for _ in range(NSEG)] for _ in range(layers)], np.int16)
        self.speed = rng.uniform(560, 640)
        n = len(TEAMS)
        self.b = []
        for i in range(n):
            a = 2 * math.pi * i / n + rng.uniform(-0.2, 0.2)
            rr = rng.uniform(60, 200)
            d = rng.uniform(0, 2 * math.pi)
            self.b.append(dict(x=CX + rr * math.cos(a), y=CY + rr * math.sin(a), vx=self.speed * math.cos(d),
                               vy=self.speed * math.sin(d), t=i, alive=True, out=None))
        self.frame, self.events, self.order, self.end = 0, [], [], None

    def inner(self, seg):
        """inner radius of the first live layer at this segment (None = hole)."""
        for L in range(self.layers):
            if self.hp[L, seg] > 0:
                return R0 + L * TH, L
        return None, None

    def step(self):
        dt = 1 / FPS / SUB
        for _ in range(SUB):
            live = [b for b in self.b if b["alive"]]
            for b in self.b:
                b["x"] += b["vx"] * dt
                b["y"] += b["vy"] * dt
            for b in live:
                dx, dy = b["x"] - CX, b["y"] - CY
                d = math.hypot(dx, dy)
                seg = int((math.atan2(dy, dx) % (2 * math.pi)) / (2 * math.pi) * NSEG) % NSEG
                rin, L = self.inner(seg)
                if rin is None:
                    if d > R0 + self.layers * TH + BR:
                        b["alive"] = False
                        b["out"] = self.frame
                        self.order.append(b["t"])
                        self.events.append((self.frame, "out", b["t"]))
                    continue
                if d + BR >= rin and d < rin + 4:
                    nx, ny = dx / d, dy / d
                    vn = b["vx"] * nx + b["vy"] * ny
                    if vn > 0:
                        b["vx"] -= 2 * vn * nx
                        b["vy"] -= 2 * vn * ny
                        a = math.atan2(b["vy"], b["vx"]) + self.rng.uniform(-0.12, 0.12)
                        b["vx"], b["vy"] = self.speed * math.cos(a), self.speed * math.sin(a)
                        self.hp[L, seg] -= 1
                        self.events.append((self.frame, "break" if self.hp[L, seg] == 0 else "hit", b["t"]))
                    b["x"] -= nx * (d + BR - rin)
                    b["y"] -= ny * (d + BR - rin)
            for i in range(len(live)):
                for j in range(i + 1, len(live)):
                    p, q = live[i], live[j]
                    dx, dy = q["x"] - p["x"], q["y"] - p["y"]
                    d = math.hypot(dx, dy)
                    if 0 < d < 2 * BR:
                        nx, ny = dx / d, dy / d
                        rel = (q["vx"] - p["vx"]) * nx + (q["vy"] - p["vy"]) * ny
                        if rel < 0:
                            p["vx"] += rel * nx
                            p["vy"] += rel * ny
                            q["vx"] -= rel * nx
                            q["vy"] -= rel * ny
                            self.events.append((self.frame, "bump", 0))
                        o = (2 * BR - d) / 2
                        p["x"] -= nx * o
                        p["y"] -= ny * o
                        q["x"] += nx * o
                        q["y"] += ny * o
        self.frame += 1
        if self.end is None and sum(b["alive"] for b in self.b) <= 1:
            self.end = self.frame

    def winner(self):
        return next(b["t"] for b in self.b if b["alive"])


def probe(seed, max_s=40):
    a = Arena(seed)
    while a.end is None and a.frame < max_s * FPS:
        a.step()
    return a


def choose(seed0, lo=15, hi=26, tries=60):
    best = None
    for s in range(seed0, seed0 + tries):
        a = probe(s)
        if a.end is None:
            continue
        secs = a.end / FPS
        if not lo <= secs <= hi:
            continue
        outs = sorted(b["out"] for b in a.b if b["out"] is not None)
        duel = (outs[-1] - outs[-2]) / FPS                 # how long the final 2 battled
        spread = (outs[-1] - outs[0]) / FPS                # eliminations spread out, not all at once
        sc = min(duel, 6) + spread / 3
        if best is None or sc > best[0]:
            best = (round(sc, 1), s, round(secs, 1), TEAMS[a.winner()][0], round(duel, 1))
    return best


def end_card(name, col, extras=None):
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    bw, bh = W * 0.76, W * 0.3
    x0, y0 = (W - bw) / 2, H * 0.36
    d.rounded_rectangle((x0, y0, x0 + bw, y0 + bh), 36, fill=(20, 20, 28, 235), outline=col + (255,), width=6)
    d.text((W / 2, y0 + bh * 0.15), f"{name} WINS!", font=gen.font(int(W * 0.095)), fill=col, anchor="mt")
    d.text((W / 2, y0 + bh * 0.66), "last ball standing", font=gen.font(int(W * 0.05)), fill=(255, 255, 255), anchor="mt")
    gen.draw_card_extras(d, W, int(y0 + bh + W * 0.035), extras)
    a = np.array(img).astype(np.float32)
    return a[..., :3], a[..., 3:] / 255.0


def seg_poly(seg, r_in, r_out, k=5):
    a0 = 2 * math.pi * seg / NSEG + 0.012
    a1 = 2 * math.pi * (seg + 1) / NSEG - 0.012
    pts = [(CX + r_in * math.cos(a0 + (a1 - a0) * i / k), CY + r_in * math.sin(a0 + (a1 - a0) * i / k)) for i in range(k + 1)]
    pts += [(CX + r_out * math.cos(a1 - (a1 - a0) * i / k), CY + r_out * math.sin(a1 - (a1 - a0) * i / k)) for i in range(k + 1)]
    return pts


LAYER_COLS = [(150, 150, 165), (115, 115, 130), (85, 85, 100)]


def render(seed, out_path, extras=None):
    a = Arena(seed)
    tmp_v, tmp_a = out_path[:-4] + ".v.tmp.mp4", out_path[:-4] + ".a.tmp.wav"
    enc = Encoder(tmp_v, W, H)
    fsm = gen.font(30)
    card, after, fly = None, 0, {}
    while a.frame < 45 * FPS:
        if a.end is None:
            a.step()
        img = Image.new("RGB", (W, H), BG)
        d = ImageDraw.Draw(img)
        for L in range(a.layers):
            for sg in range(NSEG):
                hp = a.hp[L, sg]
                if hp <= 0:
                    continue
                col = LAYER_COLS[L]
                if hp == 1 and True:
                    col = tuple(int(v * 0.75) for v in col)
                d.polygon(seg_poly(sg, R0 + L * TH + 2, R0 + (L + 1) * TH - 2), fill=col)
        # roster (2 rows of 4) with eliminated ones crossed out
        for i, (name, col) in enumerate(TEAMS):
            x = 190 + (i % 4) * 233
            y = 262 + (i // 4) * 66
            alive = a.b[i]["alive"]
            d.ellipse((x - 74, y - 13, x - 48, y + 13), fill=col if alive else (60, 60, 70))
            d.text((x - 38, y), name, font=fsm, fill=(235, 235, 240) if alive else (80, 80, 90), anchor="lm")
            if not alive:
                d.line([(x - 80, y), (x + 110, y)], fill=(255, 80, 80), width=4)
        left = sum(b["alive"] for b in a.b)
        d.text((W / 2, 440), f"{left} LEFT", font=gen.font(54), fill=(255, 255, 255), anchor="mm")
        for b in a.b:
            if not b["alive"] and a.frame - b["out"] > FPS * 1.2:
                continue
            col = TEAMS[b["t"]][1]
            x, y = b["x"], b["y"]
            if not b["alive"]:
                fade = 1 - (a.frame - b["out"]) / (FPS * 1.2)
                col = tuple(int(v * fade + 14 * (1 - fade)) for v in col)
            d.ellipse((x - BR, y - BR, x + BR, y + BR), fill=col)
            d.ellipse((x - BR * 0.45 - 4, y - BR * 0.45 - 4, x - 4, y - 4), fill=tuple(min(255, v + 70) for v in col))
        f = np.array(img)
        if a.end is not None:
            if card is None:
                w = a.winner()
                card = end_card(*TEAMS[w], extras)
            al = min(1.0, max(0, after - 8) / 8)
            f = (f.astype(np.float32) * (1 - card[1] * al) + card[0] * card[1] * al).astype(np.uint8)
            after += 1
            if after > 3.2 * FPS:
                break
        enc.write(f)
    enc.close()
    mix = np.zeros(int(enc.n / FPS * SR) + SR, np.float32)
    scale = [0, 2, 4, 7, 9, 12, 14, 16]
    last = -9
    for fr, kind, t in a.events:
        i = int(fr / FPS * SR)
        if kind == "hit":
            add(mix, i, bell(220 * 2 ** (scale[t] / 12), 0.15, 0.07, 22))
        elif kind == "break":
            add(mix, i, bell(440 * 2 ** (scale[t] / 12), 0.3, 0.13, 10))
            add(mix, i, noise_burst(0.08, 0.05, 30, fr))
        elif kind == "out":
            for j, fq in enumerate((392, 330, 262)):
                add(mix, i + int(j * 0.09 * SR), bell(fq, 0.4, 0.16, 6))
        elif kind == "bump" and fr - last > 2:
            last = fr
            add(mix, i, bell(160, 0.1, 0.06, 30))
    if a.end:
        win_chime(mix, a.end / FPS)
    write_wav(tmp_a, mix)
    mux(tmp_v, tmp_a, out_path)
    os.remove(tmp_v)
    os.remove(tmp_a)
    return dict(frames=enc.n, end=a.end / FPS if a.end else None, winner=TEAMS[a.winner()][0] if a.end else None,
                bricks=int(a.layers * NSEG))


if __name__ == "__main__":
    out = sys.argv[1]
    s0 = int(sys.argv[2]) if len(sys.argv) > 2 else 1
    b = choose(s0)
    print("picked", b)
    print(render(b[1], out))
