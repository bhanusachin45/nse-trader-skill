---
name: nse-risk
description: >-
  NSE Risk Manager. Checks every proposed Indian day trade against your
  limits and blocks anything over them. A stop is required; the loss at the
  stop must fit your max loss per trade (in rupees, from the higher of the
  plan's entry and a fresh price); reward:risk must meet your minimum; the
  day's total risk must fit your daily loss limit; no more than your trades
  per day; no new entries outside 09:30 to 14:45 IST, on weekends or NSE
  holidays. Also checks order size, position cap, cash buffer, NSE symbol
  format, margin, short sales and F&O. Getting out is never blocked by a day
  limit. Prints PASS or BLOCK with the reason. Use when the user says "check
  my order", "is this safe", "risk check", "does this break my rules", "can I
  take this trade", "how much have I risked today", or after /nse-budget, always.
argument-hint: "[--json] [--no-write]"
---

# nse-risk

The Risk Manager is the last check before an order. It reads the proposed
orders and your rules and says PASS or BLOCK for each, with the reason. It
never changes an order or a limit.

`${CLAUDE_SKILL_DIR}` below is this skill's folder (where this SKILL.md lives).
On Windows use `python` if `python3` is not found.

```bash
python3 "${CLAUDE_SKILL_DIR}/check.py"                           # trader/ files; writes trader/state/risk.json
python3 "${CLAUDE_SKILL_DIR}/check.py" --json
python3 "${CLAUDE_SKILL_DIR}/check.py" --no-write                # look without recording
python3 "${CLAUDE_SKILL_DIR}/check.py" --now "2026-12-18 10:15"  # pin the clock (IST)
```

## What it reads and writes

| file | what |
| --- | --- |
| `trader/orders.json` | the proposed orders (nse-budget) |
| `trader/config.json` | the limits (nse-budget ships `config.example.json`) |
| `trader/portfolio.json` | cash and holdings; if missing, a fresh account funded with the budget |
| `trader/prices.json` | a fresh price raises the entry it measures risk from (nse-alerts `quote --write`) |
| `trader/state/broker.json` | what was placed today: duplicates, trades per day, daily loss |
| `trader/state/risk.json` | the verdicts it writes, with a fingerprint of each exact order |

Until a broker is connected, nothing writes `trader/state/broker.json`, so the
trades-per-day and daily-loss counts only know about trades recorded there.
Tell the user to keep their own count of trades already taken today.

## The checks

- **Stop**: required. Loss at the stop = shares x (entry - stop), against
  `max_loss_per_trade_inr`.
- **Reward:risk**: at least `min_reward_risk`.
- **Day limits**: trades per day, and today's total risk against
  `max_daily_loss_inr` (each trade counts its full max loss).
- **Window**: no new entries before `no_entries_before` (09:30) or after
  `no_entries_after` (14:45), on a weekend or an NSE holiday. A date in a
  year with no holiday list (2027 until NSE publishes it) gets a warning.
- **Size and cash**: order size limits, position cap, cash after the buffer.
- **Asset**: a plain NSE symbol (`INFY`, `M&M`, `BAJAJ-AUTO`); no F&O, margin
  or short sales unless the config allows them.
- Selling what you hold is never blocked by a day limit or the window.

## Steps

1. If the price may have moved since the plan, refresh it first:
   `/nse-alerts` `alerts.py quote SYMBOL --write`.
2. Run `check.py`. Exit 0 means every order passed, 1 means at least one was blocked.
3. Tell the user order by order: the max loss at the stop, reward:risk, and
   how much of today's limits it uses. For a BLOCK, give the reason and the
   fix. Never change a limit yourself.
4. If the order changes in any way, run the check again.

## Example (live, Fri 2026-12-18)

```
PASS  #1 buy INFY 57 shares, entry
          entry 1104.50 (the plan's entry), stop 1095.80, target 1121.90: risk 8.70 a share
          max loss Rs 495.90 (limit Rs 500), reward:risk 2.00 (min 1)
          today before this: 0 of 3 trades, Rs 0 of Rs 1,500 daily loss
```

The same order at 15:00 is blocked (after 14:45), and on 25 Dec it is
blocked: "the market is closed today (NSE holiday: Christmas)".

## Safety

- Education and tooling, not financial advice. A PASS is a rules check, not a recommendation.
- Nothing in this pack places an order. No broker is connected yet: after a
  PASS the user enters the order themselves in their broker app, only if they
  say yes, with the same quantity, stop-loss and target.
- No F&O, margin, leverage or short selling unless the config allows it and the user confirms.
