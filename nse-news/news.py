#!/usr/bin/env python3
"""News monitor for nse-news (Indian stocks on NSE). Standard library only.

Watches headlines and NSE company filings for the stocks you watch or hold,
prints only what is new since the last check, newest first, in IST, with how
far each stock has moved today and any board meeting coming up to consider
results.

    python3 news.py                                    # watchlist + plan + portfolio symbols
    python3 news.py --symbols INFY TCS "M&M"
    python3 news.py --symbols INFY --all --hours 72    # everything in 3 days, seen or not
    python3 news.py --no-nse                           # headlines only
    python3 news.py --no-moves                         # skip the price line per symbol

Your symbols, when --symbols is not given: every hit in trader/watchlist.json
(nse-scanner), the symbol in trader/plan.json (nse-exit) and the positions in
trader/portfolio.json.

Sources:
  - Google News India RSS, one request per symbol, searched by the company's
    name ("Infosys" share, last N days):
    https://news.google.com/rss/search?q=...&hl=en-IN&gl=IN&ceid=IN:en
  - NSE's corporate announcements RSS, one request for every stock (about
    the last day of filings: results, board outcomes, orders, director
    changes, credit ratings, ...), matched to your symbols by company name:
    https://nsearchives.nseindia.com/content/RSS/Online_announcements.xml
  - NSE's board meetings RSS: meetings companies have announced, kept in the
    state file so a results date stays known after it leaves the feed:
    https://nsearchives.nseindia.com/content/RSS/Board_Meetings.xml
  - The move: Yahoo Finance's chart (SYMBOL.NS, unofficial, can lag), the
    last price against yesterday's close.
  - Company names: trader/universe.txt (nse-scanner universe), else NSE's
    EQUITY_L.csv, cached in the state file.

State: trader/state/news.json remembers what you have seen (30 days), so an
item shows once. Offline: --offline DIR reads gnews-<SYM>.xml,
nse-announcements.xml, nse-board-meetings.xml, chart-<SYM>.json and
EQUITY_L.csv from DIR. The tests use it.

Headlines are leads, not facts: open the story before acting, and treat
nothing here as advice.
"""

import argparse
import csv
import datetime as _dt
import email.utils
import gzip
import hashlib
import io
import json
import math
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

GNEWS = "https://news.google.com/rss/search?q=%s&hl=en-IN&gl=IN&ceid=IN:en"
CHART = "https://%s.finance.yahoo.com/v8/finance/chart/%s?range=1d&interval=5m"
NSE_ANN = "https://nsearchives.nseindia.com/content/RSS/Online_announcements.xml"
NSE_BM = "https://nsearchives.nseindia.com/content/RSS/Board_Meetings.xml"
NSE_LIST = "https://archives.nseindia.com/content/equities/EQUITY_L.csv"
UA = "Mozilla/5.0 (compatible; nse-news/1.0)"   # NSE's feed server ignores longer bot names
IST = _dt.timedelta(hours=5, minutes=30)
KEEP_DAYS = 30
NAMES_DAYS = 14         # re-read NSE's equity list after this many days
MOVE_PCT = 3.0          # a stock this far from yesterday's close is flagged as moving
RESULTS_AHEAD_DAYS = 7  # flag a results board meeting this close
# A first word this common says nothing on its own: "Tata" or "Federal" alone is not the company.
GENERIC_FIRST = {"india", "indian", "bharat", "hindustan", "state", "national", "federal", "central", "union",
                 "united", "general", "global", "new", "first", "great", "tata", "bajaj", "adani", "aditya",
                 "birla", "godrej", "mahanagar", "jindal", "reliance", "larsen", "power", "bank", "steel",
                 "capital", "finance", "home", "life", "south", "north", "east", "west", "asian", "jammu"}
PLAIN = {"\u20b9": "Rs ", "\u2018": "'", "\u2019": "'", "\u201c": '"', "\u201d": '"', "\u2013": "-",
         "\u2014": "-", "\u2026": "...", "\u00a0": " "}

