#!/usr/bin/env python3
"""
Autopost pipeline: render new brick-breaker videos and (optionally) post them.

  python3 pipeline.py              # DRY RUN: render videos + captions into output/, post nothing
  python3 pipeline.py --live       # also post to every platform whose keys are set
  python3 pipeline.py --count 3    # override videos_per_run from config.json

Quote-post mode (X only, one video): you pick a post, the pipeline renders a fresh video and quotes it.
  python3 pipeline.py --quote https://x.com/someone/status/123 --text "me trying to finish this week" --ending lose
  --ending win|lose|any   force how the video ends (default: random)
  --word MONDAY           spell a word in bricks instead of a random shape

Posting turns on per platform only when its secrets exist (see README.md):
  YouTube: YT_CLIENT_ID, YT_CLIENT_SECRET, YT_REFRESH_TOKEN
  X:       X_API_KEY, X_API_SECRET, X_ACCESS_TOKEN, X_ACCESS_SECRET
Setting AUTOPOST_LIVE=true has the same effect as --live (used by the scheduled workflow).
"""
import argparse
import datetime as dt
import json
import os
import random
import sys
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import battle  # noqa: E402
import votes  # noqa: E402
import brickdrop  # noqa: E402
import escape  # noqa: E402
import rings  # noqa: E402
import brick_breaker_gen as gen  # noqa: E402
from publishers import facebook, tiktok, youtube, x  # noqa: E402

PUBLISHERS = {"youtube": youtube, "x": x, "tiktok": tiktok, "facebook": facebook}


def load_config(path):
    with open(path) as f:
        return json.load(f)


SHAPE_NAMES = {"solid": "wall", "checker": "checkerboard", "stripes": "stripes", "rings": "rings",
               "heart": "heart", "circle": "circle", "diamond": "diamond", "pyramid": "pyramid"}

# Hooks tease the ending, never spoil it. "win"/"lose" hooks only go on videos that really end that way.
HOOKS = {
    "any": ["Will it clear? Watch to the end", "{count} bricks vs {balls}", "Don't look away", "This one gets intense", "Turn the sound on for this one",
            "{count} bricks. Place your bets."],
    "win": ["Guess which brick goes last 👀", "Guess how long this takes", "How fast can it clear {count} bricks?", "Wait for the last brick", "Don't look away before 100%",
            "Can it clear all {count} bricks?", "Satisfying all the way to the last brick",
            "Watch the {shape} disappear"],
    "lose": ["Will it make it?", "Every miss costs a ball", "Guess the final %", "Don't drop the last ball...",
             "How close can it get?", "Does it clear or run out of balls?"],
    "single": ["Can 1 ball clear the {shape}?", "1 ball vs {count} bricks"],
    "bonus": ["Every {k} bricks = 1 more ball", "It multiplies every {k} bricks...", "Watch it multiply",
              "How many balls does it take?"],
    "vault": ["Can {balls} break into the vault?", "Only one way in...", "One tiny gap. Can it get in?"],
    "maze": ["Can it find a way through the maze?", "{count} bricks hidden in a maze"],
    "funnel": ["Everything has to go through the funnel", "The funnel decides everything"],
    "pillars": ["{count} bricks behind the pillars", "Can it get around the pillars?"],
    "shelves": ["Can it reach the top shelf?", "{count} bricks stacked on shelves"],
    # color battles: invite people to pick a side (comments are what the algorithms reward)
    "battle": ["{a} or {b}? Pick before it starts", "{a} vs {b}. Comment your pick", "Which color clears first?",
               "{a} vs {b}. No switching sides", "Same bricks, same start. Who wins?", "Pick a side: {a} or {b}",
               "{a} vs {b}. This one goes down to the wire"],
    # viewer vote won: {a} = most-picked color in the comments, {b} = its opponent (never spoil who wins)
    "voted": ["You voted {a}. Can it beat {b}?", "{a} got the most votes. Now it has to win",
              "You asked for {a}. Here it is vs {b}", "Your pick: {a}. Their opponent: {b}"],
    # brick escape: 4 balls race to the finish line
    "rings": ["Can it escape all {n} rings? ⭕", "{n} rings. 1 ball. Which one traps it longest?", "Every gap is a way out...",
              "Can it break out? ⭕", "Wait for the last ring 👀", "Guess which ring it gets stuck in 👀",
              "{n} rings. 1 ball. Guess the time ⏱️", "How fast can it break out? ⭕", "Guess how many seconds ⏱️"],
    # ring race (2026-12-13): 4 colored balls in the same rings, whoever breaks the last ring wins
    "rings_race": ["Pick a ball before it starts 🔴🟡🔵🟢", "4 balls. {n} rings. Who gets out first? 🔴🟡🔵🟢",
                   "Which color escapes? Comment before it ends 👇", "{n} rings. 4 balls. Pick yours 🔴🟡🔵🟢",
                   "Only one gets out first... pick a color 🔴🟡🔵🟢"],
    # hard rings: more rings, tiny gaps
    "rings_hard": ["{n} rings. Tiny gaps. Can it escape? ⭕", "The gaps are tiny this time... 👀",
                   "Hardest ring escape yet? {n} rings ⭕", "Can 1 ball get through {n} rings? ⭕"],
    # big-number videos: 1 ball, +1 ball every k bricks, lots of bricks
    "mega": ["1 ball vs {count} bricks 🤯", "It starts with 1 ball... +1 every {k} bricks 🤯",
             "{count} bricks. 1 ball. +1 ball every {k} 🤯", "Watch 1 ball turn into a swarm 🤯",
             "1 ball. {count} bricks. Wait for it... 🤯"],
    # newstyles.py (2026-12-25)
    "survivor": ["8 balls. 1 survives. Pick your color 👇", "Last ball inside wins. Pick one now 🔴🟠🟡🟢🔵🟣",
                 "Which color is the last ball standing? 👀", "Every hole knocks one out... pick a color 👇"],
    "growball": ["It grows every time it bounces 😳", "Can it get out before it gets too big?",
                 "Every bounce makes it bigger... 😬", "Escape before it fills the ring? 👀"],
    "hexmaze": ["Can it escape all 5 spinning hexagons? ⬡", "5 spinning walls. 1 ball. How long?",
                "Every layer spins the other way 😵‍💫", "Find the gap... 5 times ⬡"],
    "paintwar": ["4 colors. 1 board. Who takes over? 🎨", "Pick a color before it starts 🔴🟡🔵🟢",
                 "Every brick they touch turns their color 🎨", "Who owns the most bricks when time runs out? 👀"],
    # ASMR Shorts (asmr.py): sand / glass sound editions
    "asmr_sand": ["The bricks turn to sand 🏜️ Sound on", "Sand bricks. Sound on 🔊", "Every brick crumbles into sand 🏜️",
                  "Watch the sand pile grow 🏜️", "This sound is so satisfying 🔊"],
    "asmr_glass": ["Glass bricks. Sound on 🔊", "Every brick breaks like glass 🔊", "The glass edition 💎 Sound on",
                   "Turn your sound up for this one 💎", "Glass bricks vs {balls} balls 💎"],
    "drop": ["Pick your color 🔴🟡🔵🟢", "Which bin fills first? 🔴🟡🔵🟢", "{balls} balls. 4 colors. Pick one 👇",
             "The bricks keep breaking... pick a color 🔴🟡🔵🟢", "Comment your color before it ends 👇"],
    # Christmas Shorts (December): bricks play Jingle Bells
    "xmas": ["The bricks play a Christmas song 🔔 Turn the sound on", "Turn your sound on for this one 🎄",
             "Name the song before it ends 🔔", "Breaking the {shape}, one note at a time 🎄",
             "{count} bricks, one Christmas song 🔔", "Wait for the last note 🎄", "Sound on 🔔 Can you name it?"],
    "escape": ["Pick your ball 🔴🟡🔵🟢", "Which one escapes first? 🔴🟡🔵🟢", "Pick a color before it starts 🔴🟡🔵🟢",
               "4 balls. 1 exit. Pick yours 🔴🟡🔵🟢", "Who breaks out first? 🔴🟡🔵🟢",
               "Comment your color 🔴🟡🔵🟢 No switching!"],
}


