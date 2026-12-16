from itertools import groupby
from statistics import mean

src = open("backtest_nfl.py", encoding="utf-8").read().rsplit("\nmain()", 1)[0]
patched = src.replace('"win": window[season], "stat": stat,',
                      '"win": window[season], "wk": week, "stat": stat,')
if patched == src:
    raise SystemExit("Could not patch backtest_nfl.py. Send me this message.")
bt = {"__name__": "backtest_core"}
exec(compile(patched, "backtest_nfl.py", "exec"), bt)

STATS, NAMES, BINS = bt["STATS"], bt["NAMES"], bt["BINS"]
nb_tail, mu_of, amer = bt["nb_tail"], bt["mu_of"], bt["amer"]
K = 100
GRID = (0.8, 1.0, 1.3, 1.7)
MODES = (("H", "last-10 hit rate"), ("asis", "model B as is"),
         ("adapt", "model B + in-season scale"),
         ("both", "model B + in-season scale + spread"))


def adaptive_scales(recs, p):
    """A scale for each record, built only from earlier weeks of the same season."""
    scales = []
    sum_act = sum_mu = 0.0
    n = 0
    for wk, grp in groupby(recs, key=lambda r: r["wk"]):
        grp = list(grp)
        ratio = (sum_act / sum_mu) if sum_mu > 0 else 1.0
        scale = 1 + (ratio - 1) * n / (n + K)
        scales.extend([scale] * len(grp))
        for r in grp:
            sum_act += r["act"]
            sum_mu += mu_of("B", r, p)
            n += 1
    return scales


def rungs_for(r, p, stat):
    base = nb_tail(mu_of("B", r, p), p["phi"]["B"], STATS[stat]["kmax"])
    return [k for k in STATS[stat]["rungs"] if 0.05 <= base[k] <= 0.95]


def score(recs, rungs, p, stat, scales, gm, mode):
    tot = n = 0
    pts = []
    for r, sc, ks in zip(recs, scales, rungs):
        if not ks:
            continue
        if mode == "H":
            vals = r["last10"]
            probs = {k: (sum(1 for v in vals if v >= k) + 0.5) / (len(vals) + 1) for k in ks}
        else:
            mu = max(mu_of("B", r, p) * (1.0 if mode == "asis" else sc), 1.0)
            phi = p["phi"]["B"] * (gm if mode == "both" else 1.0)
            tail = nb_tail(mu, phi, STATS[stat]["kmax"])
            probs = {k: tail[k] for k in ks}
        for k, pr in probs.items():
            y = 1 if r["act"] >= k else 0
            tot += (pr - y) ** 2
            n += 1
            pts.append((pr, y))
    return tot, n, pts


def calib(pts, stat):
    print(f"  {NAMES[stat]}: model says -> what actually happened")
    for lo, hi in zip(BINS, BINS[1:]):
        g = [(a, b) for a, b in pts if lo <= a < hi]
        if len(g) < 30:
            continue
        mp, ay = mean(a for a, _ in g), mean(b for _, b in g)
        print(f"    {lo:.0%}-{min(hi, 0.95):.0%}: {len(g):5d} rungs | model {mp:5.1%} ({amer(mp)}) "
              f"| actual {ay:5.1%} | gap {ay - mp:+.1%}")


def main():
    stats_nfl = bt["stats_nfl"]
    season = stats_nfl.current_season()
    seasons = [season - 3, season - 2, season - 1, season]
    print("Loading NFL weekly stats (free, no credits)...")
    rows = []
    for s in seasons:
        rows += stats_nfl.load_season(s)
    rows = [r for r in rows if r.get("season_type") in (None, "REG") and r.get("player_id")
            and r.get("week") is not None and r.get("season") is not None]
    rows.sort(key=lambda r: (r["season"], r["week"]))
    info = bt["load_info"](seasons)
    print("Walking forward through time...")
    records = bt["walk"](rows, info, seasons)
    P = bt["learn"](records)

    totals = {w: {m: [0.0, 0] for m, _ in MODES} for w in ("e1", "e2")}
    cal = {}
    for stat in STATS:
        p = P[stat]
        data = {}
        for w in ("e1", "e2"):
            recs = [r for r in records if r["win"] == w and r["stat"] == stat]
            data[w] = (recs, adaptive_scales(recs, p), [rungs_for(r, p, stat) for r in recs])
        recs1, sc1, ks1 = data["e1"]

        def b1(g):
            t, n, _ = score(recs1, ks1, p, stat, sc1, g, "both")
            return t / n

        gm = min(GRID, key=b1)
        print(f"\n  {NAMES[stat]}: spread multiplier chosen on {seasons[2]}: {gm}")
        for w, label in (("e1", seasons[2]), ("e2", seasons[3])):
            recs, sc, ks = data[w]
            print(f"    {label}: average in-season scale applied {mean(sc):.3f} "
                  "(1.000 means the 2024 fit was right that year)")
            for m, _ in MODES:
                t, n, pts = score(recs, ks, p, stat, sc, gm, m)
                totals[w][m][0] += t
                totals[w][m][1] += n
                if w == "e2" and m == "adapt":
                    cal[stat] = pts

    for w, label in (("e1", f"{seasons[2]} (the spread multiplier was chosen here, so 'both' is flattered)"),
                     ("e2", f"{seasons[3]} so far (the clean test)")):
        print(f"\nAll three stats, {label}. Lower Brier is better:")
        base = totals[w]["H"][0] / totals[w]["H"][1]
        for m, name in MODES:
            b = totals[w][m][0] / totals[w][m][1]
            print(f"  {name:40} {b:.4f}  ({(base - b) / base:+.1%} vs hit rate)")

    print(f"\nCalibration of 'model B + in-season scale' on {seasons[3]}:")
    for stat in STATS:
        calib(cal[stat], stat)
    print("\nDone. Send me everything above.")


main()