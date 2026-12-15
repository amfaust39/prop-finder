import json
import sys
import time
from collections import defaultdict
from datetime import datetime

CACHE_HOURS = 6
INJURY_CACHE_HOURS = 2

# Our market names -> the column in nflverse weekly stats
STAT_COLUMNS = {
    "pass_yds": "passing_yards",
    "rush_yds": "rushing_yards",
    "reception_yds": "receiving_yards",
    "receptions": "receptions",
    "pass_tds": "passing_tds",
}

STAT_LABELS = {
    "passing_yards": "passing yards",
    "rushing_yards": "rushing yards",
    "receiving_yards": "receiving yards",
    "receptions": "receptions",
    "passing_tds": "passing touchdowns",
}

# Listed positions -> the groups we rank defenses against
POSITION_GROUPS = {"QB": "QB", "RB": "RB", "FB": "RB", "HB": "RB", "WR": "WR", "TE": "TE"}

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
    "player_id", "player_name", "player_display_name", "position", "team",
    "recent_team", "opponent_team", "season", "week", "season_type",
] + sorted(set(STAT_COLUMNS.values()))

_cache = {}
_inj_cache = {}


def current_season():
    """NFL season year. A season starts in September and playoffs run into February."""
    now = datetime.now()
    return now.year if now.month >= 9 else now.year - 1


def load_season(season, fresh=False):
    """All weekly player rows for one season. Kept in memory for a few hours."""
    entry = _cache.get(season)
    if not fresh and entry and time.time() - entry["time"] < CACHE_HOURS * 3600:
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


# ---------- injury reports ----------

def injury_flag(r):
    """Turn one injury-report row into a warning, or None if nothing worth flagging."""
    status = (r.get("report_status") or "").strip()
    practice = (r.get("practice_status") or "").strip()
    injury = (r.get("report_primary_injury") or r.get("practice_primary_injury") or "").strip()
    if status in ("Out", "Doubtful"):
        rank = 3
    elif status == "Questionable":
        rank = 2
    elif status:
        rank = 1
    elif practice and not practice.lower().startswith("full"):
        rank = 1
    else:
        return None
    return {
        "status": status or "No game status yet",
        "injury": injury,
        "practice": practice,
        "rank": rank,
        "team": r.get("team"), "position": r.get("position"), "name": r.get("full_name"),
    }


def injury_report(fresh=False):
    """Flagged players from the latest weekly injury report this season."""
    entry = _inj_cache.get("report")
    if not fresh and entry and time.time() - entry["time"] < INJURY_CACHE_HOURS * 3600:
        return entry["data"]

    import nflreadpy as nfl
    season = current_season()
    rows = nfl.load_injuries(seasons=[season]).to_dicts()
    weeks = [r["week"] for r in rows if r.get("week") is not None]
    if not weeks:
        raise ValueError(f"no injury reports found for the {season} season yet")
    week = max(weeks)

    players = {}
    for r in rows:
        if r.get("week") != week:
            continue
        flag = injury_flag(r)
        if flag is None:
            continue
        key = norm(r.get("full_name") or "")
        if key and (key not in players or flag["rank"] > players[key]["rank"]):
            players[key] = flag

    data = {"season": season, "week": week, "players": players}
    _inj_cache["report"] = {"time": time.time(), "data": data}
    return data


def injury_for(name):
    try:
        report = injury_report()
    except Exception as e:
        return {"note": f"Injury data unavailable: {e}"}
    rec = report["players"].get(norm(name))
    if rec is None:
        return {"week": report["week"], "none": True}
    out = dict(rec)
    out["week"] = report["week"]
    return out


# ---------- games, matchups, defense ----------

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


def find_opponent(pool, game_text):
    """Work out the opponent's abbreviations. Returns (set, None) or (None, note)."""
    if not game_text or " @ " not in game_text:
        return None, "No matchup information for this lead."
    away_name, home_name = game_text.split(" @ ", 1)
    away = set(TEAM_ABBRS.get(away_name.strip().lower(), []))
    home = set(TEAM_ABBRS.get(home_name.strip().lower(), []))
    if not away or not home:
        return None, "Could not match the team names to NFL teams."

    player_team = team_of(pool[0])
    if player_team in away:
        return home, None
    if player_team in home:
        return away, None
    return None, (f"His latest team ({player_team}) is not in this game, "
                  "so the opponent can't be worked out (a recent trade?).")


def matchup_history(pool, game_text, col, prev_missing):
    opp, why = find_opponent(pool, game_text)
    if opp is None:
        return {"note": why}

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


def defense_vs_position(pool, game_text, col):
    """Rank the opponent's defense by what it allows to players at this position."""
    opp, why = find_opponent(pool, game_text)
    if opp is None:
        return {"note": why}

    position = POSITION_GROUPS.get(pool[0].get("position"))
    if position is None:
        return {"note": f"Defense rankings aren't available for position "
                        f"'{pool[0].get('position')}'."}

    season = current_season()
    rows = [r for r in load_season(season) if r.get("season_type") in (None, "REG")]

    weeks_by_team = defaultdict(set)                 # every week each defense played
    totals = defaultdict(lambda: defaultdict(float))  # defense -> week -> yards allowed
    for r in rows:
        team = r.get("opponent_team")
        if not team or r.get("week") is None:
            continue
        weeks_by_team[team].add(r["week"])
        if POSITION_GROUPS.get(r.get("position")) == position and r.get(col) is not None:
            totals[team][r["week"]] += r[col]

    averages = {
        t: sum(totals[t].values()) / len(weeks)
        for t, weeks in weeks_by_team.items() if weeks
    }
    mine = [t for t in opp if t in averages]
    if not mine:
        return {"note": "No defensive data found for that team yet this season."}
    team = mine[0]

    ranked = sorted(averages, key=lambda t: averages[t], reverse=True)   # 1 = allows the most
    last_weeks = sorted(weeks_by_team[team], reverse=True)[:5]
    last5 = sum(totals[team].get(w, 0) for w in last_weeks) / len(last_weeks)

    return {
        "team": team,
        "position": position,
        "stat": STAT_LABELS.get(col, col),
        "season": season,
        "rank": ranked.index(team) + 1,
        "of": len(ranked),
        "avg_allowed": round(averages[team], 1),
        "league_avg": round(sum(averages.values()) / len(averages), 1),
        "last5_avg": round(last5, 1),
        "games": len(weeks_by_team[team]),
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

    try:
        defense = defense_vs_position(pool, game_text, col)
    except Exception as e:
        defense = {"note": f"Defense rankings could not be calculated: {e}"}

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
        "defense": defense,
        "injury": injury_for(name),
    }


if __name__ == "__main__":
    # python stats_nfl.py injuries       (lists flagged players from the injury report)
    # python stats_nfl.py "Player Name"  (defaults to a quarterback)
    if len(sys.argv) > 1 and sys.argv[1] == "injuries":
        rep = injury_report()
        print(f"Season {rep['season']}, week {rep['week']}: {len(rep['players'])} flagged players")
        for name, rec in list(rep["players"].items())[:15]:
            print(f"  {name}: {rec['status']} | {rec['injury']} | {rec['practice']}")
    else:
        who = sys.argv[1] if len(sys.argv) > 1 else "Patrick Mahomes"
        result = last_five(who, "pass_yds", 250.5, "Kansas City Chiefs @ Cincinnati Bengals")
        print(json.dumps(result, indent=2))