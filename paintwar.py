"""PAINT WAR prototype (2026-12-25): a grid of bricks split between 4 colors. Each color has balls that pass
through their own color and BOUNCE OFF any other color's brick, flipping it to their color. Live % per color on
top; after the timer the color that owns the most bricks wins. Seeds probed for a close finish + lead changes.

  python3 prototypes/paintwar.py out.mp4 [seed]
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
from sfx import SR, Encoder, add, bell, mux, win_chime, write_wav  # noqa: E402

W, H, FPS, SUB = 1080, 1920, 30, 8
COLS, ROWS, CS = 24, 34, 34
OX, OY = (W - COLS * CS) // 2, 400
TEAMS = [("RED", (255, 80, 80)), ("YELLOW", (255, 210, 60)), ("BLUE", (70, 150, 255)), ("GREEN", (70, 220, 120))]
BR = 13
SPEED = 820.0
BG = (14, 14, 20)


class War:
    def __init__(self, seed, secs):
        rng = random.Random(seed)
        self.rng = rng
        self.secs = secs
        self.g = np.zeros((ROWS, COLS), np.int8)
        self.g[:ROWS // 2, COLS // 2:] = 1
        self.g[ROWS // 2:, :COLS // 2] = 2
        self.g[ROWS // 2:, COLS // 2:] = 3
        self.balls = []                      # [x, y, vx, vy, team]
        for t in range(4):
            r0, c0 = (0 if t < 2 else ROWS // 2), (0 if t in (0, 2) else COLS // 2)
            for k in range(2):
                a = rng.uniform(0, 2 * math.pi)
                self.balls.append([OX + (c0 + rng.uniform(3, COLS // 2 - 3)) * CS,
                                   OY + (r0 + rng.uniform(3, ROWS // 2 - 3)) * CS,
                                   SPEED * math.cos(a), SPEED * math.sin(a), t])
        self.frame, self.events, self.hist = 0, [], []

    def cell(self, x, y):
        c, r = int((x - OX) // CS), int((y - OY) // CS)
        return (r, c) if 0 <= r < ROWS and 0 <= c < COLS else None

    def step(self):
        dt = 1 / FPS / SUB
        for _ in range(SUB):
            for b in self.balls:
                x, y, vx, vy, t = b
                nx, ny = x + vx * dt, y + vy * dt
                # side probes: flip + bounce when the leading edge enters another color's brick
                for axis in (0, 1):
                    px = nx + (BR if vx > 0 else -BR) if axis == 0 else nx
                    py = ny + (BR if vy > 0 else -BR) if axis == 1 else ny
                    cl = self.cell(px, py)
                    if cl is None:
                        if axis == 0:
                            vx = -vx
                        else:
                            vy = -vy
                        continue
                    if self.g[cl] != t:
                        self.g[cl] = t
                        self.events.append((self.frame, t))
                        if axis == 0:
                            vx = -vx
                        else:
                            vy = -vy
                x, y = x + vx * dt, y + vy * dt
                # keep inside the board
                x = min(max(x, OX + BR), OX + COLS * CS - BR)
                y = min(max(y, OY + BR), OY + ROWS * CS - BR)
                b[:] = [x, y, vx, vy, t]
        # tiny random steer so balls never lock into a loop
        if self.frame % 15 == 0:
            for b in self.balls:
                a = math.atan2(b[3], b[2]) + self.rng.uniform(-0.08, 0.08)
                b[2], b[3] = SPEED * math.cos(a), SPEED * math.sin(a)
        self.frame += 1
        self.hist.append(np.bincount(self.g.ravel(), minlength=4))

    def run(self):
        while self.frame < self.secs * FPS:
            self.step()
        return self


def score(seed, secs):
    w = War(seed, secs).run()
    h = np.array(w.hist)
    lead = h.argmax(1)
    changes = int((lead[FPS * 3:][1:] != lead[FPS * 3:][:-1]).sum())
    final = np.sort(h[-1])[::-1]
    margin = (final[0] - final[1]) / h[-1].sum()
    return changes, margin, int(h[-1].argmax())


def choose(seed0, secs, tries=40):
    best = None
    for s in range(seed0, seed0 + tries):
        ch, mg, win = score(s, secs)
        if mg > 0.025 or mg < 0.002:
            continue
        sc = min(ch, 12) - mg * 100
        if best is None or sc > best[0]:
            best = (sc, s, ch, round(mg * 100, 1), TEAMS[win][0])
    return best


def end_card(name, col, pct, extras=None):
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    bw, bh = W * 0.76, W * 0.3
    x0, y0 = (W - bw) / 2, H * 0.38
    d.rounded_rectangle((x0, y0, x0 + bw, y0 + bh), 36, fill=(20, 20, 28, 235), outline=col + (255,), width=6)
    d.text((W / 2, y0 + bh * 0.15), f"{name} WINS!", font=gen.font(int(W * 0.072)), fill=col, anchor="mt")
    d.text((W / 2, y0 + bh * 0.66), f"with {pct:.1f}% of the board", font=gen.font(int(W * 0.05)), fill=(255, 255, 255),
           anchor="mt")
    gen.draw_card_extras(d, W, int(y0 + bh + W * 0.035), extras, winner=name)
    a = np.array(img).astype(np.float32)
    return a[..., :3], a[..., 3:] / 255.0


def render(seed, secs, out_path, extras=None):
    w = War(seed, secs)
    tmp_v, tmp_a = out_path[:-4] + ".v.tmp.mp4", out_path[:-4] + ".a.tmp.wav"
    enc = Encoder(tmp_v, W, H)
    fnt, fsm = gen.font(40), gen.font(34)
    card, after = None, 0
    total = ROWS * COLS
    while True:
        if w.frame < secs * FPS:
            w.step()
        img = Image.new("RGB", (W, H), BG)
        d = ImageDraw.Draw(img)
        for r in range(ROWS):
            for c in range(COLS):
                col = TEAMS[w.g[r, c]][1]
                x, y = OX + c * CS, OY + r * CS
                d.rectangle((x, y, x + CS - 1, y + CS - 1), fill=tuple(int(v * 0.5) for v in col))
                d.rectangle((x + 2, y + 2, x + CS - 3, y + CS - 3), fill=col)
        for x, y, vx, vy, t in w.balls:
            col = TEAMS[t][1]
            d.ellipse((x - BR - 6, y - BR - 6, x + BR + 6, y + BR + 6), fill=(10, 10, 14))
            d.ellipse((x - BR - 2, y - BR - 2, x + BR + 2, y + BR + 2), fill=(255, 255, 255))
            d.ellipse((x - BR + 4, y - BR + 4, x + BR - 4, y + BR - 4), fill=col)
        cnt = w.hist[-1]
        order = np.argsort(-cnt)
        # standings on top (inside the safe margin)
        for k, t in enumerate(range(4)):
            name, col = TEAMS[t]
            cx = OX + (k + 0.5) * COLS * CS / 4
            d.text((cx, 290), name, font=fsm, fill=col, anchor="mm")
            d.text((cx, 340), f"{100 * cnt[t] / total:.1f}%", font=fnt, fill=(255, 255, 255) if t == order[0] else (170, 170, 180),
                   anchor="mm")
        left = max(0.0, secs - w.frame / FPS)
        d.text((W / 2, OY + ROWS * CS + 60), f"{left:4.1f}s", font=fnt, fill=(200, 200, 210), anchor="mm")
        f = np.array(img)
        if w.frame >= secs * FPS:
            if card is None:
                win = int(cnt.argmax())
                card = end_card(TEAMS[win][0], TEAMS[win][1], 100 * cnt[win] / total, extras)
            a = min(1.0, max(0, after - 6) / 8)
            f = (f.astype(np.float32) * (1 - card[1] * a) + card[0] * card[1] * a).astype(np.uint8)
            after += 1
            if after > 3 * FPS:
                break
        enc.write(f)
    enc.close()
    mix = np.zeros(int(enc.n / FPS * SR) + SR, np.float32)
    notes = [0, 4, 7, 11]
    last = {}
    for fr, t in w.events:
        if fr - last.get(t, -9) < 2:
            continue
        last[t] = fr
        add(mix, int(fr / FPS * SR), bell(330 * 2 ** ((notes[t] + 12 * (fr % 2)) / 12), 0.18, 0.08, 18))
    win_chime(mix, secs)
    write_wav(tmp_a, mix)
    win = int(w.hist[-1].argmax())
    mux(tmp_v, tmp_a, out_path)
    os.remove(tmp_v)
    os.remove(tmp_a)
    h = np.array(w.hist)
    lead = h.argmax(1)
    fin = np.sort(h[-1])[::-1]
    return dict(frames=enc.n, winner=TEAMS[win][0], pct=round(100 * h[-1][win] / total, 1),
                margin=round(100 * (fin[0] - fin[1]) / total, 1), lead_changes=int((lead[1:] != lead[:-1]).sum()),
                bricks=total)


if __name__ == "__main__":
    out = sys.argv[1]
    s0 = int(sys.argv[2]) if len(sys.argv) > 2 else 1
    best = choose(s0, 18)
    print("picked", best)
    render(best[1], 18, out)
