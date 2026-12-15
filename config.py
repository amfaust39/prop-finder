# All the settings for the prop finder live here.

# Sportsbooks you actually use. Leads show only these books.
# Use the name exactly as it appears on the page. Leave the list empty to show every book.
MY_BOOKS = ["FanDuel"]

# Which props to search for each league.
# Each extra prop type costs 1 more credit per game.
# min_books = how many OTHER books must price a prop before a lead is trusted.
LEAGUES = {
    "nba": {
        "sport": "basketball_nba",
        "markets": "player_points,player_rebounds,player_assists",
        "min_books": 5,
    },
    "nfl": {
        "sport": "americanfootball_nfl",
        "markets": "player_pass_yds,player_rush_yds,player_reception_yds",
        "min_books": 4,
    },
}

MAX_GAMES = 5      # games checked per refresh (costs 1 credit per prop type per game)
MIN_BOOKS = 5      # used when a league doesn't set its own min_books
MIN_EDGE = 0.03    # leads need at least +3%
MAX_EDGE = 0.08    # ignore anything above +8% (almost always bad data)
WATCH_EDGE = 0.01  # smaller edges from +1% to +3% are kept as "smaller edges"

# Nearby-line matching. Books often post slightly different lines (234.5 vs 235.5).
# For these props, a book's price on a nearby line is shifted onto the lead's line.
# Each number is a rough guess at how spread out the stat is, as a share of the line
# (0.27 means a 250 yard line has a typical swing of about 67 yards).
# Run "python calibrate_nfl.py" to check these against real NFL data.
NEARBY = {
    "player_pass_yds": 0.35,
    "player_rush_yds": 0.62,
    "player_reception_yds": 0.75,
}
NEARBY_MAX_SHIFT = 0.08   # only use lines within this share of that spread (smaller = safer)
# Game lines: which regions of sportsbooks to compare FanDuel against.
# Each region costs 3 credits per refresh. "us,eu" covers the US books plus Pinnacle and many
# European books. Add "us2" and "uk" for even more books (3 more credits each).
LINES_REGIONS = "us,eu"
