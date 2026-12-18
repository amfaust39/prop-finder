"""Touchdown model: who scores, using how close to the goal line each player gets the ball.

Each carry and target is worth an 'expected touchdown' depending on its distance to the end zone
(a carry from the 1 is worth about 0.5, a target at midfield about 0). A player's recent expected
touchdowns, mixed with his actual touchdowns, give his share of the team's touchdowns, and the team's
touchdowns come from the game's betting total and spread and from how the opponent's red-zone defense
has performed. Research output, not betting advice."""
import math
from collections import defaultdict

BUCKETS = [(1, 1), (2, 2), (3, 3), (4, 4), (5, 5), (6, 7), (8, 10), (11, 15), (16, 20),
           (21, 30), (31, 50), (51, 99)]
DEFAULTS = {"alpha": 0.5, "decay": 0.88, "gamma": 0.5, "n_games": 10, "tau": 2.0, "prior": 0.02,
            "tau_def": 3.0, "def_mode": "conv", "tau_vol": 4.0, "k_rush": 0.0, "k_rec": 0.0, "delta": 0.15, "max_p": 0.9}


def bucket(y):
    y = int(y)
    for i, (a, b) in enumerate(BUCKETS):
        if a <= y <= b:
            return i
    return len(BUCKETS) - 1


def implied_points(row):
    """-> (home, away) implied points from the total and spread, or None."""
    t, s = row.get("total_line"), row.get("spread_line")
    if t is None or s is None:
        return None
    return (t + s) / 2.0, (t - s) / 2.0


def build_games(plays, schedule):
    """plays: list of dicts (offense run/pass plays). schedule: list of dicts. -> ordered list of games."""
    sched = {r["game_id"]: r for r in schedule}
    games = {}
    for p in plays:
        gid = p["game_id"]
        g = games.get(gid)
        if g is None:
            s = sched.get(gid, {})
            g = games[gid] = {"id": gid, "season": p["season"], "week": p["week"],
                              "home": s.get("home_team"), "away": s.get("away_team"),
                              "gameday": s.get("gameday") or "", "imp": implied_points(s) if s else None,
                              "teams": {}}
        t = g["teams"].setdefault(p["posteam"], {"opp": p["defteam"], "players": {}})
        b = bucket(p["yardline_100"])
        if p["play_type"] == "run" and p.get("rusher_player_id"):
            pid = p["rusher_player_id"]
            rec = t["players"].setdefault(pid, {"ro": 0, "tg": 0, "rtd": 0, "ctd": 0, "rb": defaultdict(int), "cb": defaultdict(int)})
            rec["ro"] += 1
            rec["rb"][b] += 1
            if p.get("rush_touchdown") == 1:
                rec["rtd"] += 1
        elif p["play_type"] == "pass" and p.get("receiver_player_id"):
            pid = p["receiver_player_id"]
            rec = t["players"].setdefault(pid, {"ro": 0, "tg": 0, "rtd": 0, "ctd": 0, "rb": defaultdict(int), "cb": defaultdict(int)})
            rec["tg"] += 1
            rec["cb"][b] += 1
            if p.get("pass_touchdown") == 1:
                rec["ctd"] += 1
    out = []
    for g in games.values():
        if len(g["teams"]) == 2 and g["home"] and g["away"]:
            out.append(g)
    out.sort(key=lambda g: (g["season"], g["week"], g["gameday"], g["id"]))
    return out


def fit_tables(games):
    """League chance of a TD by distance bucket, for carries and for targets."""
    n = {"r": defaultdict(int), "c": defaultdict(int)}
    td = {"r": defaultdict(int), "c": defaultdict(int)}
    for g in games:
        for t in g["teams"].values():
            for rec in t["players"].values():
                for b, c in rec["rb"].items():
                    n["r"][b] += c
                for b, c in rec["cb"].items():
                    n["c"][b] += c
                # attribute touchdowns to buckets approximately by later pass, see td_by_bucket
    return n, td


def fit_tables_from_plays(plays):
    n = {"r": defaultdict(int), "c": defaultdict(int)}
    td = {"r": defaultdict(int), "c": defaultdict(int)}
    for p in plays:
        b = bucket(p["yardline_100"])
        if p["play_type"] == "run" and p.get("rusher_player_id"):
            n["r"][b] += 1
            td["r"][b] += 1 if p.get("rush_touchdown") == 1 else 0
        elif p["play_type"] == "pass" and p.get("receiver_player_id"):
            n["c"][b] += 1
            td["c"][b] += 1 if p.get("pass_touchdown") == 1 else 0
    return {k: [td[k][b] / n[k][b] if n[k][b] else 0.0 for b in range(len(BUCKETS))] for k in ("r", "c")}


def xtd(rec, table):
    xr = sum(table["r"][b] * c for b, c in rec["rb"].items())
    xc = sum(table["c"][b] * c for b, c in rec["cb"].items())
    return xr, xc


