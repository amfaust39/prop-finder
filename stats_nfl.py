import json
import sys
import time
from datetime import datetime

CACHE_HOURS = 6

# Our market names -> the column in nflverse weekly stats
STAT_COLUMNS = {
    "pass_yds": "passing_yards",
    "rush_yds": "rushing_yards",
    "reception_yds": "receiving_yards",
    "receptions": "receptions",
    "pass_tds": "passing_tds",
}

# Full team name -> abbreviations nflverse may use
TEAM_ABBRS = {
    "arizona cardinals": ["ARI"], "atlanta falcons": ["ATL"],
    "baltimore ravens": ["BAL"], "buffalo bills": ["BUF"],
    "carolina panthers": ["CAR"], "chicago bears": ["CHI"],
    "cincinnati bengals": ["CIN"], "cleveland browns": ["CLE"],
    "dallas cowboys": ["DAL"], "denver broncos": ["DEN"],
    "detroit lions": ["DET"], "green bay packers": ["GB", "GNB"],
    "houston texans": ["HOU"], "indianapolis colts": ["IND"],
    "jacksonville jaguars": ["JAX", "JAC"], "kansas city chiefs": ["KC", "KAN"],
    "las vegas raiders": ["LV", "LVR"], "los angeles chargers": ["LAC"],
    "los angeles rams": ["LA", "LAR"], "miami dolphins": ["MIA"],
    "minnesota vikings": ["MIN"], "new england patriots": ["NE", "NWE"],
    "new orleans saints": ["NO", "NOR"], "new york giants": ["NYG"],
    "new york jets": ["NYJ"], "philadelphia eagles": ["PHI"],
    "pittsburgh steelers": ["PIT"], "san francisco 49ers": ["SF", "SFO"],
    "seattle seahawks": ["SEA"], "tampa bay buccaneers": ["TB", "TAM"],
    "tennessee titans": ["TEN"], "washington commanders": ["WAS", "WSH"],
}

KEEP = [
    "player_id", "player_name", "player_display_name", "team", "recent_team",
    "opponent_team", "season", "week", "season_type",
] + sorted(set(STAT_COLUMNS.values()))

_cache = {}


def current_season():
    """NFL season year. A season starts in September and playoffs run into February."""
    now = datetime.now()
    return now.year if now.month >= 9 else now.year - 1


def load_season(season):
    """All weekly player rows for one season. Kept in memory for a few hours."""
    entry = _cache.get(season)
    if entry and time.time() - entry["time"] < CACHE_HOURS * 3600:
        return entry["rows"]
    import nflreadpy as nfl
    df = nfl.load_player_stats(seasons=[season])
    rows = [{k: r.get(k) for k in KEEP} for r in df.to_dicts()]
    _cache[season] = {"time": time.time(), "rows": rows}
    return rows


def norm(name):
    s = (name or "").lower().replace(".", "").replace("'", "").replace("-", " ")
    parts = [p for p in s.split() if p not in ("jr", "sr", "ii", "iii", "iv", "v")]
    return " ".join(parts)


def num(v):
    if v is None:
        return None
    return int(v) if float(v) == int(v) else round(float(v), 1)


def team_of(row):
    return row.get("team") or row.get("recent_team")


def newest_first(rows):
    return sorted(rows, key=lambda r: (r["season"], r["week"]), reverse=True)


def find_games(name, col):
    """This season's and last season's games for a player, newest first."""
    target = norm(name)
    this_year = current_season()
    cur_rows = load_season(this_year)   # an error here is reported to the page
    try:
        prev_rows = load_season(this_year - 1)
    except Exception:
        prev_rows = None

    def mine(rows):
        return [
            r for r in rows
            if norm(r.get("player_display_name") or r.get("player_name")) == target
        ]

    cur = mine(cur_rows)
    prev = mine(prev_rows) if prev_rows is not None else None

    # if two players share a name, keep the one with the newest game
    pool = newest_first(cur + (prev or []))
    if not pool:
        return [], prev is None
    pid = pool[0].get("player_id")
    pool = [r for r in pool if r.get("player_id") == pid and r.get(col) is not None]
    return pool, prev is None


def matchup_history(pool, game_text, col, prev_missing):
    if not game_text or " @ " not in game_text:
        return {"note": "No matchup information for this lead."}
    away_name, home_name = game_text.split(" @ ", 1)
    away = set(TEAM_ABBRS.get(away_name.strip().lower(), []))
    home = set(TEAM_ABBRS.get(home_name.strip().lower(), []))
    if not away or not home:
        return {"note": "Could not match the team names to NFL teams."}

    player_team = team_of(pool[0])
    if player_team in away:
        opp = home
    elif player_team in home:
        opp = away
    else:
        return {"note": f"His latest team ({player_team}) is not in this game, "
                        "so the opponent can't be worked out (a recent trade?)."}

    opp_name = sorted(opp)[0]
    note = "Last season's games could not be loaded." if prev_missing else None
    opp_games = [r for r in pool if r.get("opponent_team") in opp]
    if not opp_games:
        return {"opponent": opp_name, "games": [],
                "note": note or f"No games against {opp_name} this season or last."}
    values = [r[col] for r in opp_games]
    return {
        "opponent": opp_name,
        "games": [game_row(r, col) for r in opp_games],
        "average": round(sum(values) / len(values), 1),
        "note": note,
    }


def game_row(r, col):
    kind = " (playoffs)" if r.get("season_type") == "POST" else ""
    return {
        "date": f"{r['season']} week {r['week']}{kind}",
        "matchup": f"{team_of(r)} vs. {r.get('opponent_team')}",
        "value": num(r[col]),
        "minutes": None,
    }


def last_five(name, market, line, game_text=None):
    col = STAT_COLUMNS.get(market)
    if col is None:
        return {"error": f"No stats available for '{market}' yet."}
    try:
        pool, prev_missing = find_games(name, col)
    except Exception as e:
        return {"error": f"Could not load NFL stats: {e}"}
    if not pool:
        return {"error": f"No games found for '{name}'. The name may not match, "
                         "or the player has no recorded stats."}

    recent = pool[:5]
    values = [r[col] for r in recent]
    return {
        "player": name,
        "stat": market,
        "line": line,
        "games": [game_row(r, col) for r in recent],
        "average": round(sum(values) / len(values), 1),
        "over_count": sum(1 for v in values if v > line),
        "avg_minutes": None,
        "matchup": matchup_history(pool, game_text, col, prev_missing),
    }


if __name__ == "__main__":
    # python stats_nfl.py "Player Name"   (defaults to a quarterback)
    who = sys.argv[1] if len(sys.argv) > 1 else "Patrick Mahomes"
    result = last_five(who, "pass_yds", 250.5, "Kansas City Chiefs @ Cincinnati Bengals")
    print(json.dumps(result, indent=2))