from datetime import datetime, timedelta, timezone

import stats_nba
import stats_nfl


def parse_time(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def local_date(commence):
    """The game's US date. Shifting back 8 hours keeps evening games on their own day."""
    return (parse_time(commence) - timedelta(hours=8)).date()


def season_label(day):
    start = day.year if day.month >= 10 else day.year - 1
    return f"{start}-{str(start + 1)[-2:]}"


def grade(value, line, side):
    if value == line:
        return "push"
    won = value > line if side == "Over" else value < line
    return "won" if won else "lost"


def nba_games(player, season, season_type, cache):
    key = (player, season, season_type)
    if key in cache:
        return cache[key]
    pid = stats_nba.find_player_id(player)
    if pid is None:
        cache[key] = None
        return None
    from nba_api.stats.endpoints import playergamelog
    log = playergamelog.PlayerGameLog(
        player_id=pid, season=season, season_type_all_star=season_type, timeout=30
    ).get_normalized_dict()
    cache[key] = log["PlayerGameLog"]
    return cache[key]


def nba_value(bet, cache):
    col = stats_nba.STAT_COLUMNS.get(bet["market"])
    if col is None:
        raise ValueError(f"no stat mapping for '{bet['market']}'")
    day = local_date(bet["commence"])
    season = season_label(day)
    for season_type in ("Regular Season", "Playoffs"):
        games = nba_games(bet["player"], season, season_type, cache)
        if games is None:
            raise ValueError(f"could not match the name '{bet['player']}' to an NBA player")
        for g in games:
            if datetime.strptime(g["GAME_DATE"], "%b %d, %Y").date() == day:
                return float(g[col])
    return None


def nfl_value(bet, rows_cache):
    col = stats_nfl.STAT_COLUMNS.get(bet["market"])
    if col is None:
        raise ValueError(f"no stat mapping for '{bet['market']}'")
    game = bet.get("game") or ""
    if " @ " not in game:
        raise ValueError("no game saved (needs 'Away Team @ Home Team')")
    away_name, home_name = game.split(" @ ", 1)
    teams = set(stats_nfl.TEAM_ABBRS.get(away_name.strip().lower(), []))
    teams |= set(stats_nfl.TEAM_ABBRS.get(home_name.strip().lower(), []))
    if not teams:
        raise ValueError("could not match the team names to NFL teams")

    day = local_date(bet["commence"])
    season = day.year if day.month >= 9 else day.year - 1
    if season not in rows_cache:
        rows_cache[season] = stats_nfl.load_season(season, fresh=True)

    target = stats_nfl.norm(bet["player"])
    mine = [
        r for r in rows_cache[season]
        if stats_nfl.norm(r.get("player_display_name") or r.get("player_name")) == target
        and stats_nfl.team_of(r) in teams
        and r.get("opponent_team") in teams
    ]
    if not mine:
        return None
    row = max(mine, key=lambda r: r["week"])
    if row.get(col) is None:
        return None
    return float(row[col])


def settle_pending(bets):
    """Check every pending bet against real results. Returns (number settled, messages)."""
    now = datetime.now(timezone.utc)
    nba_cache, nfl_rows = {}, {}
    messages = []
    changed = 0

    for b in bets:
        if b.get("status") != "pending":
            continue
        label = f"{b['player']} {b['side']} {b['line']} {b['market']}"
        try:
            start = parse_time(b["commence"])
        except Exception:
            messages.append(f"{label}: no game time saved, so mark it by hand.")
            continue
        if now < start + timedelta(hours=3):
            messages.append(f"{label}: the game hasn't finished yet.")
            continue

        try:
            if b["league"] == "nba":
                value = nba_value(b, nba_cache)
            elif b["league"] == "nfl":
                value = nfl_value(b, nfl_rows)
            else:
                raise ValueError("unknown league")
        except Exception as e:
            messages.append(f"{label}: could not check ({e}).")
            continue

        if value is None:
            if now - start > timedelta(hours=36):
                messages.append(
                    f"{label}: no stats found. If the player didn't play, sportsbooks "
                    "usually void the bet, so mark it Push. Otherwise check the player "
                    "name and game date."
                )
            else:
                messages.append(f"{label}: the result isn't posted yet. Try again later.")
            continue

        result = grade(value, float(b["line"]), b["side"])
        b["status"] = result
        b["actual"] = value
        changed += 1
        messages.append(f"{label}: he had {value:g}, so {result.upper()}.")

    return changed, messages