KEYWORDS = [
    ("results", r"\bresults?\b|\bQ[1-4]\b|\bquarterly\b|\bprofit\b|\brevenue\b|\bEBITDA\b|\bearnings\b|\bguidance\b"),
    ("analyst", r"\bupgrade[sd]?\b|\bdowngrade[sd]?\b|target price|price target|\bbuy rating\b|\bsell rating\b"
                r"|\boverweight\b|\bunderweight\b|\boutperform\b|\bunderperform\b|\bbrokerage\b"),
    ("deal", r"\bacqui(?:re|res|red|sition)\b|\bmerger\b|\bamalgamation\b|\bdemerger\b|\bstake\b|\btakeover\b"
             r"|\bblock deal\b|\bbulk deal\b|\bQIP\b|\bOFS\b"),
    ("capital", r"\bdividend\b|\bbuyback\b|\bbonus\b|\bstock split\b|\bsplit\b|\brights issue\b|\brecord date\b"
                r"|\bfund ?raising\b|\bpreferential\b"),
    ("orders", r"\border(?:s)? (?:win|worth|from)\b|\bbag(?:s|ged)\b|\bcontract\b|\bLoA\b|\bletter of award\b"),
    ("people", r"\bCEO\b|\bCFO\b|\bMD\b|\bresign|\bsteps down\b|\bappoint|\bKMP\b"),
    ("regulatory", r"\bSEBI\b|\bRBI\b|\bCCI\b|\bNCLT\b|\bUSFDA\b|\bUS FDA\b|\bwarning letter\b|\bapproval\b|\bpenalty\b"),
    ("risk", r"\bdefault\b|\binsolvency\b|\bfraud\b|\braid\b|\bsearch(?:es)? by\b|\bdelist|\bsuspen|\bpledge\b"
             r"|\bcredit rating\b|\bdowngrad"),
    ("macro", r"\brepo rate\b|\bMPC\b|\binflation\b|\bCPI\b|\bGDP\b|\bFIIs?\b|\bFPIs?\b|\bDIIs?\b|\bBudget\b"
              r"|\btariffs?\b|\bcrude\b|\brupee\b"),
]
IMPORTANT = re.compile(
    r"financial result|outcome of board meeting|resignation|change in director|credit rating|acquisition"
    r"|amalgamation|scheme of arrangement|default|insolvency|fraud|delisting|suspension|buy ?back|bonus"
    r"|split|dividend|search|raid|penalt|order|award of", re.I)


class NewsError(Exception):
    pass


# ---------------------------------------------------------------- time, symbols, names

def to_ist(utc):
    """Aware or naive UTC -> naive IST wall-clock time (UTC+5:30, no daylight saving)."""
    if utc.tzinfo is not None:
        utc = utc.astimezone(_dt.timezone.utc)
    return utc.replace(tzinfo=None) + IST


def ist_text_to_utc(text):
    """NSE's '18-Dec-2026 21:38:15' (IST) -> aware UTC, or None."""
    text = (text or "").strip()
    for fmt in ("%d-%b-%Y %H:%M:%S", "%d-%b-%Y %H:%M", "%d-%b-%Y"):
        try:
            local = _dt.datetime.strptime(text, fmt)
        except ValueError:
            continue
        return (local - IST).replace(tzinfo=_dt.timezone.utc)
    return None


def nse_symbol(sym):
    """'reliance', 'RELIANCE.NS' -> 'RELIANCE': our symbols are plain NSE symbols."""
    s = str(sym or "").strip().upper()
    return s[:-3] if s.endswith(".NS") else s


def norm_name(name):
    """'The Federal Bank  Limited' and 'Federal Bank Ltd.' -> 'federal bank'."""
    s = " %s " % str(name or "").lower().replace("&", " and ")
    s = re.sub(r"[^a-z0-9 ]+", " ", s)
    s = re.sub(r"^\s*the\s+", " ", s)
    s = re.sub(r"\s+(limited|ltd)\s*$", " ", s)
    return " ".join(s.split())


def short_name(name):
    """'Mahindra & Mahindra Limited' -> 'Mahindra & Mahindra', 'The Federal Bank Limited' ->
    'Federal Bank' (for searching and matching the news)."""
    s = " ".join(str(name or "").split())
    s = re.sub(r"^The\s+", "", s, flags=re.I)
    return re.sub(r"\s+(Limited|Ltd\.?)$", "", s, flags=re.I).strip()


# ---------------------------------------------------------------- inputs