# A/B test (2026-11-23): "guess the time" titles. A commenter noted the video length gives the answer away, but
# corrections are still comments. Compared against the other hooks in the weekly report (yt_tools.py).
TIME_HOOK_WORDS = ("how long", "how fast", "guess the time", "how many seconds")


def is_time_hook(hook):
    return any(w in (hook or "").lower() for w in TIME_HOOK_WORDS)


def season_of(when):
    """Seasons are calendar months; Season 1 = November 2026."""
    return (when.year - 2026) * 12 + when.month - 10


def season_standings(season):
    """Race wins (battles + escapes) per color so far this season, from data/posts.csv."""
    import csv
    path = os.path.join(HERE, "data", "posts.csv")
    wins = {}
    if not os.path.exists(path):
        return wins
    with open(path, newline="") as f:
        for r in csv.DictReader(f):
            out = (r.get("outcome") or "").split()
            try:
                when = dt.datetime.strptime(r["time_utc"], "%Y-%m-%d %H:%M")
            except (KeyError, ValueError):
                continue
            if len(out) == 2 and out[1] in ("wins", "escapes") and season_of(when) == season:
                color = {"GOLD": "YELLOW"}.get(out[0].upper(), out[0].upper())
                wins[color] = wins.get(color, 0) + 1
    return wins


NEW_STYLES = ("survivor", "growball", "hexmaze", "paintwar")  # newstyles.py (2026-12-25)


def style_of(row):
    pal = row.get("palette") or ""
    if row.get("pattern") == "compilation":
        return "episode"
    if row.get("pattern") == "names":
        return "names"
    if row.get("pattern") == "relax":
        return "relax"
    if row.get("pattern") == "league":
        return "league"
    if row.get("pattern") == "pick":
        return "pick"
    if pal == "christmas":
        return "xmas"
    if pal.startswith("rings-"):
        return "rings"
    if pal.startswith("mega-"):
        return "mega"
    if pal.startswith("asmr-"):
        return "asmr"
    if pal.split("-")[0] in NEW_STYLES:
        return pal.split("-")[0]
    if pal.startswith("drop"):
        return "drop"
    return "battle" if "-vs-" in pal else "escape" if pal.startswith("escape") else "normal"


def recent_posts(n=12):
    """Last n live Shorts (oldest first) as dicts with a 'style' key, for the variety rules."""
    import csv
    path = os.path.join(HERE, "data", "posts.csv")
    if not os.path.exists(path):
        return []
    with open(path, newline="") as f:
        rows = [r for r in csv.DictReader(f) if style_of(r) not in ("episode", "relax", "names", "pick", "league")]
    for r in rows:
        r["style"] = style_of(r)
    return rows[-n:]


def forced_style(cfg):
    """One-off request (config force_style {style, since_utc}): that style until one has been posted live after since_utc."""
    import csv
    fs = cfg.get("force_style") or {}
    if not fs.get("style"):
        return None
    path = os.path.join(HERE, "data", "posts.csv")
    if os.path.exists(path):
        with open(path, newline="") as f:
            if any(style_of(r) == fs["style"] and r.get("time_utc", "") >= fs.get("since_utc", "") for r in csv.DictReader(f)):
                return None  # already done
    return fs["style"]


def xmas_on(cfg, now=None):
    """Christmas Shorts in the mix between config xmas.from_utc and until_utc."""
    xm = cfg.get("xmas") or {}
    now = (now or dt.datetime.now(dt.timezone.utc)).strftime("%Y-%m-%d %H:%M")
    return bool(xm.get("share")) and xm.get("from_utc", "") <= now < xm.get("until_utc", "")


XMAS_WORDS = ["JOY", "NOEL", "HO HO/HO", "MERRY/XMAS", "SNOW", "SANTA"]


def vary_xmas(vcfg, rng, recent):
    """Christmas Short: tree (pyramid), ornament shapes or a Christmas word; never the last 2 shapes; always clears."""
    used = [r["pattern"] for r in recent if r["style"] == "xmas"][-2:]
    shapes = [p for p in ("pyramid", "pyramid", "heart", "circle", "diamond", "rings", "text") if p not in used] or ["pyramid"]
    vcfg["pattern"] = rng.choice(shapes)
    vcfg.update(palette="christmas", outcome="win", hp=1)
    if vcfg["pattern"] == "text":
        vcfg.update(text=rng.choice(XMAS_WORDS), obstacle="none", cell=20, balls=None, split_every=0)
    else:
        vcfg["obstacle"] = rng.choice(["none", "none", "pillars", "shelves"])


def pick_style(rng, cfg, recent):
    """Weighted by config shares, but never the same style as the previous post."""
    fs = forced_style(cfg)
    if fs and not (recent and recent[-1]["style"] == fs):  # never back-to-back, even when forced (2026-11-29)
        return fs
    weights = {k: cfg.get(f"{k}_share", 0) for k in ("battle", "escape", "rings", "drop", "mega", "asmr") + NEW_STYLES}
    weights["normal"] = max(0.0, 1 - sum(weights.values()))
    if xmas_on(cfg):
        weights["xmas"] = cfg["xmas"].get("share", 0)
    if recent:
        weights[recent[-1]["style"]] = 0
    total = sum(weights.values()) or 1
    roll, acc = rng.random() * total, 0
    for k, w in weights.items():
        acc += w
        if roll < acc:
            return k
    return "normal"


def vary_rings(vcfg, rng, cfg, recent):
    """Ring variant from config rings_variants (classic/hard/race), never the same variant as the last ring video."""
    last = next((r["palette"] for r in reversed(recent) if r["style"] == "rings"), "")
    last_v = "race" if "-race-" in last else "hard" if "-hard-" in last else "classic" if last else None
    w = {k: v for k, v in (cfg.get("rings_variants") or {"classic": 1}).items() if isinstance(v, (int, float))}
    if last_v in w and len([v for v in w.values() if v]) > 1:
        w[last_v] = 0
    roll, acc = rng.random() * (sum(w.values()) or 1), 0
    for k, v in w.items():
        acc += v
        if roll < acc:
            vcfg["variant"] = k
            return k
    vcfg["variant"] = "classic"
    return "classic"


