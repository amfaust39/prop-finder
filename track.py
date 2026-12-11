import csv
import os
import sys
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from statistics import median

from props_explore import get_props
from value_finder import US_BOOKS
from vig import remove_vig

HISTORY_FILE = "history.csv"
CLOSING_FILE = "closing.csv"
SPORTS = {"nba": "basketball_nba", "nfl": "americanfootball_nfl"}
CLOSING_FIELDS = ["key", "closed_at", "status", "close_prob", "close_books"]
MIN_CLOSE_BOOKS = 3   # books needed on the exact line to trust the closing price


def parse_time(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def bet_key(r):
    return "|".join(
        [r["event_id"], r["player"], r["market_key"], r["side"], str(r["line"]), r["book"]]
    )


def load_bets():
    """Read history.csv. A bet seen on several refreshes counts once (first sighting)."""
    bets = {}
    if not os.path.exists(HISTORY_FILE):
        return bets
    with open(HISTORY_FILE, newline="") as f:
        reader = csv.DictReader(f)
        if "event_id" not in (reader.fieldnames or []):
            print("history.csv is in the old format, so there is nothing to track yet.")
            print("Click Refresh odds in the page once, then try again.")
            return bets
        for r in reader:
            bets.setdefault(bet_key(r), r)
    return bets

def load_closing():
    closed = {}
    if os.path.exists(CLOSING_FILE):
        with open(CLOSING_FILE, newline="") as f:
            for r in csv.DictReader(f):
                closed[r["key"]] = r
    return closed


def build_groups(data):
    groups = defaultdict(dict)
    for book in data["bookmakers"]:
        if book["key"] not in US_BOOKS:
            continue
        for market in book["markets"]:
            for o in market["outcomes"]:
                if o.get("point") is None:
                    continue
                key = (market["key"], o["description"], float(o["point"]))
                groups[key].setdefault(book["title"], {})[o["name"]] = o["price"]
    return groups


def closing_prob(groups, r):
    books = groups.get((r["market_key"], r["player"], float(r["line"])), {})
    overs = []
    for prices in books.values():
        if "Over" in prices and "Under" in prices:
            over_p, _ = remove_vig([prices["Over"], prices["Under"]])
            overs.append(over_p)
    if len(overs) < MIN_CLOSE_BOOKS:
        return None, len(overs)
    p_over = median(overs)
    return (p_over if r["side"] == "Over" else 1 - p_over), len(overs)


def run_close(window_minutes):
    bets = load_bets()
    closed = load_closing()
    now = datetime.now(timezone.utc)

    due = []
    for key, r in bets.items():
        if key in closed:
            continue
        start = parse_time(r["commence"])
        if now < start <= now + timedelta(minutes=window_minutes):
            due.append((key, r))

    if not due:
        print(f"No logged bets have a game starting in the next {window_minutes} minutes.")
        print("Nothing was pulled, so no credits were used.")
        return

    by_event = defaultdict(list)
    for key, r in due:
        by_event[(r["league"], r["event_id"])].append((key, r))

    new_file = not os.path.exists(CLOSING_FILE)
    with open(CLOSING_FILE, "a", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=CLOSING_FIELDS)
        if new_file:
            writer.writeheader()
        for (league, event_id), items in by_event.items():
            markets = sorted({r["market_key"] for _, r in items})
            try:
                data = get_props(SPORTS[league], event_id, ",".join(markets))
            except Exception as e:
                print(f"Could not pull {items[0][1]['game']}: {e}")
                continue
            groups = build_groups(data)
            stamp = now.strftime("%Y-%m-%d %H:%M:%S")
            for key, r in items:
                p, n = closing_prob(groups, r)
                if p is None:
                    writer.writerow({"key": key, "closed_at": stamp, "status": "no_close",
                                     "close_prob": "", "close_books": n})
                    print(f"  {r['player']} {r['side']} {r['line']}: line moved or too few books")
                else:
                    writer.writerow({"key": key, "closed_at": stamp, "status": "ok",
                                     "close_prob": p, "close_books": n})
                    print(f"  {r['player']} {r['side']} {r['line']}: closing price recorded")
    print("\nDone. Run 'python track.py report' to see how your leads did.")


def run_report():
    bets = load_bets()
    closed = load_closing()
    now = datetime.now(timezone.utc)

    rows = []
    pending = missed = unusable = 0
    for key, r in bets.items():
        c = closed.get(key)
        if c is None:
            if parse_time(r["commence"]) > now:
                pending += 1
            else:
                missed += 1
            continue
        if c["status"] != "ok":
            unusable += 1
            continue
        p = float(c["close_prob"])
        clv = float(r["odds"]) * p - 1
        rows.append((clv, r, p))

    print(f"Logged bets (counted once each): {len(bets)}")
    print(f"  Waiting for their game to start: {pending}")
    print(f"  Game started before a closing price was pulled: {missed}")
    print(f"  Line moved or too few books at close: {unusable}")
    print(f"  Measured: {len(rows)}")

    if not rows:
        print("\nNothing measured yet. Run 'python track.py close' shortly before tip-off.")
        return

    rows.sort(key=lambda x: x[0], reverse=True)
    beat = sum(1 for clv, _, _ in rows if clv > 0)
    avg = sum(clv for clv, _, _ in rows) / len(rows)
    print(f"\nBeat the closing price: {beat} of {len(rows)} ({beat / len(rows):.0%})")
    print(f"Average value vs. closing price: {avg:+.1%}")
    if len(rows) < 100:
        print("(Fewer than 100 measured bets. Treat this as a first impression, not a verdict.)")

    print("\nEach bet (value if you compare your price to the closing fair price):")
    for clv, r, p in rows:
        print(
            f"  {clv:+.1%} | {r['player']} {r['side']} {r['line']} {r['market']} "
            f"@ {r['odds']} on {r['book']} (closing fair odds {1 / p:.2f})"
        )


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "close":
        minutes = int(sys.argv[2]) if len(sys.argv) > 2 else 45
        run_close(minutes)
    elif cmd == "report":
        run_report()
    else:
        print("Usage:")
        print("  python track.py close     (run 15-40 minutes before games start)")
        print("  python track.py report    (see how your leads did)")