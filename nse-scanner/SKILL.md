---
name: nse-scanner
description: >-
  NSE Chart Scanner. Scans Indian stocks (NSE, EQ series) for setups:
  opening-range breakouts, 20-day breakouts, bull flags, oversold bounces.
  Builds the list of ~2,450 NSE stocks you can trade intraday from NSE's own
  equity list, runs a pre-market scan of daily closes and an intraday
  opening-range breakout scan on 5-minute bars (9:15 IST open), then writes
  trader/watchlist.json for nse-entry. Free Yahoo data (SYMBOL.NS), bar by
  bar, prices in rupees. Use when the user says "scan the market", "scan
  NSE", "find me setups", "what is breaking out", "opening range breakouts",
  "scan for bull flags", "oversold stocks", "pre-market scan", "build my
  watchlist", "what should I look at today", or at the start of an Indian
  trading day. Also backtests the daily setups over up to 10 years ("backtest
  the daily setups", "do bull flags work", "test the scanner").
argument-hint: "[universe | daily | orb] [--at HH:MM]"
---

# nse-scanner

The first step of a day trade on NSE. It reads free charts and lists the ones
that match a rule. A scan is a list of charts that match a rule, not a list of
stocks to buy, and a setup is not a prediction. Most people who day trade lose
money; the scanner does not change that.

`${CLAUDE_SKILL_DIR}` below is this skill's folder (where this SKILL.md lives).
On Windows use `python` if `python3` is not found.

```bash
python3 "${CLAUDE_SKILL_DIR}/scan.py" universe                          # NSE list -> trader/universe.txt
python3 "${CLAUDE_SKILL_DIR}/scan.py" daily                             # before 9:15 or after 15:30 -> trader/watchlist.json
python3 "${CLAUDE_SKILL_DIR}/scan.py" daily --symbols "RELIANCE,TCS,M&M"  # or --watchlist FILE, --limit 200
python3 "${CLAUDE_SKILL_DIR}/scan.py" orb                               # after 9:35 AM IST -> trader/watchlist.json
python3 "${CLAUDE_SKILL_DIR}/scan.py" orb --at 10:15                    # cut the clock at 10:15 AM IST
python3 "${CLAUDE_SKILL_DIR}/scan.py" orb --watchlist trader/watchlist.json --json
```

Symbols are plain NSE symbols: `RELIANCE`, `M&M`, `BAJAJ-AUTO` (`RELIANCE.NS`
also works). Quote a symbol with `&` in the shell: `--symbols "M&M,TCS"`.

Flags: `--min-price 50` (rupees) and `--min-volume` (daily 300,000 shares,
orb 0), `--or-minutes 15`, `--max-confirm 200` (orb stage 2), `--now
"2026-12-18 10:15"` (IST) to pin the clock, `--offline PATH` to read saved
Yahoo files, `--no-write`, `--show N`, `--json`. Exit 0 when the scan found
something, 1 when it found nothing or could not run (the reason is one line).

## What it reads and writes

| file | what |
| --- | --- |
| `trader/universe.txt` | written by `universe`: one `SYMBOL\|Name` a line |
| `trader/watchlist.json` | written by `daily` and `orb`: `mode`, `as_of`, `hits[]`. nse-entry reads `hits[].symbol` |
| `trader/config.json` | read by `orb`: `no_entries_after` (default 14:45) |
| `trader/holidays.json` | optional: extra NSE holidays, e.g. next year's once NSE publishes them |

## The universe

`universe` downloads NSE's `EQUITY_L.csv` (archives.nseindia.com) and keeps
the **EQ series**: shares that trade normally and can be bought intraday.
BE and BZ (trade-for-trade, delivery only) are left out. On 2026-12-18 that
kept 2,447 of 2,658 listed equities. Re-run it every week or two.

## The daily scan

Yahoo's spark endpoint gives closes for 20 symbols a request; the whole
universe is about 123 requests. Liquidity: last price at least `--min-price`
and last session's volume at least `--min-volume`. Run it before 9:15 or after
15:30; today's daily bar is left out until the close.

| setup | the rule on closes |
| --- | --- |
| `breakout_20d` | the last close is above every close of the 20 sessions before it |
| `bull_flag` | up more than 10 % over the 10 sessions before the last 5, then the last 5 closes inside a 5 % range |
| `reclaim_ma20` | the close before was under its 20-day average, the last close is above it |
| `oversold` | RSI 14 (Wilder) under 30 |
| `oversold_bounce` | RSI 14 was under 30 yesterday and today closed up |

## The opening-range breakout scan

The opening range is the first 15 minutes: the 9:15, 9:20 and 9:25 bars
(after NSE's 9:00 to 9:08 pre-open auction). A hit is the first completed
5-minute bar to CLOSE above the range high, at that bar's close time.
Stage 1 screens every symbol on spark closes; stage 2 confirms each candidate
on its real highs and lows, at most `--max-confirm` (200), most traded first,
and says PARTIAL if it stopped short. A chart is usable only when every bar
from 9:15 to the cutoff is there. Before 9:35, on a weekend or NSE holiday,
after the close or after `no_entries_after`, it prints one plain line and
writes nothing.

## Backtest the daily setups

`backtest_daily.py` replays the daily scan on every trading day of the last
10 years (the scanner's own `find_setups` on its 62-close window), then buys
at the next day's open and measures three exits: that day's close (intraday
costs), 5 days and 10 days (delivery costs). "vs all" is the edge over the
average stock in the list on the same dates; t counts dates and allows for
overlapping holds.

```bash
python3 "${CLAUDE_SKILL_DIR}/backtest_daily.py" --nifty50
python3 "${CLAUDE_SKILL_DIR}/backtest_daily.py" --symbols INFY TCS --years 5 --json trader/bt-daily.json
```

Tell the user the "vs all" edge and its t before the raw return: a setup
that made money in a rising market may only have matched the market. With 5
setups x 3 holds, one |t| near 2 is what chance gives. The stocks are today's
index members (survivors).

Result on 2026-12-19 (Nifty 50, Mar 2017 to Dec 2026): the 20-day breakout
did WORSE than the average Nifty stock (-0.25 % over 5 days, t -4.4, weaker
in 8 of 10 years); bull flags and oversold bounces showed no edge; reclaimed
20-day average and oversold were slightly better (+0.14 % over 5 days, t 2.4
and 1.1), small next to costs.

## Data and limits

- Yahoo's NSE data is free, unofficial and can be delayed. 5-minute bars, not
  ticks. Check prices in your broker app before acting.
- Partial results are said as partial. Never round a partial scan up to "the
  whole market".
- NSE holidays for 2026 are built in (NSE circulars NSE/CMTR/71775 and 72260).
  2027's list was not out when this was written: add it to
  `trader/holidays.json` as `{"2027-01-26": "Republic Day", ...}` once NSE
  publishes it. Until then the tools warn that the date is unchecked.

## Steps

1. Every week or two: `scan.py universe`.
2. Before the open: `scan.py daily`. Tell the user the counts (fetched,
   liquid, scanned, hits) and the top few by setup.
3. After 9:35 AM IST (10:00 to 10:15 is typical): `scan.py orb`. Say how many
   usable charts broke their range and when; a later hit is closer to the
   price now.
4. The user picks one chart. Hand it on: `/nse-news SYMBOL` (what is moving it, any results
   coming), then `/nse-entry SYMBOL`. Never pick for them.

## Example (live, Fri 2026-12-18)

```
python3 scan.py orb --symbols "RELIANCE,TCS,INFY,HDFCBANK,SBIN,M&M,BAJAJ-AUTO,ITC,LT,AXISBANK,ICICIBANK,KOTAKBANK" --now "2026-12-18 10:15"
Opening-range breakout scan, Fri 2026-12-18 10:15 AM IST: 15-minute range (9:15 to 9:30 AM), 5-minute bars, Yahoo.
3 of 11 charts closed above their opening-range high by 10:15 AM:
   9:40 AM  INFY   Rs 1,104.50  range 1,088.20 to 1,103.50  +0.09% over
   9:40 AM  TCS    Rs 2,503.20  range 2,469.80 to 2,503.00  +0.01% over
  10:05 AM  KOTAKBANK  Rs 520.75  range 517.45 to 520.00  +0.14% over
```

## Rules

- Say what was scanned: how many symbols, how many charts came back, how many
  were usable, and the time of the data.
- Say "matched a rule", never "a buy", "a winner" or "a good trade".
- Never print a P&L, a return or a profit figure.

## Safety

- Education and tooling, not financial advice.
- Nothing in this pack places an order. No broker is connected yet: nse-budget
  writes the proposed order and nse-risk checks it, and the user enters it
  themselves in their broker app, only if they say yes.
- No F&O, margin, leverage or short selling unless the config allows it and the user confirms.
