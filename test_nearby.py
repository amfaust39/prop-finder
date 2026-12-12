import props_finder
from props_finder import leads_for_game

props_finder.MIN_BOOKS = 4


def make_book(key, title, line, over, under):
    return {
        "key": key,
        "title": title,
        "markets": [{
            "key": "player_pass_yds",
            "outcomes": [
                {"name": "Over", "description": "Test QB", "point": line, "price": over},
                {"name": "Under", "description": "Test QB", "point": line, "price": under},
            ],
        }],
    }


data = {"bookmakers": [
    make_book("fanduel", "FanDuel", 235.5, 2.10, 1.75),      # the soft price
    make_book("draftkings", "DraftKings", 234.5, 1.91, 1.91),
    make_book("betmgm", "BetMGM", 235.5, 1.91, 1.91),
    make_book("betrivers", "BetRivers", 236.5, 1.91, 1.91),
    make_book("espnbet", "ESPN BET", 235.5, 1.90, 1.92),
    make_book("fanatics", "Fanatics", 234.5, 1.91, 1.91),
]}
game = {"id": "test", "commence_time": "2030-01-01T00:00:00Z"}

for lead in leads_for_game(data, game, "Test Team A @ Test Team B"):
    print(f"{lead['ev']:+.1%} {lead['book']} {lead['side']} {lead['line']} "
          f"({lead['books_used']} other books, {lead['nearby_books']} at nearby lines)")