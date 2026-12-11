from fetch_odds import fetch_odds


def remove_vig(odds_list):
    """Take a list of decimal odds, return fair probabilities."""
    implied = [1 / o for o in odds_list]
    total = sum(implied)
    return [p / total for p in implied]


if __name__ == "__main__":
    games = fetch_odds()
    for game in games[:3]:
        pinnacle = next(
            (b for b in game["bookmakers"] if b["key"] == "pinnacle"), None
        )
        if pinnacle is None:
            continue
        outcomes = pinnacle["markets"][0]["outcomes"]
        names = [o["name"] for o in outcomes]
        prices = [o["price"] for o in outcomes]
        fair = remove_vig(prices)

        print(f"\n{game['away_team']} @ {game['home_team']}")
        for name, price, p in zip(names, prices, fair):
            print(f"  {name}: odds {price} -> fair chance {p:.1%}, fair odds {1/p:.2f}")
            