# Breakout Radar

Rank the Roblox games most likely to pass 100,000 visits within 30 days of
a snapshot — an offline program for the make.fun bounty "Undervisited Radar:
Rank the Next Roblox Breakout".

## Run

The grader mounts one snapshot per test at `/input/<id>.in` and reads the
answer at `/output/<id>.out`:

```
python3 main.py            # reads every /input/*.in, writes /output/*.out
python3 main.py in.json out.json
cat snapshot.json | python3 main.py   # stdin -> stdout fallback
```

Standard library only, deterministic, no network. A few hundred games of
trivial arithmetic — far inside the 2 s cap per test.

## How it ranks

1. **Winsorize** each game's daily visits at 3x their median, so a single
   viral day cannot fake a trend (the one-day-spike archetype).
2. **Fit growth**: a log-linear slope over the winsorized non-zero days
   estimates the daily growth rate — capped by history length, because a
   2-day history says almost nothing about a growth rate (uncapped
   2-point slopes were the biggest source of false positives).
3. **Project 30 days** from the last-3-days level at that rate, decaying
   7% a day, multiplied by a staying-power factor from favorites share
   and session length. Score = (visits + projected visits) / 100,000.
4. **Adaptive pick count**: emit the games clearing a high bar (0.7) plus
   one, at most 10, each at least 0.35. Quiet weeks get 3–4 picks (extra
   picks past the true breakouts only dilute the score); viral weeks get
   the full 10.
5. **No-breakout guard**: when the platform drift (all games' daily
   visits, last 7 vs first 7 days) is under 1.075 and the best two
   projected scores are weak (< 1.1, < 0.9), answer with an empty list —
   empty scores 1 on a week where nothing breaks out, any pick scores 0.

## Calibration

Tuned and checked against the kit's 13 public examples with the kit's
reference checker (`examples/reference/checker/pack/main.ts`):

| case | kind | score | bar | result |
|------|------|-------|-----|--------|
| ex1  | example | 1.000 | 1.0 | pass |
| p01–p03 | quiet | 0.469–0.637 | 0.4 | pass |
| p04–p06 | normal | 0.509–0.637 | 0.4 | pass |
| p07–p09 | viral | 0.486–0.786 | 0.4 | pass |
| p10–p12 | no-breakout | 1.000 (empty) | 0.4 | pass |

13/13 pass at bar 0.4 (100 of 100 dev points). The tuning harness lives
outside this repo; this repo holds only the program, this README, and the
MIT license.
