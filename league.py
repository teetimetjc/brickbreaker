#!/usr/bin/env python3
"""
COLOR BATTLE LEAGUE (2026-12-07): a ~10-minute widescreen long video for watch hours. The 5 battle colors play each
other once (10 split-screen color battles), a standings card after every match, then the top 2 meet in a longer
GRAND FINAL and the champion is crowned. Battles are the most-rewatched Shorts (~86% watched), and a league gives
viewers a reason to stay to the end. Winners are pure physics, like every battle.

  python3 league.py --minutes 3            # short dry-run test (fewer matches)
  python3 league.py --live --once-per-week # the weekly scheduled run (workflow league.yml)
"""
import argparse
import csv
import datetime as dt
import itertools
import json
import os
import random
import sys

from PIL import Image, ImageDraw, ImageFilter

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import battle  # noqa: E402
import brick_breaker_gen as gen  # noqa: E402
import compilation as comp  # noqa: E402  (cards, clips, chapters helpers)
import pipeline  # noqa: E402

W, H = comp.W, comp.H
MAX_TOTAL_S = 14 * 60 + 30
COLORS = list(battle.TEAMS)  # RED BLUE GREEN PURPLE YELLOW


def schedule(rng):
    """All 10 pairings, ordered so no color plays two matches in a row (a Hamiltonian path through the 'disjoint
    pairs' graph, found by randomized backtracking)."""
    pairs = list(itertools.combinations(COLORS, 2))
    rng.shuffle(pairs)

    def extend(path, left):
        if not left:
            return path
        opts = [p for p in left if not path or not (set(p) & set(path[-1]))]
        rng.shuffle(opts)
        for p in opts:
            got = extend(path + [p], [q for q in left if q != p])
            if got:
                return got
        return None

    order = extend([], pairs) or pairs
    return [tuple(rng.sample(p, 2)) for p in order]


def table(wins, played):
    """Standings rows sorted by wins, then fewest played."""
    return sorted(COLORS, key=lambda c: (-wins.get(c, 0), played.get(c, 0), c))


def standings_png(path, head, sub, wins, played, foot=None, head_color=(240, 240, 248)):
    img = Image.new("RGB", (W, H), (14, 14, 20))
    d = ImageDraw.Draw(img)
    for row, y0 in ((0, 0), (1, H - 60)):
        for c in range(0, W, 120):
            col = gen.hsv((c / W + row * 0.5) % 1, 0.7, 0.85)
            d.rectangle((c + 4, y0 + 8, c + 116, y0 + 52), fill=col)
    d.text((W / 2, H * 0.2), head, font=gen.font(110), fill=head_color, anchor="mm")
    d.text((W / 2, H * 0.32), sub, font=gen.font(56), fill=(200, 200, 215), anchor="mm")
    if played:
        x0, x1, y = W * 0.3, W * 0.7, H * 0.42
        d.text((x0, y), "STANDINGS", font=gen.font(30), fill=(130, 130, 145), anchor="lm")
        d.text((x1, y), "W - L", font=gen.font(30), fill=(130, 130, 145), anchor="rm")
        for i, c in enumerate(table(wins, played)):
            yy = y + 60 + i * 64
            w = wins.get(c, 0)
            d.text((x0, yy), f"{i + 1}.  {c.title()}", font=gen.font(50), fill=battle.TEAMS[c][1], anchor="lm")
            d.text((x1, yy), f"{w} - {played.get(c, 0) - w}", font=gen.font(50), fill=(230, 230, 240), anchor="rm")
    if foot:
        d.text((W / 2, H * 0.9), foot, font=gen.font(38), fill=(150, 150, 165), anchor="mm")
    img.save(path)


def render_match(rng, path, teams, target):
    for attempt in range(8):
        cfg = dict(seed=rng.randint(1, 10 ** 6), target=target, reject_over=None if attempt == 7 else target * 1.4,
                   teams=teams)
        try:
            return battle.make_battle(cfg, path)
        except gen.TooLong as e:
            print(f"  re-rolling ({e})")
    raise RuntimeError("could not render a match")


