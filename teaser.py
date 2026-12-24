"""CLIMAX TEASER OPENING (A/B test, 2026-12-24): 58% of Shorts viewers swiped away in the first second (Studio,
last 28 days), so YouTube never pushed any Short past its ~1,000-view test batch. The teaser opens on the most
intense moment instead: ~1.2 s from just BEFORE the finish (last bricks / last ring / photo finish - never the
result itself) with a slight zoom punch and louder sound, then a quick white flash and the video from the start.

  python3 teaser.py in.mp4 out.mp4 CLEAR_TIME
"""
import json
import os
import subprocess
import sys

LEN, GAP, FLASH = 1.2, 0.25, 0.12  # teaser length, stop this long before the finish, white flash length


def probe(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                          "stream=r_frame_rate,width,height:format=duration", "-of", "json", path],
                         capture_output=True, text=True, check=True).stdout
    j = json.loads(out)
    s = j["streams"][0]
    n, d = s["r_frame_rate"].split("/")
    return float(j["format"]["duration"]), float(n) / float(d), s["width"], s["height"]


def add_teaser(src, dst, clear_time):
    dur, fps, W, H = probe(src)
    end = min(clear_time - GAP, dur - 1.0)
    start = end - LEN
    if start < 2.0:
        raise ValueError("video too short for a teaser")
    f = int(round(fps))
    # teaser: zoom from 108% to 100% over its length (punch-in feel), flash to white at the very end
    zoom = f"1.08-0.08*min(1,t/{LEN})"
    fc = (f"[0:v]trim={start:.3f}:{end:.3f},setpts=PTS-STARTPTS,fps={fps},"
          f"scale=w='trunc(iw*({zoom})/2)*2':h='trunc(ih*({zoom})/2)*2':eval=frame,crop={W}:{H},"
          f"fade=t=out:st={LEN - FLASH:.3f}:d={FLASH}:color=white,settb=1/{f},format=yuv420p[tv];"
          f"[0:v]fps={fps},fade=t=in:st=0:d={FLASH}:color=white,settb=1/{f},format=yuv420p[mv];"
          f"[0:a]atrim={start:.3f}:{end:.3f},asetpts=PTS-STARTPTS,volume=1.6,"
          f"afade=t=out:st={LEN - 0.08:.3f}:d=0.08[ta];"
          f"[0:a]asetpts=PTS-STARTPTS[ma];"
          f"[tv][ta][mv][ma]concat=n=2:v=1:a=1[v][a]")
    r = subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", src, "-filter_complex", fc, "-map", "[v]", "-map", "[a]",
                        "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
                        "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", dst], capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError("teaser failed: " + r.stderr[-400:])
    return probe(dst)[0]


def apply_in_place(path, clear_time):
    tmp = path[:-4] + ".teaser.tmp.mp4"
    total = add_teaser(path, tmp, clear_time)
    os.replace(tmp, path)
    return total


if __name__ == "__main__":
    print(f"{add_teaser(sys.argv[1], sys.argv[2], float(sys.argv[3])):.2f}s")
