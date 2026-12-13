import json

sample = {
    "updated": "sample data",
    "lines": [
        {"game": "Kansas City Chiefs @ Cincinnati Bengals", "event_id": "s1",
         "commence": "2030-01-01T18:00:00Z", "player": "Patrick Mahomes",
         "market": "pass_yds", "market_key": "player_pass_yds", "line": 250.5,
         "book": "FanDuel", "over_odds": 1.91, "under_odds": 1.91,
         "fair_over": 0.5, "books_used": 4},
        {"game": "Kansas City Chiefs @ Cincinnati Bengals", "event_id": "s1",
         "commence": "2030-01-01T18:00:00Z", "player": "Nobody Real",
         "market": "pass_yds", "market_key": "player_pass_yds", "line": 200.5,
         "book": "FanDuel", "over_odds": 1.91, "under_odds": 1.91,
         "fair_over": None, "books_used": 0},
    ],
}
with open("board_nfl.json", "w") as f:
    json.dump(sample, f)
print("Sample board saved. Open http://localhost:8000/board")