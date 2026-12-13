#!/usr/bin/env python3
"""
RELAX VIDEOS: long-form widescreen (1920x1080) "1 hour of oddly satisfying brick breaking" for background watching
(study / sleep / relax). Long videos are the only thing that counts toward YouTube's 4,000 watch hours, and people
leave these playing, so one view can be worth 20-60 minutes.

A video is a chain of calm SCENES (3-5 min each): closed floor (never GAME OVER), a few slow balls, fine bricks,
calm shapes/walls, soft rounded notes over a quiet ambient pad, no end cards or text on screen. Scenes fade into each
other. Every video gets a different set of shapes, palettes and scene lengths (no two alike).

  python3 relax.py --minutes 3 --out sample.mp4          # quick sample for review
  python3 relax.py --minutes 60 --out relax.mp4 --live   # full video, uploaded to YouTube + thumbnail
"""
import argparse
import csv
import datetime as dt
import os
import random
import subprocess
import sys

from PIL import Image, ImageDraw, ImageFilter

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import brick_breaker_gen as gen  # noqa: E402

CALM_PATTERNS = ["solid", "heart", "circle", "diamond", "pyramid", "rings", "checker", "stripes"]
CALM_OBSTACLES = ["none", "none", "none", "pillars", "shelves"]
FADE = 1.5  # seconds of fade at each scene boundary


# A/B variants, one per video (logged as palette relax-<sound>, length in duration_s) - compared in the weekly report
SOUNDS = {"both": "soft notes + ambient pad", "pad": "ambient pad only, no break sounds", "notes": "soft notes only"}
LENGTHS = [60, 60, 180]   # minutes; most sleep listeners want 1 h or 3 h


# CHRISTMAS theme (December, 2026-12-07): red/green/gold bricks, falling snow, soft Jingle Bells (public domain) on a
# bell over the ambient pad. Trees (pyramid) come up most. Christmas-search titles + thumbnail.
XMAS_PATTERNS = ["pyramid", "pyramid", "heart", "circle", "diamond", "rings", "stripes"]


def theme_for(now=None):
    now = now or dt.datetime.now(dt.timezone.utc)
    return "christmas" if now.month == 12 and now.day <= 26 else "plain"


def scene_cfg(rng, seconds, used, sound="both", theme="plain"):
    pool = XMAS_PATTERNS if theme == "christmas" else CALM_PATTERNS
    pats = [p for p in pool if p not in used[-2:]] or pool
    if theme == "christmas" and not used:
        pats = ["pyramid"]  # open on a Christmas tree (it's also the thumbnail frame)
    cfg = gen.default_cfg(size=gen.SIZES["landscape"])
    cfg.update(seed=rng.randint(1, 10 ** 6), pattern=rng.choice(pats), obstacle=rng.choice(CALM_OBSTACLES),
               palette="christmas" if theme == "christmas" else rng.choice(list(gen.PALETTES)), lose=False, outcome="win", hp=1, balls=None, split_every=0,
               target=seconds, max_len=seconds * 1.35, end_card=False, soft_audio=True, cold_open=False,
               max_px_per_sec=rng.uniform(520, 680), max_cell=36, soft_mix=sound)  # unhurried balls; tuner adds balls instead
    return cfg


def fade(src, dst, dur):
    out = max(0.0, dur - FADE)
    r = subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", src,
                        "-vf", f"fade=t=in:st=0:d={FADE},fade=t=out:st={out:.2f}:d={FADE}",
                        "-af", f"afade=t=in:st=0:d={FADE},afade=t=out:st={out:.2f}:d={FADE}",
                        "-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-pix_fmt", "yuv420p", "-r", "30",
                        "-c:a", "aac", "-b:a", "160k", "-ar", "44100", "-ac", "1", dst])
    if r.returncode:
        raise RuntimeError("ffmpeg fade failed")


