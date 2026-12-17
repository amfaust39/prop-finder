import json
import math
import os
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from statistics import mean

import props_explore
import stats_nfl

GROUPS = stats_nfl.POSITION_GROUPS
SPORT = "americanfootball_nfl"
PARAMS_FILE = "nfl_model.json"
HOURS_AHEAD = 60
ORDER = {"QB": 0, "RB": 1, "WR": 2, "TE": 3}
STATS = {
    "pass_yds": {"col": "passing_yards", "groups": {"QB"}, "min_avg": 120, "kmax": 600,
                 "rungs": [150, 175, 200, 225, 250, 275, 300, 325, 350]},
    "rush_yds": {"col": "rushing_yards", "groups": {"RB"}, "min_avg": 20, "kmax": 250,
                 "rungs": [20, 30, 40, 50, 60, 70, 80, 100, 120]},
    "reception_yds": {"col": "receiving_yards", "groups": {"WR", "TE", "RB"}, "min_avg": 18,
                      "kmax": 250, "rungs": [20, 30, 40, 50, 60, 70, 80, 100, 120]},
}


def logit(p):
    p = min(max(p, 0.001), 0.999)
    return math.log(p / (1 - p))


def sigmoid(z):
    return 1 / (1 + math.exp(-z))


def amer(p):
    p = min(max(p, 0.001), 0.999)
    if p < 0.5:
        return f"+{round(100 * (1 - p) / p)}"
    return f"-{round(100 * p / (1 - p))}"


def nb_tail(mu, phi, kmax):
    """tail[k] = chance of k or more, from a negative binomial with mean mu."""
    r = 1.0 / max(phi, 0.002)
    q = mu / (r + mu)
    pm = [(r / (r + mu)) ** r]
    for i in range(kmax):
        pm.append(pm[-1] * (r + i) / (i + 1) * q)
    tail = [0.0] * (kmax + 2)
    run = 0.0
    for k in range(kmax, -1, -1):
        run += pm[k]
        tail[k] = run
    return tail


def load_params():
    if not os.path.exists(PARAMS_FILE):
        raise ValueError("The NFL model hasn't been fitted yet. Run: python fit_nfl_model.py")
    with open(PARAMS_FILE) as f:
        return json.load(f)["stats"]


def load_rows(season):
    notes = []
    rows = []
    for s in (season - 1, season):
        try:
            rows += stats_nfl.load_season(s)
        except Exception as e:
            if s == season:
                raise ValueError(f"Could not load this season's NFL stats: {e}")
            notes.append("Last season's games could not be loaded, so early-season form is thinner.")
    rows = [r for r in rows if r.get("season_type") in (None, "REG") and r.get("player_id")
            and r.get("week") is not None and r.get("season") is not None]
    rows.sort(key=lambda r: (r["season"], r["week"]))
    return rows, notes


def season_tables(cur_rows):
    """What each defense allows per game to each position group this season."""
    allowed = defaultdict(lambda: defaultdict(float))
    gp = defaultdict(int)
    league = defaultdict(float)
    lg = 0
    by_week = defaultdict(list)
    for r in cur_rows:
        by_week[r["week"]].append(r)
    for wk in sorted(by_week):
        teams = set()
        for r in by_week[wk]:
            team, opp = stats_nfl.team_of(r), r.get("opponent_team")
            if team:
                teams.add(team)
            if opp:
                teams.add(opp)
            g = GROUPS.get(r.get("position"))
            if g is None or not opp:
                continue
            for stat, cfg in STATS.items():
                if g in cfg["groups"]:
                    v = float(r.get(cfg["col"]) or 0)
                    allowed[(stat, g)][opp] += v
                    league[(stat, g)] += v
        for t in teams:
            gp[t] += 1
        lg += len(teams)
    return allowed, gp, league, lg


def opp_factor(tables, key, opp):
    allowed, gp, league, lg = tables
    n = gp.get(opp, 0)
    if n < 4 or lg == 0 or league[key] == 0:
        return 1.0
    raw = (allowed[key][opp] / n) / (league[key] / lg)
    return 1 + (raw - 1) * n / (n + 8)


def opp_key(opp_set, tables):
    gp = tables[1]
    for a in sorted(opp_set):
        if a in gp:
            return a
    return sorted(opp_set)[0]


def load_market():
    """FanDuel's standard lines from the last props refresh, if any."""
    out = {}
    if not os.path.exists("board_nfl.json"):
        return out
    try:
        with open("board_nfl.json") as f:
            saved = json.load(f)
    except (OSError, ValueError):
        return out
    for l in saved.get("lines", []):
        key = (l.get("event_id"), stats_nfl.norm(l.get("player", "")), l.get("market"))
        if key not in out:
            out[key] = l
    return out


