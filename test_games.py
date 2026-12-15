from datetime import datetime

from props_explore import get_events

for sport in ("americanfootball_nfl", "basketball_nba"):
    print(sport)
    for e in get_events(sport)[:8]:
        start = datetime.fromisoformat(e["commence_time"].replace("Z", "+00:00")).astimezone()
        print("  ", start.strftime("%a %I:%M %p"), e["away_team"], "@", e["home_team"])