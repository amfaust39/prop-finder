import json
import os
import time

import requests
from dotenv import load_dotenv

load_dotenv()
API_KEY = os.getenv("ODDS_API_KEY")
BASE_URL = "https://api.the-odds-api.com/v4"
CREDITS_FILE = "credits.json"


def record_credits(response):
    """Save the credit balance the odds service reports in its response headers."""
    remaining = response.headers.get("x-requests-remaining")
    if remaining is None:
        return
    try:
        with open(CREDITS_FILE, "w") as f:
            json.dump(
                {
                    "remaining": int(float(remaining)),
                    "checked": time.strftime("%Y-%m-%d %H:%M"),
                },
                f,
            )
    except (OSError, ValueError):
        pass


def get_events(sport):
    """List upcoming games. This call costs no credits."""
    r = requests.get(
        f"{BASE_URL}/sports/{sport}/events",
        params={"apiKey": API_KEY},
        timeout=15,
    )
    r.raise_for_status()
    record_credits(r)
    return r.json()


def get_props(sport, event_id, markets, regions="us"):
    """Get player props for ONE game."""
    r = requests.get(
        f"{BASE_URL}/sports/{sport}/events/{event_id}/odds",
        params={
            "apiKey": API_KEY,
            "regions": regions,
            "markets": markets,
            "oddsFormat": "decimal",
        },
        timeout=15,
    )
    r.raise_for_status()
    record_credits(r)
    print("Credits remaining:", r.headers.get("x-requests-remaining"))
    return r.json()


if __name__ == "__main__":
    sport = "basketball_nba"      # for NFL use "americanfootball_nfl"
    market = "player_points"      # for NFL try "player_pass_yds"

    events = get_events(sport)
    if not events:
        print("No upcoming games found for this sport.")
    else:
        game = events[0]
        print(f"\n{game['away_team']} @ {game['home_team']}")
        data = get_props(sport, game["id"], market)

        for book in data["bookmakers"]:
            if not book["markets"]:
                continue
            print(f"\n{book['title']}")
            for o in book["markets"][0]["outcomes"][:4]:
                print(f"  {o['description']} {o['name']} {o.get('point')} @ {o['price']}")