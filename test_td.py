import sys
from collections import defaultdict
from datetime import datetime, timezone

import requests

import props_explore

SPORT = "americanfootball_nfl"
MARKETS = "player_anytime_td,player_1st_td"
BOOKS = "fanduel,draftkings,betmgm,williamhill_us,betrivers,espnbet,fanatics,hardrockbet"


def main():
    now = datetime.now(timezone.utc)
    events = [e for e in props_explore.get_events(SPORT)
              if datetime.fromisoformat(e["commence_time"].replace("Z", "+00:00")) > now]
    if not events:
        print("No upcoming games.")
        return
    game = events[0]
    print(f"{game['away_team']} @ {game['home_team']} ({game['commence_time']})")
    r = requests.get(
        f"{props_explore.BASE_URL}/sports/{SPORT}/events/{game['id']}/odds",
        params={"apiKey": props_explore.API_KEY, "bookmakers": BOOKS, "markets": MARKETS,
                "oddsFormat": "decimal"},
        timeout=30,
    )
    r.raise_for_status()
    props_explore.record_credits(r)
    print("Credits used by this call:", r.headers.get("x-requests-last"),
          "| remaining:", r.headers.get("x-requests-remaining"))
    books = r.json().get("bookmakers", [])
    print("Books that returned TD markets:", ", ".join(b["title"] for b in books) or "none")

    for b in books:
        for m in b.get("markets", []):
            names = {o["name"] for o in m["outcomes"]}
            players = {o.get("description") or o["name"] for o in m["outcomes"]}
            total = sum(1 / o["price"] for o in m["outcomes"] if o["name"] in ("Yes", "Over") or len(names) > 2)
            print(f"  {b['title']:14} {m['key']:20} outcomes {len(m['outcomes']):3d} | players {len(players):3d} | "
                  f"names {sorted(names)[:4]} | sum of implied chances {total:.2f}")

    fd = next((b for b in books if b["key"] == "fanduel"), None)
    if not fd:
        print("\nFanDuel returned nothing for these markets.")
        return
    for m in fd["markets"]:
        print(f"\nFanDuel {m['key']} (first 12 outcomes):")
        for o in m["outcomes"][:12]:
            print("   ", {k: o[k] for k in o if k in ("name", "description", "price", "point")})
    print("\nDone. Send me everything above.")


main()