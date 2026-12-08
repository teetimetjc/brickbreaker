"""LOOP ENDING (A/B test, 2026-12-08): the last ~0.5 s of a Short cross-fades from the end card back to the
video's opening frame, so when YouTube/TikTok replays it the restart looks seamless (replays count as views).
Half of Shorts get it (config loop_ending.share); logged in posts.csv column loop=yes/no for the weekly report.

  python3 loopend.py in.mp4 out.mp4
"""
import json
import os
import subprocess
import sys

FADE, TAIL = 0.5, 0.6  # cross-fade length, length of the held opening frame


def probe(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                          "stream=r_frame_rate:format=duration", "-of", "json", path],
                         capture_output=True, text=True, check=True).stdout
    j = json.loads(out)
    n, d = j["streams"][0]["r_frame_rate"].split("/")
    return float(j["format"]["duration"]), float(n) / float(d)


def add_loop(src, dst):
    dur, fps = probe(src)
    off = dur - (FADE - 0.1)  # keep almost all of the end card, then fade into frame 1
    total = off + TAIL
    frames = int(round(TAIL * fps))
    fc = (f"[1:v]trim=end_frame=1,loop=loop={frames}:size=1:start=0,setpts=N/{fps}/TB,fps={fps},settb=1/{int(round(fps))},format=yuv420p[f];"
          f"[0:v]fps={fps},settb=1/{int(round(fps))},format=yuv420p[m];[m][f]xfade=transition=fade:duration={FADE}:offset={off:.3f}[v];"
          f"[0:a]afade=t=out:st={max(0, dur - FADE):.3f}:d={FADE},apad,atrim=0:{total:.3f}[a]")
    r = subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", src, "-i", src, "-filter_complex", fc,
                        "-map", "[v]", "-map", "[a]", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
                        "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", dst],
                       capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError("loop ending failed: " + r.stderr[-400:])
    return total


def apply_in_place(path):
    tmp = path[:-4] + ".loop.tmp.mp4"
    total = add_loop(path, tmp)
    os.replace(tmp, path)
    return total


if __name__ == "__main__":
    print(f"{add_loop(sys.argv[1], sys.argv[2]):.2f}s")
