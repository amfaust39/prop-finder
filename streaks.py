"""Prop streaks: how many games in a row a player has reached a number.

NBA streaks count games the player played (games he missed are skipped, and the
page says how long ago his last game was). Research output, not betting advice:
a streak describes the past and doesn't make the next game more likely to hit."""
from collections import defaultdict
from datetime import date, datetime, timedelta

NBA_STATS = {
    "points": ("PTS", [10, 15, 20, 25, 30, 35, 40]),
    "rebounds": ("REB", [4, 6, 8, 10, 12, 14]),
    "assists": ("AST", [3, 4, 5, 6, 8, 10, 12]),
    "threes": ("FG3M", [1, 2, 3, 4, 5, 6]),
}
NFL_STATS = {
    "pass_yds": ("passing_yards", [200, 225, 250, 275, 300]),
    "rush_yds": ("rushing_yards", [30, 40, 50, 60, 70, 80, 100]),
    "reception_yds": ("receiving_yards", [30, 40, 50, 60, 80, 100]),
    "receptions": ("receptions", [3, 4, 5, 6, 8]),
}


def streak_len(values_newest_first, k):
    n = 0
    for v in values_newest_first:
        if v >= k:
            n += 1
        else:
            break
    return n


def compute(players, stats_cfg, min_len, max_gap_days, today=None):
    """players: {pid: {"name","team","games":[(date, {col: value}, season_tag)] oldest first}}.
    Returns one row per (player, stat): the highest number he has reached for at
    least min_len games in a row."""
    today = today or date.today()
    out = []
    for pid, p in players.items():
        games = p["games"]
        if not games:
            continue
        last_date = games[-1][0]
        if (today - last_date).days > max_gap_days:
            continue                                  # hasn't played lately
        cur_tag = games[-1][2]
        for stat, (col, rungs) in stats_cfg.items():
            vals = [g[1].get(col) for g in games]
            if any(v is None for v in vals[-min_len:]):
                continue
            newest = [float(v) for v in reversed([v for v in vals if v is not None])]
            best = None
            ladder = []
            for k in rungs:
                n = streak_len(newest, k)
                if n >= min_len:
                    best = (k, n)
                    ladder.append({"k": k, "n": n})
            if not best:
                continue
            k, n = best
            season_vals = [float(g[1][col]) for g in games if g[2] == cur_tag and g[1].get(col) is not None]
            hits_season = sum(1 for v in season_vals if v >= k)
            m = [g[1].get("MIN") for g in games if g[1].get("MIN") is not None]
            min_flag = None
            if len(m) >= 15:
                last5 = sum(m[-5:]) / 5
                before = sum(m[-20:-5]) / len(m[-20:-5])
                if before > 0 and last5 / before < 0.85:
                    min_flag = "minutes down lately (%.0f last 5 vs %.0f before)" % (last5, before)
                elif before > 0 and last5 / before > 1.15:
                    min_flag = "minutes up lately (%.0f last 5 vs %.0f before)" % (last5, before)
            tags = [g[2] for g in games[-n:]]
            out.append({
                "player": p["name"], "team": p.get("team", ""), "stat": stat, "k": k,
                "streak": n, "season_hits": hits_season, "season_n": len(season_vals),
                "avg10": round(sum(newest[:10]) / min(10, len(newest)), 1),
                "last_game": games[-1][0].isoformat(),
                "days_since": (today - last_date).days,
                "crosses_seasons": len(set(tags)) > 1,
                "min_flag": min_flag, "ladder": ladder,
            })
    out.sort(key=lambda r: (r["streak"], r["k"]), reverse=True)
    return out


# ---------- data loaders ----------