def slate():
    try:
        events = props_explore.get_events(SPORT)    # free, no credits
    except Exception as e:
        raise ValueError(f"Could not load the schedule: {e}")
    now = datetime.now(timezone.utc)
    keep = []
    for e in events:
        start = datetime.fromisoformat(e["commence_time"].replace("Z", "+00:00"))
        if now < start <= now + timedelta(hours=HOURS_AHEAD):
            keep.append((start, e))
    keep.sort(key=lambda x: x[0])
    return [e for _, e in keep]


def project_player(h, opp, tables, params, event_id, name, market):
    out = {}
    pos = GROUPS.get(h[-1].get("position"))
    if pos is None or len(h) < 4:
        return out
    for stat, cfg in STATS.items():
        if pos not in cfg["groups"]:
            continue
        col = cfg["col"]
        vals = [float(x.get(col) or 0) for x in h[-12:]][::-1]      # newest first
        if mean(vals[:8]) < cfg["min_avg"]:
            continue
        w = [0.85 ** i for i in range(len(vals))]
        ewm = sum(a * b for a, b in zip(w, vals)) / sum(w)
        of = opp_factor(tables, (stat, pos), opp)
        p = params[stat]
        mu = max(ewm * of * p["bias"], 1.0)
        tail = nb_tail(mu, p["phi"], cfg["kmax"])
        if p.get("use_platt"):
            a, b = p["platt"]
            tail = [tail[0]] + [sigmoid(a + b * logit(x)) for x in tail[1:]]
        entry = {
            "mu": mu,
            "avg10": mean(vals[:10]),
            "opp_factor": of,
            "tail": {str(k): round(tail[k], 4) for k in range(1, cfg["kmax"] + 1) if 0.005 <= tail[k] <= 0.995},
            "ladder": [{"k": k, "p": tail[k], "odds": amer(tail[k])}
                       for k in cfg["rungs"] if 0.02 <= tail[k] <= 0.98],
        }
        m = market.get((event_id, stats_nfl.norm(name), stat))
        if m:
            k = int(math.floor(m["line"])) + 1
            if k <= cfg["kmax"]:
                entry["market"] = {"line": m["line"], "over_odds": m["over_odds"],
                                   "under_odds": m["under_odds"], "fair_over": m.get("fair_over"),
                                   "model_over": tail[k]}
        out[stat] = entry
    return out


def build():
    params = load_params()
    season = stats_nfl.current_season()
    rows, notes = load_rows(season)
    cur_rows = [r for r in rows if r["season"] == season]
    if not cur_rows:
        raise ValueError(f"No {season} NFL stats are posted yet.")
    tables = season_tables(cur_rows)
    max_week = max(r["week"] for r in cur_rows)
    hist = defaultdict(list)
    for r in rows:
        hist[r["player_id"]].append(r)
    latest = {pid: h[-1] for pid, h in hist.items()
              if h[-1]["season"] == season and h[-1]["week"] >= max_week - 3}
    try:
        injuries = stats_nfl.injury_report()["players"]
    except Exception:
        injuries = None
        notes.append("Injuries are unavailable right now, so players who are out may appear.")
    market = load_market()

    games_out = []
    for e in slate():
        away = set(stats_nfl.TEAM_ABBRS.get(e["away_team"].lower(), []))
        home = set(stats_nfl.TEAM_ABBRS.get(e["home_team"].lower(), []))
        if not away or not home:
            notes.append(f"Could not match the team names for {e['away_team']} @ {e['home_team']}.")
            continue
        game = {"game": f"{e['away_team']} @ {e['home_team']}", "event_id": e["id"],
                "commence": e["commence_time"], "players": [], "out": [], "absent": {}}
        for team_set, opp_set in ((away, home), (home, away)):
            label = sorted(team_set)[0]
            opp = opp_key(opp_set, tables)
            game["absent"][label] = {"names": []}
            for pid, last in latest.items():
                if stats_nfl.team_of(last) not in team_set:
                    continue
                name = last.get("player_display_name") or last.get("player_name")
                stats = project_player(hist[pid], opp, tables, params, e["id"], name, market)
                if not stats:
                    continue
                inj = injuries.get(stats_nfl.norm(name)) if injuries else None
                if inj and inj["rank"] >= 3:
                    game["out"].append({"name": name, "team": label, "status": inj["status"]})
                    game["absent"][label]["names"].append(
                        f"{name} ({last.get('position')}, {inj['status']})")
                    continue
                game["players"].append({
                    "name": name, "team": label, "opp": opp, "pos": last.get("position"),
                    "injury": (inj["status"] + (f": {inj['injury']}" if inj.get("injury") else "")) if inj else None,
                    "stats": stats,
                })
        game["players"].sort(key=lambda p: (ORDER.get(GROUPS.get(p["pos"]), 9),
                                            -sum(s["mu"] for s in p["stats"].values())))
        games_out.append(game)

    return {"league": "nfl", "updated": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "notes": notes, "games": games_out}