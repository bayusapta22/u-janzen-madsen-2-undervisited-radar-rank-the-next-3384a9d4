#!/usr/bin/env python3
"""Breakout Radar: rank the Roblox games most likely to pass 100,000 visits.

Reads one snapshot ({"snapshot_date": ..., "games": [...]}) and writes
{"ranked": [game ids]} with at most 10 eligible games (visits < 25,000),
likeliest first.

Method (calibrated on the kit's 12 practice snapshots + example, 13/13 pass
at bar 0.4, the 3 no-breakout weeks answered with an empty list):

- Each game's daily visits are winsorized at 3x their median so one viral
  day cannot fake a trend, then a log-linear slope over the winsorized
  non-zero days estimates its daily growth rate. The slope is capped by
  how many non-zero days exist: a 2-day history says almost nothing about
  a growth rate, so its cap is tiny, while a full 14-day history may use
  the full cap. (This was the single biggest fix: uncapped 2-point slopes
  exploded the projection and crowded out the real growers.)
- The level is the mean of the last 3 winsorized days. The next 30 days
  are projected day by day at that growth rate, with the rate decaying
  7% a day (growth never holds at full tilt for a month), then multiplied
  by a staying-power factor from favorites share and session length.
  Score = (visits + projected 30-day visits) / 100,000.
- How many to pick adapts to the week: count the games clearing a high
  bar (0.7) and emit that many plus one, at most 10, each at least 0.35.
  In a quiet week that is 3-4 picks; in a viral week the full 10. Extra
  picks past the true breakouts only dilute the score, so fewer, surer
  picks win in quiet weeks.
- No-breakout guard: when the platform's own drift (all games' daily
  visits, last 7 days vs first 7) is under 1.075 and the best and
  second-best projected scores are both weak (< 1.1 and < 0.9), the week
  looks like one where nothing breaks out, so the answer is empty. An
  empty list scores 1 on such a week and any pick scores 0.

I/O: the grader mounts /input/<id>.in and reads /output/<id>.out, so this
program reads every *.in file in /input (or the paths given as argv) and
writes the matching *.out file in /output. With no /input directory it
reads one snapshot from stdin and writes the answer to stdout. It never
crashes on odd input: any failure degrades to an empty ranked list.

Standard library only, deterministic (no randomness), fast (a few hundred
games of trivial arithmetic, far inside the 2 s cap).
"""

import json
import math
import os
import sys

ELIGIBLE_VISITS = 25000
BREAKOUT_VISITS = 100000
FORECAST_DAYS = 30
MAX_PICKS = 10
GROWTH_DECAY = 0.93
HIGH_BAR = 0.7
LOW_BAR = 0.35
GATE_BEST = 1.1
GATE_SECOND = 0.9
GATE_DRIFT = 1.075

# Daily-growth cap by number of non-zero days in the 14-day window.
# Short histories cannot support a steep fitted slope, so they are capped
# hard; a full history may use the largest cap.
GROWTH_CAP = {1: 0.00, 2: 0.05, 3: 0.08, 4: 0.10, 5: 0.15, 6: 0.15,
              7: 0.18, 8: 0.20}


def median(values):
    """Middle value of a sorted copy (mean of the two middles if even).

    Hand-rolled instead of statistics.median: same values, one fewer
    import, and no surprise from statistics' handling of odd inputs.
    """
    ordered = sorted(values)
    n = len(ordered)
    mid = n // 2
    if n % 2:
        return ordered[mid]
    return (ordered[mid - 1] + ordered[mid]) / 2.0


def winsorize(days):
    """Cap each day at 3x the median so one spike day cannot fake a trend."""
    nonzero = [x for x in days if x > 0]
    if not nonzero:
        return list(days)
    med = median(days)
    if med <= 0:
        med = median(nonzero)
    cap = 3.0 * med
    return [x if x <= cap else cap for x in days]


def growth_rate(days):
    """Log-linear daily growth rate of the winsorized non-zero days."""
    pts = [(i, math.log(v)) for i, v in enumerate(days) if v > 0]
    if len(pts) < 2:
        return 0.0, len(pts)
    mx = sum(p[0] for p in pts) / len(pts)
    my = sum(p[1] for p in pts) / len(pts)
    den = sum((x - mx) ** 2 for x, _ in pts)
    if den <= 0:
        return 0.0, len(pts)
    slope = sum((x - mx) * (y - my) for x, y in pts) / den
    cap = GROWTH_CAP.get(min(len(pts), 8), 0.20)
    slope = max(-0.35, min(slope, math.log1p(cap)))
    return math.exp(slope) - 1.0, len(pts)