def load_json(path):
    if path and os.path.isfile(path):
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    return None


def watch_from_files(portfolio="trader/portfolio.json", watchlist="trader/watchlist.json",
                     plan="trader/plan.json"):
    """[SYMBOL, ...]: the scanner's hits, the planned trade and your holdings."""
    out = []
    for h in (load_json(watchlist) or {}).get("hits", []):
        out.append(h.get("symbol") or h.get("ticker"))
    out.append((load_json(plan) or {}).get("symbol"))
    for p in (load_json(portfolio) or {}).get("positions", []):
        out.append(p.get("ticker") or p.get("symbol"))
    seen = []
    for s in out:
        s = nse_symbol(s)
        if s and s not in seen:
            seen.append(s)
    return seen


def names_from_universe(path):
    out = {}
    if path and os.path.isfile(path):
        with open(path, encoding="utf-8") as fh:
            for ln in fh:
                if "|" in ln:
                    sym, name = ln.rstrip("\n").split("|", 1)
                    out[nse_symbol(sym)] = name.strip()
    return out


def names_from_equity_list(text):
    rows = list(csv.reader(io.StringIO(text.lstrip("\ufeff"))))
    if not rows:
        raise NewsError("NSE's equity list is empty")
    hdr = [h.strip().upper() for h in rows[0]]
    if "SYMBOL" not in hdr or "NAME OF COMPANY" not in hdr:
        raise NewsError("not NSE's equity list")
    i, j = hdr.index("SYMBOL"), hdr.index("NAME OF COMPANY")
    return {nse_symbol(r[i]): " ".join(r[j].split()) for r in rows[1:] if len(r) > max(i, j)}


def company_names(fetcher, state, now, universe="trader/universe.txt"):
    """{SYMBOL: company name}: the scanner's universe, else NSE's list (cached two weeks)."""
    names = names_from_universe(universe)
    if names:
        return names
    cache = state.get("names") or {}
    fresh = cache.get("at", "") >= (now - _dt.timedelta(days=NAMES_DAYS)).isoformat()
    if cache.get("names") and fresh and not fetcher.offline:
        return cache["names"]
    names = names_from_equity_list(fetcher.get(NSE_LIST, "EQUITY_L.csv").decode("utf-8", "replace"))
    state["names"] = {"at": now.isoformat(), "names": names}
    return names


# ---------------------------------------------------------------- fetching

class Fetcher(object):
    def __init__(self, offline=None, pause=0.3):
        self.offline = offline
        self.pause = pause
        self._last = 0.0

    def get(self, url, name):
        if self.offline:
            path = os.path.join(self.offline, name)
            if not os.path.isfile(path):
                raise NewsError("offline: no file %s" % path)
            with open(path, "rb") as fh:
                return fh.read()
        gap = time.time() - self._last
        if gap < self.pause:
            time.sleep(self.pause - gap)
        self._last = time.time()
        req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Encoding": "gzip"})
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                data = resp.read()
                if resp.headers.get("Content-Encoding") == "gzip":
                    data = gzip.decompress(data)
                return data
        except urllib.error.HTTPError as exc:
            raise NewsError("HTTP %s for %s" % (exc.code, url.split("?")[0]))
        except (urllib.error.URLError, OSError) as exc:
            raise NewsError("could not reach %s: %s" % (url.split("?")[0], getattr(exc, "reason", exc)))


def gnews_url(name, hours):
    days = max(1, int(math.ceil(hours / 24.0)))
    return GNEWS % urllib.parse.quote('"%s" share when:%dd' % (short_name(name), days))


# ---------------------------------------------------------------- parsing

def _xml(data, what):
    try:
        return ET.fromstring(data)
    except ET.ParseError as exc:
        raise NewsError("%s is not valid XML: %s" % (what, exc))


def parse_time(value):
    """RFC 822 (RSS) or ISO 8601 -> aware UTC datetime, or None."""
    value = (value or "").strip()
    if not value:
        return None
    try:
        d = email.utils.parsedate_to_datetime(value)
    except (TypeError, ValueError, IndexError):
        d = None
    if d is None:
        try:
            d = _dt.datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
    if d.tzinfo is None:
        d = d.replace(tzinfo=_dt.timezone.utc)
    return d.astimezone(_dt.timezone.utc)


