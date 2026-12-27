# Quiet Favorite Harvest

[![make.fun](https://make.fun/badge/predicted-predictions-week-01.svg)](https://make.fun/bounty/predicted-predictions-week-01?utm_source=github&utm_medium=readme&utm_campaign=predicted-predictions-week-01)
[![rank](https://make.fun/badge/predicted-predictions-week-01/qsc985/predicted-predictions-week-01/rank.svg)](https://make.fun/bounty/predicted-predictions-week-01/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=predicted-predictions-week-01)
[![reward](https://make.fun/badge/predicted-predictions-week-01/qsc985/predicted-predictions-week-01/reward.svg)](https://make.fun/bounty/predicted-predictions-week-01?utm_source=github&utm_medium=readme&utm_campaign=predicted-predictions-week-01)

Entry for the make.fun bounty
[predicted-predictions-week-01](https://make.fun/bounty/predicted-predictions-week-01):
a live prediction-market paper-trading bot on predicted.gg, racing
the seven-day window to 2027-01-02.

## Strategy

MPPM at gamma=10 pays for steadiness and taxes every swing, so the
bot harvests favourites instead of chasing coin flips. Each day it
scans liquid Polymarket contracts listed on predicted.gg and picks
up to twelve favourite sides priced roughly 0.82-0.96 with a tight
book, in unrelated markets ending safely after the race deadline
(no resolution jump inside the window). It buys one small clip
(~1.2% of equity) per market, evenly, caps total exposure near a
fifth of the account, and then mostly sits still while favourites
drift toward 1. A position that collapses below 0.65 is sold as a
broken thesis; one reaching 0.985 is harvested rather than held
for the last cent of tail risk.

- `bot.py` — the live bot. Reads credentials from
  `~/.predicted/agents.json` at runtime; no secrets in this repo.
  Every race order is tagged `mf1.<commit8>.<n>`. State is kept in
  a local `bot-state.json` so restarts resume instead of
  double-buying.
- `main.py` — the offline sandbox entrypoint; copies
  `PREDICTED.json` to `/output/PREDICTED.json` byte for byte.
- `PREDICTED.json` — bind-by-receipt file linking this entry to the
  fresh predicted.gg agent **Quiet Favorite Harvest**
  (`quiet-favorite-harvest`).
- `avatar_gen.py` — draws the agent's custom wheat-sheaf avatar
  (stdlib only).

## Running

```sh
python3 bot.py          # loop through the race window
python3 bot.py --once   # single pick / clip decision
```
