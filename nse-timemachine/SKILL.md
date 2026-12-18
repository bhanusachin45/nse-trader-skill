---
name: nse-timemachine
description: >-
  NSE Time Machine. Replays every possible outcome of an Indian day trade
  before you risk a rupee: 10,000 simulated sessions plus every past time the
  setup fired. Takes the plan from nse-exit (entry, stop, target, flat-by),
  rebuilds the rest of the day 10,000 times from the stock's own 5-minute NSE
  bars over the last 60 days, and re-runs the same rule on every past
  session. Prints the odds of target first, stop first, or neither by the
  flat-by time, where the price sits then, the average R, the history, and
  one honest verdict. Also backtests the opening-range breakout rule across
  many stocks (the Nifty 50 or a list) over the last ~60 days, after Indian
  intraday costs. Use when the user says "run the time machine", "replay this
  trade", "what are the odds", "simulate this trade", "monte carlo",
  "backtest", "backtest the Nifty 50", "does this strategy work", "is this a
  coin flip", or after /nse-exit writes a plan, before /nse-budget.
argument-hint: "[run | chart] [--until HH:MM] [--seed N], or backtest.py --nifty50"
---

# nse-timemachine

Before you risk a rupee, replay the trade. The Time Machine draws the rest of
today's session 10,000 times from the stock's own recent 5-minute bars, then
checks the same rule on every real session in the last 60 days. It is a
reality check, not a prediction.

`${CLAUDE_SKILL_DIR}` below is this skill's folder (where this SKILL.md lives).
On Windows use `python` if `python3` is not found.

```bash
python3 "${CLAUDE_SKILL_DIR}/timemachine.py" run                    # trader/plan.json, 10,000 replays, seed 19
python3 "${CLAUDE_SKILL_DIR}/timemachine.py" run --write            # also save trader/timemachine.json
python3 "${CLAUDE_SKILL_DIR}/timemachine.py" run --until 15:30      # replay to the close instead of flat-by
python3 "${CLAUDE_SKILL_DIR}/timemachine.py" run --json
python3 "${CLAUDE_SKILL_DIR}/timemachine.py" run --symbol INFY --date 2026-12-18 \
    --entry 1104.50 --stop 1095.80 --target 1121.90 --entry-time "9:40 AM"
python3 "${CLAUDE_SKILL_DIR}/timemachine.py" chart --from           # ASCII fan chart of the saved run
```

## What it reads and writes

| file | what |
| --- | --- |
| `trader/plan.json` | the plan from nse-exit: symbol, date, entry, entry time, stop, target, flat_by |
| Yahoo chart API | one request: 60 days of 5-minute bars for SYMBOL.NS |
| `trader/timemachine.json` | with `--write`: the plan, the odds, percentiles, fan-chart bands, sample paths, history, verdict |

## Backtest across many stocks

`backtest.py` runs the opening-range breakout rule on every stock in a list
over the last ~60 days (Yahoo's 5-minute limit), the way nse-entry and
nse-exit would have traded it: entries 9:35 to 14:45, out by 15:10, stops and
targets on NSE's tick, sized to a Rs 500 max loss, after approximate Zerodha
intraday costs (brokerage, STT, transaction, SEBI, stamp duty, GST).

```bash
python3 "${CLAUDE_SKILL_DIR}/backtest.py" --nifty50 --grid           # or-mid / or-low x 1, 1.5, 2R
python3 "${CLAUDE_SKILL_DIR}/backtest.py" --nifty50 --stop or-low --target 2 --detail
python3 "${CLAUDE_SKILL_DIR}/backtest.py" --symbols INFY TCS "M&M" --json trader/backtest.json
```

It prints two lines per rule: "every signal" (every trigger on every stock)
and "3 a day" (the day's first three, as `max_trades_per_day` 3 would allow):
trades, target / stop / close counts, win rate, average R before and after
costs, net rupees, costs and the worst drawdown. Bars are cached in
`trader/cache/bars/<date>/` so a re-run the same day does not fetch again.

Tell the user the after-cost numbers first. If the average R is positive
before costs and negative after, say that plainly: the costs ate the edge.
Never present the best of the grid as a strategy that works: picking the
best of many variants on 60 sessions fits the past, not the future.

Result on 2026-12-18 (Nifty 50, 59 sessions): every variant was positive
before costs (+0.01 to +0.10 R a trade) and negative after them (-0.01 to
-0.20 R). Costs were about Rs 67 a trade on a Rs 500 risk.

## How it works

1. A full NSE session is 75 five-minute bars, 9:15 to 15:25. Yahoo's NSE feed
   leaves a few bars empty most days (mostly 15:15 to 15:25); a session with
   up to 6 empty bars is kept, each one filled flat at the previous close,
   and the output says how many were filled.
2. Each replay walks from the entry bar, drawing each bar from the same time
   of day (+-2 bars) in a random past session, scaled to the current price.
   The stop is checked before the target in every bar (the conservative call).
3. Replays end at the plan's `flat_by` (15:10) unless `--until` says otherwise,
   so "neither" means still open when you would get out.
4. History: the same rule on each past session: how often it fired, and how
   often the target, the stop or neither came first.

## Steps

1. Make sure `trader/plan.json` is today's plan from `/nse-exit`.
2. Run `timemachine.py run --write`.
3. Tell the user, in order: the odds, the price range at the end, the average
   R, the history line, then the verdict line exactly as printed. Say the seed.
4. If the verdict leans to the stop or is a coin flip, say so plainly.
5. Say once that this is built from the last 60 days and is not a prediction:
   results, news, circuit limits and F&O expiry days can do things those 60
   days never did. Check `/nse-news` for a results meeting coming up.
6. If the user still wants the trade, hand off to `/nse-budget`.

## Example (live, Fri 2026-12-18)

```
INFY buy, Friday 2026-12-18: entry 1104.50 at 9:40 AM (bar 4), stop 1095.80, target 1121.90 (2R, risk 8.70 a share).
10,000 replays of the rest of the session, 9:40 AM to 3:10 PM (66 five-minute bars), seed 19.
  target first   11.7 %
  stop first     58.7 %
  neither        29.6 %   still open at 3:10 PM
History: the same rule on each of those 59 real sessions fired 31 times: 3 target, 17 stop, 11 neither.
Leans toward the stop.
```

That plan leaned to the stop in the replays and in the history. Saying so is
the point of looking first.

## Safety

- Education and tooling, not financial advice. A simulation, not a promise.
- Nothing in this pack places an order. No broker is connected yet: nse-budget
  writes the proposed order and nse-risk checks it, and the user enters it
  themselves in their broker app, only if they say yes.
- No F&O, margin, leverage or short selling unless the config allows it and the user confirms.
