from fetch_odds import fetch_odds
from vig import remove_vig

MIN_EDGE = 0.01  # only show bets with at least +1% expected value

US_BOOKS = {
    "draftkings", "fanduel", "betmgm", "betrivers", "williamhill_us",
    "espnbet", "fanatics", "hardrockbet", "bovada", "betonlineag",
    "lowvig", "mybookieag", "betus",
}


def find_value_bets(games):
    results = []
    for game in games:
        pinnacle = next(
            (b for b in game["bookmakers"] if b["key"] == "pinnacle"), None
        )
        if pinnacle is None:
            continue

        outcomes = pinnacle["markets"][0]["outcomes"]
        fair = {
            o["name"]: p
            for o, p in zip(outcomes, remove_vig([o["price"] for o in outcomes]))
        }

        for book in game["bookmakers"]:
            if book["key"] not in US_BOOKS:
                continue
            for o in book["markets"][0]["outcomes"]:
                if o["name"] not in fair:
                    continue
                ev = fair[o["name"]] * o["price"] - 1
                if ev >= MIN_EDGE:
                    results.append(
                        {
                            "game": f"{game['away_team']} @ {game['home_team']}",
                            "book": book["title"],
                            "bet": o["name"],
                            "odds": o["price"],
                            "fair_odds": 1 / fair[o["name"]],
                            "ev": ev,
                        }
                    )
    return sorted(results, key=lambda x: x["ev"], reverse=True)


if __name__ == "__main__":
    games = fetch_odds()
    bets = find_value_bets(games)
    if not bets:
        print("No value bets found right now.")
    for b in bets:
        print(
            f"{b['ev']:+.1%} | {b['bet']} @ {b['odds']} on {b['book']} "
            f"(fair {b['fair_odds']:.2f}) | {b['game']}"
        )