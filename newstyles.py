"""Four styles added to the Shorts rotation on 2026-12-25 (Trevor liked them from the prototype samples):

  survivor  LAST BALL STANDING  8 colored balls in a round brick arena; out through a hole = eliminated; last one wins
  growball  GROWING BALL        ball grows on every bounce, must squeeze out of the brick ring before it fills it
  hexmaze   SPINNING HEX MAZE   ball with gravity escapes 5 nested spinning brick hexagons
  paintwar  PAINT WAR           4 colors flip each other's bricks; most of the board when the timer ends wins

make(style, cfg, path) probes seeds near cfg["target"] seconds (cheap headless sims), renders, and returns the
metadata dict pipeline.py logs (same keys as rings.make_ring_escape). Raises gen.TooLong if no seed fits, so the
pipeline re-rolls / falls back like it does for the other styles.
"""
import random

import brick_breaker_gen as gen
import growball
import hexmaze
import paintwar
import survivor

STYLES = ("survivor", "growball", "hexmaze", "paintwar")
CARD_S = 3.2          # end card time after the finish (renders hold the card ~3.2 s)


def _base(style, path, seed, frames, **kw):
    m = dict(file=path, mode=style, title=style, seed=seed, pattern=style, obstacle="none", palette=style,
             duration=round(frames / 30, 2), cleared_pct=100, bonus_every=0, balls_lost=0, variant=None, teams=None)
    m.update(kw)
    return m


def make(style, cfg, path, verbose=True):
    seed0 = int(cfg.get("seed") or random.randint(1, 10 ** 6)) % 1_000_000 + 1
    target = float(cfg.get("target") or 18)
    ex = cfg.get("card_extras")
    if style == "paintwar":
        secs = max(13.0, min(19.0, target - CARD_S))
        best = paintwar.choose(seed0, secs, tries=40)
        if not best:
            raise gen.TooLong("paint war: no close finish in 40 seeds")
        r = paintwar.render(best[1], secs, path, ex)
        return _base(style, path, best[1], r["frames"], bricks=r["bricks"], outcome=f"{r['winner'].lower()} wins",
                     winner=r["winner"], teams=[t[0] for t in paintwar.TEAMS], clear_time=secs, margin=r["margin"],
                     start_balls=len(paintwar.TEAMS) * 2, peak_balls=len(paintwar.TEAMS) * 2, pct=r["pct"])
    if style == "survivor":
        lo, hi = max(11.0, target - CARD_S - 5), target - CARD_S + 3
        best = survivor.choose(seed0, lo, hi, tries=50)
        if not best:
            raise gen.TooLong(f"last ball standing: nothing in {lo:.0f}-{hi:.0f}s")
        r = survivor.render(best[1], path, ex)
        n = len(survivor.TEAMS)
        return _base(style, path, best[1], r["frames"], bricks=r["bricks"], outcome=f"{r['winner'].lower()} survives",
                     winner=r["winner"], teams=[t[0] for t in survivor.TEAMS], clear_time=round(r["end"], 1),
                     start_balls=n, peak_balls=n)
    if style == "growball":
        lo, hi = max(9.0, target - CARD_S - 6), target - CARD_S + 2
        best = growball.choose(seed0, None, lo, hi, tries=60)
        if not best:
            raise gen.TooLong(f"growing ball: nothing in {lo:.0f}-{hi:.0f}s")
        r = growball.render(best[1], path, ex)
        return _base(style, path, best[1], r["frames"], bricks=r["bricks"],
                     outcome="escaped" if r["escaped"] else "stuck", clear_time=r["end"], size=r["size"],
                     start_balls=1, peak_balls=1)
    if style == "hexmaze":
        lo, hi = 12.0, max(16.0, target - CARD_S + 4)
        best = hexmaze.choose(seed0, lo, hi, tries=40)
        if not best:
            raise gen.TooLong(f"hex maze: nothing in {lo:.0f}-{hi:.0f}s")
        r = hexmaze.render(best[1], path, ex)
        return _base(style, path, best[1], r["frames"], bricks=r["bricks"], outcome="escaped", clear_time=r["end"],
                     start_balls=1, peak_balls=1, rings=5)
    raise ValueError(style)


if __name__ == "__main__":
    import sys
    st, out = sys.argv[1], sys.argv[2]
    print(make(st, dict(seed=int(sys.argv[3]) if len(sys.argv) > 3 else 1, target=18,
                        card_extras={"subscribe": "SUBSCRIBE FOR MORE"}), out))