MEGA_SHAPES = ["solid", "circle", "heart", "diamond", "pyramid"]


def vary_mega(vcfg, rng, recent):
    """Big-number video: finest bricks, 1 ball, +1 ball every few bricks, closed floor (always clears)."""
    used = [r["pattern"] for r in recent if r["style"] == "mega"][-2:]
    vcfg.update(pattern=rng.choice([p for p in MEGA_SHAPES if p not in used] or MEGA_SHAPES),
                obstacle=rng.choice(["none", "none", "pillars"]), balls=1, split_every=rng.choice([3, 4, 5, 6]),
                max_balls=150, cell=20, hp=1, lose=False, outcome="win")


def vary_asmr(vcfg, rng, recent):
    """ASMR Short (asmr.py): sand / glass, never the same variant twice in a row; closed floor, always clears."""
    import asmr
    last = next((r["palette"] for r in reversed(recent) if r["style"] == "asmr"), "")
    opts = [v for v in asmr.VARIANTS if f"asmr-{v}" != last] or list(asmr.VARIANTS)
    v = rng.choice(opts)
    used = [r["pattern"] for r in recent if r["style"] == "asmr"][-2:]
    vcfg.update(pattern=rng.choice([p for p in asmr.SHAPES[v] if p not in used] or asmr.SHAPES[v]),
                palette=rng.choice(asmr.PALETTES[v]), obstacle=rng.choice(["none", "none", "pillars"]),
                lose=False, outcome="win", hp=1, max_cell=24 if v == "glass" else vcfg.get("max_cell"))
    vcfg["asmr_variant"] = v
    return v


def vary_battle(vcfg, rng, recent, voted=None, runner=None):
    """Different color matchup than the last battle, and a shape not used in the last 3 battles.
    voted: the viewers' most-picked color always plays (vs the runner-up if it had votes, else a random color)."""
    battles = [r for r in recent if r["style"] == "battle"]
    last_pair = set(battles[-1]["palette"].upper().split("-VS-")) if battles else set()
    colors = list(battle.TEAMS)
    pairs = [(a, b) for i, a in enumerate(colors) for b in colors[i + 1:] if {a, b} != last_pair]
    rb = ("RED", "BLUE")
    if voted in battle.TEAMS:
        others = [c for c in colors if c != voted and {voted, c} != last_pair] or [c for c in colors if c != voted]
        vcfg["teams"] = (voted, runner if runner in battle.TEAMS and runner != voted else rng.choice(others))
    else:
        vcfg["teams"] = rb if (set(rb) != last_pair and rng.random() < 0.35) else rng.choice(pairs)
    if rng.random() < 0.5:
        vcfg["teams"] = vcfg["teams"][::-1]
    used = {r["pattern"] for r in battles[-3:]}
    vcfg["pattern"] = rng.choice([p for p in battle.PATTERNS if p not in used] or battle.PATTERNS)


def vary_normal(vcfg, rng, recent):
    """Shape not used in the last 3 normal videos; walls different from the last one."""
    normals = [r for r in recent if r["style"] == "normal"]
    used = {r["pattern"] for r in normals[-3:]}
    if vcfg["pattern"] in used:
        vcfg["pattern"] = rng.choice([p for p in gen.PATTERNS if p != "text" and p not in used] or [vcfg["pattern"]])
    if normals and vcfg["obstacle"] == normals[-1]["obstacle"]:
        vcfg["obstacle"] = rng.choice([o for o in gen.OBSTACLES if o != vcfg["obstacle"]])


def format_name(raw):
    """Viewer name -> brick text. Letters/digits/space/'-' only; 2 lines for two words or names over 8 letters."""
    import re
    import unicodedata
    n = unicodedata.normalize("NFKD", raw or "").encode("ascii", "ignore").decode()  # Zoë -> Zoe
    n = re.sub(r"[^A-Za-z0-9 \-]", "", n).strip().upper()[:16]
    if not n:
        return ""
    for sep in (" ", "-"):
        if sep in n:
            a, _, b = n.partition(sep)
            return f"{a}/{b.replace(' ', '').replace('-', '')}"
    if len(n) > 8:
        mid = len(n) // 2
        return f"{n[:mid]}/{n[mid:]}"
    return n


def rng_choice_name(rng, name):
    return rng.choice([f"Breaking {name}'s name brick by brick 🧱 Who's next? Comment yours 👇",
                       f"{name}, this one's for you 🧱 Comment your name for the next one 👇",
                       f"You asked, {name} 🧱 Drop your name below and you might be next 👇"])


def recent_hooks(n):
    """Hooks of the last n live posts (data/posts.csv), so titles don't repeat back to back."""
    import csv
    path = os.path.join(HERE, "data", "posts.csv")
    if n <= 0 or not os.path.exists(path):
        return []
    with open(path, newline="") as f:
        return [r.get("hook", "") for r in csv.DictReader(f)][-n:]


def pick_hook(meta, vcfg, cfg, rng, avoid):
    if meta.get("mode") in NEW_STYLES:
        opts = HOOKS[meta["mode"]]
        return rng.choice([h for h in opts if h not in avoid] or opts)
    if meta.get("mode") == "asmr":
        opts = [h.format(balls=meta.get("start_balls") or 1) for h in HOOKS[f"asmr_{meta.get('variant', 'sand')}"]]
        fresh = [h for h in opts if h not in avoid] or opts
        return rng.choice(fresh)
    if meta.get("mode") == "mega":
        opts = sorted({h.format(count=f"{meta['bricks']:,}", k=meta.get("bonus_every") or 5) for h in HOOKS["mega"]})
        fresh = [h for h in opts if h not in avoid] or opts
        return rng.choice(fresh)
    if meta.get("mode") in ("rings", "drop"):
        key = meta["mode"] if meta.get("variant", "classic") == "classic" else f"rings_{meta['variant']}"
        opts = [h.format(n=meta.get("rings", 7), balls=meta.get("start_balls", 80)) for h in HOOKS[key]]
        fresh = [h for h in opts if h not in avoid] or opts
        return rng.choice(fresh)
    if meta.get("mode") == "xmas":
        shape = "tree" if meta.get("pattern") == "pyramid" else SHAPE_NAMES.get(meta.get("pattern"), "bricks")
        if meta.get("pattern") == "text":
            shape = (vcfg.get("text") or "word").replace("/", " ")
        opts = sorted({h.format(shape=shape, count=f"{meta['bricks']:,}") for h in HOOKS["xmas"]})
        fresh = [h for h in opts if h not in avoid] or opts
        return rng.choice(fresh)
    if meta.get("mode") == "escape":
        fresh = [h for h in HOOKS["escape"] if h not in avoid] or HOOKS["escape"]
        return rng.choice(fresh)
    if meta.get("mode") == "battle" and meta.get("vote"):
        a = meta["vote"].split(":")[0]
        b = next(t for t in meta["teams"] if t != a)
        options = sorted({h.format(a=a.title(), b=b.title()) for h in HOOKS["voted"]})
        fresh = [h for h in options if h not in avoid] or options
        return rng.choice(fresh)
    if meta.get("mode") == "battle":
        a, b = (t.title() for t in meta["teams"])
        options = sorted({h.format(a=a, b=b) for h in HOOKS["battle"]})
        fresh = [h for h in options if h not in avoid] or options
        return rng.choice(fresh)
    outcome = "lose" if meta["outcome"] == "lose" else "win"
    pool = HOOKS["any"] + HOOKS[outcome] * 2
    if meta["start_balls"] == 1:
        pool += HOOKS["single"] * 2
    if meta["bonus_every"]:
        pool += HOOKS["bonus"]
    pool += HOOKS.get(vcfg.get("obstacle"), []) * 2
    shape = vcfg.get("text") if vcfg.get("pattern") == "text" else SHAPE_NAMES.get(vcfg.get("pattern"), "wall")
    b = meta["start_balls"]
    fill = dict(count=f"{meta['bricks']:,}", shape=shape, k=meta["bonus_every"], balls=f"{b} ball{'s' if b != 1 else ''}")
    options = sorted({h.format(**fill) for h in pool})
    fresh = [h for h in options if h not in avoid] or options
    return rng.choice(fresh)


