# Undervisited Radar — Rank the Next Roblox Breakout

A Python 3.13 (pure stdlib) entry for make.fun's "Undervisited Radar:
Rank the Next Roblox Breakout" bounty ($500 USDC).

## What it does

Reads one snapshot JSON (`/input/<id>.in`) of Roblox games and writes
`{"ranked": [...]}` to `/output/<id>.out`: up to 10 eligible games
(under 25,000 total visits) ranked by how likely they are to pass
100,000 visits within the next 30 days, likeliest first.

## How to run

```sh
python3 main.py            # reads /input/*.in, writes /output/<id>.out
python3 main.py path/to/x.in   # or pass an input file directly
```

Environment overrides: `MAKEFUN_INPUT_DIR`, `MAKEFUN_OUTPUT_DIR`.
On any error it writes `{"ranked": []}` and exits 0.

## Design

- **Per game:** log-linear OLS fit of `log(daily visits)` since release
  (leading zeros dropped). The fitted slope gives a daily growth rate,
  discounted by fit quality (`R²^3`) and damped (`0.98^t`) over a
  30-day projection; the score is the projected visits divided by the
  visits still needed to reach 100,000, times a favorites/session
  quality multiplier.
- **Young games (2–4 days of history):** same fit, growth discounted
  0.6 and scaled by `n/5`. Games with 0–1 days use their mean daily
  visits × 30.
- **Week drift:** the mean log growth of established games (25,000+
  visits) sets a pick-count cap — negative drift means pick nothing
  (an empty list is the only passing answer in a week where nothing
  breaks out), otherwise 4, 6, 8 or 10 picks. Only scores ≥ 0.7 are
  picked.

Deterministic: no randomness, no time dependence, explicit sort orders.

## Validation

On the kit's 12 practice snapshots: 11/12 pass at bar 0.4 (mean score
0.70); the brief's example scores 1.0. Each case runs in ~60 ms,
well under the 2 s cap.