def name_patterns(sym, name, loose=True):
    """What a headline must say to be about this company: its name, its first word when
    that word is distinctive (Infosys, Kotak, Mahindra), or the NSE symbol itself."""
    pats = [re.compile(r"(?<![A-Za-z0-9&])%s(?![A-Za-z0-9&])" % re.escape(sym))]
    nm = short_name(name)
    if nm:
        pats.append(re.compile(r"(?i)\b%s\b" % re.escape(nm).replace(r"\ ", r"[\s-]+")))
        first = re.split(r"[\s&.-]+", nm)[0]
        if loose and len(first) >= 5 and first.lower() not in GENERIC_FIRST:
            pats.append(re.compile(r"(?i)\b%s\b" % re.escape(first)))
    return pats


def relevant(title, sym, name):
    return any(rx.search(title or "") for rx in name_patterns(sym, name))


def parse_gnews(data, sym):
    """Google News RSS -> headline items. 'Title - Publisher' loses the ' - Publisher'."""
    out = []
    for it in _xml(data, "Google News for %s" % sym).iter("item"):
        title = (it.findtext("title") or "").strip()
        source = (it.findtext("source") or "").strip()
        if source and title.endswith(" - " + source):
            title = title[:-len(source) - 3].rstrip()
        link = (it.findtext("link") or "").strip()
        guid = (it.findtext("guid") or link).strip()
        out.append({"id": "gn:" + guid, "source": source or "Google News", "kind": "headline",
                    "symbol": sym, "title": title, "summary": "", "link": link,
                    "time": parse_time(it.findtext("pubDate"))})
    return out


def match_symbol(company, link, by_name, watch):
    """An NSE feed item -> one of your symbols, by company name, else by the PDF's file prefix."""
    sym = by_name.get(norm_name(company))
    if sym in watch:
        return sym
    m = re.search(r"/corporate/([A-Za-z0-9&-]+?)_", link or "")
    if m and nse_symbol(m.group(1)) in watch:
        return nse_symbol(m.group(1))
    return None


def parse_announcements(data, by_name, watch):
    """NSE Online_announcements RSS -> filing items for your symbols only."""
    out = []
    for it in _xml(data, "NSE announcements").iter("item"):
        company = " ".join((it.findtext("title") or "").split())
        link = (it.findtext("link") or "").strip()
        sym = match_symbol(company, link, by_name, watch)
        if not sym:
            continue
        desc = " ".join((it.findtext("description") or "").split())
        subject = ""
        m = re.search(r"\|\s*SUBJECT:\s*(.*)$", desc)
        if m:
            subject, desc = m.group(1).strip(), desc[:m.start()].strip()
        out.append({"id": "nse:" + link, "source": "NSE filing", "kind": "filing", "symbol": sym,
                    "title": "%s: %s" % (subject or "Announcement", desc or company),
                    "subject": subject, "summary": desc, "link": link,
                    "important": bool(IMPORTANT.search(subject + " " + desc)),
                    "time": ist_text_to_utc(it.findtext("pubDate"))})
    return out


def parse_board_meetings(data, by_name, watch):
    """NSE Board_Meetings RSS -> [{symbol, date, purpose}] for your symbols."""
    out = []
    for it in _xml(data, "NSE board meetings").iter("item"):
        company = " ".join((it.findtext("title") or "").split())
        sym = match_symbol(company, it.findtext("link"), by_name, watch)
        if not sym:
            continue
        desc = " ".join((it.findtext("description") or "").split())
        m = re.search(r"Meeting Date:\s*(\d{1,2}-[A-Za-z]{3}-\d{4})", desc)
        if not m:
            continue
        day = ist_text_to_utc(m.group(1))
        purpose = desc.split("|")[0].strip()
        if purpose.lower() == "board meeting intimation":   # says nothing about why
            purpose = ""
        out.append({"symbol": sym, "date": (day + IST).date().isoformat(), "purpose": purpose})
    return out


