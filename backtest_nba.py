from collections import defaultdict
from datetime import date
from itertools import groupby
from statistics import mean

import hitrate_nba

STATS = ("PTS", "REB", "AST")
NAMES = {"PTS": "points", "REB": "rebounds", "AST": "assists"}
RUNGS = {
    "PTS": [10, 12, 15, 18, 20, 22, 25, 28, 30, 35],
    "REB": [3, 4, 5, 6, 7, 8, 9, 10, 12, 14],
    "AST": [2, 3, 4, 5, 6, 7, 8, 9, 10, 12],
}
KMAX = {"PTS": 80, "REB": 40, "AST": 35}
MODELS = ("A", "B", "C", "D", "E")
LABELS = {
    "H": "Last-10 hit rate (what the board uses)",
    "A": "A: last-10 average + realistic spread",
    "B": "B: minutes x per-minute rate",
    "C": "C: B + opponent defense",
    "D": "D: C + home/away + rest",
    "E": "E: D + teammates out",
}
MIN_MINUTES = 18
BINS = [0.05, 0.10, 0.15, 0.20, 0.30, 0.40, 0.50, 0.60, 0.70, 0.80, 0.90, 0.95001]


def season_of(d):
    return d.year if d.month >= 10 else d.year - 1


def windows():
    prev = int(hitrate_nba.season_label(1)[:4])
    cur = int(hitrate_nba.season_label()[:4])
    return {
        "tune": (date(prev, 12, 1), date(prev + 1, 1, 31)),
        "e1": (date(prev + 1, 2, 1), date(prev + 1, 7, 1)),
        "e2": (date(cur, 11, 15), date(cur + 1, 7, 1)),
    }


def window_of(d, W):
    for name, (a, b) in W.items():
        if a <= d <= b:
            return name
    return None


def load_rows():
    prev, n1 = hitrate_nba.load_league_log(hitrate_nba.season_label(1), 24 * 30)
    cur, n2 = hitrate_nba.load_league_log(hitrate_nba.season_label(), 24)
    for n in (n1, n2):
        if n:
            print("Note:", n)
    rows = []
    for r in prev + cur:
        if r.get("MIN") is None or not r.get("MATCHUP"):
            continue
        rows.append({
            "d": hitrate_nba.parse_date(r["GAME_DATE"]).date(),
            "gid": r["GAME_ID"],
            "pid": r["PLAYER_ID"],
            "team": r["TEAM_ABBREVIATION"],
            "opp": r["MATCHUP"].split()[-1],
            "home": "vs." in r["MATCHUP"],
            "min": float(r["MIN"]),
            "PTS": float(r["PTS"] or 0),
            "REB": float(r["REB"] or 0),
            "AST": float(r["AST"] or 0),
        })
    rows.sort(key=lambda r: (r["d"], r["gid"]))
    return rows


