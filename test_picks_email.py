import emailer

board = {
    "updated": "sample data",
    "rows": [{
        "label": "Strong lean", "order": 4030, "player": "Sample Player", "side": "Over",
        "line": 44.5, "market": "reception_yds", "price": 1.877, "book": "FanDuel",
        "l10_hits": 8, "l10_n": 10, "season_hits": 7, "season_n": 9, "avg10": 54.9,
        "def_rank": 24, "def_of": 32, "injury": None,
        "teammates": ["Example Teammate (WR, Out)"],
        "game": "Kansas City Chiefs @ Cincinnati Bengals",
        "commence": "2030-01-01T18:00:00Z",
    }],
}
print(emailer.send_picks(board))