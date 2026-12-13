#!/usr/bin/env python3
"""
Ring Escape: one ball bounces (with gravity) inside 6-8 spinning rings of bricks. Each ring has a gap; when the
ball slips through, that ring shatters. Escape every ring to win. Notes rise as the ball gets further out.

Variants (2026-12-13): "classic" (1 white ball), "hard" (10-11 rings, narrow gaps) and "race" (4 colored balls
in the same rings; a ring shatters when any ball slips through it, in that ball's color; the ball that breaks the
LAST ring wins -> counts toward the season standings like escapes/battles).

Seeds are simulated headlessly first and the one whose escape time lands closest to the target length is
rendered (pipeline re-rolls via gen.TooLong if none fits).

  python3 rings.py --target 25 --out rings.mp4
"""
import argparse
import math
import os
import random

import numpy as np
from PIL import Image, ImageDraw

import brick_breaker_gen as gen
from sfx import SR, Encoder, add, bell, mux, noise_burst, win_chime, write_wav

W, H, FPS, SUB = 1080, 1920, 30, 6
CX, CY = W / 2, H * 0.47
GRAV = 950.0


def configure(w, h):
    """Switch canvas size, e.g. configure(1920, 1080) for the widescreen weekly episode."""
    global W, H, CX, CY
    W, H = w, h
    CX, CY = W / 2, H * (0.47 if H > W else 0.5)
BALL_R = 15
RACE = [("RED", (240, 70, 70)), ("YELLOW", (250, 210, 60)), ("BLUE", (70, 140, 250)), ("GREEN", (70, 210, 110))]


def make_rings(rng, variant="classic"):
    n = rng.choice([10, 11]) if variant == "hard" else 11 if variant == "race" else rng.choice([7, 8, 8, 9])
    hue0 = rng.random()
    # 4 balls find gaps ~4x faster, so race rings get the narrowest gaps
    gap = math.radians(rng.uniform(30, 36) if variant == "hard" else rng.uniform(17, 22) if variant == "race"
                       else rng.uniform(44, 56))
    sat = 0.35 if variant == "race" else 0.75  # race: soft rings so the 4 ball colors stand out
    rings = []
    for i in range(n):
        R = 95 + i * (300 / max(1, n - 1))
        rings.append(dict(R=R, n=int(2 * math.pi * R / 26), rot=rng.uniform(0, 6.28),
                          spd=(0.9 + 0.12 * i) * (1 if (i % 2) else -1) * rng.uniform(0.85, 1.15),
                          gap=gap, alive=True, color=gen.hsv((hue0 + i / n * 0.85) % 1, sat, 0.95 if variant != "race" else 0.8)))
    return rings


def in_gap(a, ring):
    return (a - ring["rot"]) % (2 * math.pi) < ring["gap"]


