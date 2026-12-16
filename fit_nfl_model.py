import json
import math
from datetime import datetime
from statistics import mean

src = open("backtest_nfl.py", encoding="utf-8").read().rsplit("\nmain()", 1)[0]
bt = {"__name__": "backtest_core"}
exec(compile(src, "backtest_nfl.py", "exec"), bt)

STATS, NAMES = bt["STATS"], bt["NAMES"]
nb_tail, mu_of = bt["nb_tail"], bt["mu_of"]
CAL_BINS = [0.0, 0.10, 0.20, 0.40, 0.60, 0.80, 1.0001]
MIN_GAIN = 0.0005


def logit(p):
    p = min(max(p, 0.001), 0.999)
    return math.log(p / (1 - p))


def sigmoid(z):
    return 1 / (1 + math.exp(-z))


def fit_platt(pts):
    """A shift and a stretch on the log-odds, fitted so chances match results."""
    xs = [(logit(p), y) for p, y in pts]
    a, b = 0.0, 1.0
    for _ in range(30):
        g0 = g1 = h00 = h01 = h11 = 0.0
        for x, y in xs:
            q = sigmoid(a + b * x)
            d = q - y
            w = q * (1 - q)
            g0 += d
            g1 += d * x
            h00 += w
            h01 += w * x
            h11 += w * x * x
        det = h00 * h11 - h01 * h01
        if abs(det) < 1e-12:
            break
        da = (h11 * g0 - h01 * g1) / det
        db = (h00 * g1 - h01 * g0) / det
        a -= da
        b -= db
        if abs(da) + abs(db) < 1e-9:
            break
    return a, b


def rung_points(recs, p, stat):
    pts = []
    for r in recs:
        tail = nb_tail(mu_of("B", r, p), p["phi"]["B"], STATS[stat]["kmax"])
        for k in STATS[stat]["rungs"]:
            if 0.05 <= tail[k] <= 0.95:
                pts.append((tail[k], 1 if r["act"] >= k else 0))
    return pts


def show(pts, a, b, label):
    print(f"  {label}")
    for lo, hi in zip(CAL_BINS, CAL_BINS[1:]):
        g = [(x, y) for x, y in pts if lo <= x < hi]
        if len(g) < 30:
            continue
        raw = mean(x for x, _ in g)
        cor = mean(sigmoid(a + b * logit(x)) for x, _ in g)
        act = mean(y for _, y in g)
        print(f"    model said {lo:.0%}-{min(hi, 1.0):.0%}: {len(g):5d} rungs | as is {raw:5.1%} "
              f"| corrected {cor:5.1%} | actual {act:5.1%}")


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

    out = {"fitted": datetime.now().strftime("%Y-%m-%d %H:%M"), "stats": {}}
    print(f"\nCorrection fitted on {seasons[2]}, tested on {seasons[3]} (it never saw {seasons[3]}):")
    for stat in STATS:
        p = P[stat]
        e1 = rung_points([r for r in records if r["win"] == "e1" and r["stat"] == stat], p, stat)
        e2 = rung_points([r for r in records if r["win"] == "e2" and r["stat"] == stat], p, stat)
        a, b = fit_platt(e1)
        asis = mean((x - y) ** 2 for x, y in e2)
        cor = mean((sigmoid(a + b * logit(x)) - y) ** 2 for x, y in e2)
        use = (asis - cor) > MIN_GAIN
        print(f"\n{NAMES[stat]}: {len(e2)} rungs | Brier as is {asis:.4f} | corrected {cor:.4f} | "
              f"shift {a:+.3f}, stretch {b:.3f} | {'USE the correction' if use else 'no correction'}")
        show(e2, a, b, f"calibration in {seasons[3]}:")
        fa, fb = fit_platt(e1 + e2) if use else (0.0, 1.0)
        out["stats"][stat] = {"bias": p["bias"]["B"], "phi": p["phi"]["B"],
                              "platt": [fa, fb], "use_platt": use}

    with open("nfl_model.json", "w") as f:
        json.dump(out, f, indent=1)
    print("\nSaved nfl_model.json.")
    print("Done. Send me everything above.")


main()