def make_league(out_path, number, seed, max_total=MAX_TOTAL_S):
    battle.configure(W, H)
    rng = random.Random(seed)
    work = out_path[:-4] + "_parts"
    os.makedirs(work, exist_ok=True)
    clips, chapters, matches, wins, played, t = [], [], [], {}, {}, 0.0
    final_target = rng.uniform(55, 70)
    reserve = comp.CARD_S + final_target * 1.3 + 4 + 6  # room for the final + champion card
    intro = os.path.join(work, "intro.mp4")
    standings_png(intro[:-4] + ".png", f"COLOR LEAGUE #{number}", "5 colors · 10 battles · 1 champion", {}, {},
                  foot="Pick your color now and keep score!")
    comp.card_clip(intro, intro[:-4] + ".png", 3)
    clips.append(intro)
    t += comp.duration(intro)
    order = schedule(rng)
    for i, (a, b) in enumerate(order):
        target = rng.uniform(38, 52)  # ~9-10 min in total (8:04 with 32-48 s in the first test)
        if t + comp.CARD_S + target * 1.2 + reserve > max_total:
            print(f"  out of time after {i} matches")
            break
        k = i + 1
        print(f"[match {k}] {a} vs {b}, target {target:.0f}s")
        raw = os.path.join(work, f"m{k:02d}_raw.mp4")
        meta = render_match(rng, raw, (a, b), target)
        card = os.path.join(work, f"c{k:02d}.mp4")
        standings_png(card[:-4] + ".png", f"MATCH {k}", f"{a.title()} vs {b.title()}", wins, played,
                      foot=comp.round_sub_before("battle", rng))
        comp.card_clip(card, card[:-4] + ".png")
        clip = os.path.join(work, f"m{k:02d}.mp4")
        comp.normalize(raw, clip)
        os.remove(raw)
        chapters.append((t, f"Match {k} – {a.title()} vs {b.title()}"))
        t += comp.duration(card) + comp.duration(clip)
        clips += [card, clip]
        w = meta["winner"]
        wins[w] = wins.get(w, 0) + 1
        for c in (a, b):
            played[c] = played.get(c, 0) + 1
        matches.append(dict(match=k, teams=[a, b], winner=w, margin_s=meta.get("margin_s"), duration=meta["duration"]))
    # grand final: top 2 (ties broken by fewer games played, then name)
    top2 = table(wins, played)[:2]
    a, b = rng.sample(top2, 2)
    raw = os.path.join(work, "final_raw.mp4")
    print(f"[final] {a} vs {b}, target {final_target:.0f}s")
    meta = render_match(rng, raw, (a, b), final_target)
    card = os.path.join(work, "cfinal.mp4")
    standings_png(card[:-4] + ".png", "GRAND FINAL", f"{a.title()} vs {b.title()}", wins, played,
                  foot="Top 2 after the league. Winner takes the title!", head_color=(255, 205, 40))
    comp.card_clip(card, card[:-4] + ".png", 3.5)
    clip = os.path.join(work, "final.mp4")
    comp.normalize(raw, clip)
    os.remove(raw)
    chapters.append((t, f"Grand Final – {a.title()} vs {b.title()}"))
    t += comp.duration(card) + comp.duration(clip)
    clips += [card, clip]
    champ = meta["winner"]
    matches.append(dict(match="final", teams=[a, b], winner=champ, margin_s=meta.get("margin_s"),
                        duration=meta["duration"]))
    outro = os.path.join(work, "outro.mp4")
    standings_png(outro[:-4] + ".png", f"{champ} IS CHAMPION!", f"Color League #{number}", wins, played,
                  foot="New league every week. Subscribe and pick your color!", head_color=battle.TEAMS[champ][1])
    comp.card_clip(outro, outro[:-4] + ".png", 5)
    clips.append(outro)
    lst = os.path.join(work, "list.txt")
    with open(lst, "w") as f:
        f.writelines(f"file '{os.path.abspath(c)}'\n" for c in clips)
    comp.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", lst, "-c", "copy",
              "-movflags", "+faststart", out_path])
    total = comp.duration(out_path)
    for f_ in os.listdir(work):
        os.remove(os.path.join(work, f_))
    os.rmdir(work)
    return dict(file=out_path, number=number, duration=round(total, 1), matches=matches, chapters=chapters,
                wins=wins, champion=champ, finalists=[a, b])