# Share prompts (2026-11-26: zero shares so far; shares are a strong push signal). {a}/{b} = battle teams.
NEW_DESC = {
    "survivor": "Eight balls bounce inside a ring of bricks. Every hit cracks the wall, and a ball that slips out "
                "through a hole is eliminated. The last ball inside wins. Comment your color!",
    "growball": "One ball, one ring of bricks. Every bounce breaks bricks AND makes the ball bigger. It has to "
                "squeeze out through a gap before it's too big to fit.",
    "hexmaze": "Five hexagons of bricks, each spinning the other way. The ball has to find (or break) a way out "
               "of every one.",
    "paintwar": "Four colors start with a quarter of the board each. Balls pass through their own color and flip "
                "every other brick they hit. Most of the board when time runs out wins.",
}

SHARE_LINES = {
    "survivor": ["Send this to a friend and see which color they pick 👀", "Share this with the friend who always picks wrong 😅"],
    "growball": ["Send this to someone who needs to see this escape 😳", "Share this with someone who'd guess it gets stuck 👀"],
    "hexmaze": ["Send this to someone who loves satisfying escapes ⬡", "Share this with a friend and race to guess the time 👀"],
    "paintwar": ["Send this to a friend and see who picks the winner 🎨", "Share this with someone who's Team Blue 🔵"],
    "battle": ["Send this to someone who'd pick {a} 👀", "Tag a friend who's Team {b} 👇", "Send this to your friend and see who they pick 🔴🔵"],
    "escape": ["Send this to the friend who always picks the wrong color 😅", "Share this and see who picks the winner 🔴🟡🔵🟢"],
    "drop": ["Send this to the friend who always picks the wrong color 😅", "Share this and see who picks the winning bin 🔴🟡🔵🟢"],
    "rings": ["Send this to someone who needs to see this escape 👀", "Share this with someone who thinks they'd guess the ring ⭕"],
    "xmas": ["Send this to someone who's already in the Christmas spirit 🎄", "Share this with your favorite elf 🎄🔔"],
    "normal": ["Send this to someone who needs something satisfying today 🧱", "Share this with the friend who loves satisfying videos 👀"],
}


def share_line(meta, rng):
    mode = meta.get("mode") or "normal"
    opts = SHARE_LINES.get(mode, SHARE_LINES["normal"])
    a, b = (t.title() for t in meta.get("teams", ("Red", "Blue"))[:2]) if mode == "battle" else ("", "")
    return rng.choice(opts).format(a=a, b=b)


def build_captions(meta, vcfg, cfg, rng, avoid=()):
    """One hook per video, chosen to fit how it really ends, used for both the YouTube title and the X post."""
    hook = pick_hook(meta, vcfg, cfg, rng, set(avoid))
    # YouTube: no #shorts (Shorts are detected automatically); one style hashtag in the title, 3 in the description.
    style_tags = cfg["youtube"].get("hashtags_by_style", {}).get(meta.get("mode") or "normal",
                                                                   cfg["youtube"]["hashtags"])[:3]
    yt_title = f"{hook} {style_tags[0]}".strip()[:100] if style_tags else hook[:100]
    b = meta["start_balls"]
    setup = f"{meta['bricks']:,} bricks. {b} starting ball{'s' if b != 1 else ''}"
    setup += f", plus 1 more every {meta['bonus_every']} bricks." if meta["bonus_every"] else "."
    if meta.get("mode") == "rings" and meta.get("variant") == "race":
        yt_desc = "\n".join([hook, "", f"Four balls, {meta.get('rings', 11)} spinning rings of bricks. Whoever slips "
                              "through a gap shatters that ring in their color. The ball that breaks the last ring wins.",
                              "Comment your color before the end!", "", " ".join(style_tags)])
    elif meta.get("mode") == "rings":
        yt_desc = "\n".join([hook, "", f"One ball, {meta.get('rings', 7)} spinning rings of bricks. Every time it slips "
                              "through a gap, that ring shatters. Escape them all.", "Which ring was the toughest? Tell us in the comments!",
                              "", " ".join(style_tags)])
    elif meta.get("mode") == "drop":
        yt_desc = "\n".join([hook, "", f"{meta['start_balls']} balls drop through a board of bricks that crack and "
                              "break. Most balls in your color's bin wins.", "Comment your color before the end!",
                              "", " ".join(style_tags)])
    elif meta.get("mode") == "xmas":
        yt_desc = "\n".join([hook, "", f"{meta['bricks']:,} Christmas bricks, and as they break they play "
                              "Jingle Bells, one note at a time. 🔔🎄", "Merry Christmas from No Brick Left Behind!",
                              "", " ".join(style_tags)])
    elif meta.get("mode") == "escape":
        yt_desc = "\n".join([hook, "", "Four balls race up through walls of bricks. Colored bricks only break for the "
                              "ball of the same color. First one across the checkered line escapes.",
                              "Comment your color before the end!", "", " ".join(style_tags)])
    elif meta.get("mode") == "battle":
        a, b = (t.title() for t in meta["teams"])
        setup = (f"{a} vs {b}: same {meta['bricks']:,} bricks, same start, same speed. Only the bounces differ. "
                 f"First side to clear wins.")
        ask = "Comment your pick before the end!"
        if meta.get("vote"):
            vc, n = meta["vote"].split(":")
            ask = (f"{vc.title()} was the most-picked color in the comments ({n} vote{'s' if n != '1' else ''}). "
                   "Comment a color and the top pick plays in the next battle!")
        else:
            ask += " The most-picked color in the comments plays in the next battle."
        yt_desc = "\n".join([hook, "", setup, ask, "", " ".join(style_tags)])
    elif meta.get("mode") == "mega":
        yt_desc = "\n".join([hook, "", setup, "No ball can fall out, so it only multiplies. 🤯", "", " ".join(style_tags)])
    elif meta.get("mode") in NEW_STYLES:
        yt_desc = "\n".join([hook, "", NEW_DESC[meta["mode"]], "", " ".join(style_tags)])
    elif meta.get("mode") == "asmr":
        yt_desc = "\n".join([hook, "", "🔊 Best with headphones. Which sound should the bricks make next?", "",
                             " ".join(style_tags)])
    else:
        yt_desc = "\n".join([hook, "", setup, "Missed balls are gone for good.", "", " ".join(style_tags)])
    # A/B test: only some X posts get hashtags (config x.hashtag_share); logged so views can be compared later.
    use_tags = rng.random() < cfg["x"].get("hashtag_share", 1.0)
    x_text = f"{hook}\n\n{' '.join(cfg['x']['hashtags'])}" if use_tags else hook
    mode = meta.get("mode") or "normal"
    sp = cfg.get("share_prompts", {})
    share = share_line(meta, rng) if sp.get("enabled") else ""
    if share and style_tags:  # just above the hashtags at the end of the description
        tail = "\n\n" + " ".join(style_tags)
        yt_desc = yt_desc[: -len(tail)] + "\n" + share + tail if yt_desc.endswith(tail) else yt_desc + "\n\n" + share
    ep = cfg.get("episode_plug", {})
    if ep.get("enabled"):  # long videos are where the watch hours are (Shorts watch time doesn't count for YPP)
        plug = "🎬 Full 14-minute episodes every Sunday on the channel"
        tail = "\n\n" + " ".join(style_tags) if style_tags else ""
        yt_desc = (yt_desc[: -len(tail)] + "\n" + plug + tail) if tail and yt_desc.endswith(tail) else yt_desc + "\n\n" + plug
    yt = {"title": yt_title, "description": yt_desc, "tags": cfg["youtube"]["tags"],
          "playlist": cfg["youtube"].get("playlists", {}).get(mode)}
    if cfg["youtube"].get("comments"):
        yt["comment"] = channel_comment(meta, rng, cfg.get("name_requests", {}).get("ask_share", 0))
        if share and not meta.get("vote") and rng.random() < sp.get("comment_share", 0):
            yt["comment"] = share  # some videos ask for a share instead of a question
        if ep.get("enabled") and not meta.get("vote") and rng.random() < ep.get("comment_share", 0):
            yt["comment"] = rng.choice(EPISODE_PLUGS)
    tags_tt = " ".join(cfg.get("tiktok", {}).get("hashtags", []))
    return {"youtube": yt, "x": {"text": x_text, "hook": hook, "hashtags": use_tags},
            "tiktok": {"text": "\n".join(t for t in (hook, share, tags_tt) if t)},
            # Facebook Reels on the Page (2026-12-13): hook + share line + the 3 style hashtags
            "facebook": {"text": "\n".join(t for t in (hook, share, " ".join(style_tags)) if t)}}  # inbox drafts can't carry it; shown in captions.txt


