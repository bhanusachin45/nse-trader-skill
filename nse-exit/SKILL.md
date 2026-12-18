---
name: nse-exit
description: >-
  NSE Exit Planner. Sets the stop and target before you enter an Indian
  stock, so you know when to get out. Reads the entry from nse-entry (or a
  price you give), puts the stop at the opening-range midpoint by default (or
  the range low, your price, a percent, or a multiple of the ATR), and the
  target at 2R (or 1R, or your price). Rounds both to NSE's tick size (stop
  down, target up) so the broker accepts them. Refuses a stop at or above the
  entry, a target at or below it, or a stop too tight to survive the spread.
  Writes trader/plan.json with a 15:10 IST flat-by. Long side only. Use when
  the user says "where's my stop", "set my stop and target", "plan the exit",
  "when do I get out", "stop loss", "what's my R", "risk reward", or right
  after /nse-entry triggers.
argument-hint: "[--stop or-mid|or-low|PRICE|pct:N|atr:K] [--target 2R|1R|PRICE]"
---

# nse-exit

The Exit Planner decides where you get out before you get in: one stop, one
target, one time. It never places an order.

`${CLAUDE_SKILL_DIR}` below is this skill's folder (where this SKILL.md lives).
On Windows use `python` if `python3` is not found.

```bash
python3 "${CLAUDE_SKILL_DIR}/exit.py" plan                          # trader/entry.json: midpoint stop, 2R target
python3 "${CLAUDE_SKILL_DIR}/exit.py" plan --stop or-mid --target 1R --write
python3 "${CLAUDE_SKILL_DIR}/exit.py" plan --stop atr:1.5           # needs the session's bars (Yahoo or --offline)
python3 "${CLAUDE_SKILL_DIR}/exit.py" plan --symbol INFY --entry 1104.50 --or-high 1103.50 --or-low 1088.20
python3 "${CLAUDE_SKILL_DIR}/exit.py" show                          # the current trader/plan.json
```

## What it reads and writes

| file | what |
| --- | --- |
| `trader/entry.json` | the trigger from nse-entry: symbol, entry price, time, bar, opening range |
| `trader/config.json` | `flat_by` (15:10) and `min_reward_risk` (1.0: a note here, nse-risk enforces it) |
| Yahoo chart API | only for an `atr:K` stop: the session's bars up to the entry bar |
| `trader/plan.json` | with `--write`: entry, stop and rule, target and R, risk a share, reward:risk, tick, flat by |

## NSE tick sizes

NSE only accepts prices on its tick grid (NSE/CMTR/62174 and 67133): under
Rs 250, Rs 0.01; Rs 250 to 1,000, Rs 0.05; to 5,000, Rs 0.10; to 10,000,
Rs 0.50; to 20,000, Rs 1; above that Rs 5. NSE sets a stock's band monthly
from the last month-end close, so the planner reads the band at 1.25 x
today's price. A coarser tick is a multiple of every finer one, so the stop
and target stay valid even if the stock moved up to 25 % since then.
The stop rounds down (a little more room), the target rounds up.

## Flat by 15:10

A day trade is closed by `flat_by`, 15:10 IST by default, win or lose. Brokers
auto square-off intraday (MIS) positions from about 15:20 and charge for it;
15:10 keeps you ahead of that. Change it in `trader/config.json`.

## Steps

1. Run it right after `/nse-entry` triggers. Before that, `--entry PRICE`
   plans ahead at the level you expect.
2. Use the default stop for an opening-range breakout unless the user names
   another. A level setup needs one: ask.
3. Run `exit.py plan --write`. Read back the entry, the stop and its rule,
   the target and its rule, the risk a share, reward:risk and flat by.
4. If it refuses, say the reason and the fix. Never loosen anything on your own.
5. Say once that the stop is a plan, not a guarantee.
6. Hand off to `/nse-timemachine` to replay the plan, then `/nse-budget` to
   size it. Offer `/nse-alerts` for the stop, the target and the flat-by time.

## Example (live, Fri 2026-12-18)

```
Exit plan: INFY long, Fri 2026-12-18, opening-range breakout on 5-minute bars
  Entry         Rs 1,104.50 at 9:40 AM (bar 4)
  Stop          Rs 1,095.80  opening-range midpoint: (Rs 1,103.50 + Rs 1,088.20) / 2 = Rs 1095.85, rounded down to the Rs 0.1 tick
  Target        Rs 1,121.90  2R (two times the risk)
  Risk a share  Rs 8.70 (0.79% of the entry)
  Reward:risk   2.0
  Flat by       15:10 IST, win or lose: no overnight hold
```

## Safety

- Education and tooling, not financial advice.
- A stop is a plan, not a guarantee: a gap, a circuit limit or a fast market can fill past it.
- Nothing in this pack places an order. No broker is connected yet: nse-budget
  writes the proposed order and nse-risk checks it, and the user enters it
  themselves in their broker app, only if they say yes.
- Long side only. No F&O, margin, leverage or short selling.
