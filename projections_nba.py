import json
import math
import os
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from statistics import mean

import hitrate_nba
import props_explore
import stats_nba

STATS = ("PTS", "REB", "AST")
NAMES = {"PTS": "points", "REB": "rebounds", "AST": "assists"}
KMAX = {"PTS": 80, "REB": 40, "AST": 35}
LADDER = {
    "PTS": [10, 15, 20, 25, 30, 35, 40],
    "REB": [4, 6, 8, 10, 12, 14, 16],
    "AST": [2, 4, 6, 8, 10, 12, 14],
}
MIN_MINUTES = 18
PARAMS_FILE = "nba_model.json"
SPORT = "basketball_nba"
HOURS_AHEAD = 36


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


# ---------- data ----------

def load_params():
    if not os.path.exists(PARAMS_FILE):
        raise ValueError("The model hasn't been fitted yet. Run: python fit_nba_model.py")
    with open(PARAMS_FILE) as f:
        return json.load(f)


def load_rows():
    cur, n1 = hitrate_nba.load_league_log(hitrate_nba.season_label(), 3)
    prev, n2 = hitrate_nba.load_league_log(hitrate_nba.season_label(1), 24 * 30)
    notes = [n for n in (n1, n2) if n]
    rows = []
    for is_cur, src in ((False, prev), (True, cur)):
        for r in src:
            if r.get("MIN") is None or not r.get("MATCHUP"):
                continue
            rows.append({
                "d": hitrate_nba.parse_date(r["GAME_DATE"]).date(),
                "gid": r["GAME_ID"],
                "pid": r["PLAYER_ID"],
                "name": r["PLAYER_NAME"],
                "team": r["TEAM_ABBREVIATION"],
                "opp": r["MATCHUP"].split()[-1],
                "min": float(r["MIN"]),
                "PTS": float(r["PTS"] or 0),
                "REB": float(r["REB"] or 0),
                "AST": float(r["AST"] or 0),
                "cur": is_cur,
            })
    rows.sort(key=lambda r: (r["d"], r["gid"]))
    return rows, notes


def season_tables(cur_rows):
    """What each team allows per game, plus each team's rotation (this season only)."""
    by_game = defaultdict(lambda: defaultdict(list))
    dates = {}
    for r in cur_rows:
        by_game[r["gid"]][r["team"]].append(r)
        dates[r["gid"]] = r["d"]
    allowed = {s: defaultdict(float) for s in STATS}
    games = defaultdict(int)
    league = {s: 0.0 for s in STATS}
    league_n = 0
    roster = defaultdict(dict)    # team -> pid -> [games, minutes, last game number, name]
    for gid in sorted(by_game, key=lambda g: (dates[g], g)):
        teams = by_game[gid]
        if len(teams) != 2:
            continue
        (t1, rs1), (t2, rs2) = teams.items()
        tot1 = {s: sum(x[s] for x in rs1) for s in STATS}
        tot2 = {s: sum(x[s] for x in rs2) for s in STATS}
        for s in STATS:
            allowed[s][t1] += tot2[s]
            allowed[s][t2] += tot1[s]
            league[s] += tot1[s] + tot2[s]
        league_n += 2
        for t, rs in ((t1, rs1), (t2, rs2)):
            games[t] += 1
            for x in rs:
                e = roster[t].setdefault(x["pid"], [0, 0.0, 0, x["name"]])
                e[0] += 1
                e[1] += x["min"]
                e[2] = games[t]
    return allowed, games, league, league_n, roster


def opp_factor(tables, s, opp):
    allowed, games, league, league_n = tables[0], tables[1], tables[2], tables[3]
    n = games.get(opp, 0)
    if n < 5 or league_n == 0 or league[s] == 0:
        return 1.0
    raw = (allowed[s][opp] / n) / (league[s] / league_n)
    return 1 + (raw - 1) * n / (n + 8)


def absent_info(team, tables, injuries):
    """Rotation players (15+ minutes) who are out or doubtful, and how many minutes that removes."""
    games, roster = tables[1], tables[4]
    ng = games.get(team, 0)
    total = 0.0
    names = []
    for pid, (n, msum, last_idx, name) in roster.get(team, {}).items():
        inj = injuries.get(hitrate_nba.norm(name)) if injuries else None
        if not inj or inj["rank"] < 3:
            continue
        avg = msum / n
        if n >= 5 and avg >= 15 and ng - last_idx <= 20:
            total += avg
            names.append(f"{name} ({inj['status']}, {avg:.0f} min)")
    bucket = 0 if total <= 0 else (1 if total <= 25 else (2 if total <= 60 else 3))
    return bucket, total, names


def load_market():
    """FanDuel's standard lines from the last props refresh, if any."""
    out = {}
    if not os.path.exists("board_nba.json"):
        return out
    try:
        with open("board_nba.json") as f:
            saved = json.load(f)
    except (OSError, ValueError):
        return out
    for l in saved.get("lines", []):
        key = (l.get("event_id"), hitrate_nba.norm(l.get("player", "")), l.get("market"))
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


# ---------- the projection ----------