class Run:
    """Deterministic physics for one seed; step() advances one video frame."""
    def __init__(self, seed, variant="classic", colors=None):
        self.rng = random.Random(seed)
        self.variant = variant
        self.rings = make_rings(self.rng, variant)
        if variant == "race":
            self.teams = colors or RACE
            self.balls = [[CX + (k - 1.5) * 40, CY, self.rng.uniform(-260, 260), -380.0 - k * 15]
                          for k in range(len(self.teams))]
        else:
            self.teams = [("WHITE", (255, 255, 255))]
            self.balls = [[CX, CY, self.rng.uniform(-260, 260), -380.0]]
        self.ball = self.balls[0]
        self.frame, self.events, self.shards, self.end = 0, [], [], None
        self.winner, self.breakers = None, []   # race: index of the winning ball; who broke each ring

    def step(self):
        dt = 1 / FPS / SUB
        for _ in range(SUB):
            if self.end is not None:
                break
            for bi, b in enumerate(self.balls):
                self._sub(b, bi, dt)
            if len(self.balls) > 1:
                self._collide()
        for r in self.rings:
            r["rot"] += r["spd"] / FPS
        self.frame += 1

    def _collide(self):
        bs, d2 = self.balls, (2 * BALL_R) ** 2
        for i in range(len(bs)):
            for j in range(i + 1, len(bs)):
                a, b = bs[i], bs[j]
                dx, dy = b[0] - a[0], b[1] - a[1]
                q = dx * dx + dy * dy
                if 0 < q < d2:
                    dist = math.sqrt(q)
                    nx, ny = dx / dist, dy / dist
                    rel = (a[2] - b[2]) * nx + (a[3] - b[3]) * ny
                    if rel > 0:
                        a[2] -= rel * nx; a[3] -= rel * ny
                        b[2] += rel * nx; b[3] += rel * ny
                    push = (2 * BALL_R - dist) / 2
                    a[0] -= nx * push; a[1] -= ny * push
                    b[0] += nx * push; b[1] += ny * push

    def _sub(self, b, bi, dt):
        rng = self.rng
        if True:
            b[3] += GRAV * dt
            b[0] += b[2] * dt
            b[1] += b[3] * dt
            dx, dy = b[0] - CX, b[1] - CY
            dist = math.hypot(dx, dy) or 1
            k = next((i for i, r in enumerate(self.rings) if r["alive"]), None)
            if k is None:
                return
            rg = self.rings[k]
            if dist + BALL_R <= rg["R"] - 10:
                return
            if dist > rg["R"] + 14:          # out through the gap -> shatter the ring
                rg["alive"] = False
                self.breakers.append(bi)
                self.events.append((self.frame, "break", k))
                shard_col = self.teams[bi][1] if self.variant == "race" else rg["color"]
                for j in range(rg["n"]):
                    t = rg["rot"] + j / rg["n"] * 2 * math.pi
                    if in_gap(t, rg):
                        continue
                    sp = rng.uniform(150, 420)
                    self.shards.append([CX + rg["R"] * math.cos(t), CY + rg["R"] * math.sin(t),
                                        math.cos(t) * sp + rng.uniform(-60, 60),
                                        math.sin(t) * sp - rng.uniform(0, 200), 1.0, shard_col])
                if all(not r["alive"] for r in self.rings):
                    self.end, self.winner = self.frame, bi
            elif not in_gap(math.atan2(dy, dx), rg):
                nx, ny = dx / dist, dy / dist
                vn = b[2] * nx + b[3] * ny
                if vn > 0:
                    b[2] -= 2 * vn * nx
                    b[3] -= 2 * vn * ny
                    sp = math.hypot(b[2], b[3]) or 1
                    want = max(sp, 720)
                    b[2] *= want / sp
                    b[3] *= want / sp
                    b[2] += rng.uniform(-40, 40)
                    self.events.append((self.frame, "bounce", k if bi == 0 or self.frame % 2 == 0 else -1))
                over = dist + BALL_R - (rg["R"] - 10)
                if over > 0:
                    b[0] -= nx * over
                    b[1] -= ny * over


def probe(seed, cap, variant="classic"):
    r = Run(seed, variant)
    while r.end is None and r.frame < cap:
        r.step()
    return r.end, r


def choose(cfg, verbose=True):
    # ring escapes are naturally quick: aim for 12-30 s whatever the general length target is
    variant = cfg.get("variant", "classic")
    target, best = min(max(cfg["target"], 12), 30), None
    tries = 40 if variant == "race" else 24
    for s in range(cfg["seed"], cfg["seed"] + tries):
        end, run = probe(s, int(target * FPS * 1.6), variant)
        if end is None:
            continue
        err = abs(end / FPS - target)
        if variant == "race":
            # a real race: several different balls break rings, and the early leader doesn't simply win
            leaders = len(set(run.breakers))
            changes = sum(1 for a, b in zip(run.breakers, run.breakers[1:]) if a != b)
            err += max(0, 3 - leaders) * 2.0 + (1.5 if run.breakers[0] == run.winner else 0) - min(changes, 5) * 0.3
        if best is None or err < best[0]:
            best = (err, s, end)
        if err < (0.5 if variant == "race" else 1.5):
            break
    limit = cfg.get("reject_over")
    if best is None or (limit and best[2] / FPS > limit) or best[2] / FPS < target * 0.6:
        raise gen.TooLong(f"no ring layout near {target:.0f}s")
    if verbose:
        print(f"  rings ({variant}): seed {best[1]} escapes at {best[2] / FPS:.1f}s (target {target:.0f}s)")
    return best[1]