def walk(rows, W):
    """One pass through time. Each player-game is predicted from earlier games only."""
    hist = defaultdict(list)
    allowed = {s: defaultdict(float) for s in STATS}
    games = defaultdict(int)
    league = {s: 0.0 for s in STATS}
    league_n = 0
    roster = defaultdict(dict)
    records = []
    season = None

    def opp_factor(s, opp):
        n = games.get(opp, 0)
        if n < 5 or league_n == 0:
            return 1.0
        raw = (allowed[s][opp] / n) / (league[s] / league_n)
        return 1 + (raw - 1) * n / (n + 8)

    for d, day_iter in groupby(rows, key=lambda r: r["d"]):
        day = list(day_iter)
        if season_of(d) != season:
            season = season_of(d)
            allowed = {s: defaultdict(float) for s in STATS}
            games = defaultdict(int)
            league = {s: 0.0 for s in STATS}
            league_n = 0
            roster = defaultdict(dict)

        present = defaultdict(set)
        by_gt = defaultdict(list)
        for r in day:
            present[(r["team"], r["gid"])].add(r["pid"])
            by_gt[(r["team"], r["gid"])].append(r)
        absent_cache = {}

        win = window_of(d, W)
        if win:
            for r in day:
                h = hist[r["pid"]]
                if len(h) < 15:
                    continue
                last = h[-40:][::-1]
                m10 = [g["min"] for g in last[:10]]
                wts = [0.85 ** i for i in range(len(m10))]
                ewm = sum(a * b for a, b in zip(wts, m10)) / sum(wts)
                mhat = 0.7 * ewm + 0.3 * mean(g["min"] for g in last[:30])
                if mhat < MIN_MINUTES:
                    continue
                rest_days = (d - h[-1]["d"]).days - 1
                rest = 0 if rest_days <= 0 else min(rest_days, 2)

                key = (r["team"], r["gid"])
                if key not in absent_cache:
                    ng = games.get(r["team"], 0)
                    tot = 0.0
                    for pid, (n, msum, last_idx) in roster[r["team"]].items():
                        if pid in present[key]:
                            continue
                        if n >= 5 and msum / n >= 15 and ng - last_idx <= 20:
                            tot += msum / n
                    absent_cache[key] = tot
                tot = absent_cache[key]
                bucket = 0 if tot <= 0 else (1 if tot <= 25 else (2 if tot <= 60 else 3))

                rec = {"win": win, "loc": "home" if r["home"] else "away", "rest": rest,
                       "abs": bucket, "act": {}, "A": {}, "B": {}, "C": {}, "last10": {}}
                for s in STATS:
                    vals10 = [g[s] for g in last[:10]]
                    m15 = sum(g["min"] for g in last[:15])
                    s15 = sum(g[s] for g in last[:15])
                    m40 = sum(g["min"] for g in last)
                    s40 = sum(g[s] for g in last)
                    r15 = s15 / m15 if m15 > 0 else 0.0
                    r40 = s40 / m40 if m40 > 0 else 0.0
                    mu_b = mhat * (0.5 * r15 + 0.5 * r40)
                    rec["act"][s] = r[s]
                    rec["A"][s] = mean(vals10)
                    rec["B"][s] = mu_b
                    rec["C"][s] = mu_b * opp_factor(s, r["opp"])
                    rec["last10"][s] = vals10
                records.append(rec)

        # now add this date's games to the running totals
        gm = defaultdict(dict)
        for (team, gid), rs in by_gt.items():
            gm[gid][team] = {s: sum(x[s] for x in rs) for s in STATS}
        for gid, teams in gm.items():
            if len(teams) != 2:
                continue
            (t1, a), (t2, b) = teams.items()
            for s in STATS:
                allowed[s][t1] += b[s]
                allowed[s][t2] += a[s]
                league[s] += a[s] + b[s]
            league_n += 2
            for t in (t1, t2):
                games[t] += 1
                for x in by_gt[(t, gid)]:
                    e = roster[t].setdefault(x["pid"], [0, 0.0, 0])
                    e[0] += 1
                    e[1] += x["min"]
                    e[2] = games[t]
        for r in day:
            hist[r["pid"]].append(r)
    return records


def group_factors(recs, s, base, keyfn, keys, k=400):
    total = sum(r["act"][s] for r in recs) / sum(base(r) for r in recs)
    out = {}
    for key in keys:
        g = [r for r in recs if keyfn(r) == key]
        if not g:
            out[key] = 1.0
            continue
        raw = (sum(r["act"][s] for r in g) / sum(base(r) for r in g)) / total
        out[key] = 1 + (raw - 1) * len(g) / (len(g) + k)
    return out


def mu_of(m, r, s, p):
    if m == "A":
        mu = r["A"][s] * p["bias"]["A"]
    elif m == "B":
        mu = r["B"][s] * p["bias"]["B"]
    else:
        mu = r["C"][s] * p["bias"]["C"]
        if m in ("D", "E"):
            mu *= p["fh"][r["loc"]] * p["fr"][r["rest"]]
        if m == "E":
            mu *= p["fa"][r["abs"]]
    return max(mu, 0.05)


def learn(records):
    tune = [r for r in records if r["win"] == "tune"]
    if len(tune) < 500:
        raise SystemExit("Not enough tuning data found. Send me the lines above this message.")
    P = {}
    for s in STATS:
        act = sum(r["act"][s] for r in tune)
        p = {
            "bias": {m: act / sum(r[m][s] for r in tune) for m in ("A", "B", "C")},
            "fh": {"home": 1.0, "away": 1.0},
            "fr": {0: 1.0, 1: 1.0, 2: 1.0},
            "fa": {0: 1.0, 1: 1.0, 2: 1.0, 3: 1.0},
        }
        p["fh"] = group_factors(tune, s, lambda r: mu_of("C", r, s, p), lambda r: r["loc"], ("home", "away"))
        p["fr"] = group_factors(tune, s, lambda r: mu_of("D", r, s, p), lambda r: r["rest"], (0, 1, 2))
        p["fa"] = group_factors(tune, s, lambda r: mu_of("D", r, s, p), lambda r: r["abs"], (0, 1, 2, 3))
        p["phi"] = {}
        for m in MODELS:
            num = sum((r["act"][s] - mu_of(m, r, s, p)) ** 2 - mu_of(m, r, s, p) for r in tune)
            den = sum(mu_of(m, r, s, p) ** 2 for r in tune)
            p["phi"][m] = max(num / den, 0.002)
        P[s] = p
    return P


def nb_pmf_list(mu, phi, kmax):
    r = 1.0 / max(phi, 0.002)
    pm = [(r / (r + mu)) ** r]
    q = mu / (r + mu)
    for i in range(kmax):
        pm.append(pm[-1] * (r + i) / (i + 1) * q)
    return pm