def make_relax(total_min, out_path, seed=None, verbose=True, scene_range=(180, 300), sound="both", theme="plain"):
    rng = random.Random(seed)
    work = out_path[:-4] + "_scenes"
    os.makedirs(work, exist_ok=True)
    remaining, used, parts, scenes = total_min * 60.0, [], [], []
    while remaining > 45:
        lo, hi = scene_range
        sec = min(remaining, rng.uniform(lo, hi)) if remaining > hi * 1.2 else remaining
        cfg = scene_cfg(rng, round(sec), used, sound, theme)
        raw = os.path.join(work, f"raw_{len(parts):02d}.mp4")
        if verbose:
            print(f"scene {len(parts) + 1}: {cfg['pattern']}/{cfg['obstacle']}/{cfg['palette']} ~{sec / 60:.1f} min")
        meta = gen.make_video(cfg, raw, verbose=verbose)
        faded = os.path.join(work, f"scene_{len(parts):02d}.mp4")
        fade(raw, faded, meta["duration"])
        os.remove(raw)
        parts.append(faded)
        used.append(cfg["pattern"])
        scenes.append(dict(pattern=cfg["pattern"], obstacle=cfg["obstacle"], palette=cfg["palette"],
                           seconds=meta["duration"], bricks=meta["bricks"]))
        remaining -= meta["duration"]
    lst = os.path.join(work, "list.txt")
    with open(lst, "w") as f:
        f.writelines(f"file '{os.path.abspath(p)}'\n" for p in parts)
    r = subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", lst, "-c", "copy",
                        "-movflags", "+faststart", out_path])
    if r.returncode:
        raise RuntimeError("ffmpeg concat failed")
    for p in parts + [lst]:
        os.remove(p)
    os.rmdir(work)
    total = sum(s["seconds"] for s in scenes)
    if verbose:
        print(f"wrote {out_path}: {total / 60:.1f} min, {len(scenes)} scenes")
    return dict(file=out_path, duration=total, scenes=scenes, sound=sound, theme=theme)


# ------------------------------------------------------------------ publishing
# Search-friendly (2026-11-26): lead with what people type - relaxing / brick breaker / satisfying / ASMR / sleep / study.
TITLES = ["{len} Relaxing Brick Breaker 😴 Oddly Satisfying ASMR for Sleep & Study",
          "Oddly Satisfying Brick Breaker for {len} 💤 Relaxing Sounds to Fall Asleep",
          "{len} of Calm Brick Breaking ASMR 🌙 No Talking, Relax & Study",
          "Satisfying Brick Breaker Relaxation {len} 😌 Calm Sounds for Sleep"]
XMAS_TITLES = ["{len} Christmas Brick Breaker 🎄 Relaxing Jingle Bells & Snow, Oddly Satisfying ASMR",
               "Relaxing Christmas Ambience {len} ❄️ Satisfying Brick Breaker with Soft Jingle Bells",
               "{len} of Cozy Christmas Brick Breaking 🎄 Calm Jingle Bells for Sleep & Study",
               "Christmas Background Video {len} 🎄 Oddly Satisfying Bricks, Snow & Soft Bells"]
XMAS_TAGS = ["christmas ambience", "christmas background", "jingle bells", "christmas relaxing", "christmas music",
             "cozy christmas", "snow", "christmas asmr", "holiday background"]
SEO_TAGS = ["relaxing video", "sleep video", "study with me", "brick breaker", "oddly satisfying", "asmr no talking",
            "calm video", "background video", "satisfying video", "relaxing sounds", "sleep sounds", "focus music"]


def seo_intro(label, theme="plain"):
    if theme == "christmas":
        return (f"Relaxing Christmas brick breaker: {label.lower()} of red, green and gold bricks breaking under falling "
                "snow, with soft Jingle Bells and no talking. A cozy Christmas background video for the TV, to sleep, "
                "study, work or relax.")
    return (f"Relaxing brick breaker ASMR: {label.lower()} of oddly satisfying bricks breaking, with soft sounds and no "
            "talking. A calm background video to sleep, study, work, focus or just relax.")


def length_label(sec):
    m = round(sec / 60)
    return "1 Hour" if 55 <= m <= 65 else f"{m // 60} Hours" if m >= 110 and m % 60 < 6 else f"{m} Minutes"