EPISODE_PLUGS = ["Want more? There's a full 14-minute episode on the channel every Sunday 🎬",
                 "Liked this? Watch the weekly episode on our channel: 14 minutes of battles, races and escapes 🎬",
                 "Every Sunday we post a full episode with 18+ rounds like this one. It's on the channel 🎬"]


NAME_ASKS = ["Comment your name and we'll break it in bricks next week 👇 (first names only)",
             "Want YOUR name broken in bricks? Comment it 👇 We pick a few every week",
             "Drop your first name 👇 A few get spelled in bricks and smashed next week"]


def channel_comment(meta, rng, ask_share=0.0):
    """The channel's own first comment: a question that invites replies (replies push videos to more viewers).
    On some normal/ring videos it asks for names instead (namereq.py collects them; the text must say 'your name')."""
    if (meta.get("mode") in (None, "normal", "rings") and meta.get("variant") != "race"
            and rng.random() < ask_share):
        return rng.choice(NAME_ASKS)
    if meta.get("mode") == "xmas":
        return rng.choice(["Did you name the song before the end? 🔔", "What Christmas song should the bricks play next? 🎄👇",
                           "Tree, ornament or a word: what should we break next? 🎄"])
    if meta.get("mode") == "rings" and meta.get("variant") == "race":
        return rng.choice(["Which ball did you pick? 🔴🟡🔵🟢", "Did your color get out first? 👇",
                           "Pick your color for the next ring race 🔴🟡🔵🟢"])
    if meta.get("mode") == "survivor":
        return rng.choice(["Which color did you pick? 🔴🟠🟡🟢🔵🟣", "Who did you think would go out first? 👀",
                           "Pick your color for the next one 👇"])
    if meta.get("mode") == "growball":
        return rng.choice(["Did you think it would make it? 😳", "Should it grow even faster next time? 👇",
                           "When did you start getting nervous? 😬"])
    if meta.get("mode") == "hexmaze":
        return rng.choice(["Which layer had you nervous? ⬡", "More layers next time? 👇", "Hexagons or circles next? ⬡⭕"])
    if meta.get("mode") == "paintwar":
        return rng.choice(["Which color did you pick? 🔴🟡🔵🟢", "Did your color take over? 🎨",
                           "Pick a color for the next paint war 👇"])
    if meta.get("mode") == "asmr":
        return rng.choice(["Sand or glass: which sound is better? 🔊", "What sound should the bricks make next? 👇",
                           "Did you watch it with sound on? 🔊"])
    if meta.get("mode") == "mega":
        return rng.choice(["How many balls do you think it ended with? 👀", "Bigger next time? How many bricks? 👇",
                           "When did it start getting crazy for you? 🤯"])
    if meta.get("mode") == "rings":
        return rng.choice(["Which ring did you think would trap it? ⭕", "Which ring had you nervous? ⭕", "More rings next time? 👇"])
    if meta.get("mode") == "drop":
        return rng.choice(["Which color did you pick? 🔴🟡🔵🟢", "Did your bin win? Comment your color 👇",
                           "Close one! Who called it? 👀"])
    if meta.get("mode") == "battle" and meta.get("vote"):
        vc = meta["vote"].split(":")[0].title()
        return rng.choice([f"You picked {vc}, so here it is! Which color should fight next? Comment it 👇",
                           f"{vc} won the vote. Did it win the battle? Vote for the next color 👇"])
    if meta.get("mode") == "battle":
        a, b = (t.title() for t in meta["teams"])
        if rng.random() < 0.5:
            return "Comment a color 🔴🔵🟢🟣🟡 The most-picked one fights in the next battle 👇"
        return rng.choice([f"Which side did you pick, {a} or {b}? Be honest if you switched 👀",
                           f"{a} or {b}: who did you have before it started? Season standings are on the end card 🏆",
                           f"Team {a} or Team {b}? Drop your color for the next battle 👇"])
    if meta.get("mode") == "escape":
        return rng.choice(["Which ball were you rooting for? 🔴🟡🔵🟢",
                           "Did your color escape? Comment it for the next race 👇",
                           "Pick your color for tomorrow's escape: 🔴🟡🔵🟢"])
    if meta["outcome"] == "lose":
        return rng.choice([f"{100 - meta['cleared_pct']}% away. Did you think it would make it? 😬",
                           "So close! What % did you guess before the end?",
                           "Should it get a rematch? 👇"])
    return rng.choice(["Where did you think the last brick would be? 👀",
                       "Most satisfying moment? Comment the timestamp 👇",
                       "Which shape should we try next? 👇"])


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", default=os.path.join(HERE, "config.json"))
    ap.add_argument("--count", type=int, default=None)
    ap.add_argument("--live", action="store_true")
    ap.add_argument("--outdir", default=os.path.join(HERE, "output"))
    ap.add_argument("--seed", type=int, default=None, help="reproduce a run")
    ap.add_argument("--quote", default="", help="X post link (or id) to quote; posts to X only, 1 video")
    ap.add_argument("--text", default="", help="your own caption (default: a random hook)")
    ap.add_argument("--ending", default="any", choices=["any", "win", "lose"], help="force the ending")
    ap.add_argument("--word", default="", help="spell this word in bricks")
    ap.add_argument("--names", default="", help="comma list of viewer names: one video each, spelled in bricks; "
                                                "goes to TikTok drafts only unless --platforms says otherwise")
    ap.add_argument("--style", default="auto", choices=["auto", "normal", "battle", "escape", "rings", "drop", "xmas", "mega", "asmr", *NEW_STYLES],
                    help="battle = split-screen color race, escape = 4-ball race to the finish; auto mixes them "
                         "using config battle_share / escape_share")
    ap.add_argument("--platforms", default="all", help="comma list to post to, e.g. youtube or x,youtube (default all)")
    a = ap.parse_args()
    a.quote, a.text, a.word = a.quote.strip(), a.text.strip(), a.word.strip().upper()
    word_palette = None
    if "@" in a.word:  # "NVDA@lime" = spell NVDA in the lime palette (the workflow has no spare input for colors)
        a.word, _, pal = a.word.partition("@")
        a.word, word_palette = a.word.strip(), pal.strip().lower()
        if word_palette not in gen.PALETTES:
            sys.exit(f"unknown palette '{word_palette}'; pick one of {', '.join(gen.PALETTES)}")
    if a.quote:
        x.tweet_id(a.quote)  # fail fast on a bad link, before spending time rendering

    cfg = load_config(a.config)
    ov = cfg.get("length_override") or {}
    now_s = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M")
    if ov and ov.get("from_utc", "") <= now_s < ov.get("until_utc", ""):  # one-off length test (e.g. a 15-25 s night)
        cfg["min_len_sec"], cfg["max_len_sec"] = ov["min_len_sec"], ov["max_len_sec"]
        print(f"== length override: {ov['min_len_sec']}-{ov['max_len_sec']} s ({ov.get('note', '')})")
    live = a.live or os.environ.get("AUTOPOST_LIVE", "").lower() in ("1", "true", "yes")
    raw_names = [n.strip() for n in a.names.split(",") if format_name(n)]
    names = [format_name(n) for n in raw_names]
    count = 1 if a.quote else len(names) if names else (a.count or cfg["videos_per_run"])
    publishers = {"x": x} if a.quote else dict(PUBLISHERS)
    pause = cfg.get("youtube_shorts_pause_until_utc", "")
    if pause and dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M") < pause and "youtube" in publishers:
        publishers.pop("youtube")  # cool-off after the channel's Shorts stopped being served (2026-11-29)
        print(f"== YouTube Shorts paused until {pause} UTC (config youtube_shorts_pause_until_utc); X/TikTok still post")
    if names and a.platforms.strip() in ("", "all"):
        a.platforms = "tiktok"  # name requests are replies on TikTok; don't flood YouTube/X with them by default
    if a.platforms.strip() not in ("", "all"):
        want = {p.strip().lower() for p in a.platforms.split(",")}
        publishers = {k: v for k, v in publishers.items() if k in want}
    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%d-%H%M%S")
    run_dir = os.path.join(a.outdir, stamp)
    os.makedirs(run_dir, exist_ok=True)
    master = random.Random(a.seed)

    ready = {name: p.configured() for name, p in publishers.items()}
    mode = "LIVE" if live else "DRY RUN"
    print(f"== {mode} | {count} video(s) | platforms with keys: "
          f"{', '.join(k for k, v in ready.items() if v) or 'none'}")
    if a.quote:
        print(f"== quote mode: will quote {a.quote}")
        if live and not ready["x"]:
            sys.exit("quote mode needs the X keys (X_API_KEY, X_API_SECRET, X_ACCESS_TOKEN, X_ACCESS_SECRET)")

    results = []
    avoid = recent_hooks(cfg.get("recent_hooks_to_avoid", 10))
    recent = recent_posts()
    season = season_of(dt.datetime.now(dt.timezone.utc))
    standings = season_standings(season)
    sub_race = cfg.get("subscribe_text_race", "")
    sub_normal = cfg.get("subscribe_text", "")
    vote_counts = None  # read lazily, only when a battle comes up
    for i in range(count):
        vote = None
        st = cfg.get("short_test") or {}
        lo, hi, meta_len = cfg["min_len_sec"], cfg["max_len_sec"], "std"
        if st.get("share") and not (names or a.word or a.quote) and master.random() < st["share"]:
            # A/B (2026-12-13): shorter Shorts held 78-92% watched vs ~46-65% for 30 s+
            lo, hi, meta_len = st.get("min_len_sec", 15), st.get("max_len_sec", 22), "short"
        # The length tuner occasionally can't hit the target for a design (e.g. huge bricks + 1 ball) and
        # overshoots; re-roll a fresh design rather than post a 2-minute video.
        too_long = hi * 1.3
        for attempt in range(8):
            vcfg = gen.random_cfg(master, gen.default_cfg(max_cell=cfg.get("max_brick_px")), lo, hi,
                                  cfg["game_over_share"])
            if a.ending != "any":
                vcfg["lose"], vcfg["outcome"] = True, a.ending
            word = names[i] if names else a.word
            if word:
                # no walls (they cut letters) and small bricks (bigger ones make letters unreadable); names always
                # end CLEARED - the satisfying part is watching the whole name get broken
                vcfg.update(pattern="text", text=word, obstacle="none", cell=20, balls=None, split_every=0)
                if word_palette and not names:
                    vcfg["palette"] = word_palette
                if names:
                    vcfg.update(lose=True, outcome="win", cold_open=False)  # show the whole name before breaking it
            last = attempt == 7
            vcfg["reject_over"] = None if last else too_long  # checked before rendering; last try renders anyway
            if attempt == 0:
                style = a.style
                if style == "auto":
                    style = "normal" if (a.word or names) else pick_style(master, cfg, recent)
            if style not in ("normal", "xmas", "mega", "asmr"):
                vcfg = dict(seed=vcfg["seed"], target=vcfg["target"], reject_over=vcfg["reject_over"])
                vcfg["card_extras"] = {"season": season, "standings": dict(standings), "subscribe": sub_race}
                if style in NEW_STYLES:  # only Paint War colors count in the season standings
                    if style != "paintwar":
                        sub = sub_race if style == "survivor" else sub_normal
                        vcfg["card_extras"] = {"subscribe": sub} if sub else None
                if style == "rings":  # classic/hard: single ball -> just the subscribe line; race counts in standings
                    if vary_rings(vcfg, master, cfg, recent) != "race":
                        vcfg["card_extras"] = {"subscribe": sub_normal} if sub_normal else None
                if style == "battle":
                    vcfg_vote = cfg.get("vote", {})
                    if vote_counts is None and vcfg_vote.get("enabled") and not a.quote:
                        try:
                            vote_counts = votes.tally(vcfg_vote.get("max_days", 10))
                            print(f"  viewer color votes: {vote_counts or 'none yet'}")
                        except Exception as e:  # never block a post over the vote
                            print(f"  votes skipped: {str(e)[:160]}")
                            vote_counts = {}
                    voted, runner = votes.pick(vote_counts or {}, master, vcfg_vote.get("min_votes", 1))
                    vote = f"{voted}:{vote_counts[voted]}" if voted else None
                    vary_battle(vcfg, master, recent, voted, runner)
            else:
                if style == "mega":
                    vary_mega(vcfg, master, recent)
                    vcfg["card_extras"] = {"subscribe": sub_normal} if sub_normal else None
                elif style == "asmr":
                    vary_asmr(vcfg, master, recent)
                    vcfg["card_extras"] = {"subscribe": sub_normal} if sub_normal else None
                elif style == "xmas":
                    vary_xmas(vcfg, master, recent)
                    xm = cfg.get("xmas") or {}
                    if xm.get("max_len_sec"):  # 2026-12-13: long Christmas Shorts lost viewers; keep them short
                        vcfg["target"] = min(vcfg["target"], round(master.uniform(xm.get("min_len_sec", 15),
                                                                               xm["max_len_sec"])))
                    vcfg["card_extras"] = {"subscribe": "MERRY CHRISTMAS! SUBSCRIBE FOR MORE"}
                elif not (a.word or names):
                    vary_normal(vcfg, master, recent)
                    vcfg["card_extras"] = {"subscribe": sub_normal} if sub_normal else None
                else:
                    vcfg["card_extras"] = {"subscribe": sub_normal} if sub_normal else None
            name = (f"{i + 1:02d}_{style}_{vcfg['seed']}.mp4" if style != "normal"
                    else f"{i + 1:02d}_{vcfg['pattern']}_{vcfg['obstacle']}_{vcfg['seed']}.mp4")
            path = os.path.join(run_dir, name)
            print(f"[{i + 1}/{count}] rendering {name}")
            try:
                meta = (battle.make_battle(vcfg, path) if style == "battle" else
                        escape.make_escape(vcfg, path) if style == "escape" else
                        rings.make_ring_escape(vcfg, path) if style == "rings" else
                        brickdrop.make_brick_drop(vcfg, path) if style == "drop" else
                        __import__("asmr").make_asmr(vcfg, path, vcfg["asmr_variant"]) if style == "asmr" else
                        __import__("newstyles").make(style, vcfg, path) if style in NEW_STYLES else
                        gen.make_video(vcfg, path))
            except gen.TooLong as e:
                print(f"  skipped before rendering: {e}; re-rolling")
                if attempt >= 4 and style not in ("normal",) and not (a.word or names):
                    style = "normal"  # this style can't fit right now; fall back so the slot still gets a post
                    print("  falling back to a normal video")
                continue
            if style == "xmas" and meta.get("palette") == "christmas":
                meta["mode"] = "xmas"
            if style == "mega":
                meta["mode"], meta["palette"] = "mega", f"mega-{meta.get('palette', '')}"
            if meta["duration"] <= too_long or last:
                break
            print(f"  {meta['duration']:.0f}s is too long (> {too_long:.0f}s); re-rolling")
            os.remove(path)
        tz = cfg.get("teaser", {})
        meta["teaser"] = ""
        if tz.get("enabled") and not (names or a.word or a.quote) and meta.get("clear_time"):
            # A/B (2026-12-24): 58% swiped away in the first second -> open on ~1.2 s of the climax (just before
            # the finish, never the result), white flash, then the video from the start
            meta["teaser"] = "no"
            if master.random() < tz.get("share", 0.5):
                import teaser
                try:
                    meta["duration"] = round(teaser.apply_in_place(path, meta["clear_time"]), 2)
                    meta["teaser"] = "yes"
                    print("  climax teaser opening added")
                except Exception as e:  # never lose the post over it
                    print(f"  teaser skipped: {e}")
        if vote and meta.get("mode") == "battle":
            meta["vote"] = vote
            vote_counts = {}  # one voted battle per tally
            import banner
            vc = vote.split(":")[0]
            try:  # show it's their pick right away: "YOU VOTED PURPLE" for the first 3 s
                banner.apply_in_place(path, "", at=0.3, show=3.0, fill=(18, 18, 24), icon_on=False,
                                      parts=[("YOU VOTED ", (255, 255, 255)), (vc, battle.TEAMS[vc][1])])
                print(f"  vote banner: YOU VOTED {vc}")
            except Exception as e:
                print(f"  vote banner skipped: {e}")
        hl = cfg.get("hook_line", {})
        meta["hook_line"] = ""
        if hl.get("enabled") and not (names or a.word or a.quote or vote):
            # A/B (2026-12-13): short line on screen for the first 2 s vs nothing (voted battles already open
            # with "YOU VOTED <COLOR>", so they stay out of the test)
            meta["hook_line"] = "no"
            if master.random() < hl.get("share", 0.5):
                import hookline
                txt = hookline.line_for(meta, master)
                try:
                    hookline.apply_in_place(path, txt)
                    meta["hook_line"] = "yes"
                    meta["hook_text"] = txt
                    print(f"  hook line: {txt}")
                except Exception as e:
                    print(f"  hook line skipped: {e}")
        mb = cfg.get("mid_banner", {})
        if mb.get("enabled") and not names:
            # mid-video SUBSCRIBE pill: most viewers swipe away before the end card, so ask ~40% in as well
            import banner
            race = (meta.get("mode") or "normal") in ("battle", "escape", "drop", "survivor", "paintwar") or meta.get("variant") == "race"
            try:
                at = banner.apply_in_place(path, mb["race"] if race else mb["normal"])
                meta["banner_at"] = round(at, 1) if at is not None else None
                print(f"  subscribe banner at {at:.1f}s" if at is not None else "  (too short for a banner)")
            except Exception as e:  # never lose the post over the banner
                print(f"  banner skipped: {e}")
        meta["len_test"] = meta_len
        le = cfg.get("loop_ending", {})
        meta["loop"] = "no"
        if le.get("enabled") and not names and random.random() < le.get("share", 0.5):
            # A/B test: fade the end card back into the opening frame so the replay looks seamless
            import loopend
            try:
                meta["duration"] = round(loopend.apply_in_place(path), 2)
                meta["loop"] = "yes"
                print("  loop ending added")
            except Exception as e:  # never lose the post over it
                print(f"  loop ending skipped: {e}")
        if meta.get("winner"):
            standings[meta["winner"]] = standings.get(meta["winner"], 0) + 1
        recent.append({"style": meta.get("mode") or "normal", "pattern": meta["pattern"],
                       "obstacle": meta["obstacle"], "palette": meta["palette"]})
        caps = build_captions(meta, vcfg, cfg, master, avoid)
        avoid.append(caps["x"]["hook"])
        if names:
            import unicodedata
            shown = unicodedata.normalize("NFKC", raw_names[i]).strip().title()
            line = rng_choice_name(master, shown)
            caps["x"]["hook"], caps["x"]["hashtags"], caps["x"]["text"] = line, False, line
            caps["tiktok"]["text"] = f"{line} #satisfying #brickbreaker #yourname"
            caps["youtube"]["title"] = f"{line} #brickbreaker"[:100]
        if a.text:
            caps["x"]["hook"], caps["x"]["hashtags"] = a.text, False
            caps["x"]["text"] = a.text  # your words only; no hashtags (they look spammy on a reply-style quote)
        if a.quote:
            caps["x"]["quote"] = a.quote
            if not a.text:
                caps["x"]["text"], caps["x"]["hashtags"] = caps["x"]["hook"], False
        entry = {"video": meta, "captions": caps, "posts": {}}

        for pname, pub in publishers.items():
            if not ready[pname]:
                entry["posts"][pname] = {"status": "skipped", "reason": "no keys yet"}
            elif not live:
                entry["posts"][pname] = {"status": "dry-run"}
            else:
                try:
                    url = pub.post(path, caps[pname], cfg.get(pname, {}))
                    entry["posts"][pname] = {"status": "posted", "url": url}
                    print(f"  posted to {pname}: {url}")
                except Exception as e:  # keep going so one platform can't block the other
                    traceback.print_exc()
                    entry["posts"][pname] = {"status": "error", "error": str(e)}
        with open(path[:-4] + ".json", "w") as f:
            json.dump(entry, f, indent=2)
        results.append(entry)

    write_captions(run_dir, results)
    if live:
        append_post_log(results, a.quote)
    with open(os.path.join(run_dir, "run_log.json"), "w") as f:
        json.dump({"mode": mode, "time_utc": stamp, "results": results}, f, indent=2)
    write_summary(mode, results)
    if any(p.get("status") == "error" for r in results for p in r["posts"].values()):
        sys.exit(1)


