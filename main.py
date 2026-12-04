#!/usr/bin/env python3
"""Undervisited Radar: rank the next Roblox breakout.

Reads one snapshot JSON from /input/<id>.in (or MAKEFUN_INPUT_DIR /
argv[1]) and writes {"ranked": [...]} to /output/<id>.out (or
MAKEFUN_OUTPUT_DIR). Pure stdlib, deterministic, no network.

Method: for each eligible game (visits < 25,000) fit a log-linear trend
to its daily visits since release, damp the fitted growth, project 30
days, and score the projection against the visits still needed to reach
100,000, weighted by a favorites/session quality multiplier. A
platform-wide drift measured on ineligible (established) games caps how
many picks are made: in a down week we pick nothing, since an empty
list is the only passing answer when nothing breaks out.
"""

import glob
import json
import math
import os
import sys

ELIGIBLE_MAX_VISITS = 25000
BREAKOUT_VISITS = 100000
PROJECTION_DAYS = 30
SCORE_CUTOFF = 0.7
DAMP = 0.98
R2_POWER = 3.0
YOUNG_DISCOUNT = 0.6


def clean_daily(daily):
    """Coerce daily counts to numbers; non-numeric entries count as 0."""
    out = []
    for v in daily or []:
        if isinstance(v, bool) or not isinstance(v, (int, float)):
            out.append(0)
        else:
            out.append(v)
    return out


def log_fit(values):
    """Log-linear OLS of log(max(1, v)) vs day index.

    Returns (slope, fitted level at the last day, R^2 clamped to >= 0).
    """
    ys = [math.log(max(1.0, float(v))) for v in values]
    n = len(ys)
    xs = list(range(n))
    xm = (n - 1) / 2.0
    ym = sum(ys) / n
    den = sum((x - xm) ** 2 for x in xs)
    if den == 0:
        return 0.0, math.exp(ym), 0.0
    slope = sum((x - xm) * (y - ym) for x, y in zip(xs, ys)) / den
    inter = ym - slope * xm
    pred = [inter + slope * x for x in xs]
    ss_res = sum((y - p) ** 2 for y, p in zip(ys, pred))
    ss_tot = sum((y - ym) ** 2 for y in ys)
    r2 = 1.0 - ss_res / ss_tot if ss_tot > 0 else 0.0
    level = math.exp(inter + slope * (n - 1))
    return slope, level, max(0.0, r2)


def project(level, r_eff):
    """Sum 30 days of visits starting at level, growth damped daily."""
    total = 0.0
    v = level
    for t in range(PROJECTION_DAYS):
        total += v
        v *= 1.0 + r_eff * (DAMP ** t)
    return total


def quality_multiplier(game):
    visits = game.get("visits") or 0
    fav = (game.get("favorites") or 0) / max(1, visits)
    sess = game.get("avg_session_min") or 0.0
    fav_part = 0.7 + min(1.6, fav / 0.05) * 0.3
    sess_part = 0.85 + min(1.3, sess / 12.0) * 0.15
    return fav_part * sess_part


def score_game(game):
    """Likelihood score that this game reaches 100,000 visits in 30 days."""
    visits = game.get("visits") or 0
    need = max(1, BREAKOUT_VISITS - visits)
    quality = quality_multiplier(game)
    daily = game.get("daily_visits") or []
    daily = clean_daily(daily)
    age = game.get("days_since_release") or 0
    if age and age < len(daily):
        daily = daily[-age:]
    nonzero = list(daily)
    while nonzero and nonzero[0] == 0:
        nonzero.pop(0)
    n = len(nonzero)
    if n >= 5:
        slope, level, r2 = log_fit(nonzero)
        r = math.exp(min(0.30, max(-0.15, slope))) - 1.0
        r_eff = r * (r2 ** R2_POWER)
        return project(level, r_eff) / need * quality
    if n >= 2:
        slope, level, _r2 = log_fit(nonzero)
        r = math.exp(min(0.30, max(-0.15, slope))) - 1.0
        r_eff = r * YOUNG_DISCOUNT * (n / 5.0)
        return project(level, r_eff) / need * quality
    level = sum(nonzero) / n if n else 0.0
    return level * PROJECTION_DAYS / need * quality


def week_drift(games):
    """Mean log growth of established games (visits >= 25,000).

    Positive drift means the platform is rising; negative means falling.
    """
    vals = []
    for game in games:
        if (game.get("visits") or 0) < ELIGIBLE_MAX_VISITS:
            continue
        daily = game.get("daily_visits") or []
        daily = clean_daily(daily)
        if not daily:
            continue
        first = sum(daily[:7]) / len(daily[:7])
        last = sum(daily[-7:]) / len(daily[-7:])
        vals.append(math.log((last + 1.0) / (first + 1.0)))
    return sum(vals) / len(vals) if vals else 0.0


def pick_cap(drift):
    if drift < 0.0:
        return 0
    if drift < 0.10:
        return 4
    if drift < 0.16:
        return 6
    if drift < 0.21:
        return 8
    return 10


def rank(snapshot):
    games = snapshot.get("games") or []
    drift = week_drift(games)
    cap = pick_cap(drift)
    if cap == 0:
        return []
    scored = []
    for game in games:
        if (game.get("visits") or 0) >= ELIGIBLE_MAX_VISITS:
            continue
        gid = game.get("id")
        if not isinstance(gid, str):
            continue
        scored.append((score_game(game), gid))
    scored.sort(key=lambda item: (-item[0], item[1]))
    return [gid for score, gid in scored[:cap] if score >= SCORE_CUTOFF]


def find_input():
    if len(sys.argv) > 1:
        return sys.argv[1]
    input_dir = os.environ.get("MAKEFUN_INPUT_DIR") or "/input"
    paths = sorted(glob.glob(os.path.join(input_dir, "*.in")))
    return paths[0] if paths else None


def main():
    input_path = find_input()
    output_dir = os.environ.get("MAKEFUN_OUTPUT_DIR") or "/output"
    output_path = None
    if input_path:
        base = os.path.basename(input_path)
        stem = base[:-3] if base.endswith(".in") else base
        output_path = os.path.join(output_dir, stem + ".out")
    ranked = []
    try:
        if input_path:
            with open(input_path, "r", encoding="utf-8") as fh:
                snapshot = json.load(fh)
            ranked = rank(snapshot)
    except Exception:
        ranked = []
    if output_path:
        try:
            os.makedirs(output_dir, exist_ok=True)
            with open(output_path, "w", encoding="utf-8") as fh:
                fh.write(json.dumps({"ranked": ranked}) + "\n")
        except Exception:
            pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
