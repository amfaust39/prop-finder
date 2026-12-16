from collections import defaultdict
from itertools import groupby
from statistics import mean

import stats_nfl

GROUPS = stats_nfl.POSITION_GROUPS
STATS = {
    "pass_yds": {"col": "passing_yards", "groups": {"QB"}, "min_avg": 120, "kmax": 600,
                 "rungs": [150, 175, 200, 225, 250, 275, 300, 325, 350]},
    "rush_yds": {"col": "rushing_yards", "groups": {"RB"}, "min_avg": 20, "kmax": 250,
                 "rungs": [20, 30, 40, 50, 60, 70, 80, 100, 120]},
    "reception_yds": {"col": "receiving_yards", "groups": {"WR", "TE", "RB"}, "min_avg": 18,
                      "kmax": 250, "rungs": [20, 30, 40, 50, 60, 70, 80, 100, 120]},
}
NAMES = {"pass_yds": "passing yds", "rush_yds": "rushing yds", "reception_yds": "receiving yds"}
MODELS = ("A", "B", "C")
LABELS = {
    "H": "Last-10 hit rate (what the board uses)",
    "A": "A: recent-form average + realistic spread",
    "B": "B: A + opponent defense vs the position",
    "C": "C: B + game script (total, spread, wind)",
}
BINS = [0.0, 0.05, 0.10, 0.15, 0.20, 0.30, 0.40, 0.50, 0.60, 0.70, 0.80, 0.90, 1.0001]


def itt_bucket(x):
    return 0 if x < 19.5 else (1 if x < 23.5 else (2 if x < 27 else 3))


def spread_bucket(f):
    return 0 if f <= -6.5 else (2 if f >= 6.5 else 1)     # 0 big underdog, 1 close, 2 big favorite


def wind_bucket(w):
    return 1 if w >= 15 else 0


def load_info(seasons):
    """Each team's game script for every week: implied points, spread, wind."""
    try:
        import nflreadpy as nfl
        sched = nfl.load_schedules(seasons=seasons).to_dicts()
    except Exception as e:
        print("Schedule data could not be loaded:", repr(e))
        return {}
    info = {}
    for g in sched:
        if g.get("game_type") not in (None, "REG"):
            continue
        total, spread = g.get("total_line"), g.get("spread_line")
        if total is None or spread is None or g.get("week") is None:
            continue
        roof = str(g.get("roof") or "").lower()
        wind = 0.0 if roof in ("dome", "closed") else float(g.get("wind") or 0)
        for team, fav in ((g.get("home_team"), float(spread)), (g.get("away_team"), -float(spread))):
            if team:
                info[(g["season"], g["week"], team)] = {
                    "itt": float(total) / 2 + fav / 2, "fav": fav, "wind": wind}
    print(f"Schedule rows with betting lines: {len(info) // 2} games")
    if not info and sched:
        print("Schedule columns found:", ", ".join(sched[0].keys()))
    return info


def walk(rows, info, seasons):
    window = {seasons[1]: "tune", seasons[2]: "e1", seasons[3]: "e2"}
    hist = defaultdict(list)
    records = []
    cur = None
    allowed = defaultdict(lambda: defaultdict(float))
    gp = defaultdict(int)
    league = defaultdict(float)
    lg = 0

    def opp_factor(key, opp):
        n = gp.get(opp, 0)
        if n < 4 or lg == 0 or league[key] == 0:
            return 1.0
        raw = (allowed[key][opp] / n) / (league[key] / lg)
        return 1 + (raw - 1) * n / (n + 8)

    for (season, week), grp in groupby(rows, key=lambda r: (r["season"], r["week"])):
        wk = list(grp)
        if season != cur:
            cur = season
            allowed = defaultdict(lambda: defaultdict(float))
            gp = defaultdict(int)
            league = defaultdict(float)
            lg = 0

        if season in window:
            for r in wk:
                g = GROUPS.get(r.get("position"))
                h = hist[r["player_id"]]
                if g is None or len(h) < 4:
                    continue
                team, opp = stats_nfl.team_of(r), r.get("opponent_team")
                inf = info.get((season, week, team))
                for stat, cfg in STATS.items():
                    if g not in cfg["groups"]:
                        continue
                    col = cfg["col"]
                    vals = [float(x[col] or 0) for x in h[-12:]][::-1]     # newest first
                    if mean(vals[:8]) < cfg["min_avg"]:
                        continue
                    w = [0.85 ** i for i in range(len(vals))]
                    ewm = sum(a * b for a, b in zip(w, vals)) / sum(w)
                    records.append({
                        "win": window[season], "stat": stat,
                        "act": float(r[col] or 0),
                        "A": ewm, "B": ewm * opp_factor((stat, g), opp),
                        "last10": vals[:10],
                        "itt": itt_bucket(inf["itt"]) if inf else 1,
                        "spr": spread_bucket(inf["fav"]) if inf else 1,
                        "wnd": wind_bucket(inf["wind"]) if inf else 0,
                    })

        teams = set()
        for r in wk:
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
                    v = float(r[cfg["col"]] or 0)
                    allowed[(stat, g)][opp] += v
                    league[(stat, g)] += v
        for t in teams:
            gp[t] += 1
        lg += len(teams)
        for r in wk:
            hist[r["player_id"]].append(r)
    return records


