import os
import requests
from dotenv import load_dotenv

load_dotenv()
API_KEY = os.getenv("ODDS_API_KEY")

BASE_URL = "https://api.the-odds-api.com/v4"


def fetch_odds(sport="basketball_nba", regions="us,eu", markets="h2h"):
    url = f"{BASE_URL}/sports/{sport}/odds"
    params = {
        "apiKey": API_KEY,
        "regions": regions,
        "markets": markets,
        "oddsFormat": "decimal",
    }
    r = requests.get(url, params=params, timeout=15)
    r.raise_for_status()
    print("Credits remaining:", r.headers.get("x-requests-remaining"))
    return r.json()


if __name__ == "__main__":
    games = fetch_odds()
    for game in games[:2]:
        print(f"\n{game['away_team']} @ {game['home_team']}")
        for book in game["bookmakers"]:
            outcomes = book["markets"][0]["outcomes"]
            line = ", ".join(f"{o['name']}: {o['price']}" for o in outcomes)
            print(f"  {book['title']}: {line}")
            