# ------------------------------------------------------------------ publishing
TITLES = ["Color Battle League #{n} 🏆 5 Colors, 1 Champion | Oddly Satisfying Brick Breaker",
          "Which Color Wins the League? 🏆 Brick Breaker Color Battles #{n}",
          "{m} Minutes of Color Battles 🏆 Who Becomes Champion? | Color League #{n}"]
SEO_TAGS = ["color battle", "marble race", "satisfying video", "brick breaker", "oddly satisfying", "tournament",
            "color race", "ball race", "satisfying simulation", "which color wins"]


def captions(lg, cfg, rng):
    n = lg["number"]
    title = rng.choice(TITLES).format(n=n, m=max(1, round(lg["duration"] / 60)))
    lines = ["Brick breaker color battle league: Red, Blue, Green, Purple and Yellow each play each other once in "
             "split-screen brick-breaking races. Same bricks, same start, only the bounces differ. The top two meet "
             "in the Grand Final.", "", "Pick a color before Match 1 and keep score! 🏆", "", "Chapters:"]
    lines += [f"{comp.fmt_ts(ts)} {name}" for ts, name in lg["chapters"]]
    a, b = lg["finalists"]
    lines += ["", f"Grand Final: {a.title()} vs {b.title()}. Comment who you picked before it started 👇",
              "New league every week, daily Shorts on the channel too.", "",
              "#colorbattle #satisfying #brickbreaker"]
    return {"title": title[:100], "description": "\n".join(lines),
            "tags": cfg["youtube"]["tags"] + SEO_TAGS,
            "playlist": cfg["youtube"].get("playlists", {}).get("league", "Color Battle League"),
            "comment": "Which color did you pick before Match 1? Did it make the final? 🔴🔵🟢🟣🟡"}


def thumbnail(out_path, n, seed, head=("WHO WINS", "THE LEAGUE?")):
    import thumbnail as th
    rng = random.Random(seed)
    teams = tuple(rng.sample(COLORS, 2))
    workdir = os.path.dirname(os.path.abspath(out_path)) or "."
    img = th.battle_frame(rng.randint(1, 10 ** 6), teams, workdir).resize((th.TW, th.TH), Image.LANCZOS)
    shade = Image.new("L", (th.TW, th.TH))
    sd = ImageDraw.Draw(shade)
    for x in range(th.TW):
        sd.line((x, 0, x, th.TH), fill=int(210 * max(0.0, 1 - x / (th.TW * 0.66))))
    img = Image.composite(Image.new("RGB", (th.TW, th.TH), (8, 8, 12)), img, shade)
    d = ImageDraw.Draw(img)
    th.text_stroked(d, (56, 190), head[0], gen.font(150), (255, 255, 255), stroke=9)
    th.text_stroked(d, (56, 345), head[1], gen.font(110), (255, 205, 40), stroke=9)
    x = 60
    f2 = gen.font(54)
    for c in COLORS:
        th.text_stroked(d, (x, 560), c.title(), f2, battle.TEAMS[c][1], stroke=6)
        x += f2.getlength(c.title()) + 28
    badge = f"COLOR LEAGUE #{n}"
    fb = gen.font(48)
    bw = fb.getlength(badge) + 56
    d.rounded_rectangle((52, 60, 52 + bw, 136), radius=38, fill=(255, 205, 40))
    d.text((52 + bw / 2, 98), badge, font=fb, fill=(15, 15, 20), anchor="mm")
    img.filter(ImageFilter.UnsharpMask(radius=2, percent=60)).save(out_path, "JPEG", quality=90)
    for p in os.listdir(workdir):
        if p.startswith("battle_") and p.endswith(".jpg"):
            os.remove(os.path.join(workdir, p))
    return out_path


