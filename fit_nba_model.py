import json
import math
from datetime import datetime

src = open("backtest_nba.py", encoding="utf-8").read().rsplit("\nmain()", 1)[0]
bt = {"__name__": "backtest_core"}
exec(compile(src, "backtest_nba.py", "exec"), bt)

STATS = bt["STATS"]
NAMES = bt["NAMES"]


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


def main():
    print("Loading saved game logs (no credits are used)...")
    rows = bt["load_rows"]()
    W = bt["windows"]()
    print("Fitting the model. This takes about a minute...")
    records = bt["walk"](rows, W)
    P = bt["learn"](records)
    ev, _ = bt["evaluate"](records, P)
    e1 = [e for e in ev if e[1] == "e1"]

    out = {"fitted": datetime.now().strftime("%Y-%m-%d %H:%M"), "stats": {}}
    for s in STATS:
        p = P[s]
        a, b = 0.0, 1.0
        if s == "PTS":                       # the correction only helped points
            a, b = fit_platt([(e[3]["F"], e[2]) for e in e1 if e[0] == s])
        out["stats"][s] = {
            "bias": p["bias"]["C"],
            "phi": p["phi"]["F"],
            "fa": {str(k): v for k, v in p["fa"].items()},
            "platt": [a, b],
        }
        print(f"  {NAMES[s]}: scale {p['bias']['C']:.3f} | spread {p['phi']['F']:.3f} | "
              f"teammates out {[round(p['fa'][k], 3) for k in range(4)]} | correction {a:+.3f}, {b:.3f}")
    with open("nba_model.json", "w") as f:
        json.dump(out, f, indent=1)
    print("\nSaved nba_model.json. Run python test_projections.py next.")


main()