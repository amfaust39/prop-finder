import json
import os
import time
from datetime import datetime

from nba_api.stats.endpoints import playergamelog
from nba_api.stats.static import players, teams

CACHE_FILE = "stats_cache.json"
CACHE_HOURS = 6

# Our market names -> the column in NBA.com game logs
STAT_COLUMNS = {
    "points": "PTS",
    "rebounds": "REB",
    "assists": "AST",
}


def _load_cache():
    if os.path.exists(CACHE_FILE):
        with open(CACHE_FILE) as f:
            return json.load(f)
    return {}


def _save_cache(cache):
    with open(CACHE_FILE, "w") as f:
        json.dump(cache, f)


def previous_season_label():
    """Last season in NBA.com format, like '2025-26'. A season starts in October."""
    now = datetime.now()
    start = now.year if now.month >= 10 else now.year - 1
    prev = start - 1
    return f"{prev}-{str(prev + 1)[-2:]}"


def find_player_id(name):
    """Match a player name to an NBA.com player id. Returns None if not found."""
    matches = players.find_players_by_full_name(name)
    if matches:
        active = [m for m in matches if m.get("is_active")]
        return (active or matches)[0]["id"]
    # fallback: ignore suffixes like Jr. / III and punctuation
    clean = name.replace(".", "").replace(" Jr", "").replace(" Sr", "")
    for suffix in (" III", " II", " IV"):
        clean = clean.replace(suffix, "")
    matches = players.find_players_by_full_name(clean)
    if matches:
        active = [m for m in matches if m.get("is_active")]
        return (active or matches)[0]["id"]
    return None


def get_game_log(name, season=None):
    """Return a player's games for one season, newest first. Cached for a few hours.
    season=None means the current season."""
    cache = _load_cache()
    key = name if season is None else f"{name}|{season}"
    entry = cache.get(key)
    if entry and time.time() - entry["time"] < CACHE_HOURS * 3600:
        return entry["games"]

    pid = find_player_id(name)
    if pid is None:
        return None

    kwargs = {"player_id": pid, "timeout": 20}
    if season is not None:
        kwargs["season"] = season
    log = playergamelog.PlayerGameLog(**kwargs).get_normalized_dict()
    games = log["PlayerGameLog"]   # NBA.com returns newest first
    cache[key] = {"time": time.time(), "games": games}
    _save_cache(cache)
    return games


def team_abbr(full_name):
    """Turn a team name like 'Indiana Pacers' into 'IND'. Returns None if unknown."""
    lower = full_name.strip().lower()
    all_teams = teams.get_teams()
    for t in all_teams:
        if t["full_name"].lower() == lower:
            return t["abbreviation"]
    for t in all_teams:
        if t["nickname"].lower() in lower:
            return t["abbreviation"]
    return None


def matchup_history(games, prev_games, game_text, col):
    """The player's games against the opponent in game_text, this season and last."""
    if not game_text or " @ " not in game_text:
        return {"note": "No matchup information for this lead."}
    away_name, home_name = game_text.replace("Demo: ", "").split(" @ ", 1)
    away, home = team_abbr(away_name), team_abbr(home_name)
    if away is None or home is None:
        return {"note": "Could not match the team names to NBA teams."}

    player_team = games[0]["MATCHUP"].split()[0]   # e.g. "WAS" from "WAS @ NYK"
    if player_team == away:
        opp = home
    elif player_team == home:
        opp = away
    else:
        return {"note": f"His latest team ({player_team}) is not in this game, "
                        "so the opponent can't be worked out (a recent trade?)."}

    pool = list(games) + list(prev_games or [])
    opp_games = [g for g in pool if g["MATCHUP"].split()[-1] == opp]

    note = None
    if prev_games is None:
        note = "Last season's games could not be loaded, so this shows this season only."

    if not opp_games:
        return {"opponent": opp, "games": [],
                "note": note or f"No games against {opp} this season or last."}

    values = [g[col] for g in opp_games]
    return {
        "opponent": opp,
        "games": [
            {"date": g["GAME_DATE"], "matchup": g["MATCHUP"], "value": g[col], "minutes": g["MIN"]}
            for g in opp_games
        ],
        "average": round(sum(values) / len(values), 1),
        "note": note,
    }


def last_five(name, market, line, game_text=None):
    """Summarize a player's last 5 games for one stat, plus games vs. this opponent."""
    col = STAT_COLUMNS.get(market)
    if col is None:
        return {"error": f"No stats available for '{market}' yet."}
    try:
        games = get_game_log(name)
    except Exception as e:
        return {"error": f"Could not reach NBA.com: {e}"}
    if games is None:
        return {"error": f"Could not match the name '{name}' to an NBA player."}
    if not games:
        return {"error": "No games found this season."}

    try:
        prev_games = get_game_log(name, previous_season_label())
    except Exception:
        prev_games = None   # the panel will say last season couldn't be loaded

    recent = games[:5]
    values = [g[col] for g in recent]
    return {
        "player": name,
        "stat": market,
        "line": line,
        "games": [
            {"date": g["GAME_DATE"], "matchup": g["MATCHUP"], "value": g[col], "minutes": g["MIN"]}
            for g in recent
        ],
        "average": round(sum(values) / len(values), 1),
        "over_count": sum(1 for v in values if v > line),
        "avg_minutes": round(sum(g["MIN"] for g in recent) / len(recent), 1),
        "matchup": matchup_history(games, prev_games, game_text, col),
    }


if __name__ == "__main__":
    # quick test with a well-known player
    result = last_five("Anthony Davis", "assists", 2.5, "Indiana Pacers @ Washington Wizards")
    print(json.dumps(result, indent=2))