def merge_meetings(state, meetings, today):
    """Keep announced meetings in the state (purposes merged per day); drop past ones."""
    book = state.setdefault("meetings", {})
    for m in meetings:
        purposes = book.setdefault(m["symbol"], {}).setdefault(m["date"], [])
        if m["purpose"] and m["purpose"] not in purposes:
            purposes.append(m["purpose"])
    for sym in list(book):
        book[sym] = {d: p for d, p in book[sym].items() if d >= today.isoformat()}
        if not book[sym]:
            del book[sym]
    return book


def results_ahead(book, watch, today, days=RESULTS_AHEAD_DAYS):
    """[(symbol, date, days_away, purposes)] for meetings on results within `days`."""
    out = []
    for sym in watch:
        for d, purposes in sorted((book.get(sym) or {}).items()):
            away = (_dt.date.fromisoformat(d) - today).days
            if 0 <= away <= days and any(re.search(r"result", p, re.I) for p in purposes):
                out.append((sym, d, away, purposes))
    return out


def parse_chart(data, sym):
    """Yahoo chart JSON -> {"symbol", "price", "prev_close", "pct", "time"} or raise."""
    try:
        doc = json.loads(data.decode("utf-8") if isinstance(data, bytes) else data)
        meta = doc["chart"]["result"][0]["meta"]
    except (ValueError, KeyError, IndexError, TypeError):
        raise NewsError("chart for %s is not usable" % sym)
    price = meta.get("regularMarketPrice")
    prev = meta.get("chartPreviousClose") or meta.get("previousClose")
    if not price or not prev:
        raise NewsError("chart for %s has no price" % sym)
    when = meta.get("regularMarketTime")
    return {"symbol": sym, "price": round(float(price), 2), "prev_close": round(float(prev), 2),
            "pct": round((float(price) / float(prev) - 1) * 100, 2),
            "time": _dt.datetime.fromtimestamp(when, _dt.timezone.utc) if when else None}


def collect_moves(fetcher, watch, errors):
    out = []
    for s in watch:
        ysym = urllib.parse.quote(s + ".NS", safe=".-")
        name = "chart-%s.json" % s
        try:
            try:
                data = fetcher.get(CHART % ("query2", ysym), name)
            except NewsError as exc:
                if fetcher.offline or not re.search(r"HTTP (429|5\d\d)", str(exc)):
                    raise
                data = fetcher.get(CHART % ("query1", ysym), name)
            out.append(parse_chart(data, s))
        except NewsError as exc:
            if not (fetcher.offline and "no file" in str(exc)):
                errors.append("price for %s: %s" % (s, exc))
    return out


# ---------------------------------------------------------------- tagging and state

def mention_patterns(watch, names):
    """Strict: the full name or the symbol (Kotak Mahindra Bank is not M&M news)."""
    return {s: name_patterns(s, names.get(s, ""), loose=False) for s in watch}


def tag(items, watch, names):
    """Which of your symbols each item touches, and what kind of news it is."""
    pats = mention_patterns(watch, names)
    for it in items:
        hay = "%s %s %s" % (it["title"], it.get("subject") or "", it.get("summary") or "")
        touches = {it["symbol"]}
        for s, rxs in pats.items():
            if any(rx.search(hay) for rx in rxs):
                touches.add(s)
        it["touches"] = sorted(touches)
        it["tags"] = [label for label, rx in KEYWORDS if re.search(rx, hay, re.I)]
    return items


def dedupe(items):
    """One item per story: same id, or same link, or same title the same day."""
    seen, out = {}, []
    for it in items:
        keys = [it["id"], it["link"],
                "%s|%s" % (re.sub(r"\W+", " ", it["title"].lower()).strip(),
                           it["time"].date() if it["time"] else "")]
        hit = next((seen[k] for k in keys if k and k in seen), None)
        if hit is not None:
            hit["touches"] = sorted(set(hit["touches"]) | set(it.get("touches", [])))
            continue
        for k in keys:
            if k:
                seen[k] = it
        out.append(it)
    return out


def fingerprint(it):
    return hashlib.sha1(it["id"].encode("utf-8")).hexdigest()[:16]


