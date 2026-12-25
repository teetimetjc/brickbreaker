"""HALF PIPE prototype (2026-12-25): a duct-tape roll drops into a cascade of half pipes. In each one it rolls
down, up the low side and launches off the lip toward the next (lower, opposite side) pipe: land it, clip the
lip, or fly past and fall out. Brick blocks hang in the air between pipes (smash or just miss). Gold finish pipe at
the bottom: MADE IT! / FELL OUT AT PIPE N. Real rolling physics on curves (friction turns sliding into spin).

  python3 prototypes/halfpipe.py out.mp4 [seed] [made|fail]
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

W, H, FPS, SUB = 1080, 1920, 30, 12
DT = 1 / FPS / SUB
G = 2400.0
R = 46.0
K = 0.5
WALL_L, WALL_R = 125, 955
BS = 40
BG = (14, 14, 20)
PIPE_COLS = [(80, 200, 255), (190, 120, 255), (255, 120, 200), (255, 160, 70), (90, 230, 150), (120, 140, 255)]


class Pipe:
    def __init__(self, cx, cy, rp, side, lip_deg, color, finish=False):
        # side = +1: exits to the right (low lip on the right, tall back wall on the left)
        self.cx, self.cy, self.rp, self.side, self.color, self.finish = cx, cy, rp, side, color, finish
        lip = math.radians(lip_deg)
        pts = []
        back = -side * math.pi / 2
        n = 40
        for k in range(n + 1):  # from the top of the back wall's curve through the bottom to the lip
            a = back + (side * lip - back) * k / n
            pts.append((cx + rp * math.sin(a), cy + rp * math.cos(a)))
        top = (pts[0][0], pts[0][1] - (rp * 0.9 if not finish else rp * 0.5))
        self.pts = [top] + pts
        if finish:  # finish pipe: both sides tall
            self.pts = self.pts[:-1] + [(cx + side * rp, cy), (cx + side * rp, cy - rp * 0.5)]
        self.segs = list(zip(self.pts[:-1], self.pts[1:]))
        self.lip = self.pts[-1]


class Run:
    """The course is built from the roll's real flight: when it launches off a lip, the next pipe is placed so its tall
    back wall sits where the roll comes down (drop-in), plus a small random offset -> clean landing, lip clip or a miss."""

    def __init__(self, seed, course=None, miss_finish=False):
        self.miss_finish = miss_finish
        rng = random.Random(seed)
        self.rng = rng
        self.n = rng.randint(9, 12)
        cols = PIPE_COLS[:]
        rng.shuffle(cols)
        self.cols = cols
        self.fixed = course is not None
        if course:
            self.pipes = course[0]
            self.bricks = [dict(b) for b in course[1]]
        else:
            rp = rng.uniform(165, 185)
            self.pipes = [Pipe(WALL_L + rp + rng.uniform(5, 30), 700.0, rp, 1, rng.uniform(40, 50), cols[0])]
            self.bricks = []
        p0 = self.pipes[0]
        self.x = p0.cx - p0.rp + R + 2
        self.y = p0.cy - p0.rp * 1.3
        self.vx, self.vy, self.ang, self.om = 0.0, 0.0, 0.0, 0.0
        self.frame, self.end, self.made, self.reached = 0, None, None, 0
        self.events, self.shards, self.contact = [], [], 0.0
        self.still, self.lip_hits, self.air = 0, 0, 0
        self.update_segs()

    def update_segs(self):
        self.floor = self.pipes[-1].cy + self.pipes[-1].rp + 300
        self.segs = [sg for p in self.pipes for sg in p.segs]
        self.segs += [((WALL_L, -3000), (WALL_L, self.floor + 400)), ((WALL_R, -3000), (WALL_R, self.floor + 400)),
                      ((WALL_L, self.floor), (WALL_R, self.floor))]
        self.world_h = self.floor + 120

    def build_next(self):
        """Ballistic path from now -> place the next pipe's back wall where the roll comes down."""
        rng, j = self.rng, len(self.pipes)
        last = self.pipes[-1]
        finish = j == self.n - 1
        d = 1 if self.vx > 0 else -1                      # travel direction; back wall faces it, exit is the other way
        rp = rng.uniform(165, 185)
        drop = rng.uniform(380, 460)
        cy = last.lip[1] + drop
        x, y, vx, vy, path = self.x, self.y, self.vx, self.vy, []
        while y < cy - rp * 0.2:
            vy += G / 240
            x += vx / 240
            y += vy / 240
            path.append((x, y))
        off = rng.choice([rng.uniform(2, 14)] * 4 + [rng.uniform(-26, -8)])  # negative: clips the top
        if finish and self.miss_finish:
            off = rng.uniform(-62, -48)               # just too short: hits the top of the finish pipe's wall
        cx = self.aim(x, d, rp, off)
        side = -d
        col = (255, 210, 80) if finish else self.cols[j % len(self.cols)]
        lip = rng.uniform(40, 50)
        self.pipes.append(Pipe(cx, cy, rp, side, lip, col, finish))
        self.pending = dict(j=j, d=d, rp=rp, off=off, cy=cy, lip=lip, col=col, finish=finish, side=side)
        if path and rng.random() < 0.85:                  # bricks on/near the flight path: smash or just miss
            px, py = path[len(path) // 2]
            sh = rng.uniform(-1.6, 1.2) * R
            wid, hgt = rng.choice([(1, 2), (2, 2), (1, 3), (2, 1)])
            for a in range(wid):
                for b in range(hgt):
                    hp = rng.choice([1, 1, 2])
                    self.bricks.append(dict(x=px + sh * d * 0.3 + (a - (wid - 1) / 2) * BS,
                                            y=py - sh + (b - (hgt - 1) / 2) * BS, hp=hp, hp0=hp, color=last.color))
        self.update_segs()

    @staticmethod
    def aim(x, d, rp, off):
        cx = x + d * (R + off) - d * rp
        return min(max(cx, WALL_L + rp + 4), WALL_R - rp - 4)

    def reaim(self):
        """Just before landing (after any bricks changed the path): move the pipe under the real path."""
        q = self.pending
        self.pending = None
        x, y, vx, vy = self.x, self.y, self.vx, self.vy
        while y < q["cy"] - q["rp"] * 0.2:
            vy += G / 240
            x += vx / 240
            y += vy / 240
        cx = self.aim(x, q["d"], q["rp"], q["off"])
        self.pipes[q["j"]] = Pipe(cx, q["cy"], q["rp"], q["side"], q["lip"], q["col"], q["finish"])
        self.update_segs()

    def collide(self, px, py, e, mu, kind):
        dx, dy = self.x - px, self.y - py
        d = math.hypot(dx, dy)
        if d >= R or d == 0:
            return False
        nx, ny = dx / d, dy / d
        self.x += nx * (R - d)
        self.y += ny * (R - d)
        vn = self.vx * nx + self.vy * ny
        jn = 0.0
        if vn < 0:
            jn = -(1 + e) * vn
            self.vx += jn * nx
            self.vy += jn * ny
            if -vn > 300:
                self.events.append((self.frame, kind, min(1.0, -vn / 1500)))
        tx, ty = -ny, nx
        rx, ry = -nx * R, -ny * R
        s = (self.vx - self.om * ry) * tx + (self.vy + self.om * rx) * ty
        jt = -s / (1 + 1 / K)
        lim = mu * (abs(jn) + G * DT * 1.5)
        jt = max(-lim, min(lim, jt))
        self.vx += jt * tx
        self.vy += jt * ty
        self.om += jt * (rx * ty - ry * tx) / (K * R * R)
        self.contact = max(self.contact, math.hypot(self.vx, self.vy))
        return True

    def step(self):
        self.contact = 0.0
        for _ in range(SUB):
            self.vy += G * DT
            self.x += self.vx * DT
            self.y += self.vy * DT
            self.ang += self.om * DT
            touched = False
            for (a, b) in self.segs:
                ex, ey = b[0] - a[0], b[1] - a[1]
                if abs(self.x - (a[0] + b[0]) / 2) > R + abs(ex) / 2 + 4 or abs(self.y - (a[1] + b[1]) / 2) > R + abs(ey) / 2 + 4:
                    continue
                ll = ex * ex + ey * ey
                t = max(0.0, min(1.0, ((self.x - a[0]) * ex + (self.y - a[1]) * ey) / ll))
                touched |= self.collide(a[0] + ex * t, a[1] + ey * t, 0.12, 0.7, "thud")
            self.air = 0 if touched else self.air + 1
            for p in self.pipes:
                if math.hypot(self.x - p.lip[0], self.y - p.lip[1]) < R + 1.5 and self.vy > 200:
                    self.lip_hits += 1
            for bk in self.bricks:
                if bk["hp"] <= 0 or abs(bk["x"] - self.x) > R + BS or abs(bk["y"] - self.y) > R + BS:
                    continue
                h = BS / 2
                px = min(max(self.x, bk["x"] - h), bk["x"] + h)
                py = min(max(self.y, bk["y"] - h), bk["y"] + h)
                if math.hypot(self.x - px, self.y - py) < R:
                    bk["hp"] -= 1
                    if bk["hp"] <= 0:
                        self.events.append((self.frame, "break", len([e for e in self.events if e[1] == "break"])))
                        for _ in range(8):
                            self.shards.append([bk["x"], bk["y"], self.rng.uniform(-280, 280) + self.vx * 0.3,
                                                self.rng.uniform(-450, -60), 1.0, bk["color"]])
                        self.vx *= 0.93
                        self.vy *= 0.93
                    else:
                        self.events.append((self.frame, "crack", 0))
                        self.collide(px, py, 0.4, 0.4, "tick")
        self.frame += 1
        for j, p in enumerate(self.pipes):
            if abs(self.x - p.cx) < p.rp and p.cy - p.rp * 0.3 < self.y < p.cy + p.rp:
                self.reached = max(self.reached, j + 1)
        cur = self.pipes[self.reached - 1] if self.reached else None
        if (not self.fixed and cur is not None and self.reached == len(self.pipes) and len(self.pipes) < self.n
                and self.air > SUB * 2 and abs(self.x - cur.lip[0]) < R * 3 and self.y < cur.lip[1] + R
                and (self.x - cur.cx) * cur.side > 0 and self.vx * cur.side > 0):
            self.build_next()
        q = getattr(self, "pending", None)
        if q and not self.fixed and self.vy > 0 and self.y > q["cy"] - q["rp"] * 1.6:
            self.reaim()
        if self.end is None:
            sp = math.hypot(self.vx, self.vy)
            self.still = self.still + 1 if sp < 40 else 0
            self.fin = getattr(self, "fin", 0) + (1 if self.reached == self.n and len(self.pipes) == self.n else 0)
            if self.fin > FPS * 1.3:
                self.end, self.made = self.frame, True
            elif self.y > self.floor - R - 6:
                self.end, self.made = self.frame, False
            elif self.still > FPS * 1.5:
                self.end, self.made = self.frame, None


def probe(seed, max_s=45, miss_finish=False):
    r = Run(seed, miss_finish=miss_finish)
    while r.end is None and r.frame < max_s * FPS:
        r.step()
    return r


def choose(seed0, want=None, lo=12, hi=26, tries=80):
    best = None
    for s in range(seed0, seed0 + tries):
        r = probe(s)
        if r.made is None or r.end is None:
            continue
        secs = r.end / FPS
        if not lo <= secs <= hi or (want is not None and r.made != want):
            continue
        if r.made is False and r.reached < r.n - 2:   # a fail should come late (pipe 4+)
            continue
        breaks = len([e for e in r.events if e[1] == "break"])
        score = 3 * breaks + min(r.lip_hits, 40) + 10 * r.reached
        if best is None or score > best[0]:
            best = (score, s, round(secs, 1), r.made, r.reached, breaks, r.lip_hits)
    return best


def draw_roll(d, x, y, ang):
    d.ellipse((x - R, y - R, x + R, y + R), fill=(178, 182, 190))
    for rr, c in ((R - 6, (158, 162, 170)), (R - 12, (192, 196, 204))):
        d.ellipse((x - rr, y - rr, x + rr, y + rr), outline=c, width=2)
    rc, rh = R * 0.52, R * 0.40
    d.ellipse((x - rc, y - rc, x + rc, y + rc), fill=(150, 110, 70))
    d.ellipse((x - rh, y - rh, x + rh, y + rh), fill=BG)
    a2 = ang + 0.5
    d.polygon([(x + R * math.cos(ang), y + R * math.sin(ang)), (x + (R + 9) * math.cos(a2), y + (R + 9) * math.sin(a2)),
               (x + R * math.cos(a2 + 0.25), y + R * math.sin(a2 + 0.25))], fill=(205, 208, 215))
    d.line([(x + rh * math.cos(ang), y + rh * math.sin(ang)), (x + rc * math.cos(ang), y + rc * math.sin(ang))],
           fill=(110, 80, 50), width=3)


def end_card(made, secs, reached, n):
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    bw, bh = W * 0.74, W * 0.3
    x0, y0 = (W - bw) / 2, H * 0.3
    d.rounded_rectangle((x0, y0, x0 + bw, y0 + bh), 36, fill=(20, 20, 28, 235),
                        outline=(255, 210, 80, 255) if made else (255, 90, 90, 255), width=6)
    d.text((W / 2, y0 + bh * 0.16), "MADE IT!" if made else "FELL OUT!", font=gen.font(int(W * 0.11)),
           fill=(255, 255, 255), anchor="mt")
    sub = f"{n} pipes in {secs:.1f}s" if made else f"made {max(0, reached - 1)} of {n - 1} jumps"
    d.text((W / 2, y0 + bh * 0.66), sub, font=gen.font(int(W * 0.05)), fill=(255, 200, 90), anchor="mt")
    arr = np.array(img).astype(np.float32)
    return arr[..., :3], arr[..., 3:] / 255.0


def draw_pipe(d, p, oy):
    nx_prev = None
    for (a, b) in p.segs:
        ax, ay, bx, by = a[0], a[1] + oy, b[0], b[1] + oy
        if max(ay, by) < -60 or min(ay, by) > H + 60:
            continue
        ln = math.hypot(bx - ax, by - ay) or 1
        ux, uy = (bx - ax) / ln, (by - ay) / ln
        nx, ny = uy, -ux           # outward (away from the inside of the bowl)
        if p.side == -1:
            nx, ny = -nx, -ny
        if p.finish and nx_prev is not None and (nx * nx_prev[0] + ny * nx_prev[1]) < 0:
            nx, ny = -nx, -ny
        nx_prev = (nx, ny)
        t = 22
        d.polygon([(ax, ay), (bx, by), (bx + nx * t, by + ny * t), (ax + nx * t, ay + ny * t)], fill=p.color)
        dark = tuple(int(v * 0.6) for v in p.color)
        d.line([(ax + nx * t, ay + ny * t), (bx + nx * t, by + ny * t)], fill=dark, width=4)
    lx, ly = p.lip[0], p.lip[1] + oy
    d.ellipse((lx - 7, ly - 7, lx + 7, ly + 7), fill=(255, 255, 255))


def render(seed, out_path, miss_finish=False):
    pre = probe(seed, miss_finish=miss_finish)
    run = Run(seed, course=(pre.pipes, [dict(b, hp=b.get("hp0", b["hp"])) for b in pre.bricks]))
    C = run
    n = run.n
    tmp_v, tmp_a = out_path[:-4] + ".v.tmp.mp4", out_path[:-4] + ".a.tmp.wav"
    enc = Encoder(tmp_v, W, H)
    cam = max(0.0, run.y - H * 0.35)
    card, after, roll_lvl = None, 0, []
    while run.frame < 45 * FPS:
        run.step()
        roll_lvl.append(run.contact)
        target = min(max(0.0, run.y - H * 0.42), C.world_h - H)
        cam += (target - cam) * 0.1
        img = Image.new("RGB", (W, H), BG)
        d = ImageDraw.Draw(img)
        oy = -cam
        d.rectangle((WALL_L - 14, 0, WALL_L, H), fill=(50, 50, 60))
        d.rectangle((WALL_R, 0, WALL_R + 14, H), fill=(50, 50, 60))
        for k, p in enumerate(C.pipes):
            draw_pipe(d, p, oy)
            if p.finish:
                d.text((p.cx, p.cy - p.rp * 0.75 + oy), "FINISH", font=gen.font(44), fill=(255, 210, 80), anchor="mm")
        fy = C.floor + oy
        d.rectangle((WALL_L, fy, WALL_R, fy + 18), fill=(120, 40, 40))
        for bk in C.bricks:
            if bk["hp"] <= 0:
                continue
            by = bk["y"] + oy
            if by < -40 or by > H + 40:
                continue
            h = BS / 2
            d.rectangle((bk["x"] - h, by - h, bk["x"] + h, by + h), fill=tuple(int(v * 0.55) for v in bk["color"]))
            d.rectangle((bk["x"] - h + 3, by - h + 3, bk["x"] + h - 3, by + h - 3), fill=bk["color"])
            if bk["hp"] >= 2:
                d.rectangle((bk["x"] - 5, by - 5, bk["x"] + 5, by + 5), fill=(255, 255, 255))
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
                card = end_card(run.made, run.end / FPS, run.reached, n)
            a = min(1.0, max(0, after - 8) / 8)
            f = (f.astype(np.float32) * (1 - card[1] * a) + card[0] * card[1] * a).astype(np.uint8)
            after += 1
            if after > 3.2 * FPS:
                break
        enc.write(f)
    enc.close()
    nsamp = int(enc.n / FPS * SR) + SR
    mix = np.zeros(nsamp, np.float32)
    rng = np.random.default_rng(seed)
    noise = np.convolve(rng.standard_normal(nsamp).astype(np.float32), np.ones(36) / 36, mode="same")
    env = np.repeat(np.clip(np.array(roll_lvl + [0]) / 1000, 0, 1), SR // FPS + 1)[:nsamp]
    mix[:len(env)] += noise[:len(env)] * env * 1.0
    scale = [0, 2, 4, 7, 9, 12, 14, 16, 19, 21, 24]
    last = -9
    for fr, kind, v in run.events:
        i = int(fr / FPS * SR)
        if kind == "thud" and fr - last > 3:
            last = fr
            add(mix, i, bell(75, 0.3, 0.35 * v + 0.1, 13))
            add(mix, i, noise_burst(0.12, 0.13 * v + 0.03, 30, fr))
        elif kind == "break":
            add(mix, i, bell(392 * 2 ** (scale[v % len(scale)] / 12), 0.45, 0.22, 8))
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
    return run.end / FPS if run.end else None, run.made, run.reached


if __name__ == "__main__":
    out = sys.argv[1]
    s0 = int(sys.argv[2]) if len(sys.argv) > 2 else 1
    want = {"made": True, "fail": False}.get(sys.argv[3]) if len(sys.argv) > 3 else None
    best = choose(s0, want)
    print("picked", best)
    if best:
        print(render(best[1], out))