def posts():
    path = os.path.join(HERE, "data", "posts.csv")
    if not os.path.exists(path):
        return []
    with open(path, newline="") as f:
        return list(csv.DictReader(f))


def posted_within(days):
    cut = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=days)).strftime("%Y-%m-%d %H:%M")
    return any(r.get("pattern") == "league" and r.get("time_utc", "") >= cut for r in posts())


def log_post(url, lg):
    path = os.path.join(HERE, "data", "posts.csv")
    new = not os.path.exists(path)
    with open(path, "a", newline="") as f:
        w = csv.DictWriter(f, fieldnames=pipeline.LOG_FIELDS)
        if new:
            w.writeheader()
        w.writerow({"time_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M"), "youtube_url": url,
                    "hook": f"Color League #{lg['number']}", "hashtags": "no", "pattern": "league",
                    "obstacle": f"{len(lg['matches'])} matches", "palette": "league",
                    "duration_s": round(lg["duration"]), "outcome": f"champion {lg['champion']}",
                    "file": os.path.basename(lg["file"])})


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--live", action="store_true")
    ap.add_argument("--minutes", type=float, default=None, help="shorter league for testing")
    ap.add_argument("--seed", type=int, default=None)
    ap.add_argument("--outdir", default=os.path.join(HERE, "output"))
    ap.add_argument("--once-per-week", action="store_true", help="skip if a league was posted in the last 6 days")
    a = ap.parse_args()
    if a.once_per_week and posted_within(6):
        print("== a league video was already posted this week; nothing to do")
        return
    cfg = pipeline.load_config(os.path.join(HERE, "config.json"))
    live = a.live or os.environ.get("AUTOPOST_LIVE", "").lower() in ("1", "true", "yes")
    n = 1 + sum(1 for r in posts() if r.get("pattern") == "league")
    seed = a.seed if a.seed is not None else random.randint(1, 10 ** 9)
    run_dir = os.path.join(a.outdir, f"league-{dt.datetime.now(dt.timezone.utc):%Y%m%d-%H%M%S}")
    os.makedirs(run_dir, exist_ok=True)
    print(f"== {'LIVE' if live else 'DRY RUN'} | color league {n} | seed {seed}")
    lg = make_league(os.path.join(run_dir, f"league_{n:03d}.mp4"), n, seed,
                     a.minutes * 60 if a.minutes else MAX_TOTAL_S)
    caps = captions(lg, cfg, random.Random(seed))
    with open(os.path.join(run_dir, "league.json"), "w") as f:
        json.dump({"league": lg, "captions": caps}, f, indent=2)
    print(f"== {comp.fmt_ts(lg['duration'])} long, {len(lg['matches'])} matches, champion {lg['champion']}")
    print(caps["title"])
    status = "dry-run"
    thumb = thumbnail(os.path.join(run_dir, "thumbnail.jpg"), n, seed)
    if live:
        from publishers import youtube
        url = youtube.post(lg["file"], caps, cfg.get("youtube", {})).replace("/shorts/", "/watch?v=")
        try:
            youtube.set_thumbnail(url.rsplit("=", 1)[-1], thumb)
            print("  set custom thumbnail")
            import thumbnail as th
            alts = [thumbnail(os.path.join(run_dir, f"thumbnail_{k}.jpg"), n, seed + i, head=h)
                    for i, (k, h) in enumerate((("B", ("5 COLORS", "1 CHAMPION")),
                                                ("C", ("PICK YOUR", "CHAMPION"))), 1)]
            print(f"  thumbnail test set: {th.save_test([thumb] + alts, 'league')}")
        except Exception as e:
            print(f"  note: thumbnail skipped ({str(e)[:160]})")
        status = f"[posted]({url})"
        print(f"  posted to youtube: {url}")
        log_post(url, lg)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as f:
            f.write(f"## Color League #{n} ({'LIVE' if live else 'DRY RUN'})\n\n{caps['title']}\n\n"
                    f"{comp.fmt_ts(lg['duration'])} · {len(lg['matches'])} matches · champion {lg['champion']} · "
                    f"YouTube: {status}\n")


if __name__ == "__main__":
    main()
