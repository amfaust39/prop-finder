from collections import defaultdict
from datetime import datetime, timedelta, timezone

import stats_nba
import stats_nfl

# how long after the scheduled start a game is assumed to be finished
WAIT_HOURS = {"nba": 3.5, "nfl": 3}


class NoRow(Exception):
    """NFL: the game's stats are posted, but this player has no row in them."""


class DidNotPlay(Exception):
    """NBA: the game's stats are posted and he isn't in them, so he didn't play."""


def parse_time(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def local_date(commence):
    """The game's US date. Shifting back 8 hours keeps evening games on their own day."""
    return (parse_time(commence) - timedelta(hours=8)).date()


def day_over(day, now):
    """True once every game on this US date is certainly finished (about 3 AM Eastern the next day)."""
    end = datetime(day.year, day.month, day.day, tzinfo=timezone.utc) + timedelta(days=1, hours=8)
    return now >= end


def season_label(day):
    start = day.year if day.month >= 10 else day.year - 1
    return f"{start}-{str(start + 1)[-2:]}"


def grade(value, line, side):
    if value == line:
        return "push"
    won = value > line if side == "Over" else value < line
    return "won" if won else "lost"


# ---------- NBA ----------

def nba_league_index(season, cache):
    """Every player's games for a season from ONE request, pulled fresh once per run."""
    if season in cache:
        return cache[season]
    import hitrate_nba
    rows, note = hitrate_nba.load_league_log(season, 0)   # 0 hours = always pull a fresh copy
    if note:
        cache.setdefault("_notes", set()).add(note)
    index = defaultdict(list)    # player name -> [(date, row)]
    teams_on = defaultdict(set)  # date -> teams with posted stats
    for r in rows:
        d = hitrate_nba.parse_date(r["GAME_DATE"]).date()
        index[hitrate_nba.norm(r["PLAYER_NAME"])].append((d, r))
        teams_on[d].add(r["TEAM_ABBREVIATION"])
    cache[season] = (index, teams_on)
    return cache[season]


def nba_games(player, season, season_type, cache):
    """The slow way: one request for one player. Used for playoffs and as a fallback."""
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


def nba_value_by_player(leg, col, day, cache):
    season = season_label(day)
    for season_type in ("Regular Season", "Playoffs"):
        games = nba_games(leg["player"], season, season_type, cache)
        if games is None:
            raise ValueError(f"could not match the name '{leg['player']}' to an NBA player")
        for g in games:
            if datetime.strptime(g["GAME_DATE"], "%b %d, %Y").date() == day:
                return float(g[col])
    return None


def nba_value(leg, cache):
    col = stats_nba.STAT_COLUMNS.get(leg["market"])
    if col is None:
        raise ValueError(f"no stat mapping for '{leg['market']}'")
    day = local_date(leg["commence"])

    if day.month in (4, 5, 6):   # may be playoffs, which the league-wide log doesn't include
        return nba_value_by_player(leg, col, day, cache)
    try:
        index, teams_on = nba_league_index(season_label(day), cache)
    except Exception:
        return nba_value_by_player(leg, col, day, cache)

    import hitrate_nba
    games = index.get(hitrate_nba.norm(leg["player"]))
    if not games:
        raise ValueError(f"could not match the name '{leg['player']}' to an NBA player")
    for d, r in games:
        if d == day:
            return float(r[col])
    if day in teams_on and day_over(day, datetime.now(timezone.utc)):
        raise DidNotPlay()   # that day's games are posted, and he isn't in them
    return None


# ---------- NFL ----------

def nfl_value(leg, rows_cache):
    col = stats_nfl.STAT_COLUMNS.get(leg["market"])
    if col is None:
        raise ValueError(f"no stat mapping for '{leg['market']}'")
    game = leg.get("game") or ""
    if " @ " not in game:
        raise ValueError("no game saved (needs 'Away Team @ Home Team')")
    away_name, home_name = game.split(" @ ", 1)
    teams = set(stats_nfl.TEAM_ABBRS.get(away_name.strip().lower(), []))
    teams |= set(stats_nfl.TEAM_ABBRS.get(home_name.strip().lower(), []))
    if not teams:
        raise ValueError("could not match the team names to NFL teams")

    day = local_date(leg["commence"])
    season = day.year if day.month >= 9 else day.year - 1
    if season not in rows_cache:
        rows_cache[season] = stats_nfl.load_season(season, fresh=True)

    in_game = [
        r for r in rows_cache[season]
        if stats_nfl.team_of(r) in teams and r.get("opponent_team") in teams
    ]
    target = stats_nfl.norm(leg["player"])
    mine = [
        r for r in in_game
        if stats_nfl.norm(r.get("player_display_name") or r.get("player_name")) == target
    ]
    if not mine:
        if in_game:
            raise NoRow()   # the game's stats are posted, but he isn't in them
        return None         # the game's stats aren't posted yet
    row = max(mine, key=lambda r: r["week"])
    if row.get(col) is None:
        return None
    return float(row[col])


# ---------- grading ----------

def settle_leg(leg, now, caches):
    """Look up one bet or parlay leg. Returns (status or None, actual or None, message)."""
    label = f"{leg['player']} {leg['side']} {leg['line']} {leg['market']}"
    try:
        start = parse_time(leg["commence"])
    except Exception:
        return None, None, f"{label}: no game time saved, so mark it by hand."
    wait = timedelta(hours=WAIT_HOURS.get(leg["league"], 3))
    if now < start + wait:
        return None, None, f"{label}: the game hasn't finished yet."

    try:
        if leg["league"] == "nba":
            value = nba_value(leg, caches["nba"])
        elif leg["league"] == "nfl":
            value = nfl_value(leg, caches["nfl"])
        else:
            raise ValueError("unknown league")
    except DidNotPlay:
        return "push", None, (
            f"{label}: he didn't play in that game, so the bet is void (counted as a push)."
        )
    except NoRow:
        return None, None, (
            f"{label}: the game's stats are posted but he has no row. Either he didn't play "
            "(the book usually voids the bet, so mark it Push) or he played without recording "
            "this stat (an Under wins, an Over loses). Check the box score and mark it by hand."
        )
    except Exception as e:
        return None, None, f"{label}: could not check ({e})."

    if value is None:
        if leg["league"] == "nba" and now - start > timedelta(hours=36):
            msg = (f"{label}: no game found. Check the player name and game date.")
        else:
            msg = f"{label}: the result isn't posted yet. Try again later."
        return None, None, msg

    status = grade(value, float(leg["line"]), leg["side"])
    return status, value, f"{label}: he had {value:g}, so {status.upper()}."


def settle_parlay(bet, now, caches, messages):
    """Grade each leg. Returns True if the parlay itself is now settled."""
    messages.append(f"Parlay ({len(bet['legs'])} legs):")
    for leg in bet["legs"]:
        if leg.get("result"):
            continue
        status, actual, msg = settle_leg(leg, now, caches)
        messages.append("- " + msg)
        if status:
            leg["result"] = status
            leg["actual"] = actual

    results = [leg.get("result") for leg in bet["legs"]]
    if "lost" in results:
        bet["status"] = "lost"
        messages.append("- A leg lost, so the parlay lost.")
        return True
    if all(results):
        won = [leg for leg in bet["legs"] if leg["result"] == "won"]
        if not won:
            bet["status"] = "push"
            messages.append("- Every leg pushed, so the parlay is a push.")
        else:
            bet.setdefault("listed_odds", bet["odds"])
            new_odds = 1.0
            for leg in won:
                new_odds *= float(leg["odds"])
            bet["odds"] = new_odds
            bet["status"] = "won"
            extra = " Pushed legs are dropped and the payout is recalculated." \
                if len(won) < len(results) else ""
            messages.append("- Every leg won, so the parlay won." + extra)
        return True
    return False


def settle_pending(bets):
    """Check every pending bet against real results. Returns (number settled, messages)."""
    now = datetime.now(timezone.utc)
    caches = {"nba": {}, "nfl": {}}
    messages = []
    changed = 0

    for b in bets:
        if b.get("status") != "pending":
            continue
        if b.get("type") == "parlay":
            if settle_parlay(b, now, caches, messages):
                changed += 1
            continue
        status, actual, msg = settle_leg(b, now, caches)
        messages.append(msg)
        if status:
            b["status"] = status
            b["actual"] = actual
            changed += 1

    for note in caches["nba"].get("_notes", ()):
        messages.append(note)
    return changed, messages