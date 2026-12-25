"""GROWING BALL prototype (2026-12-25): one ball inside a ring of bricks (2 layers) grows a little with EVERY
bounce. Breaking out needs a hole wider than the ball - the hole grows as bricks break, the ball grows on every hit.
Live size % on top. ESCAPED! (it squeezes out) or STUCK! (it fills the hole-less ring / no hole fits it anymore).

  python3 prototypes/growball.py out.mp4 [seed] [escape|stuck]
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
CX, CY = W / 2, 1000
R0, TH, NSEG, LAYERS = 300, 34, 28, 1
BG = (14, 14, 20)
RING_COLS = [(255, 90, 120), (255, 170, 70)]


class Sim:
    def __init__(self, seed, grow=None):
        rng = random.Random(seed)
        self.rng = rng
        self.hp = np.array([[rng.choice([1, 1, 2]) for _ in range(NSEG)] for _ in range(LAYERS)], np.int16)
        self.r = 16.0
        self.grow = grow or rng.uniform(5.5, 7.5)
        self.speed = 820.0
        a = rng.uniform(0, 2 * math.pi)
        self.x, self.y, self.vx, self.vy = CX, CY, self.speed * math.cos(a), self.speed * math.sin(a)
        self.frame, self.events, self.end, self.escaped, self.hits = 0, [], None, None, 0

    def first_live(self, seg):
        for L in range(LAYERS):
            if self.hp[L, seg] > 0:
                return L
        return None

    def step(self):
        dt = 1 / FPS / SUB
        for _ in range(SUB):
            self.x += self.vx * dt
            self.y += self.vy * dt
            dx, dy = self.x - CX, self.y - CY
            d = math.hypot(dx, dy)
            if d > R0 + LAYERS * TH + self.r + 10:
                if self.end is None:
                    self.end, self.escaped = self.frame, True
                continue
            # check the segments the ball's front edge overlaps (it can only pass where ALL are open)
            ang = math.atan2(dy, dx)
            if d + self.r < R0:
                continue
            # angular span where the ball overlaps the ring's inner circle
            cosv = (d * d + R0 * R0 - self.r * self.r) / (2 * max(d, 1e-6) * R0)
            half = math.acos(max(-1.0, min(1.0, cosv))) if d > 1e-6 else math.pi
            n = NSEG
            s0 = int(math.floor(((ang - half) % (2 * math.pi)) / (2 * math.pi) * n))
            s1 = int(math.floor(((ang + half) % (2 * math.pi)) / (2 * math.pi) * n))
            segs = [s0 % n]
            k = s0
            while k % n != s1 % n and len(segs) < n:
                k += 1
                segs.append(k % n)
            # nearest wall radius among the overlapped segments
            rin, hitseg, hitL = None, None, None
            for sg in segs:
                L = self.first_live(sg)
                if L is None:
                    continue
                rr = R0 + L * TH
                if rin is None or rr < rin:
                    rin, hitseg, hitL = rr, sg, L
            if rin is None or d + self.r < rin:
                continue
            if d > rin + TH:          # already past this layer's middle (squeezing through): let it go
                continue
            nx, ny = dx / d, dy / d
            vn = self.vx * nx + self.vy * ny
            if vn > 0:
                self.vx -= 2 * vn * nx
                self.vy -= 2 * vn * ny
                a = math.atan2(self.vy, self.vx) + self.rng.uniform(-0.25, 0.25)
                self.vx, self.vy = self.speed * math.cos(a), self.speed * math.sin(a)
                self.hp[hitL, hitseg] -= 1
                self.hits += 1
                self.r += self.grow
                self.events.append((self.frame, "break" if self.hp[hitL, hitseg] == 0 else "hit", self.hits))
            self.x -= nx * (d + self.r - rin)
            self.y -= ny * (d + self.r - rin)
        self.frame += 1
        if self.end is None and self.r >= R0 - 4:
            self.end, self.escaped = self.frame, False


def probe(seed, max_s=40):
    s = Sim(seed)
    while s.end is None and s.frame < max_s * FPS:
        s.step()
    return s


def choose(seed0, want=None, lo=13, hi=26, tries=80):
    best = None
    for sd in range(seed0, seed0 + tries):
        s = probe(sd)
        if s.end is None or (want is not None and s.escaped != want):
            continue
        secs = s.end / FPS
        if not lo <= secs <= hi:
            continue
        tight = s.r / R0                               # escaped when already huge = squeaker
        sc = tight if s.escaped else 1 - (np.count_nonzero(s.hp.sum(0) == 0) / NSEG)
        if best is None or sc > best[0]:
            best = (round(sc, 2), sd, s.escaped, round(secs, 1), round(s.r))
    return best


def end_card(esc, pct, extras=None):
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    bw, bh = W * 0.76, W * 0.3
    x0, y0 = (W - bw) / 2, H * 0.075
    d.rounded_rectangle((x0, y0, x0 + bw, y0 + bh), 36, fill=(20, 20, 28, 235),
                        outline=(80, 230, 130, 255) if esc else (255, 90, 90, 255), width=6)
    d.text((W / 2, y0 + bh * 0.15), "ESCAPED!" if esc else "STUCK!", font=gen.font(int(W * 0.11)),
           fill=(255, 255, 255), anchor="mt")
    d.text((W / 2, y0 + bh * 0.66), f"at {pct}x its starting size", font=gen.font(int(W * 0.05)), fill=(255, 200, 90),
           anchor="mt")
    gen.draw_card_extras(d, W, int(y0 + bh + W * 0.03), extras)
    a = np.array(img).astype(np.float32)
    return a[..., :3], a[..., 3:] / 255.0


def seg_poly(seg, r_in, r_out, k=5):
    a0 = 2 * math.pi * seg / NSEG + 0.01
    a1 = 2 * math.pi * (seg + 1) / NSEG - 0.01
    pts = [(CX + r_in * math.cos(a0 + (a1 - a0) * i / k), CY + r_in * math.sin(a0 + (a1 - a0) * i / k)) for i in range(k + 1)]
    pts += [(CX + r_out * math.cos(a1 - (a1 - a0) * i / k), CY + r_out * math.sin(a1 - (a1 - a0) * i / k)) for i in range(k + 1)]
    return pts


def render(seed, out_path, extras=None):
    s = Sim(seed)
    tmp_v, tmp_a = out_path[:-4] + ".v.tmp.mp4", out_path[:-4] + ".a.tmp.wav"
    enc = Encoder(tmp_v, W, H)
    big = gen.font(64)
    card, after, r_start = None, 0, s.r
    while s.frame < 45 * FPS:
        if s.end is None:
            s.step()
        else:
            s.x += s.vx / FPS
            s.y += s.vy / FPS
        img = Image.new("RGB", (W, H), BG)
        d = ImageDraw.Draw(img)
        for L in range(LAYERS):
            for sg in range(NSEG):
                hp = s.hp[L, sg]
                if hp <= 0:
                    continue
                col = RING_COLS[L]
                col = tuple(int(v * (0.55 + 0.15 * hp)) for v in col)
                d.polygon(seg_poly(sg, R0 + L * TH + 2, R0 + (L + 1) * TH - 2), fill=col)
        r = s.r
        hue = min(1.0, (r - r_start) / (R0 - r_start))
        col = (int(90 + 165 * hue), int(200 - 120 * hue), int(255 - 175 * hue))
        d.ellipse((s.x - r, s.y - r, s.x + r, s.y + r), fill=col)
        d.ellipse((s.x - r * 0.55, s.y - r * 0.55, s.x - r * 0.1, s.y - r * 0.1), fill=tuple(min(255, v + 60) for v in col))
        d.text((W / 2, 300), f"SIZE x{r / r_start:.1f}", font=big, fill=(255, 255, 255), anchor="mm")
        f = np.array(img)
        if s.end is not None:
            if card is None:
                card = end_card(s.escaped, f"{s.r / r_start:.1f}", extras)
            al = min(1.0, max(0, after - 10) / 8)
            f = (f.astype(np.float32) * (1 - card[1] * al) + card[0] * card[1] * al).astype(np.uint8)
            after += 1
            if after > 3.3 * FPS:
                break
        enc.write(f)
    enc.close()
    mix = np.zeros(int(enc.n / FPS * SR) + SR, np.float32)
    for fr, kind, n in s.events:
        i = int(fr / FPS * SR)
        # pitch DROPS as the ball grows (bigger ball, deeper sound)
        fq = 880 * 2 ** (-n / 40)
        add(mix, i, bell(fq, 0.3, 0.15 if kind == "break" else 0.09, 9))
        if kind == "break":
            add(mix, i, noise_burst(0.08, 0.05, 30, fr))
    if s.end:
        if s.escaped:
            win_chime(mix, s.end / FPS)
        else:
            for j, fq in enumerate((330, 294, 262)):
                add(mix, int((s.end / FPS + j * 0.15) * SR), bell(fq, 0.8, 0.22, 4))
    write_wav(tmp_a, mix)
    mux(tmp_v, tmp_a, out_path)
    os.remove(tmp_v)
    os.remove(tmp_a)
    return dict(frames=enc.n, escaped=s.escaped, end=round(s.end / FPS, 1) if s.end else None,
                size=round(s.r / r_start, 1), bricks=NSEG * LAYERS)


if __name__ == "__main__":
    out = sys.argv[1]
    s0 = int(sys.argv[2]) if len(sys.argv) > 2 else 1
    want = {"escape": True, "stuck": False}.get(sys.argv[3]) if len(sys.argv) > 3 else None
    b = choose(s0, want)
    print("picked", b)
    print(render(b[1], out))
