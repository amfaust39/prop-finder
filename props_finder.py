from collections import defaultdict
from statistics import median

import config
from props_explore import get_events, get_props
from value_finder import US_BOOKS
from vig import remove_vig

# The app switches SPORT and MARKETS depending on the league you pick.
SPORT = config.LEAGUES["nba"]["sport"]
MARKETS = config.LEAGUES["nba"]["markets"]
MAX_GAMES = config.MAX_GAMES
MIN_BOOKS = config.MIN_BOOKS
MIN_EDGE = config.MIN_EDGE
MAX_EDGE = config.MAX_EDGE


def find_prop_bets():
    results = []
    events = get_events(SPORT)[:MAX_GAMES]

    for game in events:
        data = get_props(SPORT, game["id"], MARKETS)
        matchup = f"{game['away_team']} @ {game['home_team']}"

        groups = defaultdict(dict)
        for book in data["bookmakers"]:
            if book["key"] not in US_BOOKS:
                continue
            for market in book["markets"]:
                for o in market["outcomes"]:
                    key = (market["key"], o["description"], o.get("point"))
                    groups[key].setdefault(book["title"], {})[o["name"]] = o["price"]

        for (market, player, point), books in groups.items():
            # fair Over chance from each book, skipping impossible prices
            fair_by_book = {}
            for title, prices in books.items():
                if "Over" in prices and "Under" in prices:
                    total = 1 / prices["Over"] + 1 / prices["Under"]
                    if total < 1.01:   # a real book always has a fee built in
                        continue
                    over_p, _ = remove_vig([prices["Over"], prices["Under"]])
                    fair_by_book[title] = over_p

            for title, prices in books.items():
                # fair price from the OTHER books only
                others = [p for t, p in fair_by_book.items() if t != title]
                if len(others) < MIN_BOOKS:
                    continue
                fair_over = median(others)
                fair = {"Over": fair_over, "Under": 1 - fair_over}

                for side, price in prices.items():
                    if side not in fair:
                        continue
                    ev = fair[side] * price - 1
                    if MIN_EDGE <= ev <= MAX_EDGE:
                        results.append(
                            {
                                "game": matchup,
                                "event_id": game["id"],
                                "commence": game["commence_time"],
                                "player": player,
                                "market": market.replace("player_", ""),
                                "market_key": market,
                                "side": side,
                                "line": point,
                                "book": title,
                                "odds": price,
                                "fair_odds": 1 / fair[side],
                                "books_used": len(others),
                                "ev": ev,
                            }
                        )

    # drop any prop where both Over and Under were flagged
    sides_seen = defaultdict(set)
    for r in results:
        sides_seen[(r["game"], r["player"], r["market"], r["line"])].add(r["side"])
    results = [
        r for r in results
        if len(sides_seen[(r["game"], r["player"], r["market"], r["line"])]) == 1
    ]
    return sorted(results, key=lambda x: x["ev"], reverse=True)


if __name__ == "__main__":
    bets = find_prop_bets()
    if not bets:
        print("\nNo prop bets passed the safety checks right now.")
    for b in bets[:25]:
        print(
            f"{b['ev']:+.1%} | {b['player']} {b['side']} {b['line']} {b['market']} "
            f"@ {b['odds']} on {b['book']} (fair {b['fair_odds']:.2f}, "
            f"{b['books_used']} other books) | {b['game']}"
        )