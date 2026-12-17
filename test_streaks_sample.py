from datetime import date, timedelta
import streaks

today = date(2026, 12, 17)
def mk(vals_reb, mins=34):
    games = []
    d = today - timedelta(days=2 * len(vals_reb))
    for i, v in enumerate(vals_reb):
        games.append((d + timedelta(days=2 * i), {"PTS": 20, "REB": v, "AST": 5, "FG3M": 3, "MIN": mins}, 1 if i >= len(vals_reb) - 20 else 0))
    return {"name": "Big Man", "team": "AAA", "games": games}

players = {
    1: mk([11, 12, 10, 13, 11] * 6 + [10]),                 # long streak of 10+ rebounds
    2: mk([8, 9, 3, 9, 8, 7]),                              # no streak
    3: {"name": "Gone", "team": "BBB", "games": mk([12] * 10)["games"][:5]},
}
players[3]["games"] = [(today - timedelta(days=40 + i), g[1], g[2]) for i, g in enumerate(players[3]["games"])]
rows = streaks.compute(players, streaks.NBA_STATS, 5, 14, today=today)
for r in rows:
    print(r["player"], r["stat"], str(r["k"]) + "+", r["streak"], "games | season", r["season_hits"], "/", r["season_n"],
          "| avg10", r["avg10"], "| crosses seasons", r["crosses_seasons"], "|", r["min_flag"])
print("rows:", len(rows), "(Gone is skipped: last game 40 days ago)")
