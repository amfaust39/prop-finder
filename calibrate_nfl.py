import statistics
from collections import defaultdict

import stats_nfl

TESTS = {
    "player_pass_yds": ("passing_yards", {"QB"}, 100),
    "player_rush_yds": ("rushing_yards", {"RB", "FB", "HB"}, 25),
    "player_reception_yds": ("receiving_yards", {"WR", "TE", "RB"}, 20),
}

season = stats_nfl.current_season()
rows = []
for s in (season, season - 1):
    try:
        rows += stats_nfl.load_season(s)
    except Exception as e:
        print(f"Could not load {s}: {e}")

print("Paste these into NEARBY in config.py if they differ a lot:")
for market, (col, positions, min_avg) in TESTS.items():
    by_player = defaultdict(list)
    for r in rows:
        if r.get("position") in positions and r.get(col) is not None:
            by_player[r.get("player_id")].append(float(r[col]))
    cvs = []
    for values in by_player.values():
        if len(values) >= 8:
            mean = statistics.mean(values)
            if mean >= min_avg:
                cvs.append(statistics.pstdev(values) / mean)
    if cvs:
        print(f'    "{market}": {statistics.median(cvs):.2f},   # {len(cvs)} players')
    else:
        print(f"    {market}: not enough data")