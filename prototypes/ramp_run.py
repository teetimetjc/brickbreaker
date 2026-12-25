"""RAMP RUN prototype (2026-12-25): a tape-roll ring rolls down zigzag brick ramps, smashes through brick walls,
drops off each ramp end onto the next, clips hanging bricks (hit or miss), and finally drops toward a cup at the
bottom: MADE IT! or MISSED! The camera follows the roll down. Real rolling physics (friction turns sliding into
spin). Seeds are probed headlessly for a good length, no getting stuck and a close call at the cup.

  python3 prototypes/ramp_run.py out.mp4 [seed]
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

W, H, FPS, SUB = 1080, 1920, 30, 10
DT = 1 / FPS / SUB
G = 2600.0
R = 58.0                      # roll radius
K = 0.75                      # moment of inertia factor (thick ring of tape)
WALL_L, WALL_R = 130, 950     # inside the 11.5% side safe margin
BS = 40                       # brick size
BG = (14, 14, 20)
PALS = [[(255, 90, 90), (255, 160, 70), (255, 220, 80)], [(80, 200, 255), (120, 140, 255), (190, 120, 255)],
        [(90, 230, 150), (60, 200, 200), (160, 240, 90)], [(255, 120, 200), (200, 120, 255), (120, 170, 255)]]


class Level:
    def __init__(self, seed):
        rng = random.Random(seed)
        self.rng = rng
        self.pal = rng.choice(PALS)
        self.ramps = []        # (x0, y0, x1, y1)
        self.bricks = []       # dict x, y, hp, color
        n = rng.randint(5, 6)
        y = 560.0
        gap = 230
        for i in range(n):
            ang = math.radians(rng.uniform(11, 16))
            if i % 2 == 0:     # rolls to the right, drops off the right end
                x0, x1 = WALL_L, WALL_R - gap
            else:
                x0, x1 = WALL_R, WALL_L + gap
            y1 = y + abs(x1 - x0) * math.tan(ang)
            self.ramps.append((x0, y, x1, y1))
            col = self.pal[i % len(self.pal)]
            # 1-2 brick walls standing on the ramp
            for _ in range(rng.choice([1, 2, 2])):
                f = rng.uniform(0.35, 0.8)
                bx = x0 + (x1 - x0) * f
                hgt, wid = rng.randint(2, 4), rng.randint(1, 2)
                for cx in range(wid):
                    xx = bx + cx * BS * (1 if x1 > x0 else -1)
                    ground = y + (y1 - y) * (xx - x0) / (x1 - x0)
                    for cy in range(hgt):
                        self.bricks.append(dict(x=xx, y=ground - BS * (cy + 0.5) - 1, hp=rng.choice([1, 1, 1, 2]),
                                                color=col))
            # hanging bricks under the drop zone: the roll may clip them or just miss
            if i < n - 1 and rng.random() < 0.8:
                dx = x1 + (rng.uniform(-30, 60) if x1 > x0 else -rng.uniform(-30, 60))
                for k in range(rng.randint(1, 3)):
                    self.bricks.append(dict(x=dx + k * BS * (1 if x1 > x0 else -1), y=y1 + rng.uniform(190, 250),
                                            hp=1, color=col))
            y = y1 + rng.uniform(330, 380)
        # cup at the bottom
        self.floor = y + 300
        self.cup_w = 2 * R + rng.uniform(34, 60)
        last = self.ramps[-1]
        drop_x = last[2]
        self.cup_x = min(max(drop_x + rng.uniform(-160, 160), WALL_L + 120), WALL_R - 120)
        cw = self.cup_w / 2
        self.cup_top = self.floor - 190
        self.segs = [r for r in self.ramps]
        self.segs += [(WALL_L, -2000, WALL_L, self.floor + 400), (WALL_R, -2000, WALL_R, self.floor + 400),
                      (WALL_L, self.floor, WALL_R, self.floor),
                      (self.cup_x - cw, self.cup_top, self.cup_x - cw, self.floor),
                      (self.cup_x + cw, self.cup_top, self.cup_x + cw, self.floor)]
        self.world_h = self.floor + 160


class Run:
    def __init__(self, seed):
        self.L = Level(seed)
        self.x, self.y = WALL_L + R + 10, self.L.ramps[0][1] - R - 140
        self.vx, self.vy, self.ang, self.om = 180.0, 0.0, 0.0, 0.0
        self.frame, self.end, self.made = 0, None, None
        self.events, self.shards, self.contact_speed = [], [], 0.0
        self.still = 0

    def collide_point(self, px, py, e, mu, kind):
        dx, dy = self.x - px, self.y - py
        d = math.hypot(dx, dy)
        if d >= R or d == 0:
            return False
        nx, ny = dx / d, dy / d
        self.x += nx * (R - d)
        self.y += ny * (R - d)
        vn = self.vx * nx + self.vy * ny
        if vn < 0:
            jn = -(1 + e) * vn
            self.vx += jn * nx
            self.vy += jn * ny
            if -vn > 320:
                self.events.append((self.frame, kind, min(1.0, -vn / 1400)))
        else:
            jn = 0
        tx, ty = -ny, nx
        rx, ry = -nx * R, -ny * R
        vcx, vcy = self.vx - self.om * ry, self.vy + self.om * rx
        s = vcx * tx + vcy * ty
        jt = -s / (1 + 1 / K)
        lim = mu * (abs(jn) + G * DT)
        jt = max(-lim, min(lim, jt))
        self.vx += jt * tx
        self.vy += jt * ty
        self.om += jt * (rx * ty - ry * tx) / (K * R * R)
        self.contact_speed = max(self.contact_speed, math.hypot(self.vx, self.vy))
        return True

    def step(self):
        L = self.L
        self.contact_speed = 0.0
        for _ in range(SUB):
            self.vy += G * DT
            self.x += self.vx * DT
            self.y += self.vy * DT
            self.ang += self.om * DT
            for (x0, y0, x1, y1) in L.segs:
                ex, ey = x1 - x0, y1 - y0
                ll = ex * ex + ey * ey
                t = max(0.0, min(1.0, ((self.x - x0) * ex + (self.y - y0) * ey) / ll))
                self.collide_point(x0 + ex * t, y0 + ey * t, 0.28, 0.6, "thud")
            for b in L.bricks:
                if b["hp"] <= 0 or abs(b["x"] - self.x) > R + BS or abs(b["y"] - self.y) > R + BS:
                    continue
                h = BS / 2
                px = min(max(self.x, b["x"] - h), b["x"] + h)
                py = min(max(self.y, b["y"] - h), b["y"] + h)
                if math.hypot(self.x - px, self.y - py) < R:
                    sp = math.hypot(self.vx, self.vy)
                    b["hp"] -= 1
                    if b["hp"] <= 0:
                        self.events.append((self.frame, "break", len([e for e in self.events if e[1] == "break"])))
                        rng = L.rng
                        for _ in range(7):
                            self.shards.append([b["x"], b["y"], rng.uniform(-260, 260) + self.vx * 0.3,
                                                rng.uniform(-420, -60), 1.0, b["color"]])
                        f = 0.9 if sp > 300 else 0.75
                        self.vx *= f
                        self.vy *= f
                    else:
                        self.events.append((self.frame, "crack", 0))
                        self.collide_point(px, py, 0.35, 0.4, "tick")
        self.om *= 0.9995
        self.frame += 1
        cw = L.cup_w / 2
        if self.end is None:
            sp = math.hypot(self.vx, self.vy)
            self.still = self.still + 1 if sp < 35 else 0
            if self.y > L.cup_top and abs(self.x - L.cup_x) < cw and self.still > 8:
                self.end, self.made = self.frame, True
            elif self.y > L.floor - R - 4 and abs(self.x - L.cup_x) > cw and (self.still > 8 or sp < 160):
                self.end, self.made = self.frame, False
            elif self.still > FPS * 2:
                self.end, self.made = self.frame, None   # stuck


def probe(seed, max_s=40):
    r = Run(seed)
    rims = 0
    while r.end is None and r.frame < max_s * FPS:
        r.step()
        if abs(abs(r.x - r.L.cup_x) - r.L.cup_w / 2) < R + 6 and r.y > r.L.cup_top - R - 10:
            rims += 1
    return r, rims


def choose(seed0, want=None, lo=14, hi=26):
    best = None
    for s in range(seed0, seed0 + 60):
        r, rims = probe(s)
        if r.made is None or r.end is None:
            continue
        secs = r.end / FPS
        if not lo <= secs <= hi or (want is not None and r.made != want):
            continue
        breaks = len([e for e in r.events if e[1] == "break"])
        score = breaks + 25 * min(rims, 6) + (15 if r.made else 0)
        if best is None or score > best[0]:
            best = (score, s, secs, r.made, breaks, rims)
    return best


def draw_roll(d, x, y, ang):
    d.ellipse((x - R, y - R, x + R, y + R), fill=(178, 182, 190))                      # tape (silver)
    for rr, c in ((R - 6, (160, 164, 172)), (R - 13, (190, 194, 202))):
        d.ellipse((x - rr, y - rr, x + rr, y + rr), outline=c, width=2)
    rc = R * 0.52
    d.ellipse((x - rc, y - rc, x + rc, y + rc), fill=(150, 110, 70))                   # cardboard core
    rh = R * 0.40
    d.ellipse((x - rh, y - rh, x + rh, y + rh), fill=BG)                               # hole
    # loose tape end flap shows the spin
    a2 = ang + 0.5
    p0 = (x + R * math.cos(ang), y + R * math.sin(ang))
    p1 = (x + (R + 9) * math.cos(a2), y + (R + 9) * math.sin(a2))
    p2 = (x + R * math.cos(a2 + 0.25), y + R * math.sin(a2 + 0.25))
    d.polygon([p0, p1, p2], fill=(205, 208, 215))
    d.line([(x + rh * math.cos(ang), y + rh * math.sin(ang)), (x + rc * math.cos(ang), y + rc * math.sin(ang))],
           fill=(110, 80, 50), width=3)


def end_card(made, secs):
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    base = W
    bw, bh = base * 0.72, base * 0.3
    x0, y0 = (W - bw) / 2, H * 0.36
    d.rounded_rectangle((x0, y0, x0 + bw, y0 + bh), 36, fill=(20, 20, 28, 235),
                        outline=(90, 230, 150, 255) if made else (255, 90, 90, 255), width=6)
    d.text((W / 2, y0 + bh * 0.16), "MADE IT!" if made else "MISSED!", font=gen.font(int(base * 0.11)),
           fill=(255, 255, 255), anchor="mt")
    d.text((W / 2, y0 + bh * 0.66), f"in {secs:.1f}s" if made else "so close...", font=gen.font(int(base * 0.05)),
           fill=(255, 200, 90), anchor="mt")
    arr = np.array(img).astype(np.float32)
    return arr[..., :3], arr[..., 3:] / 255.0


def render(seed, out_path):
    run = Run(seed)
    L = run.L
    tmp_v, tmp_a = out_path[:-4] + ".v.tmp.mp4", out_path[:-4] + ".a.tmp.wav"
    enc = Encoder(tmp_v, W, H)
    cam = max(0.0, run.y - H * 0.4)
    card, after, roll_lvl = None, 0, []
    while run.frame < 45 * FPS:
        run.step()
        roll_lvl.append(run.contact_speed)
        target = min(max(0.0, run.y - H * 0.42), L.world_h - H)
        cam += (target - cam) * 0.12
        img = Image.new("RGB", (W, H), BG)
        d = ImageDraw.Draw(img)
        oy = -cam
        # walls
        d.rectangle((WALL_L - 14, 0, WALL_L, H), fill=(55, 55, 66))
        d.rectangle((WALL_R, 0, WALL_R + 14, H), fill=(55, 55, 66))
        # ramps: a line of gray bricks along each slope
        for (x0, y0, x1, y1) in L.ramps:
            ln = math.hypot(x1 - x0, y1 - y0)
            n = int(ln // BS)
            ux, uy = (x1 - x0) / ln, (y1 - y0) / ln
            nx, ny = -uy, ux
            if ny < 0:
                nx, ny = -nx, -ny
            for k in range(n):
                cx, cy = x0 + ux * (k + 0.5) * BS, y0 + uy * (k + 0.5) * BS + oy
                if cy < -40 or cy > H + 40:
                    continue
                pts = [(cx - ux * BS / 2 + nx * dd, cy - uy * BS / 2 + ny * dd) for dd in (0, 24)]
                pts += [(cx + ux * BS / 2 + nx * dd, cy + uy * BS / 2 + ny * dd) for dd in (24, 0)]
                d.polygon(pts, fill=(105, 108, 122) if k % 2 else (92, 95, 108))
        # cup + floor
        fy = L.floor + oy
        d.rectangle((WALL_L, fy, WALL_R, fy + 18), fill=(70, 70, 82))
        cw = L.cup_w / 2
        ct = L.cup_top + oy
        for sx in (L.cup_x - cw, L.cup_x + cw):
            d.rectangle((sx - 9, ct, sx + 9, fy), fill=(255, 210, 80))
        d.rectangle((L.cup_x - cw, fy - 4, L.cup_x + cw, fy + 4), fill=(255, 210, 80))
        # bricks
        for b in L.bricks:
            if b["hp"] <= 0:
                continue
            by = b["y"] + oy
            if by < -40 or by > H + 40:
                continue
            h = BS / 2
            dark = tuple(int(v * 0.55) for v in b["color"])
            d.rectangle((b["x"] - h, by - h, b["x"] + h, by + h), fill=dark)
            d.rectangle((b["x"] - h + 2, by - h + 2, b["x"] + h - 2, by + h - 2), fill=b["color"])
            if b["hp"] >= 2:
                d.rectangle((b["x"] - 4, by - 4, b["x"] + 4, by + 4), fill=(255, 255, 255))
        keep = []
        for s in run.shards:
            s[3] += G / FPS * 0.8
            s[0] += s[2] / FPS
            s[1] += s[3] / FPS
            s[4] -= 0.03
            if s[4] > 0:
                keep.append(s)
                c = tuple(int(v * s[4] + 14 * (1 - s[4])) for v in s[5])
                sy = s[1] + oy
                d.rectangle((s[0] - 9, sy - 9, s[0] + 9, sy + 9), fill=c)
        run.shards = keep
        draw_roll(d, run.x, run.y + oy, run.ang)
        f = np.array(img)
        if run.end is not None:
            if card is None:
                card = end_card(run.made, run.end / FPS)
            a = min(1.0, max(0, after - 10) / 8)
            f = (f.astype(np.float32) * (1 - card[1] * a) + card[0] * card[1] * a).astype(np.uint8)
            after += 1
            if after > 3.2 * FPS:
                break
        enc.write(f)
    enc.close()
    # audio: rolling rumble follows speed while touching; thuds on landings; rising notes per broken brick
    n = int(enc.n / FPS * SR) + SR
    mix = np.zeros(n, np.float32)
    rng = np.random.default_rng(seed)
    noise = np.convolve(rng.standard_normal(n).astype(np.float32), np.ones(40) / 40, mode="same")
    env = np.repeat(np.clip(np.array(roll_lvl + [0]) / 900, 0, 1), SR // FPS + 1)[:n]
    mix[:len(env)] += noise[:len(env)] * env * 0.9
    scale = [0, 2, 4, 7, 9, 12, 14, 16, 19, 21, 24, 26, 28]
    last = -9
    for fr, kind, v in run.events:
        i = int(fr / FPS * SR)
        if kind == "thud" and fr - last > 3:
            last = fr
            add(mix, i, bell(70, 0.3, 0.35 * v + 0.1, 14))
            add(mix, i, noise_burst(0.12, 0.12 * v + 0.03, 30, fr))
        elif kind == "break":
            add(mix, i, bell(392 * 2 ** (scale[v % len(scale)] / 12), 0.45, 0.2, 8))
            add(mix, i, noise_burst(0.15, 0.06, 25, fr))
        elif kind == "crack":
            add(mix, i, bell(900, 0.15, 0.1, 25))
    if run.end is not None:
        if run.made:
            win_chime(mix, run.end / FPS)
        else:
            for j, fq in enumerate((330, 294, 262)):
                add(mix, int((run.end / FPS + j * 0.15) * SR), bell(fq, 0.8, 0.22, 4))
    write_wav(tmp_a, mix)
    mux(tmp_v, tmp_a, out_path)
    os.remove(tmp_v)
    os.remove(tmp_a)
    return run.end / FPS if run.end else None, run.made


if __name__ == "__main__":
    out = sys.argv[1]
    s0 = int(sys.argv[2]) if len(sys.argv) > 2 else 1
    want = {"made": True, "miss": False}.get(sys.argv[3]) if len(sys.argv) > 3 else None
    best = choose(s0, want)
    print("picked", best)
    if best:
        print(render(best[1], out))
