---
name: nse-budget
description: >-
  NSE Budget Manager. Sizes an Indian day trade to your rupee budget and your
  max loss per trade. Reads the plan from nse-exit (entry, stop, target),
  finds the whole shares that fit inside four limits (max loss per trade,
  position cap, max order, cash after your buffer), says which limit decided
  it, and writes ONE bracket order (entry, stop-loss, take-profit) to
  trader/orders.json. A stop too far away for your max loss is a plain
  refusal, not a smaller order. Nothing is placed. Use when the user says
  "how many shares", "size this trade", "how much should I buy", "I have
  Rs 1 lakh", "I only want to risk Rs 500 a trade", "set my rules", "keep 10%
  in cash", or after /nse-exit writes a plan.
argument-hint: "[--write] [--limit [PRICE]]"
---

# nse-budget

The Budget Manager answers one question: how many shares, so that if the
stop is hit you lose no more than you decided. It never places an order.

`${CLAUDE_SKILL_DIR}` below is this skill's folder (where this SKILL.md lives).
On Windows use `python` if `python3` is not found.

```bash
python3 "${CLAUDE_SKILL_DIR}/size.py"                         # trader/plan.json + trader/config.json
python3 "${CLAUDE_SKILL_DIR}/size.py" --write                 # write trader/orders.json
python3 "${CLAUDE_SKILL_DIR}/size.py" --limit --write         # a limit order at the plan's entry
python3 "${CLAUDE_SKILL_DIR}/size.py" --limit 1104.00 --json  # a limit order at 1104.00
```

## What it reads and writes

| file | what |
| --- | --- |
| `trader/config.json` | the rules: copy `config.example.json` from this folder and edit it |
| `trader/plan.json` | the trade: entry, stop, target, setup, flat-by (nse-exit writes it) |
| `trader/prices.json` | optional: a fresh price above the plan's entry means a bigger risk (nse-alerts writes it) |
| `trader/portfolio.json` | optional: `{"cash": 100000, "positions": []}`; its cash caps the size |
| `trader/orders.json` | the one proposed bracket order, with `--write` |

## The rules (trader/config.json)

| key | example | what |
| --- | --- | --- |
| `budget` | 100000 | the money for trading, in rupees |
| `cash_buffer_pct` | 10 | cash kept aside, never used |
| `max_position_pct` | 75 | largest position as a share of the budget |
| `max_order_inr` / `min_order_inr` | 75000 / 500 | order size limits |
| `max_loss_per_trade_inr` | 500 | the most you lose if the stop fills at its price |
| `max_daily_loss_inr` | 1500 | nse-risk stops new trades once today's risk reaches this |
| `max_trades_per_day` | 3 | |
| `min_reward_risk` | 1.0 | |
| `no_entries_before` / `no_entries_after` / `flat_by` | 09:30 / 14:45 / 15:10 | IST |

Sizing is on your own cash: intraday leverage (MIS margin) is not used, so a
loss can never be bigger than the budget allows.

## Steps

1. If there is no `trader/config.json`, ask the user for their budget and max
   loss per trade, copy `config.example.json` and fill those in.
2. Run `size.py --write`. Say the shares, the order value, which limit bound,
   and the max loss at the stop.
3. If it refuses, give the reason and the fix (a closer stop from nse-exit,
   or skip the trade). Never raise a limit yourself.
4. Hand off to `/nse-risk`.

## Example (live, Fri 2026-12-18, Rs 1,00,000 budget, Rs 500 max loss)

```
Limits (whole shares; the smallest one wins):
  max loss      Rs 500 max loss / 8.70 risk a share          57 shares  <- binds
  position cap  75% of Rs 100,000 = Rs 75,000 / 1104.50      67 shares
  max order     Rs 75,000 / 1104.50                          67 shares
  cash          Rs 100,000 minus the Rs 10,000 buffer = Rs 90,000 / 1104.50  81 shares
Size: 57 shares of INFY = Rs 62,956.50 at 1104.50. Max loss at the stop: 57 x 8.70 = Rs 495.90.
```

Brokerage, STT, exchange charges and GST are not in these numbers; on a small
risk they are a noticeable part of it.

## Safety

- Education and tooling, not financial advice.
- Nothing in this pack places an order. No broker is connected yet: the order
  in `trader/orders.json` is a proposal. After nse-risk passes it, the user
  enters it themselves in their broker app, only if they say yes.
- No F&O, margin, leverage or short selling unless the config allows it and the user confirms.
