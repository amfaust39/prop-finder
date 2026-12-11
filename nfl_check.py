from collections import defaultdict

from props_explore import get_events, get_props
from value_finder import US_BOOKS

SPORT = "americanfootball_nfl"
MARKET = "player_pass_yds"
GAME_INDEX = 0   # 0 = the first upcoming game, 1 = the second, and so on


def main():
    events = get_events(SPORT)
    if not events:
        print("No upcoming NFL games found.")
        return

    print("Upcoming NFL games (listing is free):")
    for i, g in enumerate(events[:8]):
        print(f"  {i}: {g['away_team']} @ {g['home_team']}  starts {g['commence_time']} (UTC)")

    game = events[GAME_INDEX]
    print(f"\nChecking: {game['away_team']} @ {game['home_team']}")
    data = get_props(SPORT, game["id"], MARKET)

    books_posting = [
        b["title"] for b in data["bookmakers"]
        if b["key"] in US_BOOKS and b["markets"]
    ]
    print(f"\nUS books with {MARKET} posted: {len(books_posting)}")
    print("  " + ", ".join(books_posting) if books_posting else "  (none)")

    # count how many US books have BOTH Over and Under for each player + line
    lines = defaultdict(dict)
    for b in data["bookmakers"]:
        if b["key"] not in US_BOOKS:
            continue
        for m in b["markets"]:
            for o in m["outcomes"]:
                key = (o["description"], o.get("point"))
                lines[key].setdefault(b["title"], set()).add(o["name"])

    counts = {}
    for key, books in lines.items():
        counts[key] = sum(1 for sides in books.values() if {"Over", "Under"} <= sides)

    total = len(counts)
    enough = sum(1 for c in counts.values() if c >= MIN_BOOKS_NEEDED)
    print(f"\nDifferent player lines found: {total}")
    print(f"Lines posted by {MIN_BOOKS_NEEDED}+ books (enough for our filter): {enough}")

    print("\nMost widely posted lines:")
    for (player, point), c in sorted(counts.items(), key=lambda x: -x[1])[:8]:
        print(f"  {player} {point}: {c} books")


MIN_BOOKS_NEEDED = 6   # 5 other books plus the one being tested

if __name__ == "__main__":
    main()