import emailer

rows = [
    {"label": "Strong lean", "order": 4030, "player": "Sample Receiver", "side": "Over",
     "line": 44.5, "market": "reception_yds", "price": 1.877, "book": "FanDuel",
     "l10_hits": 8, "l10_n": 10, "season_hits": 7, "season_n": 9, "avg10": 54.9,
     "def_rank": 24, "def_of": 32, "injury": None, "from_last": 1, "no_stat_games": 3,
     "teammates": ["Example Teammate (WR, Out)"],
     "game": "Kansas City Chiefs @ Cincinnati Bengals", "commence": "2030-01-01T18:00:00Z"},
    {"label": "Lean", "order": 3020, "player": "Sample Back", "side": "Under",
     "line": 29.5, "market": "rush_yds", "price": 1.877, "book": "FanDuel",
     "l10_hits": 8, "l10_n": 10, "season_hits": 4, "season_n": 5, "avg10": 25.1,
     "def_rank": 31, "def_of": 32, "injury": "Questionable (Shoulder)", "from_last": 0,
     "no_stat_games": 0, "teammates": [],
     "game": "Kansas City Chiefs @ Cincinnati Bengals", "commence": "2030-01-01T18:00:00Z"},
    {"label": "Lean", "order": 3018, "player": "Sample Quarterback", "side": "Over",
     "line": 233.5, "market": "pass_yds", "price": 1.877, "book": "FanDuel",
     "l10_hits": 8, "l10_n": 10, "season_hits": 7, "season_n": 9, "avg10": 256.3,
     "def_rank": 24, "def_of": 32, "injury": None, "from_last": 0, "no_stat_games": 0,
     "teammates": [],
     "game": "Chicago Bears @ Miami Dolphins", "commence": "2030-01-01T20:25:00Z"},
]

html = emailer.picks_html(rows, "sample data")
with open("email_preview.html", "w", encoding="utf-8") as f:
    f.write(html)
print("Saved email_preview.html. Double-click it in the bet-finder folder to see the layout.")

if input("Send it to yourself too? (y/n) ").strip().lower() == "y":
    print("Sent to:", emailer.send("Prop Finder sample", emailer.pick_text(1, rows[0]), html))