import gamelines


def book(key, markets):
    return {"key": key, "title": key, "markets": markets}


def mk(key, outcomes):
    return {"key": key, "outcomes": outcomes}


game = {
    "id": "t1", "commence_time": "2030-01-01T00:00:00Z",
    "home_team": "Home U", "away_team": "Away U",
    "bookmakers": [
        book("pinnacle", [
            mk("spreads", [{"name": "Home U", "price": 1.95, "point": -5.0},
                           {"name": "Away U", "price": 1.95, "point": 5.0}]),
            mk("totals", [{"name": "Over", "price": 1.91, "point": 150.0},
                          {"name": "Under", "price": 1.91, "point": 150.0}]),
        ]),
        book("fanduel", [
            mk("spreads", [{"name": "Home U", "price": 1.91, "point": -5.0},
                           {"name": "Away U", "price": 1.95, "point": 6.0}]),
            mk("totals", [{"name": "Over", "price": 1.91, "point": 148.5},
                          {"name": "Under", "price": 1.91, "point": 148.5}]),
        ]),
    ],
}

rows, compared = gamelines.analyze_game(game, "ncaab")
print("Compared:", compared)
for r in rows:
    print(f"{r['ev']:+.1%}", r["pick"], "@", r["odds"], "| adjusted" if r["shifted"] else "| same number")
print("(expect Compared: 4, then Away U +6 at about +4.9% and Over 148.5 at about +3.6%)")

p1, p2 = gamelines.fair_two_way(1 / 1.30, 1 / 3.70)
print(f"Power-method fair chances: {p1:.3f} and {p2:.3f}, adding to {p1 + p2:.3f}")
print("(expect about 0.755 and 0.245, adding to 1.000. An even split would give 0.740 and 0.260.)")