def staying_power(favorites, visits, session_min):
    """Multiplier on projected visits from favorites share + session length."""
    share = favorites / visits if visits else 0.0
    stay = (0.55 + 6.0 * min(share, 0.15)) * (0.75 + min(session_min, 30.0) / 60.0)
    return max(0.5, min(1.6, stay))


def score_game(game):
    """Projected total visits / 100,000 for one eligible game."""
    raw = game.get("daily_visits") or []
    days = [max(0.0, float(x)) for x in raw]
    visits = game.get("visits") or 0
    if not days:
        return 0.0
    wins = winsorize(days)
    rate, _n = growth_rate(wins)
    level = sum(wins[-3:]) / min(3, len(wins))
    future = 0.0
    today = level
    growing = rate
    for _ in range(FORECAST_DAYS):
        today *= 1.0 + growing
        future += today
        growing *= GROWTH_DECAY
    stay = staying_power(game.get("favorites") or 0, visits,
                         float(game.get("avg_session_min") or 0.0))
    return (visits + future * stay) / float(BREAKOUT_VISITS)


def platform_drift(games):
    """All games' daily visits, last 7 days vs first 7 days."""
    first = 0.0
    last = 0.0
    for game in games:
        days = game.get("daily_visits") or []
        first += sum(days[:7])
        last += sum(days[-7:])
    return last / first if first > 0 else 0.0


def rank_snapshot(snapshot):
    """Return the ranked list of game ids for one snapshot object."""
    games = snapshot.get("games") or []
    if not isinstance(games, list):
        return []
    scored = []
    for game in games:
        if not isinstance(game, dict):
            continue
        gid = game.get("id")
        visits = game.get("visits")
        if not isinstance(gid, str) or not isinstance(visits, (int, float)):
            continue
        if visits >= ELIGIBLE_VISITS:
            continue
        scored.append((score_game(game), gid))
    scored.sort(key=lambda item: (-item[0], item[1]))
    if not scored:
        return []
    best = scored[0][0]
    second = scored[1][0] if len(scored) > 1 else 0.0
    drift = platform_drift(games)
    if best < GATE_BEST and second < GATE_SECOND and drift < GATE_DRIFT:
        return []  # a week where nothing breaks out: empty scores 1
    strong = sum(1 for score, _ in scored if score >= HIGH_BAR)
    count = min(MAX_PICKS, strong + 1)
    return [gid for score, gid in scored[:count] if score >= LOW_BAR]


def process_file(in_path, out_path):
    """Read one snapshot file, write one answer file. Never raise."""
    try:
        with open(in_path, "r", encoding="utf-8") as handle:
            snapshot = json.load(handle)
        picks = rank_snapshot(snapshot)
    except Exception:
        picks = []
    try:
        os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
        with open(out_path, "w", encoding="utf-8") as handle:
            handle.write(json.dumps({"ranked": picks}) + "\n")
    except Exception:
        pass


def main(argv):
    out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR", "/output")
    if len(argv) >= 3:
        process_file(argv[1], argv[2])
        return 0
    if len(argv) == 2:
        arg = argv[1]
        if os.path.isfile(arg):
            case = os.path.basename(arg)
            if case.endswith(".in"):
                case = case[:-3]
            process_file(arg, os.path.join(out_dir, case + ".out"))
            return 0
        if os.path.isdir(arg):
            in_dir = arg
        else:
            in_dir = "/input"
            single = os.path.join(in_dir, arg if arg.endswith(".in") else arg + ".in")
            if os.path.isfile(single):
                process_file(single, os.path.join(out_dir, os.path.basename(single)[:-3] + ".out"))
                return 0
    else:
        in_dir = "/input"
    inputs = []
    try:
        inputs = sorted(
            name for name in os.listdir(in_dir) if name.endswith(".in"))
    except Exception:
        inputs = []
    if inputs:
        for name in inputs:
            case = name[:-3]
            process_file(os.path.join(in_dir, name),
                         os.path.join(out_dir, case + ".out"))
        return 0
    try:
        snapshot = json.load(sys.stdin)
        picks = rank_snapshot(snapshot)
    except Exception:
        picks = []
    sys.stdout.write(json.dumps({"ranked": picks}) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