def end_card(secs, n, extras, winner=None):
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    base = min(W, H * 0.5625)          # card sized like a phone-width card, also in widescreen
    bw, bh = int(base * 0.8), int(base * 0.3)
    x0, y0 = (W - bw) // 2, (H - bh) // 2
    d.rounded_rectangle((x0, y0, x0 + bw, y0 + bh), radius=40, fill=(10, 10, 14, 235))
    if winner:
        d.text((W / 2, y0 + bh * 0.14), f"{winner[0]} ESCAPES!", font=gen.font(int(base * 0.085)), fill=winner[1],
               anchor="mt")
    else:
        d.text((W / 2, y0 + bh * 0.14), "ESCAPED!", font=gen.font(int(base * 0.105)), fill=(255, 255, 255), anchor="mt")
    d.text((W / 2, y0 + bh * 0.66), f"{n} rings in {secs}s", font=gen.font(int(base * 0.05)), fill=(255, 200, 90),
           anchor="mt")
    gen.draw_card_extras(d, W, y0 + bh + int(base * 0.04), extras, winner=winner[0] if winner else None)
    arr = np.array(img).astype(np.float32)
    return arr[..., :3], arr[..., 3:] / 255.0


def make_ring_escape(cfg, out_path, verbose=True):
    """cfg: seed, target, [variant classic|hard|race], [colors], [reject_over], [card_extras]."""
    variant = cfg.get("variant", "classic")
    seed = choose(cfg, verbose)
    colors = list(RACE)
    random.Random(seed * 7).shuffle(colors)  # which color gets which start spot is random per race
    run = Run(seed, variant, colors)
    n = len(run.rings)
    tmp_v, tmp_a = out_path[:-4] + ".v.tmp.mp4", out_path[:-4] + ".a.tmp.wav"
    enc = Encoder(tmp_v, W, H)
    bg = np.zeros((H, W, 3), np.uint8)
    bg[:] = (14, 14, 20)
    if variant == "race":  # color names on top so viewers can pick a ball (inside the 4% top / 11.5% side margins)
        hdr = Image.fromarray(bg)
        hd = ImageDraw.Draw(hdr)
        base = min(W, H * 0.5625)
        fnt = gen.font(int(base * 0.04))
        x0, x1 = W / 2 - base * 0.3, W / 2 + base * 0.3
        for k, (nm, col) in enumerate(run.teams):
            x = x0 + (x1 - x0) * k / 3
            y = H * 0.12
            hd.ellipse((x - base * 0.018, y - base * 0.06, x + base * 0.018, y - base * 0.024), fill=col)
            hd.text((x, y), nm, font=fnt, fill=col, anchor="mt")
        bg = np.array(hdr)
    trails, card, after = [[] for _ in run.balls], None, 0
    cap = int(cfg.get("max_len", 90) * FPS)
    while run.frame < cap:
        run.step()
        img = Image.fromarray(bg.copy())
        d = ImageDraw.Draw(img)
        for rg in run.rings:
            if not rg["alive"]:
                continue
            for j in range(rg["n"]):
                t = rg["rot"] + (j + 0.5) / rg["n"] * 2 * math.pi
                if in_gap(t, rg):
                    continue
                px, py = CX + rg["R"] * math.cos(t), CY + rg["R"] * math.sin(t)
                dark = tuple(int(v * 0.55) for v in rg["color"])
                d.rectangle((px - 11, py - 11, px + 11, py + 11), fill=dark)
                d.rectangle((px - 9, py - 9, px + 9, py + 9), fill=rg["color"])
        keep = []
        for s in run.shards:
            s[3] += GRAV / FPS * 0.9
            s[0] += s[2] / FPS
            s[1] += s[3] / FPS
            s[4] -= 0.025
            if s[4] > 0 and s[1] < H:
                keep.append(s)
                c = tuple(int(v * s[4] + 14 * (1 - s[4])) for v in s[5])
                d.rectangle((s[0] - 8, s[1] - 8, s[0] + 8, s[1] + 8), fill=c)
        run.shards = keep
        for bi, b in enumerate(run.balls):
            col = run.teams[bi][1]
            trails[bi] = (trails[bi] + [(b[0], b[1])])[-5:]
            for k, (tx, ty) in enumerate(trails[bi][:-1]):
                a, r = 0.15 + 0.12 * k, BALL_R * (0.6 + 0.08 * k)
                d.ellipse((tx - r, ty - r, tx + r, ty + r), fill=tuple(int(14 + (c - 14) * a) for c in col))
            d.ellipse((b[0] - BALL_R, b[1] - BALL_R, b[0] + BALL_R, b[1] + BALL_R), fill=col)
            if variant == "race":
                d.ellipse((b[0] - BALL_R, b[1] - BALL_R, b[0] + BALL_R, b[1] + BALL_R), outline=(255, 255, 255),
                          width=2)
        f = np.array(img)
        if run.end is not None:
            if card is None:
                card = end_card(run.end // FPS, n, cfg.get("card_extras"),
                                run.teams[run.winner] if variant == "race" else None)
            a = min(1.0, after / 8)
            f = (f.astype(np.float32) * (1 - card[1] * a) + card[0] * card[1] * a).astype(np.uint8)
            after += 1
            if after > 2.5 * FPS:
                break
        enc.write(f)
    enc.close()
    mix = np.zeros(int(enc.n / FPS * SR) + SR, np.float32)
    scale = [0, 2, 4, 7, 9, 12, 14, 16, 19, 21, 24]
    last_bounce = -9
    for fr, kind, k in run.events:
        i = int(fr / FPS * SR)
        if kind == "bounce":
            if k < 0 or fr - last_bounce < 2:   # race: 4 balls -> thin the bounce notes so it doesn't clatter
                continue
            last_bounce = fr
            add(mix, i, bell(262 * 2 ** (scale[k % len(scale)] / 12), 0.35, 0.22, 9))
        else:
            for j, st in enumerate((0, 4, 7, 12)):
                add(mix, i + int(j * 0.04 * SR), bell(523 * 2 ** ((scale[k % len(scale)] + st) / 12), 0.6, 0.16, 6))
            add(mix, i, noise_burst(0.25, 0.08, 18, fr))
    if run.end is not None:
        win_chime(mix, run.end / FPS)
    write_wav(tmp_a, mix)
    mux(tmp_v, tmp_a, out_path)
    os.remove(tmp_v)
    os.remove(tmp_a)
    secs = round((run.end if run.end is not None else run.frame) / FPS, 1)
    tag = f"rings-{n}" if variant == "classic" else f"rings-{variant}-{n}"
    win = run.teams[run.winner][0] if (variant == "race" and run.winner is not None) else None
    meta = dict(file=out_path, mode="rings", title="Ring Escape", seed=seed, pattern=tag, obstacle="none",
                palette=tag, variant=variant, teams=[t[0] for t in run.teams] if variant == "race" else None, duration=round(enc.n / FPS, 2), bricks=sum(r["n"] for r in run.rings),
                outcome=(f"{win.lower()} escapes" if win else "escaped") if run.end is not None else "timeout", cleared_pct=100, clear_time=secs,
                winner=win, start_balls=len(run.balls), bonus_every=0, peak_balls=len(run.balls), balls_lost=0, rings=n)
    if verbose:
        print(f"  wrote {out_path}  ({enc.n / FPS:.1f}s, {n} rings, escaped at {secs}s)")
    return meta


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--target", type=float, default=25)
    ap.add_argument("--seed", type=int, default=None)
    ap.add_argument("--out", default="rings.mp4")
    ap.add_argument("--variant", default="classic", choices=["classic", "hard", "race"])
    a = ap.parse_args()
    make_ring_escape(dict(seed=a.seed if a.seed is not None else random.randint(1, 10 ** 6), target=a.target,
                          variant=a.variant), a.out)


if __name__ == "__main__":
    main()