def select(items, state, now, hours=48, show_all=False):
    """Items within the window; only unseen ones unless show_all."""
    seen = state.setdefault("seen", {})
    cutoff = now - _dt.timedelta(hours=hours)
    ahead = now + _dt.timedelta(minutes=10)  # a pinned --now: nothing from after it
    out = []
    for it in items:
        if it["time"] is not None and (it["time"] < cutoff or it["time"] > ahead):
            continue
        it["new"] = fingerprint(it) not in seen
        if it["new"] or show_all:
            out.append(it)
    out.sort(key=lambda i: (i["time"] or now), reverse=True)
    return out


def remember(items, state, now):
    seen = state.setdefault("seen", {})
    stamp = now.isoformat()
    for it in items:
        seen.setdefault(fingerprint(it), stamp)
    cutoff = (now - _dt.timedelta(days=KEEP_DAYS)).isoformat()
    state["seen"] = {k: v for k, v in seen.items() if v >= cutoff}
    state["last_check"] = stamp


# ---------------------------------------------------------------- the check

def collect(fetcher, watch, names, state, now, hours, headlines=True, nse=True, errors=None):
    errors = [] if errors is None else errors
    items = []
    if headlines:
        for s in watch:
            if not names.get(s):
                errors.append("no company name for %s: is it an NSE symbol?" % s)
                continue
            try:
                got = parse_gnews(fetcher.get(gnews_url(names[s], hours), "gnews-%s.xml" % s), s)
                items += [it for it in got if relevant(it["title"], s, names[s])]
            except NewsError as exc:
                if not (fetcher.offline and "no file" in str(exc)):
                    errors.append("headlines for %s: %s" % (s, exc))
    meetings = []
    if nse:
        by_name = {}
        for s, n in names.items():
            by_name.setdefault(norm_name(n), s)
        try:
            items += parse_announcements(fetcher.get(NSE_ANN, "nse-announcements.xml"), by_name, watch)
        except NewsError as exc:
            errors.append("NSE announcements: %s" % exc)
        try:
            meetings = parse_board_meetings(fetcher.get(NSE_BM, "nse-board-meetings.xml"), by_name, watch)
        except NewsError as exc:
            errors.append("NSE board meetings: %s" % exc)
    merge_meetings(state, meetings, to_ist(now).date())
    return items


def render_moves(moves, move_pct=MOVE_PCT):
    out = []
    for m in moves:
        flag = "MOVING" if abs(m["pct"]) >= move_pct else ""
        when = (" at %s IST" % to_ist(m["time"]).strftime("%H:%M")) if m.get("time") else ""
        out.append("%-10s Rs %s %+.2f%% vs yesterday's close Rs %s%s  %s" % (
            m["symbol"], "{:,.2f}".format(m["price"]), m["pct"], "{:,.2f}".format(m["prev_close"]),
            when, flag))
    return out


def render(items, errors, now, moves=None, ahead=None, move_pct=MOVE_PCT):
    out = render_moves(moves or [], move_pct)
    for sym, d, away, purposes in ahead or []:
        out.append("RESULTS %s: board meets %s (%s) to consider %s. Results days move prices hard; "
                   "a day trade is flat by 15:10, but expect wide ranges that day."
                   % ("TODAY" if away == 0 else "in %d day%s" % (away, "" if away == 1 else "s"),
                      d, sym, "; ".join(purposes)))
    if out:
        out.append("")
    if not items:
        out.append("Nothing new.")
    for it in items:
        when = to_ist(it["time"]).strftime("%Y-%m-%d %H:%M IST") if it["time"] else "time unknown"
        mark = "!" if it.get("important") else " "
        who = ",".join(it["touches"]) or it["symbol"]
        out.append("%s %s  %-11s %-16s %s" % (mark, when, who, it["source"][:16], it["title"]))
        extra = []
        if it["tags"]:
            extra.append("tags: " + ", ".join(it["tags"]))
        if it["kind"] == "filing":
            extra.append(it["link"])          # the filing's PDF; headline links are in --json
        if extra:
            out.append("      " + "  ".join(extra))
    for e in errors:
        out.append("note: %s" % e)
    out.append("Checked %s. Headlines are leads, not facts; open the story or the filing before acting "
               "(links: --json). Not financial advice." % to_ist(now).strftime("%Y-%m-%d %H:%M IST"))
    return "\n".join(out) + "\n"


def plain(text):
    """Rs for the rupee sign and straight quotes, so any console can print it."""
    for a, b in PLAIN.items():
        text = text.replace(a, b)
    return text