def group_factors(recs, base, keyfn, keys, k=150):
    total = sum(r["act"] for r in recs) / sum(base(r) for r in recs)
    out = {}
    for key in keys:
        g = [r for r in recs if keyfn(r) == key]
        if not g:
            out[key] = 1.0
            continue
        raw = (sum(r["act"] for r in g) / sum(base(r) for r in g)) / total
        out[key] = 1 + (raw - 1) * len(g) / (len(g) + k)
    return out


def mu_of(m, r, p):
    if m == "A":
        mu = r["A"] * p["bias"]["A"]
    else:
        mu = r["B"] * p["bias"]["B"]
        if m == "C":
            mu *= p["fi"][r["itt"]] * p["fs"][r["spr"]] * p["fw"][r["wnd"]]
    return max(mu, 1.0)


def learn(records):
    P = {}
    for stat in STATS:
        tune = [r for r in records if r["win"] == "tune" and r["stat"] == stat]
        if len(tune) < 150:
            raise SystemExit(f"Not enough tuning data for {stat} ({len(tune)}). Send me the lines above this message.")
        p = {"bias": {}, "phi": {}, "fi": {i: 1.0 for i in range(4)},
             "fs": {i: 1.0 for i in range(3)}, "fw": {0: 1.0, 1: 1.0}}
        act = sum(r["act"] for r in tune)
        p["bias"]["A"] = act / sum(r["A"] for r in tune)
        p["bias"]["B"] = act / sum(r["B"] for r in tune)
        p["fi"] = group_factors(tune, lambda r: mu_of("B", r, p), lambda r: r["itt"], range(4))
        p["fs"] = group_factors(tune, lambda r: mu_of("C", r, p), lambda r: r["spr"], range(3))
        p["fw"] = group_factors(tune, lambda r: mu_of("C", r, p), lambda r: r["wnd"], (0, 1))
        for m in MODELS:
            num = sum((r["act"] - mu_of(m, r, p)) ** 2 - mu_of(m, r, p) for r in tune)
            den = sum(mu_of(m, r, p) ** 2 for r in tune)
            p["phi"][m] = max(num / den, 0.002)
        P[stat] = p
    return P


def nb_tail(mu, phi, kmax):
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


def evaluate(records, P):
    ev = []
    mae = {m: {s: [] for s in STATS} for m in MODELS}
    for r in records:
        if r["win"] == "tune":
            continue
        s, p, cfg = r["stat"], P[r["stat"]], STATS[r["stat"]]
        mus = {m: mu_of(m, r, p) for m in MODELS}
        for m in MODELS:
            mae[m][s].append(abs(r["act"] - mus[m]))
        tails = {m: nb_tail(mus[m], p["phi"][m], cfg["kmax"]) for m in MODELS}
        vals = r["last10"]
        for k in cfg["rungs"]:
            if not 0.05 <= tails["C"][k] <= 0.95:
                continue
            pr = {m: tails[m][k] for m in MODELS}
            hits = sum(1 for v in vals if v >= k)
            pr["H"] = (hits + 0.5) / (len(vals) + 1)
            ev.append((s, r["win"], 1 if r["act"] >= k else 0, pr))
    return ev, mae


def brier(events, m, stat=None, win=None):
    xs = [(e[3][m] - e[2]) ** 2 for e in events
          if (stat is None or e[0] == stat) and (win is None or e[1] == win)]
    return (mean(xs), len(xs)) if xs else (float("nan"), 0)


def amer(p):
    if p <= 0 or p >= 1:
        return "n/a"
    return f"+{round(100 * (1 - p) / p)}" if p < 0.5 else f"-{round(100 * p / (1 - p))}"


