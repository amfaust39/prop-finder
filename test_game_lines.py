import os
import sys
from datetime import datetime, timezone

import requests
from dotenv import load_dotenv

load_dotenv()
API_KEY = os.getenv("ODDS_API_KEY")

SPORTS = {"ncaab": "basketball_ncaab", "nba": "basketball_nba", "nfl": "americanfootball_nfl"}
MARKETS = ("h2h", "spreads", "totals")


def fetch(sport):
    r = requests.get(
        f"https://api.the-odds-api.com/v4/sports/{sport}/odds",
        params={
            "apiKey": API_KEY,
            "bookmakers": "fanduel,pinnacle",
            "markets": ",".join(MARKETS),
            "oddsFormat": "decimal",
        },
        timeout=30,
    )
    r.raise_for_status()
    print(f"Credits used by this call: {r.headers.get('x-requests-last')} | "
          f"remaining: {r.headers.get('x-requests-remaining')}")
    return r.json()


def book_market(game, book_key, market_key):
    for b in game.get("bookmakers", []):
        if b["key"] == book_key:
            for m in b.get("markets", []):
                if m["key"] == market_key:
                    return m["outcomes"]
    return None


def fair_probs(outcomes):
    inv = [1 / o["price"] for o in outcomes]
    total = sum(inv)
    return {o["name"]: i / total for o, i in zip(outcomes, inv)}


def compare(game, market):
    """FanDuel prices on the same line as Pinnacle, with the edge against Pinnacle's fair price."""
    fd = book_market(game, "fanduel", market)
    pin = book_market(game, "pinnacle", market)
    if not fd or not pin or len(pin) != 2:
        return []
    fair = fair_probs(pin)
    pin_points = {o["name"]: o.get("point") for o in pin}
    out = []
    for o in fd:
        name = o["name"]
        if name not in fair or o.get("point") != pin_points.get(name):
            continue
        out.append((fair[name] * o["price"] - 1, name, o.get("point"), o["price"]))
    return out


def point_gap(game, market):
    key = game["home_team"] if market == "spreads" else "Over"
    fd = book_market(game, "fanduel", market)
    pin = book_market(game, "pinnacle", market)
    if not fd or not pin:
        return None
    a = next((o.get("point") for o in fd if o["name"] == key), None)
    b = next((o.get("point") for o in pin if o["name"] == key), None)
    if a is None or b is None:
        return None
    return abs(a - b)


def line_text(game, book, market):
    outs = book_market(game, book, market)
    if not outs:
        return "-"
    key = "Over" if market == "totals" else game["home_team"]
    o = next((x for x in outs if x["name"] == key), None)
    if not o:
        return "-"
    if market == "spreads" and o.get("point") is not None:
        return f"{o['point']:+g} @ {o['price']:.2f}"
    if market == "totals" and o.get("point") is not None:
        return f"o{o['point']:g} @ {o['price']:.2f}"
    return f"{o['price']:.2f}"


def main():
    which = sys.argv[1].lower() if len(sys.argv) > 1 else "ncaab"
    if which not in SPORTS:
        print("Use one of:", ", ".join(SPORTS))
        return
    games = fetch(SPORTS[which])
    now = datetime.now(timezone.utc)

    def start(g):
        return datetime.fromisoformat(g["commence_time"].replace("Z", "+00:00"))

    upcoming = [g for g in games if start(g) > now]
    print(f"Games returned: {len(games)} | already started: {len(games) - len(upcoming)} "
          f"| upcoming: {len(upcoming)}")
    if not upcoming:
        return
    first = min(start(g) for g in upcoming).astimezone().strftime("%a %I:%M %p")
    last = max(start(g) for g in upcoming).astimezone().strftime("%a %b %d %I:%M %p")
    print(f"Upcoming games run from {first} to {last}\n")

    print("Coverage (upcoming games):")
    for m in MARKETS:
        fd = sum(1 for g in upcoming if book_market(g, "fanduel", m))
        pin = sum(1 for g in upcoming if book_market(g, "pinnacle", m))
        both = sum(1 for g in upcoming if book_market(g, "fanduel", m) and book_market(g, "pinnacle", m))
        print(f"  {m:8} FanDuel {fd} | Pinnacle {pin} | both {both}")

    print("\nHow often FanDuel's number matches Pinnacle's:")
    for m in ("spreads", "totals"):
        gaps = [x for x in (point_gap(g, m) for g in upcoming) if x is not None]
        if not gaps:
            print(f"  {m}: nothing to compare")
            continue
        print(f"  {m}: {len(gaps)} games | same number: {sum(1 for x in gaps if x == 0)} "
              f"| off by 0.5 or less: {sum(1 for x in gaps if 0 < x <= 0.5)} "
              f"| off by up to 1: {sum(1 for x in gaps if 0.5 < x <= 1)} "
              f"| off by more than 1: {sum(1 for x in gaps if x > 1)}")

    found = []
    for g in upcoming:
        for m in MARKETS:
            for ev, name, point, price in compare(g, m):
                found.append((ev, g, m, name, point, price))
    found.sort(key=lambda f: f[0], reverse=True)
    print(f"\nFanDuel prices comparable to Pinnacle (same line): {len(found)}")
    for t in (0.01, 0.02, 0.03, 0.05, 0.08):
        print(f"  edge of {t:.0%} or more: {sum(1 for f in found if f[0] >= t)}")
    print("Top 10:")
    for ev, g, m, name, point, price in found[:10]:
        pt = f" {point:g}" if point is not None else ""
        print(f"  {ev:+.1%} {m} {name}{pt} @ {price:.2f} | {g['away_team']} @ {g['home_team']}")

    print("\nSample games (FanDuel | Pinnacle):")
    for g in sorted(upcoming, key=start)[:5]:
        when = start(g).astimezone().strftime("%a %I:%M %p")
        print(f"{g['away_team']} @ {g['home_team']} ({when})")
        for m in MARKETS:
            print(f"   {m:8} {line_text(g, 'fanduel', m):16} | {line_text(g, 'pinnacle', m)}")

    print("\nDone. Send me everything above.")


main()