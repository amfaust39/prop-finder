from statistics import mean

src = open("backtest_nfl.py", encoding="utf-8").read().rsplit("\nmain()", 1)[0]
bt = {"__name__": "backtest_core"}
exec(compile(src, "backtest_nfl.py", "exec"), bt)

STATS, NAMES, BINS = bt["STATS"], bt["NAMES"], bt["BINS"]
nb_tail, mu_of, amer = bt["nb_tail"], bt["mu_of"], bt["amer"]
GRID = (0.8, 1.0, 1.3, 1.7, 2.2, 3.0)
KEYS = (("H", "last-10 hit rate"), ("asis", "model B as is (tuned on 2024)"),
        ("scale", "model B rescaled to 2025"), ("both", "model B rescaled + spread adjusted"))


def prep(recs, p, stat):
    out = []
    for r in recs:
        mu = mu_of("B", r, p)
        base = nb_tail(mu, p["phi"]["B"], STATS[stat]["kmax"])
        rungs = [k for k in STATS[stat]["rungs"] if 0.05 <= base[k] <= 0.95]
        if rungs:
            out.append((r, mu, rungs))
    return out


def sq(items, scale, gm, p, stat):
    tot = n = 0
    for r, mu, rungs in items:
        tail = nb_tail(max(mu * scale, 1.0), p["phi"]["B"] * gm, STATS[stat]["kmax"])
        for k in rungs:
            tot += (tail[k] - (1 if r["act"] >= k else 0)) ** 2
            n += 1
    return tot, n


def sq_hit(items):
    tot = n = 0
    for r, mu, rungs in items:
        vals = r["last10"]
        for k in rungs:
            ph = (sum(1 for v in vals if v >= k) + 0.5) / (len(vals) + 1)
            tot += (ph - (1 if r["act"] >= k else 0)) ** 2
            n += 1
    return tot, n


def calib(items, scale, gm, p, stat):
    pts = []
    for r, mu, rungs in items:
        tail = nb_tail(max(mu * scale, 1.0), p["phi"]["B"] * gm, STATS[stat]["kmax"])
        for k in rungs:
            pts.append((tail[k], 1 if r["act"] >= k else 0))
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

    totals = {k: [0.0, 0] for k, _ in KEYS}
    chosen = {}
    print(f"\nCorrection fitted on {seasons[2]}, tested on {seasons[3]} (never seen by the correction):")
    for stat in STATS:
        p = P[stat]
        rec1 = [r for r in records if r["win"] == "e1" and r["stat"] == stat]
        rec2 = [r for r in records if r["win"] == "e2" and r["stat"] == stat]
        e1, e2 = prep(rec1, p, stat), prep(rec2, p, stat)
        scale = sum(r["act"] for r in rec1) / sum(mu_of("B", r, p) for r in rec1)

        def e1_brier(g):
            t, n = sq(e1, scale, g, p, stat)
            return t / n

        gm = min(GRID, key=e1_brier)
        chosen[stat] = (scale, gm)
        res = {"H": sq_hit(e2), "asis": sq(e2, 1.0, 1.0, p, stat),
               "scale": sq(e2, scale, 1.0, p, stat), "both": sq(e2, scale, gm, p, stat)}
        for k, (t, n) in res.items():
            totals[k][0] += t
            totals[k][1] += n
        print(f"\n  {NAMES[stat]}: scale {scale:.3f} (1.000 would mean the tuning scale still fits), "
              f"spread multiplier {gm}")
        for k, label in KEYS:
            t, n = res[k]
            print(f"    {label:38} Brier {t / n:.4f} ({n} rungs)")

    print(f"\nAll three stats together, {seasons[3]} so far (lower Brier is better):")
    base = totals["H"][0] / totals["H"][1]
    for k, label in KEYS:
        b = totals[k][0] / totals[k][1]
        print(f"  {label:38} {b:.4f}  ({(base - b) / base:+.1%} vs hit rate)")

    print(f"\nCalibration of the corrected model on {seasons[3]}:")
    for stat in STATS:
        scale, gm = chosen[stat]
        calib(prep([r for r in records if r["win"] == "e2" and r["stat"] == stat], P[stat], stat),
              scale, gm, P[stat], stat)
    print("\nDone. Send me everything above.")


main()