def calibration(events, m, stat):
    pts = [(e[3][m], e[2]) for e in events if e[0] == stat]
    print(f"  {NAMES[stat]}: model says -> what actually happened")
    for lo, hi in zip(BINS, BINS[1:]):
        g = [(p, y) for p, y in pts if lo <= p < hi]
        if len(g) < 30:
            continue
        mp, ay = mean(p for p, _ in g), mean(y for _, y in g)
        print(f"    {lo:.0%}-{min(hi, 0.95):.0%}: {len(g):5d} rungs | model {mp:5.1%} ({amer(mp)}) "
              f"| actual {ay:5.1%} | gap {ay - mp:+.1%}")


def main():
    season = stats_nfl.current_season()
    seasons = [season - 3, season - 2, season - 1, season]
    print("Loading NFL weekly stats for", ", ".join(str(s) for s in seasons), "(free, no credits)...")
    rows = []
    for s in seasons:
        try:
            rows += stats_nfl.load_season(s)
        except Exception as e:
            raise SystemExit(f"Could not load {s}: {e}")
    rows = [r for r in rows if r.get("season_type") in (None, "REG") and r.get("player_id")
            and r.get("week") is not None and r.get("season") is not None]
    rows.sort(key=lambda r: (r["season"], r["week"]))
    print(f"{len(rows)} player-games loaded.")
    info = load_info(seasons)
    print("Walking forward through time...")
    records = walk(rows, info, seasons)
    n = defaultdict(int)
    for r in records:
        n[(r["stat"], r["win"])] += 1
    print("Usable player-games (players with a row in that game):")
    for stat in STATS:
        print(f"  {NAMES[stat]}: tuning {n[(stat, 'tune')]} | test 1 {n[(stat, 'e1')]} | test 2 {n[(stat, 'e2')]}")
    P = learn(records)

    print("\nWhat was learned from the tuning season (1.000 = no effect):")
    for stat in STATS:
        p = P[stat]
        print(f"  {NAMES[stat]}: scale A {p['bias']['A']:.3f}, B {p['bias']['B']:.3f} | spread {p['phi']['C']:.3f}")
        print("     team's implied points (low to high): " + " ".join(f"{p['fi'][i]:.3f}" for i in range(4)))
        print("     spread (big underdog / close / big favorite): " + " ".join(f"{p['fs'][i]:.3f}" for i in range(3)))
        print(f"     wind (calm / 15+ mph): {p['fw'][0]:.3f} {p['fw'][1]:.3f}")

    ev, mae = evaluate(records, P)
    print(f"\nTest rungs scored: {len(ev)}")
    print("\nAverage miss on the stat itself, in yards (lower is better):")
    print(f"  {'':44}" + "".join(f"{NAMES[s]:>14}" for s in STATS))
    for m in MODELS:
        print(f"  {LABELS[m]:44}" + "".join(f"{mean(mae[m][s]):14.2f}" for s in STATS))

    print("\nBrier score on rungs near each player's range (lower is better):")
    print(f"  {'':44}" + "".join(f"{NAMES[s]:>14}" for s in STATS) + f"{'all':>9}{'vs hit rate':>13}")
    base = brier(ev, "H")[0]
    for m in ("H",) + MODELS:
        vals = [brier(ev, m, stat=s)[0] for s in STATS]
        allb = brier(ev, m)[0]
        print(f"  {LABELS[m]:44}" + "".join(f"{v:14.4f}" for v in vals) + f"{allb:9.4f}{(base - allb) / base:13.1%}")

    print("\nBy test season (all stats):")
    for w, name in (("e1", f"{seasons[2]}"), ("e2", f"{seasons[3]} so far")):
        h, c = brier(ev, "H", win=w), brier(ev, "C", win=w)
        print(f"  {name}: {c[1]} rungs | hit rate {h[0]:.4f} | model C {c[0]:.4f} | "
              f"change {(h[0] - c[0]) / h[0]:.1%}")

    best = min(MODELS, key=lambda m: brier(ev, m)[0])
    print(f"\nCalibration of the best model ({LABELS[best]}):")
    for s in STATS:
        calibration(ev, best, s)

    print("\nHow to read this: lower Brier and lower average miss are better. 'vs hit rate' is how much")
    print("better each model is than the last-10 hit rate. In the calibration tables, 'model' and")
    print("'actual' should match. Only player-games where the player recorded a stat are tested, so a")
    print("game he sat out or played without a stat is not in this test. No betting prices are tested.")
    print("\nDone. Send me everything above.")


main()