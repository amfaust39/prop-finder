import time
from collections import defaultdict
from datetime import datetime, timedelta, timezone

import hitrate_nba
import settle

now = datetime.now(timezone.utc)

# Test 1: a game you already know the answer to (Anthony Davis, Dec 6: 4 assists)
leg = {"league": "nba", "player": "Anthony Davis", "market": "assists", "side": "Over",
       "line": 2.5, "commence": "2026-12-06T20:00:00Z", "game": ""}
start = time.time()
print("Test 1:", settle.settle_leg(leg, now, {"nba": {}, "nfl": {}}))
print(f"Looked up in {time.time() - start:.1f} seconds (expect WON, he had 4)")

# Test 2: find a game one player sat out, to check the "didn't play" rule
rows, note = hitrate_nba.load_league_log(hitrate_nba.season_label(), 24)
team_dates = defaultdict(set)
player_dates = defaultdict(set)
player_team = {}
for r in rows:
    d = hitrate_nba.parse_date(r["GAME_DATE"]).date()
    team_dates[r["TEAM_ABBREVIATION"]].add(d)
    player_dates[r["PLAYER_NAME"]].add(d)
    player_team[r["PLAYER_NAME"]] = r["TEAM_ABBREVIATION"]

cutoff = (now - timedelta(days=3)).date()
found = None
for name, dates in player_dates.items():
    if len(dates) >= 15:
        missed = sorted(d for d in team_dates[player_team[name]] - dates if d <= cutoff)
        if missed:
            found = (name, missed[-1])
            break

if found:
    name, day = found
    leg = {"league": "nba", "player": name, "market": "points", "side": "Over",
           "line": 10.5, "commence": f"{day}T20:00:00Z", "game": ""}
    print("\nTest 2:", name, "missed his team's game on", day)
    print("Result:", settle.settle_leg(leg, now, {"nba": {}, "nfl": {}}))
    print("(expect a PUSH saying he didn't play. A traded player can show a false example.)")
else:
    print("\nTest 2: no player with a recently missed game was found.")