def project(h, opp, tables, bucket, params, lines):
    last = h[-40:][::-1]                      # newest first, up to 40 games
    m10 = [g["min"] for g in last[:10]]
    wts = [0.85 ** i for i in range(len(m10))]
    ewm = sum(a * b for a, b in zip(wts, m10)) / sum(wts)
    mhat = 0.7 * ewm + 0.3 * mean(g["min"] for g in last[:30])
    if mhat < MIN_MINUTES:
        return None
    stats = {}
    for s in STATS:
        m15 = sum(g["min"] for g in last[:15])
        s15 = sum(g[s] for g in last[:15])
        m40 = sum(g["min"] for g in last)
        s40 = sum(g[s] for g in last)
        r15 = s15 / m15 if m15 > 0 else 0.0
        r40 = s40 / m40 if m40 > 0 else 0.0
        of = opp_factor(tables, s, opp)
        p = params[s]
        fa = p["fa"][str(bucket)]
        mu = max(mhat * (0.5 * r15 + 0.5 * r40) * of * p["bias"] * fa, 0.05)
        tail = nb_tail(mu, p["phi"], KMAX[s])
        a, b = p.get("platt", [0.0, 1.0])
        if (a, b) != (0.0, 1.0):
            tail = [tail[0]] + [sigmoid(a + b * logit(x)) for x in tail[1:]]

        entry = {
            "mu": mu,
            "avg10": mean(g[s] for g in last[:10]),
            "opp_factor": of,
            "absent_factor": fa,
            "ladder": [{"k": k, "p": tail[k], "odds": amer(tail[k])}
                       for k in LADDER[s] if 0.02 <= tail[k] <= 0.98],
            "tail": {str(k): round(tail[k], 4) for k in range(1, KMAX[s] + 1)
                     if 0.005 <= tail[k] <= 0.995},
        }
        m = lines.get(NAMES[s])
        if m:
            k = int(math.floor(m["line"])) + 1
            if k <= KMAX[s]:
                entry["market"] = {
                    "line": m["line"],
                    "over_odds": m["over_odds"],
                    "under_odds": m["under_odds"],
                    "fair_over": m.get("fair_over"),
                    "model_over": tail[k],
                }
        stats[s] = entry
    return mhat, stats


def build():
    params = load_params()["stats"]
    rows, notes = load_rows()
    tables = season_tables([r for r in rows if r["cur"]])
    hist = defaultdict(list)
    for r in rows:
        hist[r["pid"]].append(r)
    try:
        injuries = hitrate_nba.load_injuries()
    except Exception:
        injuries = None
        notes.append("Injuries are unavailable right now (ESPN didn't respond), so the "
                     "teammates-out effect is off.")
    market = load_market()
    today = datetime.now().date()

    games_out = []
    for e in slate():
        away, home = stats_nba.team_abbr(e["away_team"]), stats_nba.team_abbr(e["home_team"])
        if not away or not home:
            notes.append(f"Could not match the team names for {e['away_team']} @ {e['home_team']}.")
            continue
        game = {"game": f"{e['away_team']} @ {e['home_team']}", "event_id": e["id"],
                "commence": e["commence_time"], "players": [], "out": [], "absent": {}}
        for team, opp in ((away, home), (home, away)):
            bucket, total, names = absent_info(team, tables, injuries)
            game["absent"][team] = {"bucket": bucket, "minutes": round(total), "names": names}
            for pid, (n, msum, last_idx, name) in tables[4].get(team, {}).items():
                h = hist[pid]
                if len(h) < 15 or h[-1]["team"] != team:
                    continue
                inj = injuries.get(hitrate_nba.norm(name)) if injuries else None
                if inj and inj["rank"] >= 3:
                    if n >= 5 and msum / n >= 12:
                        game["out"].append({"name": name, "team": team, "status": inj["status"],
                                            "minutes": round(msum / n), "note": inj["kind"] or inj["note"]})
                    continue
                if (today - h[-1]["d"]).days > 21:
                    continue
                lines = {}
                for s in STATS:
                    l = market.get((e["id"], hitrate_nba.norm(name), NAMES[s]))
                    if l:
                        lines[NAMES[s]] = l
                result = project(h, opp, tables, bucket, params, lines)
                if result is None:
                    continue
                mhat, stats = result
                cur_mins = [g["min"] for g in h if g["cur"]]
                min_season = mean(cur_mins) if len(cur_mins) >= 8 else None
                min_l5 = mean(g["min"] for g in h[-5:])
                flag = None
                if min_season:
                    if min_l5 < 0.85 * min_season:
                        flag = "down"
                    elif min_l5 > 1.15 * min_season:
                        flag = "up"
                game["players"].append({
                    "name": name, "team": team, "opp": opp,
                    "minutes": mhat, "min_l5": min_l5, "min_season": min_season, "min_flag": flag,
                    "injury": (inj["status"] + (f": {inj['kind']}" if inj and inj["kind"] else "")) if inj else None,
                    "stats": stats,
                })
        game["players"].sort(key=lambda p: -p["minutes"])
        games_out.append(game)

    return {"updated": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "notes": notes, "games": games_out}