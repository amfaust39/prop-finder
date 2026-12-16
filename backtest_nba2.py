import math
from statistics import mean

src = open("backtest_nba.py", encoding="utf-8").read().rsplit("\nmain()", 1)[0]
bt = {"__name__": "backtest_core"}
exec(compile(src, "backtest_nba.py", "exec"), bt)

STATS, NAMES, BINS = bt["STATS"], bt["NAMES"], bt["BINS"]
brier, amer = bt["brier"], bt["amer"]


def mu_new(m, r, s, p):
    if m == "A":
        mu = r["A"][s] * p["bias"]["A"]
    elif m == "B":
        mu = r["B"][s] * p["bias"]["B"]
    else:
        mu = r["C"][s] * p["bias"]["C"]
        if m in ("D", "E"):
            mu *= p["fh"][r["loc"]] * p["fr"][r["rest"]]
        if m in ("E", "F"):
            mu *= p["fa"][r["abs"]]
    return max(mu, 0.05)


bt["mu_of"] = mu_new
bt["MODELS"] = ("C", "D", "E", "F")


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


def main2():
    print("Loading saved game logs (no credits are used)...")
    rows = bt["load_rows"]()
    W = bt["windows"]()
    print("Walking forward through time (about a minute)...")
    records = bt["walk"](rows, W)
    P = bt["learn"](records)
    ev, _ = bt["evaluate"](records, P)
    e1 = [e for e in ev if e[1] == "e1"]
    e2 = [e for e in ev if e[1] == "e2"]
    print(f"Test rungs: last season {len(e1)} | this season {len(e2)}")

    names = {"H": "Last-10 hit rate", "C": "C: minutes x rate + opponent",
             "D": "D: C + home/rest", "E": "E: D + teammates out",
             "F": "F: C + teammates out (no home/rest)"}
    print("\nDoes dropping home/away and rest hurt? (Brier, lower is better)")
    for w, label in (("e1", "last season"), ("e2", "this season")):
        print(f"  {label}:")
        for m in ("H", "C", "D", "E", "F"):
            print(f"    {names[m]:38} {brier(ev, m, win=w)[0]:.4f}")

    print("\nCorrection fitted on last season, tested on this season:")
    for s in STATS:
        a, b = fit_platt([(e[3]["F"], e[2]) for e in e1 if e[0] == s])
        for e in e1 + e2:
            if e[0] == s:
                e[3]["Fcal"] = sigmoid(a + b * logit(e[3]["F"]))
        print(f"  {NAMES[s]}: shift {a:+.3f}, stretch {b:.3f} "
              "(a stretch below 1 pulls probabilities toward 50%)")

    print("\nThis season (never seen by the correction), Brier score:")
    print(f"  {'':22}" + "".join(f"{NAMES[s]:>10}" for s in STATS) + f"{'all':>10}")
    for m, label in (("H", "last-10 hit rate"), ("F", "model F as is"), ("Fcal", "model F corrected")):
        vals = [brier(ev, m, stat=s, win="e2")[0] for s in STATS]
        allv = brier(ev, m, win="e2")[0]
        print(f"  {label:22}" + "".join(f"{v:10.4f}" for v in vals) + f"{allv:10.4f}")

    print("\nCalibration this season, grouped by the model's original chance:")
    for s in STATS:
        pts = [(e[3]["F"], e[3]["Fcal"], e[2]) for e in e2 if e[0] == s]
        print(f"  {NAMES[s]}:")
        for lo, hi in zip(BINS, BINS[1:]):
            g = [t for t in pts if lo <= t[0] < hi]
            if len(g) < 30:
                continue
            before = mean(t[0] for t in g)
            after = mean(t[1] for t in g)
            actual = mean(t[2] for t in g)
            print(f"    {lo:.0%}-{min(hi, 0.95):.0%}: {len(g):5d} rungs | before {before:5.1%} | "
                  f"after {after:5.1%} ({amer(after)}) | actual {actual:5.1%} | "
                  f"still off by {(actual - after) / after:+.0%}")
    print("\nDone. Send me everything above.")


main2()