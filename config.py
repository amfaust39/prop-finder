# All the settings for the prop finder live here.

# Sportsbooks you actually use. Leads show only these books.
# Use the name exactly as it appears on the page. Leave the list empty to show every book.
MY_BOOKS = ["FanDuel"]

# Which props to search for each league.
# Each extra prop type costs 1 more credit per game.
LEAGUES = {
    "nba": {
        "sport": "basketball_nba",
        "markets": "player_points,player_rebounds,player_assists",
    },
    "nfl": {
        "sport": "americanfootball_nfl",
        "markets": "player_pass_yds,player_rush_yds,player_reception_yds",
    },
}

MAX_GAMES = 5      # games checked per refresh (costs 1 credit per prop type per game)
MIN_BOOKS = 5      # other books needed on the exact same line to trust the fair price
MIN_EDGE = 0.03    # ignore anything below +3%
MAX_EDGE = 0.08    # ignore anything above +8% (almost always bad data)