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
bot harvests near-certainties instead of chasing coin flips. It
holds a curated basket of twelve favourite sides resolving around
the turn of the year — heads of government not leaving office in
the last four days of 2026, regimes not falling by New Year's Eve,
bills not becoming law while Congress is away, Bitcoin not dipping
to $35,000 in four days — one clip of ~1.5% of equity each, total
exposure capped under a quarter of the account. Each favourite
bought below 1 drifts to 1 as its deadline passes; no single
surprise can dent the week. Once phase A settles, a smaller phase B
basket of January-and-later favourites carries the remaining days.
Every symbol is verified still listed and tradable before buying.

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