LOG_FIELDS = ["time_utc", "x_url", "youtube_url", "quote_of", "hook", "hashtags", "pattern", "obstacle", "palette",
              "duration_s", "outcome", "cleared_pct", "bricks", "start_balls", "bonus_every", "peak_balls", "file",
              "vote", "loop", "len_test", "hook_line", "facebook_url", "teaser"]


def append_post_log(results, quote):
    """Permanent record of every live post (data/posts.csv, committed by the workflow) for the view-count review."""
    import csv
    path = os.path.join(HERE, "data", "posts.csv")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    new = not os.path.exists(path)
    if not new:  # older file without the newest columns: rewrite the header once (old rows get blanks)
        with open(path, newline="") as f:
            rd = csv.DictReader(f)
            old_rows, old_fields = list(rd), rd.fieldnames or []
        if old_fields != LOG_FIELDS:
            with open(path, "w", newline="") as f:
                w = csv.DictWriter(f, fieldnames=LOG_FIELDS, extrasaction="ignore")
                w.writeheader()
                w.writerows(old_rows)
    with open(path, "a", newline="") as f:
        w = csv.DictWriter(f, fieldnames=LOG_FIELDS)
        if new:
            w.writeheader()
        for r in results:
            v, c, p = r["video"], r["captions"]["x"], r["posts"]
            urls = {k: p.get(k, {}).get("url", "") for k in ("x", "youtube")}
            fb_url = p.get("facebook", {}).get("url", "")
            if not any(urls.values()):
                continue
            w.writerow({"time_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M"),
                        "x_url": urls["x"], "youtube_url": urls["youtube"], "quote_of": quote or "",
                        "hook": c.get("hook", ""), "hashtags": "yes" if c.get("hashtags") else "no",
                        "pattern": v["pattern"], "obstacle": v["obstacle"], "palette": v["palette"],
                        "duration_s": round(v["duration"]), "outcome": v["outcome"], "cleared_pct": v["cleared_pct"],
                        "bricks": v["bricks"], "start_balls": v["start_balls"], "bonus_every": v["bonus_every"],
                        "peak_balls": v["peak_balls"], "file": os.path.basename(v["file"]),
                        "vote": v.get("vote", ""), "loop": v.get("loop", ""), "len_test": v.get("len_test", ""),
                        "hook_line": v.get("hook_text", "") if v.get("hook_line") == "yes" else v.get("hook_line", ""),
                        "facebook_url": fb_url, "teaser": v.get("teaser", "")})