def nba_players():
    import hitrate_nba
    cur, n1 = hitrate_nba.load_league_log(hitrate_nba.season_label(), 6)
    prev, n2 = hitrate_nba.load_league_log(hitrate_nba.season_label(1), 24 * 30)
    players = {}
    missing3 = True
    for tag, src in ((0, prev), (1, cur)):
        for r in src:
            if r.get("MIN") is None or not r.get("MATCHUP"):
                continue
            if "FG3M" in r:
                missing3 = False
            d = hitrate_nba.parse_date(r["GAME_DATE"]).date()
            p = players.setdefault(r["PLAYER_ID"], {"name": r["PLAYER_NAME"], "team": r["TEAM_ABBREVIATION"], "games": []})
            p["team"] = r["TEAM_ABBREVIATION"]
            p["games"].append((d, {"PTS": r.get("PTS") or 0, "REB": r.get("REB") or 0,
                                   "AST": r.get("AST") or 0, "FG3M": r.get("FG3M") if "FG3M" in r else None,
                                   "MIN": float(r["MIN"])}, tag))
    for p in players.values():
        p["games"].sort(key=lambda g: g[0])
    notes = [n for n in (n1, n2) if n]
    if missing3:
        notes.append("Three-pointers aren't in your saved game log, so that stat is skipped.")
    return players, notes, hitrate_nba.norm


def nfl_players():
    import nflreadpy
    yr = datetime.now().year
    seasons = [yr - 1, yr] if datetime.now().month >= 9 else [yr - 2, yr - 1]
    df = nflreadpy.load_player_stats(seasons=seasons)
    rows = df.to_dicts()
    cols = set(df.columns)
    name_col = "player_display_name" if "player_display_name" in cols else "player_name"
    team_col = "team" if "team" in cols else "recent_team"
    players = {}
    for r in rows:
        if r.get("season_type") not in (None, "REG", "POST"):
            continue
        pid = r.get("player_id")
        if not pid:
            continue
        tag = int(r["season"])
        p = players.setdefault(pid, {"name": r.get(name_col) or "", "team": r.get(team_col) or "",
                                     "pos": r.get("position"), "games": []})
        p["team"] = r.get(team_col) or p["team"]
        p["games"].append((_nfl_date(r), {c: r.get(c) for c in
                           ("passing_yards", "rushing_yards", "receiving_yards", "receptions")}, tag, int(r.get("week") or 0)))
    for p in players.values():
        p["games"].sort(key=lambda g: (g[2], g[3]))
        p["games"] = [(g[0], g[1], g[2]) for g in p["games"]]
    import stats_nfl
    return players, ["NFL: a week where a player recorded no stat has no row, so streaks skip it. "
                     "Treat NFL streaks as softer than NBA ones."], stats_nfl.norm


def _nfl_date(r):
    # weekly stats have no calendar date; approximate from season and week for the "days since" check
    return date(int(r["season"]), 9, 5) + timedelta(days=7 * (int(r.get("week") or 1) - 1))


# ---------- the page's data ----------

def tonight_map(league, norm):
    """FanDuel lines from the Picks page, keyed by (player, stat)."""
    try:
        import picks
        data = picks.build(league)
        if data.get("error"):
            return {}, None
        out = {}
        for r in data["rows"]:
            key = (norm(r["player"]), r["stat"])
            if key not in out or r["edge"] > out[key]["edge"]:
                out[key] = {"line": r["line"], "side": r["side"], "odds": r["odds"],
                            "label": r["label"], "game": r["game"], "commence": r["commence"]}
        return out, data.get("lines_updated")
    except Exception:
        return {}, None


def build(params):
    league = params.get("league", "nba")
    if league not in ("nba", "nfl"):
        return {"error": "Unknown sport."}
    try:
        min_len = max(2, min(40, int(params.get("min_len", 5 if league == "nba" else 3))))
    except (TypeError, ValueError):
        min_len = 5
    stat_pick = params.get("stat", "all")
    tonight_only = bool(params.get("tonight_only"))
    try:
        players, notes, norm = nba_players() if league == "nba" else nfl_players()
    except Exception as e:
        return {"error": "Could not load the %s game logs: %s" % (league.upper(), e)}
    cfg = NBA_STATS if league == "nba" else NFL_STATS
    if stat_pick != "all" and stat_pick in cfg:
        cfg = {stat_pick: cfg[stat_pick]}
    rows = compute(players, cfg, min_len, 14 if league == "nba" else 21)
    tonight, pulled = tonight_map(league, norm)
    for r in rows:
        t = tonight.get((norm(r["player"]), r["stat"]))
        r["tonight"] = t
    if tonight_only:
        rows = [r for r in rows if r["tonight"]]
    return {"league": league, "rows": rows[:300], "n_total": len(rows), "notes": notes,
            "lines_pulled": pulled, "updated": datetime.now().strftime("%Y-%m-%d %H:%M:%S")}
