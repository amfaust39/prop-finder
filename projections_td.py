"""Touchdown projections: each player's chance to score a touchdown and to score first, for the
upcoming NFL games. Uses real play-by-play (how close to the goal line each player gets the ball),
the game's betting total and spread, and the injury report. Research output, not betting advice."""
import json
import math
import os
import time
from datetime import datetime, timedelta, timezone

import tdmodel

PARAMS_FILE = "td_model.json"
SPORT = "americanfootball_nfl"
HOURS_AHEAD = 60
RZ_BUCKETS = 9            # buckets 0..8 are inside the 20
GL_BUCKETS = 5            # buckets 0..4 are inside the 5
_cache = {"t": 0, "data": None}
TEAMS = {"arizona cardinals": "ARI", "atlanta falcons": "ATL", "baltimore ravens": "BAL", "buffalo bills": "BUF",
         "carolina panthers": "CAR", "chicago bears": "CHI", "cincinnati bengals": "CIN", "cleveland browns": "CLE",
         "dallas cowboys": "DAL", "denver broncos": "DEN", "detroit lions": "DET", "green bay packers": "GB",
         "houston texans": "HOU", "indianapolis colts": "IND", "jacksonville jaguars": "JAX", "kansas city chiefs": "KC",
         "las vegas raiders": "LV", "los angeles chargers": "LAC", "los angeles rams": "LA", "miami dolphins": "MIA",
         "minnesota vikings": "MIN", "new england patriots": "NE", "new orleans saints": "NO", "new york giants": "NYG",
         "new york jets": "NYJ", "philadelphia eagles": "PHI", "pittsburgh steelers": "PIT", "san francisco 49ers": "SF",
         "seattle seahawks": "SEA", "tampa bay buccaneers": "TB", "tennessee titans": "TEN", "washington commanders": "WAS"}
ABBR_FIX = {"LAR": "LA", "JAC": "JAX", "WSH": "WAS", "OAK": "LV", "SD": "LAC", "STL": "LA"}


def abbrs(team_name):
    a = TEAMS.get(str(team_name).lower())
    return [a] if a else []


def injured_out(season):
    """-> (set of gsis ids listed Out or Doubtful on the latest injury report, {gsis id: text}, week) or None."""
    import nflreadpy
    import polars as pl
    df = nflreadpy.load_injuries(season).filter(pl.col("game_type") == "REG")
    if df.height == 0:
        return None
    wk = df["week"].max()
    cur = df.filter(pl.col("week") == wk).to_dicts()
    out = {r["gsis_id"] for r in cur if r["report_status"] in ("Out", "Doubtful") and r["gsis_id"]}
    text = {r["gsis_id"]: (r["report_status"] + (": " + r["report_primary_injury"] if r["report_primary_injury"] else ""))
            for r in cur if r["report_status"] in ("Out", "Doubtful", "Questionable") and r["gsis_id"]}
    return out, text, wk


def logit(p):
    p = min(max(p, 1e-4), 1 - 1e-4)
    return math.log(p / (1 - p))


def sig(z):
    return 1 / (1 + math.exp(-z))


def load_params():
    if not os.path.exists(PARAMS_FILE):
        raise ValueError("The touchdown model hasn't been fitted yet. Run: python fit_td_model.py")
    with open(PARAMS_FILE) as f:
        return json.load(f)


def anytime_p(lam, cfg):
    a, b = cfg["anytime_platt"]
    return min(sig(a + b * logit(1 - math.exp(-lam))), 0.95)


def first_p(raw, cfg):
    s, c = cfg["first_power"]
    return min(c * (raw ** s) / (0.03 ** (s - 1)), 0.5)


def rz_counts(games, team, pid, n=6):
    """Red-zone targets, carries inside the 10 and inside the 5, over the team's last n games."""
    tg = gl = rc = 0
    for g in games[-n:]:
        rec = g["teams"][team]["players"].get(pid)
        if not rec:
            continue
        tg += sum(c for b, c in rec["cb"].items() if b < RZ_BUCKETS)
        gl += sum(c for b, c in rec["rb"].items() if b < GL_BUCKETS)
        rc += sum(c for b, c in rec["rb"].items() if b < 7)
    return tg, rc, gl


def opp_rz_text(m, opp):
    """How many touchdowns the opponent's defense has allowed on red-zone plays (information only)."""
    games = m.hist[opp][-8:]
    n = td = 0
    for g in games:
        off = [t for t in g["teams"] if t != opp][0]
        for rec in g["teams"][off]["players"].values():
            n += sum(c for b, c in rec["rb"].items() if b < RZ_BUCKETS) + sum(c for b, c in rec["cb"].items() if b < RZ_BUCKETS)
            td += rec["rtd"] + rec["ctd"]
    return n, td


