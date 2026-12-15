import gamelines


def book(key, markets):
    return {"key": key, "title": key, "markets": markets}


def totals(over, under, point):
    return [{"key": "totals", "outcomes": [
        {"name": "Over", "price": over, "point": point},
        {"name": "Under", "price": under, "point": point}]}]


def game(gid, fd_over, fd_under, with_pin=True, soft=5):
    books = [book("fanduel", totals(fd_over, fd_under, 150.0))]
    if with_pin:
        books.append(book("pinnacle", totals(1.91, 1.91, 150.0)))
    for i in range(soft):
        books.append(book(f"soft{i}", totals(1.91, 1.91, 150.0)))
    return {"id": gid, "commence_time": "2030-01-01T00:00:00Z",
            "home_team": "Home U", "away_team": "Away U", "bookmakers": books}


cases = [
    ("A: Pinnacle + 5 books, FanDuel Over 2.05", game("a", 2.05, 1.77)),
    ("B: no Pinnacle, 5 books, FanDuel Over 2.07", game("b", 2.07, 1.75, with_pin=False)),
    ("C: no Pinnacle, only 3 books", game("c", 2.07, 1.75, with_pin=False, soft=3)),
    ("D: Pinnacle + 5 books, FanDuel Over 2.03", game("d", 2.03, 1.79)),
]
for label, g in cases:
    rows, compared = gamelines.analyze_game(g, "ncaab")
    print(label, "| compared:", compared)
    for r in rows:
        print(f"    {r['ev']:+.1%} {r['pick']} | source: {r['source']} | "
              f"{r['n_cons']} other books | {'small edge' if r['watch'] else 'lead'}")

print("\nExpect:")
print("A: compared 2, then +2.5% Over, source both, 5 other books, lead")
print("B: compared 2, then +3.5% Over, source consensus, 5 other books, lead")
print("C: compared 0, no rows (3 books is too few to trust)")
print("D: compared 2, then +1.5% Over, source both, small edge")