def ending_text(v):
    if v.get("mode") in ("survivor", "paintwar"):
        return v["outcome"]
    if v.get("mode") in ("growball", "hexmaze"):
        return f"{v['outcome']} at {v['clear_time']}s"
    if v.get("mode") == "rings":
        return f"escaped in {v['clear_time']}s"
    if v.get("mode") == "drop":
        return f"{v['outcome']} by {v['margin']} ball{'s' if v['margin'] != 1 else ''}"
    if v.get("mode") in ("battle", "escape"):
        return f"{v['outcome']} by {v['margin_s']}s"
    return "cleared" if v["outcome"] == "win" else f"game over at {v['cleared_pct']}%"


def write_captions(run_dir, results):
    """One file with every video's captions, for copy-pasting when posting by hand."""
    out = []
    for r in results:
        v, c = r["video"], r["captions"]
        ending = ending_text(v).upper()
        out += [f"=== {os.path.basename(v['file'])}  ({v['duration']:.0f}s, {ending})",
                "X caption:", c["x"]["text"], "",
                "YouTube title:", c["youtube"]["title"], "",
                "TikTok caption (paste when you post the draft):", c.get("tiktok", {}).get("text", ""), "", ""]
    with open(os.path.join(run_dir, "captions.txt"), "w") as f:
        f.write("\n".join(out))


def write_summary(mode, results):
    lines = [f"## Brick breaker autopost ({mode})", "",
             "| Video | Length | Ending | YouTube | X | TikTok | Facebook |", "|---|---|---|---|---|---|---|"]
    for r in results:
        v, p = r["video"], r["posts"]

        def cell(k):
            s = p.get(k, {"status": "n/a"})
            if s["status"] == "posted":
                return "inbox draft" if str(s["url"]).startswith("tiktok-inbox") else f"[posted]({s['url']})"
            return s["status"]

        ending = ending_text(v)
        lines.append(f"| {os.path.basename(v['file'])} | {v['duration']:.0f}s | {ending} | {cell('youtube')} | {cell('x')} | {cell('tiktok')} | {cell('facebook')} |")
    text = "\n".join(lines)
    print(text)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as f:
            f.write(text + "\n")


if __name__ == "__main__":
    main()