def posted_within(days):
    path = os.path.join(HERE, "data", "posts.csv")
    if not os.path.exists(path):
        return False
    cut = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=days)).strftime("%Y-%m-%d %H:%M")
    with open(path, newline="") as f:
        return any(r.get("pattern") == "relax" and r.get("time_utc", "") >= cut for r in csv.DictReader(f))


def volume_number():
    path = os.path.join(HERE, "data", "posts.csv")
    if not os.path.exists(path):
        return 1
    with open(path, newline="") as f:
        return 1 + sum(1 for r in csv.DictReader(f) if r.get("pattern") == "relax")


def captions(meta, vol, cfg, rng):
    label = length_label(meta["duration"])
    xmas = meta.get("theme") == "christmas"
    title = rng.choice(XMAS_TITLES if xmas else TITLES).format(len=label)
    tags = cfg["youtube"].get("hashtags_by_style", {}).get("relax", ["#relaxing", "#satisfying", "#sleep"])
    if meta.get("theme") == "christmas":
        tags = ["#christmas", "#christmasambience", "#relaxing"]
    chapters, t = [], 0.0
    for i, s in enumerate(meta["scenes"]):
        mm, ss = divmod(int(t), 60)
        hh, mm = divmod(mm, 60)
        stamp = f"{hh}:{mm:02d}:{ss:02d}" if hh else f"{mm}:{ss:02d}"
        shape = {"solid": "wall", "checker": "checkerboard"}.get(s["pattern"], s["pattern"])
        chapters.append(f"{stamp} Scene {i + 1}: {shape}")
        t += s["seconds"]
    sound = {"both": "Soft sounds", "pad": "A quiet ambient hum (no break sounds)",
             "notes": "Soft brick sounds"}[meta.get("sound", "both")]
    if xmas:
        sound = {"both": "Soft Jingle Bells over a quiet ambient pad", "pad": "A quiet ambient hum",
                 "notes": "Soft Jingle Bells"}[meta.get("sound", "both")]
    desc = "\n".join([seo_intro(label, meta.get("theme", "plain")), "", f"Relax Vol. {vol}. {sound}.",
                      "", *chapters, "", "New relaxing videos every week. Subscribe for more 🧱", "", " ".join(tags)])
    return {"title": title[:100], "description": desc, "tags": cfg["youtube"]["tags"] + ["relaxing", "sleep",
                                                                                           "study", "asmr", "calm"] + SEO_TAGS
            + (XMAS_TAGS if xmas else []),
            "playlist": cfg["youtube"].get("playlists", {}).get("relax"),
            "comment": ("Merry Christmas! 🎄 Is this on your TV tonight? Tell us what you're doing while it plays 👇"
                        if xmas else "What are you listening to this for: studying, working or sleeping? 😴")}


