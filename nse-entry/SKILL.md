---
name: nse-entry
description: >-
  NSE Entry Timer. Watches an Indian stock's setup bar by bar and says the
  moment to get in. Reads free Yahoo 1-minute or 5-minute bars (SYMBOL.NS),
  builds the opening range (first 15 minutes from the 9:15 IST open) and calls
  the entry on the first completed bar that CLOSES above the range high, or
  above a level you give it (like a 20-day high from nse-scanner), with an
  optional volume check. Says waiting and how far, triggered with the time
  and rupee price, expired, or not open yet, and writes trader/entry.json for
  nse-exit. Long side only. It never places an order. Use when the user says
  "tell me when to get in", "watch RELIANCE", "has it broken out", "did it
  break the opening range", "entry signal", "time my entry", "check my
  watchlist", or after /nse-scanner, before /nse-exit.
argument-hint: "SYMBOL [--setup orb|level] [--level PRICE]"
---

# nse-entry

The Entry Timer turns a setup into one moment: the first completed bar that
closes above the line. A wick above the line is not a trigger, and a bar does
not count until it has closed. It never places an order.

`${CLAUDE_SKILL_DIR}` below is this skill's folder (where this SKILL.md lives).
On Windows use `python` if `python3` is not found.

```bash
python3 "${CLAUDE_SKILL_DIR}/entry.py" check INFY                  # 15-minute opening range, 5-minute bars
python3 "${CLAUDE_SKILL_DIR}/entry.py" check INFY --write          # also save trader/entry.json
python3 "${CLAUDE_SKILL_DIR}/entry.py" check INFY --setup level --level 1110.00
python3 "${CLAUDE_SKILL_DIR}/entry.py" check INFY --interval 1m --min-volume-x 1.5
python3 "${CLAUDE_SKILL_DIR}/entry.py" watch INFY --until 14:45    # one line per closed bar, stops on the trigger
python3 "${CLAUDE_SKILL_DIR}/entry.py" watchlist                   # every hit in trader/watchlist.json
```

Symbols are plain NSE symbols (`INFY`, `M&M`, `BAJAJ-AUTO`); quote one with
`&` in the shell. `--now "2026-12-18 10:15"` pins the clock (IST);
`--offline FILE` reads a saved Yahoo chart.

## What it reads and writes

| file | what |
| --- | --- |
| `trader/watchlist.json` | the scanner's hits (`hits[].symbol`), for `watchlist` |
| `trader/config.json` | `no_entries_before` (09:30) and `no_entries_after` (14:45), IST. Optional |
| Yahoo chart API | today's bars for SYMBOL.NS: free, unofficial, can be delayed |
| `trader/entry.json` | with `check --write`, or when `watch` triggers: symbol, setup, status, time, bar, price, level, opening range |

## The rules

- Opening range: the high and low of the 9:15, 9:20 and 9:25 five-minute bars
  (`--or-minutes 15`). The 9:15 bar follows NSE's pre-open auction, so its
  volume is high; `--min-volume-x 1.0` is already a high bar.
- Trigger: the first completed bar after the range that closes above the high
  (or `--level`). Its time is the bar's close time, its price that close.
- Statuses: `triggered`, `waiting` (not open yet, range forming, or no close
  above yet), `expired` (no trigger by `no_entries_after`, 14:45), `no-data`
  (weekend, NSE holiday, or no bars).
- No entries after 14:45 by default, so a trade has time to work before the
  15:10 flat-by and your broker's intraday auto square-off (about 15:20).

## Steps

1. Get the symbol from the user, or run `entry.py watchlist` after
   `/nse-scanner`. Check `/nse-news` for it first.
2. Run `entry.py check SYMBOL`. Tell the user the status in one line.
3. To wait for it, run `entry.py watch SYMBOL --until 14:45` in the
   background, or `entry.py check SYMBOL --write` on a `/loop` every 5
   minutes. Keep the computer awake while it watches.
4. When it triggers, say the time and the price, and that nothing was placed.
   If the trigger is more than a bar old, say so: a late entry is a different
   trade.
5. Hand off to `/nse-exit` to set the stop and the target BEFORE anything is bought.

## Example (live, Fri 2026-12-18)

```
INFY.NS  Fri 2026-12-18 10:15 IST  opening-range breakout (15-minute range) on 5-minute bars
Opening range 9:15-9:30: high Rs 1103.50, low Rs 1088.20 (3 of 3 bars).
TRIGGERED 9:40 AM at Rs 1104.50: the 9:35 bar (bar 4) closed above the range high Rs 1103.50 (+0.09%).
That was 35 minutes ago; the last close is Rs 1107.00 (10:10 bar). A late entry is a different trade.
Nothing was placed.
```

## Safety

- Education and tooling, not financial advice. A trigger is a rule firing, not a recommendation.
- Nothing in this pack places an order. No broker is connected yet: nse-budget
  writes the proposed order and nse-risk checks it, and the user enters it
  themselves in their broker app, only if they say yes.
- Long side only. No F&O, margin, leverage or short selling.
