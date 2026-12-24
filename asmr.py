"""ASMR Shorts (2026-12-24, style `asmr`): the normal brick breaker with a different sound + look.
  sand  - broken bricks crumble into grains that pile up on the floor; soft trickle sound
  glass - see-through glassy bricks; every break is a glass clink
Built from prototypes/sand.py + prototypes/musical_glass.py. Always a closed floor (always CLEARED).

  python3 asmr.py sand|glass out.mp4 [seed]
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "prototypes"))

import brick_breaker_gen as gen  # noqa: E402

VARIANTS = ("sand", "glass")
SHAPES = {"sand": ["rings", "circle", "pyramid", "diamond", "heart", "stripes"],
          "glass": ["heart", "diamond", "circle", "solid", "rings"]}
PALETTES = {"sand": ["sunset", "gold", "red", "rainbow", "grape"], "glass": ["ocean"]}  # glass colors its own bricks


def _parts(variant):
    if variant == "glass":
        import musical_glass as m
        return m.GlassRenderer, m.glass_audio
    src = open(os.path.join(HERE, "prototypes", "sand.py")).read().split("gen.Renderer = SandRenderer")[0]
    ns = {"__name__": "asmr_sand"}
    exec(compile(src, "prototypes/sand.py", "exec"), ns)  # only the class + audio, not the demo at the bottom
    return ns["SandRenderer"], ns["sand_audio"]


def make_asmr(cfg, out_path, variant="sand"):
    renderer, audio = _parts(variant)
    old_r, old_a = gen.Renderer, gen.build_audio
    gen.Renderer = renderer
    gen.build_audio = lambda *a, **k: audio(*a)
    try:
        meta = gen.make_video(cfg, out_path)
    finally:
        gen.Renderer, gen.build_audio = old_r, old_a
    meta.update(mode="asmr", variant=variant, palette=f"asmr-{variant}")
    return meta


if __name__ == "__main__":
    v, out = sys.argv[1], sys.argv[2]
    seed = int(sys.argv[3]) if len(sys.argv) > 3 else 1
    cfg = gen.default_cfg(pattern=SHAPES[v][0], obstacle="none", palette=PALETTES[v][0], lose=False, target=18,
                          max_cell=24 if v == "glass" else 30, seed=seed, outdir=os.path.dirname(out) or ".", title="ASMR")
    print(make_asmr(cfg, out, v))