def _json_ready(items):
    out = []
    for it in items:
        d = dict(it)
        d["time"] = it["time"].isoformat() if it["time"] else None
        out.append(d)
    return out


def main(argv=None):
    try:
        sys.stdout.reconfigure(errors="replace")   # headlines carry Rs signs; old consoles cannot print them
    except (AttributeError, ValueError):
        pass
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--symbols", "--tickers", nargs="*", help="default: watchlist + plan + portfolio")
    ap.add_argument("--portfolio", default="trader/portfolio.json")
    ap.add_argument("--watchlist", default="trader/watchlist.json")
    ap.add_argument("--plan", default="trader/plan.json")
    ap.add_argument("--universe", default="trader/universe.txt", help="SYMBOL|Name list for company names")
    ap.add_argument("--state", default="trader/state/news.json")
    ap.add_argument("--hours", type=float, default=48, help="ignore items older than this")
    ap.add_argument("--all", action="store_true", help="show seen items too")
    ap.add_argument("--no-nse", action="store_true", help="headlines only, no NSE filings or meetings")
    ap.add_argument("--no-headlines", action="store_true", help="NSE filings and meetings only")
    ap.add_argument("--no-moves", action="store_true", help="skip the price line per symbol")
    ap.add_argument("--move-pct", type=float, default=MOVE_PCT, help="flag a move this big (percent)")
    ap.add_argument("--offline", metavar="DIR")
    ap.add_argument("--now", help="ISO time, for reproducible runs (no offset = IST)")
    ap.add_argument("--dry-run", action="store_true", help="do not update the state file")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)

    if args.symbols:
        watch = []
        for s in args.symbols:
            s = nse_symbol(s)
            if s and s not in watch:
                watch.append(s)
    else:
        watch = watch_from_files(args.portfolio, args.watchlist, args.plan)
    if not watch:
        print("news: no symbols. Pass --symbols, or run /nse-scanner first (it writes "
              "trader/watchlist.json).", file=sys.stderr)
        return 2
    if args.now:
        now = parse_time(args.now) if re.search(r"(Z|[+-]\d\d:?\d\d)$", args.now.strip()) else None
        if now is None:
            try:
                now = (_dt.datetime.fromisoformat(args.now.strip()) - IST).replace(tzinfo=_dt.timezone.utc)
            except ValueError:
                print('news: --now wants a time like "2026-12-18 10:15" (IST)', file=sys.stderr)
                return 2
    else:
        now = _dt.datetime.now(_dt.timezone.utc)
    state = load_json(args.state) or {}
    errors = []
    fetcher = Fetcher(offline=args.offline)
    try:
        names = company_names(fetcher, state, now, args.universe)
    except NewsError as exc:
        names = {}
        errors.append("company names: %s (headlines and filings need them)" % exc)
    items = collect(fetcher, watch, names, state, now, args.hours, headlines=not args.no_headlines,
                    nse=not args.no_nse, errors=errors)
    items = dedupe(tag(items, watch, names))
    shown = select(items, state, now, hours=args.hours, show_all=args.all)
    ahead = results_ahead(state.get("meetings") or {}, watch, to_ist(now).date())
    moves = [] if args.no_moves else collect_moves(fetcher, watch, errors)
    if args.json:
        mv = [dict(m, time=m["time"].isoformat() if m.get("time") else None,
                   moving=abs(m["pct"]) >= args.move_pct) for m in moves]
        print(json.dumps({"checked": now.isoformat(), "moves": mv, "items": _json_ready(shown),
                          "results_ahead": [{"symbol": s, "date": d, "days_away": a, "purposes": p}
                                            for s, d, a, p in ahead],
                          "notes": errors}, indent=2))
    else:
        sys.stdout.write(plain(render(shown, errors, now, moves, ahead, args.move_pct)))
    if not args.dry_run:
        remember(items, state, now)
        folder = os.path.dirname(args.state)
        if folder:
            os.makedirs(folder, exist_ok=True)
        with open(args.state, "w", encoding="utf-8") as fh:
            json.dump(state, fh, indent=2)
            fh.write("\n")
    return 0 if any(i["new"] for i in shown) else 1


if __name__ == "__main__":
    sys.exit(main())
