---
name: nse-news
description: >-
  NSE News Monitor. Tracks news on every Indian stock you watch and flags
  what moves it: Google News India headlines that name the company, NSE's
  own corporate filings (results, board outcomes, orders, director changes,
  credit ratings, fund raising), board meetings coming up to consider
  results, and how far each stock is from yesterday's close. Shows only what
  is new since the last check, newest first, in IST, tags each item (results,
  analyst, deal, capital, orders, people, regulatory, risk, macro) and never
  repeats one. Use when the user says "any news on INFY", "why is this
  moving", "what's the news on my watchlist", "morning briefing", "pre-market
  news", "monitor the news", "did anything break", "check NSE filings", "any
  announcements", "when are the results", or after /nse-scanner finds setups.
argument-hint: "[--symbols SYM ...] [--hours N] [--all]"
---

# nse-news

The News Monitor answers "what is moving this stock, and is anything coming
that could?" before you trade it. It reads three free sources and shows only
what you have not seen yet.

`${CLAUDE_SKILL_DIR}` below is this skill's folder (where this SKILL.md lives).
On Windows use `python` if `python3` is not found.

```bash
python3 "${CLAUDE_SKILL_DIR}/news.py"                                # watchlist + plan + portfolio symbols
python3 "${CLAUDE_SKILL_DIR}/news.py" --symbols INFY TCS "M&M"
python3 "${CLAUDE_SKILL_DIR}/news.py" --symbols INFY --all --hours 72  # seen items too, 3 days back
python3 "${CLAUDE_SKILL_DIR}/news.py" --no-headlines                 # NSE filings and meetings only
python3 "${CLAUDE_SKILL_DIR}/news.py" --json                         # everything, with links
```

Flags: `--hours 48`, `--all`, `--no-nse`, `--no-headlines`, `--no-moves`,
`--move-pct 3`, `--now "2026-12-18 21:50"` (IST), `--dry-run` (do not mark
items as seen), `--offline DIR`. Exit 0 when something new showed, 1 when
nothing did, 2 when there were no symbols.

## Sources

| source | what | how |
| --- | --- | --- |
| Google News India RSS | headlines | one request per symbol, `"<company name>" share`; a headline is kept only if its title names the company (full name, its distinctive first word such as Infosys or Kotak, or the symbol) |
| NSE announcements RSS | the company's own filings | one request for all stocks (about the last day), matched by company name |
| NSE board meetings RSS | meetings announced, and why | kept in the state file, so a results date stays known after it leaves the feed |
| Yahoo chart (SYMBOL.NS) | today's move vs yesterday's close | flagged MOVING at 3 % |

Company names come from `trader/universe.txt` (nse-scanner) or NSE's equity
list, cached for two weeks. NSE's announcement feed only holds about one day,
so run this at least once a day to catch every filing.

## What it reads and writes

| file | what |
| --- | --- |
| `trader/watchlist.json`, `trader/plan.json`, `trader/portfolio.json` | your symbols, when `--symbols` is not given |
| `trader/universe.txt` | company names (optional) |
| `trader/state/news.json` | what you have seen (30 days), company names, upcoming board meetings |

## Reading the output

- `!` marks an important filing: results, board outcome, resignation,
  director change, credit rating, acquisition, scheme, default, buyback,
  bonus, split, dividend, orders.
- `RESULTS in N days: board meets DATE (SYM)` appears when a board meeting on
  results is 7 days away or less. Results days move prices hard. A day trade
  is flat by 15:10, so it is not held into the numbers, but expect wide ranges
  and fast moves that day.
- Text output leaves out the long Google links; `--json` has every link.

## Steps

1. Run it for the symbol the user is looking at, or with no flags for the
   watchlist, plan and holdings.
2. Tell the user, per symbol: the move today, any results meeting coming, the
   important filings, then the main headline themes in a line or two. Do not
   read out every headline.
3. If a filing matters (results, a resignation, a rating change), open the
   PDF link before drawing conclusions. Headlines are leads, not facts.
4. Then `/nse-entry` for the stock the user picks.

## Example (live, Fri 2026-12-18)

```
KOTAKBANK  Rs 520.85 +0.38% vs yesterday's close Rs 518.90 at 15:39 IST
  2026-12-18 21:38 IST  IKS         NSE filing       Options to purchase securities: Inventurus Knowledge Solutions Limited has informed ...
  2026-12-18 20:54 IST  KOTAKBANK   The Economic Tim Kotak Mahindra Bank gets RBI nod to acquire up to 9.99% stake in IndusInd Bank
      tags: deal, regulatory
! 2026-12-18 15:03 IST  UTIAMC      NSE filing       Board Meeting Intimation: ... Board Meeting to be held on 21-Jan-2027 to consider and approve the Quarterly Unaudited Financial results ...
```

## Safety

- Education and tooling, not financial advice. News is not a signal to buy or sell.
- Nothing in this pack places an order. No broker is connected yet: nse-budget
  writes the proposed order and nse-risk checks it, and the user enters it
  themselves in their broker app, only if they say yes.
- Google News and Yahoo are free, unofficial and can lag or change. NSE's feeds
  are official but only cover about the last day.
