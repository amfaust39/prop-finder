import sys
from collections import defaultdict
from datetime import datetime, timezone

import requests

import props_explore

SPORTS = {
    "nfl": ("americanfootball_nfl",
            "player_pass_yds_alternate,player_rush_yds_alternate,player_reception_yds_alternate"),
    "nba": ("basketball_nba",
            "player_points_alternate,player_rebounds_alternate,player_assists_alternate"),
}
BOOKS = "fanduel,draftkings,betmgm,williamhill_us,betrivers,espnbet,fanatics,hardrockbet"


def main():
    which = sys.argv[1].lower() if len(sys.argv) > 1 else "nfl"
    if which not in SPORTS:
        print("Use nfl or nba after the file name.")
        return
    sport, markets = SPORTS[which]
    now = datetime.now(timezone.utc)
    events = [e for e in props_explore.get_events(sport)
              if datetime.fromisoformat(e["commence_time"].replace("Z", "+00:00")) > now]
    if not events:
        print("No upcoming games.")
        return
    game = events[0]
    print(f"{game['away_team']} @ {game['home_team']} ({game['commence_time']})")
    r = requests.get(
        f"{props_explore.BASE_URL}/sports/{sport}/events/{game['id']}/odds",
        params={"apiKey": props_explore.API_KEY, "bookmakers": BOOKS, "markets": markets,
                "oddsFormat": "decimal"},
        timeout=30,
    )
    r.raise_for_status()
    props_explore.record_credits(r)
    print("Credits used by this call:", r.headers.get("x-requests-last"),
          "| remaining:", r.headers.get("x-requests-remaining"))
    books = r.json().get("bookmakers", [])
    print("Books that returned alternates:", ", ".join(b["title"] for b in books) or "none")

    for b in books:
        for m in b.get("markets", []):
            per = defaultdict(list)
            sides = set()
            for o in m["outcomes"]:
                per[o.get("description")].append(o)
                sides.add(o["name"])
            counts = sorted(len(v) for v in per.values())
            typical = counts[len(counts) // 2] if counts else 0
            print(f"  {b['title']:14} {m['key']:34} players {len(per):3d} | "
                  f"outcomes per player (typical) {typical} | sides {sorted(sides)}")

    fd = next((b for b in books if b["key"] == "fanduel"), None)
    if not fd:
        print("\nFanDuel returned nothing for these markets.")
        return
    print("\nFanDuel's ladders (first 2 players per market):")
    for m in fd["markets"]:
        per = defaultdict(list)
        for o in m["outcomes"]:
            per[o.get("description")].append(o)
        print(" ", m["key"])
        for name in list(per)[:2]:
            rungs = sorted(per[name], key=lambda o: (o["name"], o.get("point") or 0))
            text = "  ".join(
                f"{o['name'][0]}{o['point']:g} @ {o['price']:.2f}" if o.get("point") is not None
                else f"{o['name']} @ {o['price']:.2f}" for o in rungs)
            print("    " + name + ":", text)
    print("\nDone. Send me everything above.")


main()