def thumbnail(video, out, label, theme="plain", at=None):
    """1280x720: a calm mid-video frame, soft vignette, big '1 HOUR' + 'RELAX · STUDY · SLEEP'."""
    still = out[:-4] + "_frame.jpg"
    at = at or ("2" if theme == "christmas" else "12")  # Christmas: the whole tree, before much has broken
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", at, "-i", video, "-frames:v", "1", still],
                   check=True)
    img = Image.open(still).convert("RGB").resize((1280, 720), Image.LANCZOS)
    os.remove(still)
    shade = Image.new("L", (1280, 720))
    d = ImageDraw.Draw(shade)
    for y in range(720):
        d.line((0, y, 1280, y), fill=int(170 * max(0.0, (y - 300) / 420)))
    img = Image.composite(Image.new("RGB", (1280, 720), (6, 6, 12)), img, shade)
    d = ImageDraw.Draw(img)
    big = label.upper()
    size = 150
    while gen.font(size).getlength(big) > 1180 and size > 60:
        size -= 4
    d.text((640, 545), big, font=gen.font(size), fill=(255, 255, 255), anchor="ms", stroke_width=8,
           stroke_fill=(10, 10, 16))
    sub, col = (("CHRISTMAS · RELAX · SLEEP", (250, 205, 80)) if theme == "christmas"
                else ("RELAX · STUDY · SLEEP", (170, 200, 255)))
    d.text((640, 640), sub, font=gen.font(54), fill=col, anchor="ms",
           stroke_width=5, stroke_fill=(10, 10, 16))
    img.filter(ImageFilter.UnsharpMask(radius=2, percent=50)).save(out, "JPEG", quality=90)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--minutes", type=float, default=0, help="0 = pick from LENGTHS (A/B)")
    ap.add_argument("--sound", default="auto", choices=["auto", *SOUNDS], help="auto = random (A/B)")
    ap.add_argument("--out", default="relax.mp4")
    ap.add_argument("--seed", type=int, default=None)
    ap.add_argument("--live", action="store_true")
    ap.add_argument("--theme", default="auto", choices=["auto", "plain", "christmas"],
                    help="auto = christmas Dec 1-26, else plain")
    ap.add_argument("--scene-sec", default="180,300", help="min,max scene length in seconds")
    ap.add_argument("--once-per-week", action="store_true",
                    help="skip if a relax video was posted in the last 6 days (scheduled runs)")
    a = ap.parse_args()
    live = a.live or os.environ.get("AUTOPOST_LIVE", "").lower() in ("1", "true", "yes")
    import pipeline
    cfg = pipeline.load_config(os.path.join(HERE, "config.json"))
    # 2026-12-13: relax videos got ~0 views -> every other week (config relax_every_days 13)
    every = int(cfg.get("relax_every_days", 6))
    if a.once_per_week and posted_within(days=every):
        print(f"a relax video was posted in the last {every} days; skipping this scheduled one")
        return
    rng = random.Random(a.seed)
    minutes = a.minutes or rng.choice(LENGTHS)
    theme = theme_for() if a.theme == "auto" else a.theme
    sound = a.sound if a.sound != "auto" else rng.choice(["both", "notes"] if theme == "christmas" else list(SOUNDS))
    print(f"relax: {minutes:.0f} min, theme = {theme}, sound = {SOUNDS[sound]}")
    meta = make_relax(minutes, a.out, seed=rng.randint(1, 10 ** 6), sound=sound, theme=theme,
                      scene_range=tuple(float(x) for x in a.scene_sec.split(",")))
    vol = volume_number()
    cap = captions(meta, vol, cfg, rng)
    thumb = thumbnail(a.out, a.out[:-4] + "_thumb.jpg", length_label(meta["duration"]), theme)
    print(f"title: {cap['title']}\n{cap['description']}\nthumbnail: {thumb}")
    lines = [f"## Relax video ({'LIVE' if live else 'DRY RUN'})", f"{cap['title']} ({meta['duration'] / 60:.1f} min, "
             f"{len(meta['scenes'])} scenes)"]
    if live:
        from publishers import youtube
        url = youtube.post(a.out, cap, cfg.get("youtube", {})).replace("/shorts/", "/watch?v=")
        print(f"posted: {url}")
        lines.append(f"Posted: {url}")
        try:
            youtube.set_thumbnail(url.split("v=")[-1], thumb)
            print("thumbnail set")
            import thumbnail as th
            times = ("40", "150") if theme == "christmas" else ("90", "400")  # other scenes / moments
            alts = [thumbnail(a.out, a.out[:-4] + f"_thumb_{k}.jpg", length_label(meta["duration"]), theme, at=t)
                    for k, t in zip("BC", times)]
            print(f"thumbnail test set: {th.save_test([thumb] + alts, 'relax')}")
        except Exception as e:
            print(f"thumbnail skipped: {e}")
        v = dict(file=a.out, pattern="relax", obstacle=f"{len(meta['scenes'])} scenes", palette=f"relax-{'xmas-' if theme == 'christmas' else ''}{sound}",
                 duration=meta["duration"], outcome="", cleared_pct="", bricks=sum(s["bricks"] for s in meta["scenes"]),
                 start_balls="", bonus_every="", peak_balls="")
        pipeline.append_post_log([{"video": v, "captions": {"x": {"hook": f"Relax Vol. {vol}", "hashtags": False}},
                                   "posts": {"youtube": {"url": url}}}], "")
    p = os.environ.get("GITHUB_STEP_SUMMARY")
    if p:
        with open(p, "a") as f:
            f.write("\n".join(lines) + "\n")


if __name__ == "__main__":
    main()
