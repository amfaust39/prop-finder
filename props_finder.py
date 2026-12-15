from collections import defaultdict
from statistics import NormalDist, median

import config
from props_explore import get_events, get_props
from value_finder import US_BOOKS
from vig import remove_vig

# The app switches these depending on the league you pick.
SPORT = config.LEAGUES["nba"]["sport"]
MARKETS = config.LEAGUES["nba"]["markets"]
MIN_BOOKS = config.LEAGUES["nba"].get("min_books", config.MIN_BOOKS)

MAX_GAMES = config.MAX_GAMES
MIN_EDGE = config.MIN_EDGE
MAX_EDGE = config.MAX_EDGE
WATCH_EDGE = getattr(config, "WATCH_EDGE", config.MIN_EDGE)
NEARBY = getattr(config, "NEARBY", {})
NEARBY_MAX_SHIFT = getattr(config, "NEARBY_MAX_SHIFT", 0.0)

ND = NormalDist()


def upcoming_events(events):
    """Drop games that have already started (they cost credits and give no pregame lines)."""
    from datetime import datetime, timezone
    now = datetime.now(timezone.utc)
    keep = []
    for e in events:
        try:
            start = datetime.fromisoformat(e["commence_time"].replace("Z", "+00:00"))
        except (KeyError, ValueError):
            continue
        if start > now:
            keep.append(e)
    return keep


def upcoming_events(events):
    """Drop games that have already started (they cost credits and give no pregame lines)."""
    from datetime import datetime, timezone
    now = datetime.now(timezone.utc)
    keep = []
    for e in events:
        try:
            start = datetime.fromisoformat(e["commence_time"].replace("Z", "+00:00"))
        except (KeyError, ValueError):
            continue
        if start > now:
            keep.append(e)
    return keep
LAST_BOARD = []   # every line at your books from the latest refresh


def clamp(p):
    return min(max(p, 0.001), 0.999)


def is_mine(title):
    mine = getattr(config, "MY_BOOKS", [])
    return (not mine) or title in mine


def build_entries(books):
    """books: {title: {line: {"Over": price, "Under": price}}}
    -> list of (title, line, fair_over_probability, prices). Only two-sided prices count."""
    entries = []
    for title, lines in books.items():
        for line, prices in lines.items():
            if "Over" not in prices or "Under" not in prices:
                continue
            total = 1 / prices["Over"] + 1 / prices["Under"]
            if total < 1.01:   # a real book always has a fee built in
                continue
            over_p, _ = remove_vig([prices["Over"], prices["Under"]])
            entries.append((title, line, over_p, prices))
    return entries


def leads_for_game(data, game, matchup, board=None):
    results = []

    # (market, player) -> book -> line -> {"Over": price, "Under": price}
    groups = defaultdict(lambda: defaultdict(lambda: defaultdict(dict)))
    for book in data["bookmakers"]:
        if book["key"] not in US_BOOKS:
            continue
        for market in book["markets"]:
            for o in market["outcomes"]:
                point = o.get("point")
                if point is None:
                    continue
                groups[(market["key"], o["description"])][book["title"]][float(point)][o["name"]] = o["price"]

    for (market, player), books in groups.items():
        entries = build_entries(books)
        cv = NEARBY.get(market)

        for title, line, _p, prices in entries:
            sigma = cv * line if cv else None
            tol = NEARBY_MAX_SHIFT * sigma if sigma else 0.0

            # one estimate per OTHER book: its closest usable line, shifted onto this line
            others = {}
            for t2, line2, p2, _ in entries:
                if t2 == title:
                    continue
                d = abs(line2 - line)
                if d > tol + 1e-9:
                    continue
                if d < 1e-9:
                    adj = p2
                else:
                    adj = ND.cdf(ND.inv_cdf(clamp(p2)) + (line2 - line) / sigma)
                if t2 not in others or d < others[t2][0]:
                    others[t2] = (d, adj)

            # keep every line at your books for the hit-rate board
            if board is not None and is_mine(title):
                board.append(
                    {
                        "game": matchup,
                        "event_id": game["id"],
                        "commence": game["commence_time"],
                        "player": player,
                        "market": market.replace("player_", ""),
                        "market_key": market,
                        "line": line,
                        "book": title,
                        "over_odds": prices["Over"],
                        "under_odds": prices["Under"],
                        "fair_over": median(a for _, a in others.values()) if len(others) >= 2 else None,
                        "books_used": len(others),
                    }
                )

            if len(others) < MIN_BOOKS:
                continue

            fair_over = median(a for _, a in others.values())
            nearby = sum(1 for d, _ in others.values() if d > 1e-9)
            fair = {"Over": fair_over, "Under": 1 - fair_over}

            for side, price in prices.items():
                ev = fair[side] * price - 1
                if WATCH_EDGE <= ev <= MAX_EDGE:
                    results.append(
                        {
                            "game": matchup,
                            "event_id": game["id"],
                            "commence": game["commence_time"],
                            "player": player,
                            "market": market.replace("player_", ""),
                            "market_key": market,
                            "side": side,
                            "line": line,
                            "book": title,
                            "odds": price,
                            "fair_odds": 1 / fair[side],
                            "books_used": len(others),
                            "nearby_books": nearby,
                            "watch": ev < MIN_EDGE,
                            "ev": ev,
                        }
                    )
    return results


def find_prop_bets():
    global LAST_BOARD
    results = []
    board = []
    events = upcoming_events(get_events(SPORT))[:MAX_GAMES]

    for game in events:
        data = get_props(SPORT, game["id"], MARKETS)
        matchup = f"{game['away_team']} @ {game['home_team']}"
        results.extend(leads_for_game(data, game, matchup, board))

    LAST_BOARD = board

    # drop any prop where both Over and Under were flagged (books disagree too much)
    sides_seen = defaultdict(set)
    for r in results:
        sides_seen[(r["game"], r["player"], r["market"])].add(r["side"])
    results = [
        r for r in results
        if len(sides_seen[(r["game"], r["player"], r["market"])]) == 1
    ]
    return sorted(results, key=lambda x: x["ev"], reverse=True)


if __name__ == "__main__":
    bets = find_prop_bets()
    if not bets:
        print("\nNo prop bets passed the safety checks right now.")
    for b in bets[:25]:
        tag = " (small edge)" if b["watch"] else ""
        print(
            f"{b['ev']:+.1%}{tag} | {b['player']} {b['side']} {b['line']} {b['market']} "
            f"@ {b['odds']} on {b['book']} (fair {b['fair_odds']:.2f}, "
            f"{b['books_used']} other books, {b['nearby_books']} nearby) | {b['game']}"
        )