def compute(plays, sched, cfg, names, injuries, events, now=None):
    """events: [{'id','commence_time','away_team','home_team'}]. injuries: (out ids, {id: text}, week) or None."""
    out_ids, inj_text = (injuries[0], injuries[1]) if injuries else (set(), {})
    now = now or datetime.now(timezone.utc)
    table = cfg["table"]
    m = tdmodel.Model(table, cfg["params"])
    games = tdmodel.build_games(plays, sched)
    played = {g["id"] for g in games}
    for g in games:
        m.add_game(g)
    notes = []
    upcoming = [r for r in sched if r["game_id"] not in played]
    out_games = []
    for e in events:
        start = datetime.fromisoformat(e["commence_time"].replace("Z", "+00:00"))
        if not (now < start <= now + timedelta(hours=HOURS_AHEAD)):
            continue
        away_set, home_set = set(abbrs(e["away_team"])), set(abbrs(e["home_team"]))
        row = next((r for r in sorted(upcoming, key=lambda r: r.get("gameday") or "")
                    if ABBR_FIX.get(r["away_team"], r["away_team"]) in away_set
                    and ABBR_FIX.get(r["home_team"], r["home_team"]) in home_set), None)
        if row is None:
            notes.append(f"Could not match {e['away_team']} @ {e['home_team']} to the schedule.")
            continue
        imp = tdmodel.implied_points(row)
        if imp is None:
            imp = (22.5, 22.5)
            notes.append(f"{e['away_team']} @ {e['home_team']}: no betting total or spread is posted in the schedule "
                         "data yet, so both teams are assumed to score about 22.5.")
        implied = {row["home_team"]: imp[0], row["away_team"]: imp[1]}
        lam_by_team, meta = {}, {}
        for team in (row["home_team"], row["away_team"]):
            opp = row["away_team"] if team == row["home_team"] else row["home_team"]
            rates = m.player_rates(team)
            out = {pid for pid in rates if pid in out_ids}
            lam_by_team[team] = m.predict(team, opp, implied[team], out)
            meta[team] = (opp, out)
        first_raw = tdmodel.first_td_probs(lam_by_team, cfg["params"]["delta"])
        players, outl = [], []
        for team, lams in lam_by_team.items():
            opp, out = meta[team]
            hist = m.hist[team]
            for pid in out:
                outl.append({"name": names.get(pid, ("?", ""))[0], "team": team})
            for pid, (a, b) in lams.items():
                lam = a + b
                p_any = anytime_p(lam, cfg)
                if p_any < 0.01:
                    continue
                nm, pos = names.get(pid, (None, None))
                if not nm:
                    continue
                inj = inj_text.get(pid)
                tg, rc, gl = rz_counts(hist, team, pid)
                players.append({
                    "pid": pid, "name": nm, "team": team, "opp": opp, "pos": pos,
                    "lam": lam, "lam_rush": a, "lam_rec": b,
                    "p_any": p_any, "p_first": first_p(first_raw.get(pid, 0.0), cfg),
                    "rz_targets": tg, "rz_carries": rc, "gl_carries": gl,
                    "injury": inj,
                })
        players.sort(key=lambda p: -p["p_any"])
        o1, t1 = opp_rz_text(m, row["away_team"])
        o2, t2 = opp_rz_text(m, row["home_team"])
        out_games.append({
            "game": f"{e['away_team']} @ {e['home_team']}", "event_id": e["id"], "game_id": row["game_id"],
            "commence": e["commence_time"], "implied": implied, "players": players, "out": outl,
            "rz_notes": {row["away_team"]: f"{row['away_team']} defense: {t1} touchdowns allowed on {o1} red-zone plays in its last 8 games",
                         row["home_team"]: f"{row['home_team']} defense: {t2} touchdowns allowed on {o2} red-zone plays in its last 8 games"},
        })
    return {"updated": datetime.now().strftime("%Y-%m-%d %H:%M:%S"), "notes": notes, "games": out_games}


def build():
    cfg = load_params()
    import props_explore
    import td_data
    now = time.time()
    season = datetime.now().year if datetime.now().month >= 8 else datetime.now().year - 1
    if _cache["data"] is None or now - _cache["t"] > 600:
        _cache["data"] = (td_data.load([season - 1, season], with_injuries=False), td_data.player_names())
        _cache["t"] = now
    (plays, sched, _first, _outs), names = _cache["data"]
    try:
        events = props_explore.get_events(SPORT)          # free
    except Exception as ex:
        raise ValueError(f"Could not load the schedule: {ex}")
    try:
        injuries = injured_out(season)
    except Exception:
        injuries = None
    data = compute(plays, sched, cfg, names, injuries, events)
    if injuries is None:
        data["notes"].append("Injuries are unavailable right now, so players who are out may appear.")
    else:
        data["notes"].append(f"Players listed Out or Doubtful on the week {injuries[2]} injury report are removed. "
                             "Check the news yourself close to kickoff.")
    data["notes"].append("Touchdowns here are rushing and receiving touchdowns. The opponent's red-zone defense is shown "
                         "for context but is not in the numbers, because testing on past seasons showed it adds nothing "
                         "beyond the game's total and spread.")
    return data
