#!/usr/bin/env python3
"""
On-screen HOOK LINE A/B (2026-12-13): a short line ("PICK A COLOR NOW", "WAIT FOR THE LAST BRICK") in a dark pill,
visible from the very first frame for ~2 s, then fades out. The first 1-2 s decide whether a viewer swipes away;
without it the opening frame is just bricks. Applied after rendering with ffmpeg (video re-encoded, audio copied).
Sits at 19% from the top: below battle/race color names, above the rings, inside the safe margins.

  python3 hookline.py in.mp4 out.mp4 --text "PICK A COLOR NOW"
"""
import argparse
import os
import subprocess
import tempfile

import banner

SHOW, FADE, Y_FRAC = 2.0, 0.35, 0.19

LINES = {
    "normal": ["WAIT FOR THE LAST BRICK", "WATCH THE LAST BRICK", "DON'T BLINK AT THE END", "WILL IT CLEAR THEM ALL?"],
    "battle": ["{a} OR {b}? PICK NOW", "PICK A SIDE NOW", "WHO CLEARS FIRST? PICK NOW"],
    "race": ["PICK A COLOR NOW", "PICK YOUR BALL NOW", "WHICH ONE WINS? PICK NOW"],
    "rings": ["CAN IT ESCAPE?", "WAIT FOR THE LAST RING", "WATCH THE LAST RING"],
    "mega": ["1 BALL... FOR NOW", "WATCH IT MULTIPLY", "IT STARTS WITH 1 BALL"],
    "xmas": ["TURN YOUR SOUND ON", "SOUND ON FOR THIS ONE", "NAME THE SONG"],
}


def line_for(meta, rng):
    mode = meta.get("mode") or "normal"
    if mode == "battle":
        a, b = meta.get("teams") or ("RED", "BLUE")
        return rng.choice(LINES["battle"]).format(a=a, b=b)
    if mode in ("drop", "escape") or meta.get("variant") == "race":
        return rng.choice(LINES["race"])
    return rng.choice(LINES.get(mode, LINES["normal"]))


def add_hook(src, dst, text, show=SHOW, y_frac=Y_FRAC):
    W, H, dur = banner.probe(src)
    with tempfile.TemporaryDirectory() as td:
        png = os.path.join(td, "hook.png")
        bw, bh = banner.banner_png(text, W, png, fill=(18, 18, 26), icon_on=False, scale=1.35, max_w=0.68)
        x, y = (W - bw) // 2, int(H * y_frac)
        filt = (f"[1:v]format=rgba,fade=t=out:st={show - FADE:.2f}:d={FADE}:alpha=1[b];"
                f"[0:v][b]overlay=x={x}:y={y}:enable='lt(t,{show:.2f})':shortest=1[v]")
        r = subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", src, "-loop", "1", "-framerate", "30",
                            "-i", png, "-filter_complex", filt, "-map", "[v]", "-map", "0:a?", "-c:v", "libx264",
                            "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p", "-c:a", "copy", "-shortest",
                            "-movflags", "+faststart", dst])
        if r.returncode:
            raise RuntimeError("ffmpeg hook overlay failed")


def apply_in_place(path, text, **kw):
    tmp = path[:-4] + ".hook.tmp.mp4"
    add_hook(path, tmp, text, **kw)
    os.replace(tmp, path)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("src")
    ap.add_argument("dst")
    ap.add_argument("--text", default="WAIT FOR THE LAST BRICK")
    a = ap.parse_args()
    add_hook(a.src, a.dst, a.text)


if __name__ == "__main__":
    main()
