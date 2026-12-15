import json
import os
import time
import unicodedata
from collections import Counter
from datetime import datetime

import requests


def season_label(back=0):
    now = datetime.now()
    start = (now.year if now.month >= 10 else now.year - 1) - back
    return f"{start}-{str(start + 1)[-2:]}"


def norm(name):
    s = unicodedata.normalize("NFKD", name or "")
    s = "".join(c for c in s if not unicodedata.combining(c))
    s = s.lower().replace(".", "").replace("'", "").replace("-", " ")
    parts = [p for p in s.split() if p not in ("jr", "sr", "ii", "iii", "iv", "v")]
    return " ".join(parts)


def parse_date(s):
    for fmt in ("%Y-%m-%d", "%b %d, %Y", "%Y-%m-%dT%H:%M:%S"):
        try:
            return datetime.strptime(s, fmt)
        except ValueError:
            pass
    return datetime.min


def fetch_log(season, **extra):
    from nba_api.stats.endpoints import leaguegamelog
    start = time.time()
    data = leaguegamelog.LeagueGameLog(
        player_or_team_abbreviation="P",
        season=season,
        season_type_all_star="Regular Season",
        timeout=120,
        **extra,
    ).get_normalized_dict()
    rows = data.get("LeagueGameLog")
    if rows is None:
        keys = list(data.keys())
        rows = data[keys[0]] if keys else []
        print("  (the dataset has a different name:", keys, ")")
    return rows, time.time() - start


def check_logs():
    season = season_label()
    print(f"=== 1. Game log for {season} (one request for all players) ===")
    rows, secs = fetch_log(season)
    print(f"Rows: {len(rows)}   Time: {secs:.0f}s")
    if len(rows) == 1000:
        print("Exactly 1000 rows looks like a limit. Retrying with a bigger counter...")
        rows, secs = fetch_log(season, counter=100000)
        print(f"Rows now: {len(rows)}   Time: {secs:.0f}s")
    if not rows:
        print("No rows came back.")
        return None

    print("Columns:", ", ".join(rows[0].keys()))
    keep = ("PLAYER_NAME", "TEAM_ABBREVIATION", "GAME_DATE", "MATCHUP", "MIN", "PTS", "REB", "AST")
    print("Sample row:", {k: rows[0].get(k) for k in keep})
    dates = sorted({parse_date(r["GAME_DATE"]) for r in rows})
    print(f"Date range: {dates[0].date()} to {dates[-1].date()} ({len(dates)} game days)")
    print("Players:", len({r["PLAYER_ID"] for r in rows}))
    print("MIN is a", type(rows[0].get("MIN")).__name__)

    mine = [r for r in rows if norm(r["PLAYER_NAME"]) == "anthony davis"]
    mine.sort(key=lambda r: parse_date(r["GAME_DATE"]), reverse=True)
    print("\nAnthony Davis, newest first.")
    print("From earlier: Dec 6 = 4 AST, Dec 3 = 4, Nov 30 = 7, Nov 24 = 1, Nov 22 = 1")
    for r in mine[:8]:
        print("  ", r["GAME_DATE"], r["MATCHUP"], "MIN", r["MIN"], "PTS", r["PTS"],
              "REB", r["REB"], "AST", r["AST"])

    try:
        prev, secs = fetch_log(season_label(1))
        print(f"\nPrevious season ({season_label(1)}): {len(prev)} rows, {secs:.0f}s")
    except Exception as e:
        print("\nPrevious season failed:", repr(e))
    return rows


def check_injuries():
    print("=== 2. ESPN NBA injury list ===")
    url = "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/injuries"
    r = requests.get(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=30)
    print("HTTP status:", r.status_code)
    data = r.json()
    print("Top-level keys:", list(data.keys()))
    teams = data.get("injuries", [])
    print("Teams listed:", len(teams))
    statuses = Counter()
    total = 0
    for t in teams:
        for item in t.get("injuries", []):
            statuses[item.get("status")] += 1
            total += 1
    print("Injury entries:", total, dict(statuses))
    for t in teams:
        if t.get("injuries"):
            print("Team keys:", list(t.keys()))
            print("One entry (cut short):")
            print(json.dumps(t["injuries"][0], indent=1)[:1500])
            break


def check_names(rows):
    print("=== 3. Do FanDuel's player names match the game log? ===")
    path = "board_nba.json"
    if not os.path.exists(path):
        print("No board_nba.json yet. Start the app, choose NBA, Search 2 games, Refresh odds,")
        print("then run this test again.")
        return
    with open(path) as f:
        saved = json.load(f)
    lines = saved.get("lines", [])
    print("Lines saved:", len(lines), dict(Counter(l["market"] for l in lines)))
    names = sorted({l["player"] for l in lines})
    known = {norm(r["PLAYER_NAME"]) for r in rows}
    missing = [n for n in names if norm(n) not in known]
    print(f"Players: {len(names)}   matched: {len(names) - len(missing)}   unmatched: {len(missing)}")
    if missing:
        print("Unmatched names:", ", ".join(missing))


if __name__ == "__main__":
    rows = None
    try:
        rows = check_logs()
    except Exception as e:
        print("Game log check FAILED:", repr(e))
    print()
    try:
        check_injuries()
    except Exception as e:
        print("Injury check FAILED:", repr(e))
    print()
    if rows:
        check_names(rows)
    print("\nDone. Send me everything above.")