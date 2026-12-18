# The Day Trader skill, NSE edition

A port of [Jake Schincariol's day-trader-skill](https://github.com/Jakeschincariol/day-trader-skill)
(MIT) to Indian stocks on the NSE: IST, 9:15 to 15:30, NSE holidays, NSE
symbols, rupees and NSE tick sizes.

Free, no signup, no API key. Plain Python 3.8+ (standard library only) that
reads free public data: Yahoo Finance charts (`SYMBOL.NS`) and NSE's own
equity list.

## Status

| skill | job | NSE |
| --- | --- | --- |
| `/nse-scanner` | Chart Scanner: opening-range breakouts and daily setups over ~2,450 NSE stocks | done |
| `/nse-entry` | Entry Timer: the first 5-minute close above the opening range | done |
| `/nse-exit` | Exit Planner: stop and target on NSE's tick grid, flat by 15:10 | done |
| `/nse-timemachine` | Time Machine: 10,000 replays plus the last 60 days of history | done |
| `/nse-budget` | Budget Manager: shares sized to your rupee max loss | done |
| `/nse-risk` | Risk Manager: PASS or BLOCK against your limits and the NSE calendar | done |
| `/nse-alerts` | Price Alerts and the NSE clock | done |
| `/nse-news` | News Monitor: Google News India, NSE filings, results board meetings | done |
| `trader-broker` | Order Executor | step 3: an Indian broker (Zerodha Kite is the likely one) |
| `trader-analyst` | Earnings Analyst | step 4: NSE quarterly results |
| `trader-pelosi` | Congress trades | dropped: no Indian equivalent |

## Backtests

- `nse-timemachine/backtest.py --nifty50 --grid`: the opening-range breakout
  on many stocks over the last ~60 days of 5-minute bars, after approximate
  Zerodha intraday costs.
- `nse-scanner/backtest_daily.py --nifty50`: the scanner's daily setups on
  every day of the last 10 years, held to the next close, 5 days or 10 days,
  compared with the average stock on the same dates.

Results in December 2026: the opening-range breakout was slightly positive
before costs and negative after them on the Nifty 50, the Sensex 30 and INFY
(59 sessions); over 10 years the 20-day breakout did worse than the average
Nifty stock, and no daily setup showed a clear edge after costs. The tools
are useful for planning, sizing and risk; the signals alone are not an edge.

Until a broker is connected, nothing here places an order. nse-budget writes
the proposed order, nse-risk checks it, and you enter it yourself in your
broker app if you want it.

## One trade (live data, Fri 2026-12-18)

```
scanner -> news -> entry -> exit -> timemachine -> budget -> risk -> (you, in your broker app)
alerts: stop, target, flat by 15:10
```

1. `/nse-scanner` at 10:15 AM IST: INFY closed above its 9:15 to 9:30 range
   (1,088.20 to 1,103.50) at 9:40 AM, Rs 1,104.50.
2. `/nse-entry INFY`: triggered 9:40 AM at Rs 1,104.50.
3. `/nse-exit`: stop Rs 1,095.80 (range midpoint 1,095.85, rounded down to the
   Rs 0.10 tick), target Rs 1,121.90 (2R), flat by 15:10.
4. `/nse-timemachine`: to 15:10, target first 11.7 %, stop first 58.7 %,
   neither 29.6 %; on the last 59 sessions the rule fired 31 times, 3 target,
   17 stop. It leaned to the stop, and it says so.
5. `/nse-budget` with Rs 1,00,000 and a Rs 500 max loss: 57 shares, max loss
   at the stop Rs 495.90.
6. `/nse-risk`: PASS at 10:15; BLOCK at 15:00 (after 14:45) and on 25 Dec.

## What changed from the US pack

- **Clock**: IST is a fixed UTC+5:30. Session 9:15 to 15:30. Opening range is
  the 9:15, 9:20 and 9:25 bars.
- **Defaults**: no entries before 09:30 or after 14:45; flat by 15:10, ahead
  of brokers' intraday (MIS) auto square-off around 15:20.
- **Holidays**: NSE's 2026 equity holidays are built in (circulars
  NSE/CMTR/71775 and 72260). Add later years in `trader/holidays.json`:
  `{"2027-01-26": "Republic Day"}`. A year without a list gets a warning.
- **Symbols**: plain NSE symbols (`INFY`, `M&M`, `BAJAJ-AUTO`); Yahoo is asked
  for `SYMBOL.NS`. The universe is NSE's `EQUITY_L.csv`, EQ series only.
- **Money**: rupees. Config keys end in `_inr`; example limits are a
  Rs 1,00,000 budget, Rs 500 max loss a trade, Rs 1,500 a day.
- **Ticks**: stops and targets land on NSE's tick grid (Rs 0.01 under 250,
  0.05 to 1,000, 0.10 to 5,000, 0.50 to 10,000, 1 to 20,000, 5 above), read
  at 1.25 x the price so a month-old band still accepts them.
- **Yahoo's NSE gaps**: Yahoo leaves a few 5-minute bars empty most days
  (mostly 15:15 to 15:25). The Time Machine keeps a session with up to 6 empty
  bars, filled flat at the previous close, and says how many it filled.
- **Prices**: Yahoo only (Stooq has no NSE prices). Free, unofficial and can
  be delayed: check your broker app before acting.

## Install

Copy the `nse-*` folders into `~/.claude/skills/` (or a project's
`.claude/skills/`). Copy `nse-budget/config.example.json` to
`trader/config.json` in your project and set your budget and limits.

```bash
python -m unittest discover -s tests      # offline, on real NSE data from 2026-12-18
```

## Fine print

**Not financial advice.** This is software that reads public data and does
arithmetic. Most people who day trade lose money. SEBI's own studies found
that a large majority of individual intraday traders lose money. Decide for
yourself, and talk to a SEBI-registered adviser if you need advice.

**The Time Machine is a simulation, not a prediction.** Results days, news,
circuit limits and F&O expiry days can do things the last 60 days never did.

**A stop is a plan, not a guarantee.** A gap or a circuit can fill a stop far
past its price. Brokerage, STT, exchange charges, stamp duty and GST are not
in the numbers.

MIT. Original by [Jake Schincariol](https://opusjake.ai); NSE port derived from it.