def tail_from_pmf(pm):
    tail = [0.0] * (len(pm) + 1)
    run = 0.0
    for k in range(len(pm) - 1, -1, -1):
        run += pm[k]
        tail[k] = run
    return tail          # tail[k] = chance of k or more


def evaluate(records, P):
    ev = []
    mae = {m: {s: [] for s in STATS} for m in MODELS}
    for r in records:
        if r["win"] == "tune":
            continue
        for s in STATS:
            p = P[s]
            mus = {m: mu_of(m, r, s, p) for m in MODELS}
            for m in MODELS:
                mae[m][s].append(abs(r["act"][s] - mus[m]))
            tails = {m: tail_from_pmf(nb_pmf_list(mus[m], p["phi"][m], KMAX[s])) for m in MODELS}
            vals = r["last10"][s]
            for k in RUNGS[s]:
                if not 0.05 <= tails["E"][k] <= 0.95:
                    continue
                pr = {m: tails[m][k] for m in MODELS}
                hits = sum(1 for v in vals if v >= k)
                pr["H"] = (hits + 0.5) / (len(vals) + 1)
                ev.append((s, r["win"], 1 if r["act"][s] >= k else 0, pr))
    return ev, mae


def brier(events, m, stat=None, win=None):
    xs = [(e[3][m] - e[2]) ** 2 for e in events
          if (stat is None or e[0] == stat) and (win is None or e[1] == win)]
    return (sum(xs) / len(xs), len(xs)) if xs else (float("nan"), 0)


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
        mp = mean(p for p, _ in g)
        ay = mean(y for _, y in g)
        print(f"    {lo:.0%}-{min(hi, 0.95):.0%}: {len(g):5d} rungs | model {mp:5.1%} ({amer(mp)}) "
              f"| actual {ay:5.1%} | gap {ay - mp:+.1%}")


def main():
    print("Loading saved game logs (no credits are used)...")
    rows = load_rows()
    W = windows()
    print(f"{len(rows)} player-games loaded. Walking forward through time (about a minute)...")
    records = walk(rows, W)
    n = defaultdict(int)
    for r in records:
        n[r["win"]] += 1
    print(f"Usable player-games: tuning {n['tune']} | test 1 {n['e1']} | test 2 {n['e2']}")
    P = learn(records)

    print("\nWhat was learned from the tuning period (1.000 = no effect):")
    for s in STATS:
        p = P[s]
        print(f"  {NAMES[s]}: home {p['fh']['home']:.3f}, away {p['fh']['away']:.3f} | "
              f"rest: back-to-back {p['fr'][0]:.3f}, 1 day {p['fr'][1]:.3f}, 2+ days {p['fr'][2]:.3f} | "
              f"teammates out (none/some/more/lots): " + " ".join(f"{p['fa'][b]:.3f}" for b in range(4)))

    ev, mae = evaluate(records, P)
    print(f"\nTest rungs scored: {len(ev)}")

    print("\nAverage miss on the stat itself (lower is better):")
    print(f"  {'':42}" + "".join(f"{NAMES[s]:>10}" for s in STATS))
    for m in MODELS:
        print(f"  {LABELS[m]:42}" + "".join(f"{mean(mae[m][s]):10.3f}" for s in STATS))

    print("\nBrier score on rungs near each player's range (lower is better):")
    print(f"  {'':42}" + "".join(f"{NAMES[s]:>10}" for s in STATS) + f"{'all':>9}{'vs hit rate':>13}")
    base = brier(ev, "H")[0]
    for m in ("H",) + MODELS:
        vals = [brier(ev, m, stat=s)[0] for s in STATS]
        allb = brier(ev, m)[0]
        print(f"  {LABELS[m]:42}" + "".join(f"{v:10.4f}" for v in vals) + f"{allb:9.4f}{(base - allb) / base:13.1%}")

    print("\nBy test period (all stats):")
    for w, name in (("e1", "last season, Feb to Apr"), ("e2", "this season, Nov 15 on")):
        h, c = brier(ev, "H", win=w), brier(ev, "E", win=w)
        print(f"  {name}: {c[1]} rungs | hit rate {h[0]:.4f} | model E {c[0]:.4f} | "
              f"change {(h[0] - c[0]) / h[0]:.1%}")

    best = min(MODELS, key=lambda m: brier(ev, m)[0])
    print(f"\nCalibration of the best model ({LABELS[best]}):")
    for s in STATS:
        calibration(ev, best, s)

    print("\nHow to read this:")
    print("  Brier and 'average miss' are lower-is-better. 'vs hit rate' is how much better each model")
    print("  is than the last-10 hit rate. In the calibration tables the model and actual columns should")
    print("  match. A positive gap means the rungs hit MORE often than the model said.")
    print("  Model E uses who actually sat out. The live page will only know the injury report,")
    print("  so expect less benefit there. This does not test profit: there are no past betting prices.")


main()