class Model:
    def __init__(self, table, params=None):
        self.table = table
        self.p = dict(DEFAULTS)
        if params:
            self.p.update(params)
        self.hist = defaultdict(list)      # team -> list of game dicts played so far
        self.cache = {}
        self.lx = [0.0, 0.0]
        self.ln = 0

    # ---- per team-game numbers ----
    def team_game_stats(self, g, team):
        key = (g["id"], team)
        v = self.cache.get(key)
        if v is None:
            players = {}
            tr = tc = 0
            xr_t = xc_t = 0.0
            for pid, rec in g["teams"][team]["players"].items():
                xr, xc = xtd(rec, self.table)
                players[pid] = (xr, xc, rec["rtd"], rec["ctd"])
                tr += rec["rtd"]
                tc += rec["ctd"]
                xr_t += xr
                xc_t += xc
            v = self.cache[key] = {"players": players, "rtd": tr, "ctd": tc, "xr": xr_t, "xc": xc_t}
        return v

    def player_rates(self, team):
        """Per-game weighted rates for each player's rush and receiving touchdown value."""
        p = self.p
        games = self.hist[team][-p["n_games"]:]
        recent_ids = set()
        for g in games[-6:]:
            recent_ids.update(self.team_game_stats(g, team)["players"])
        num = {pid: [0.0, 0.0] for pid in recent_ids}
        den = {pid: 0.0 for pid in recent_ids}
        a = p["alpha"]
        for k, g in enumerate(reversed(games)):
            w = p["decay"] ** k
            st = self.team_game_stats(g, team)["players"]
            for pid in recent_ids:
                rec = st.get(pid)
                if rec is None:
                    continue
                xr, xc, rtd, ctd = rec
                num[pid][0] += w * (a * xr + (1 - a) * rtd)
                num[pid][1] += w * (a * xc + (1 - a) * ctd)
                den[pid] += w
        out = {}
        for pid in recent_ids:
            d = den[pid]
            out[pid] = ((num[pid][0] + p["tau"] * p["prior"]) / (d + p["tau"]),
                        (num[pid][1] + p["tau"] * p["prior"]) / (d + p["tau"]), d)
        return out

    def def_factors(self, opp):
        """Actual touchdowns this defense allowed against what the field position says (shrunk), rush and rec."""
        p = self.p
        games = self.hist[opp + "_def"][-p["n_games"]:]
        ar = ac = er = ec = 0.0
        for k, g in enumerate(reversed(games)):
            w = p["decay"] ** k
            off = [t for t in g["teams"] if t != opp][0]
            st = self.team_game_stats(g, off)
            ar += w * st["rtd"]
            ac += w * st["ctd"]
            er += w * st["xr"]
            ec += w * st["xc"]
        if p["def_mode"] == "vol":
            if self.ln < 50:
                return 1.0, 1.0
            lr, lc = self.lx[0] / self.ln, self.lx[1] / self.ln
            nw = sum(p["decay"] ** k for k in range(len(games)))
            tv = p["tau_vol"]
            fr = ((er + tv * lr) / (nw + tv)) / lr
            fc = ((ec + tv * lc) / (nw + tv)) / lc
            return fr ** p["gamma"], fc ** p["gamma"]
        td = p["tau_def"]
        fr = (ar + td) / (er + td)
        fc = (ac + td) / (ec + td)
        return fr ** p["gamma"], fc ** p["gamma"]

    def predict(self, team, opp, implied, out=None):
        """-> {pid: (lam_rush, lam_rec)} for the team's recent players (minus `out`)."""
        p = self.p
        rates = self.player_rates(team)
        if out:
            rates = {k: v for k, v in rates.items() if k not in out}
        if not rates or implied is None:
            return {}
        fr, fc = self.def_factors(opp)
        tr = p["k_rush"] * implied * fr
        tc = p["k_rec"] * implied * fc
        sr = sum(v[0] for v in rates.values())
        sc = sum(v[1] for v in rates.values())
        return {pid: (tr * v[0] / sr, tc * v[1] / sc) for pid, v in rates.items()}

    def add_game(self, g):
        for team in g["teams"]:
            st = self.team_game_stats(g, team)
            self.lx[0] += st["xr"]
            self.lx[1] += st["xc"]
            self.ln += 1
        for team in g["teams"]:
            self.hist[team].append(g)
            self.hist[team + "_def"].append(g)   # games this team's defense has faced, same game list
        # note: the defense list holds the same games; def_factors reads the opposing offense's numbers


def first_td_probs(lams_by_team, delta):
    """Chance each player scores first: his share of all expected touchdowns, times the chance of any."""
    total = delta + sum(sum(a + b for a, b in t.values()) for t in lams_by_team.values())
    any_td = 1 - math.exp(-total)
    return {pid: (a + b) / total * any_td for t in lams_by_team.values() for pid, (a, b) in t.items()}
