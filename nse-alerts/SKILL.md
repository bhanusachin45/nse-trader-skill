---
name: nse-alerts
description: >-
  NSE Price Alerts and market clock. Rings when an Indian stock's price, a
  stop, a target or a time hits. Turns the trade plan into three alerts in
  one go (the stop, the target and "flat by close" at 15:10 IST), plus above
  / below / percent-move / time-of-day alerts and the 9:15 opening bell, each
  ringing once. Knows NSE hours (9:15 to 15:30 IST) and the 2026 NSE
  holidays, fetches free delayed Yahoo quotes (SYMBOL.NS) in rupees, and
  writes trader/prices.json for sizing and the risk check. Use when the user
  says "alert me when", "tell me if INFY hits", "watch my stop", "watch my
  trade", "remind me to close by 3:10", "is the market open", "is NSE open
  today", "when does the market open", "get me a price", or right after
  /nse-exit writes a plan.
argument-hint: "[clock | add | check | quote | list | reset]"
---

# nse-alerts

Price alerts and the NSE clock. An alert is information, not an order.

`${CLAUDE_SKILL_DIR}` below is this skill's folder (where this SKILL.md lives).
On Windows use `python` if `python3` is not found.

```bash
python3 "${CLAUDE_SKILL_DIR}/alerts.py" clock                          # NSE open or closed, next open
python3 "${CLAUDE_SKILL_DIR}/alerts.py" add --from-plan                # stop, target, flat by close from trader/plan.json
python3 "${CLAUDE_SKILL_DIR}/alerts.py" add --opening-bell
python3 "${CLAUDE_SKILL_DIR}/alerts.py" add --symbol INFY --stop 1095.80
python3 "${CLAUDE_SKILL_DIR}/alerts.py" add --symbol INFY --target 1121.90
python3 "${CLAUDE_SKILL_DIR}/alerts.py" add --at 15:10 --label "flat by close" --before-close
python3 "${CLAUDE_SKILL_DIR}/alerts.py" add --symbol SBIN --pct 3
python3 "${CLAUDE_SKILL_DIR}/alerts.py" check                          # exit 0 = something rang
python3 "${CLAUDE_SKILL_DIR}/alerts.py" quote INFY --write             # -> trader/prices.json
python3 "${CLAUDE_SKILL_DIR}/alerts.py" quote --holdings --write       # portfolio + plan symbols
python3 "${CLAUDE_SKILL_DIR}/alerts.py" list
python3 "${CLAUDE_SKILL_DIR}/alerts.py" reset infy-plan-stop
```

## What it reads and writes

| file | what |
| --- | --- |
| `trader/plan.json` | the trade from nse-exit, for `add --from-plan` |
| `trader/alerts.json` | the rules (`alerts.example.json` in this folder) |
| `trader/state/alerts.json` | which rules rang and when, so each rings once |
| `trader/prices.json` | the latest quotes, for nse-budget and nse-risk |
| `trader/portfolio.json` | the symbols held, for `quote --holdings` |
| `trader/holidays.json` | optional: extra NSE holidays (e.g. 2027 once NSE publishes them) |

## The NSE clock

Regular session 9:15 to 15:30 IST, Monday to Friday, closed on NSE's trading
holidays (2026 built in, from NSE's circulars). NSE has no scheduled half
days. Special sessions (Muhurat trading on Diwali, a Budget-day Sunday
session) are not in the calendar: check NSE's notice for those. For a year
with no holiday list, `clock` says so.

## Steps

1. Right after nse-exit writes the plan, run `add --from-plan`. Confirm the
   three alerts: the stop, the target and the flat-by time.
2. Run `check` every few minutes while the trade is open (a scheduled task or
   `/loop`). Quotes are free and delayed: a price can pass a level between
   two checks. The stop-loss order at the broker is what actually protects you.
3. Tell the user what rang, one line each. "Flat by close" means close
   anything still open in their broker app before the auto square-off
   (about 15:20). Never act for them.

## Example (live, Fri 2026-12-18)

```
Added infy-plan-stop, infy-plan-target, infy-flat-by (15:10)
INFY   Rs 1098.90 (+0.34% vs prev close Rs 1095.20)  2026-12-18 15:39:20 IST  [yahoo]
ALERT Flat by close: it is 15:10 IST (set for 15:10), the market closes at 15:30. If INFY is still open, close it.
```

## Safety

- Education and tooling, not financial advice.
- Nothing in this pack places an order. No broker is connected yet: the user
  places and closes orders themselves in their broker app, only if they say yes.
- No F&O, margin, leverage or short selling unless the config allows it and the user confirms.
