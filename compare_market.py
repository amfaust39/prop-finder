from statistics import mean

import projections_nba as pj

data = pj.build()
for n in data["notes"]:
    print("Note:", n)

rows = []
for g in data["games"]:
    for p in g["players"]:
        bucket = g["absent"][p["team"]]["bucket"]
        for s in pj.STATS:
            m = p["stats"][s].get("market")
            if m and m.get("fair_over") is not None:
                rows.append({
                    "stat": pj.NAMES[s], "name": p["name"], "game": g["game"],
                    "line": m["line"], "model": m["model_over"], "fair": m["fair_over"],
                    "bucket": bucket, "mu": p["stats"][s]["mu"],
                })

print(f"Player lines with a market price to compare: {len(rows)}")
if not rows:
    print("None matched. Pull props first (main page, NBA, Search 2 games, Refresh odds), then run this again.")
    raise SystemExit

print("\nModel's chance of the Over minus the market's fair chance (0 means they agree):")
for stat in ("points", "rebounds", "assists"):
    g = [r for r in rows if r["stat"] == stat]
    if g:
        d = [r["model"] - r["fair"] for r in g]
        print(f"  {stat:9} {len(g):3d} lines | average gap {mean(d) * 100:+.1f} points | "
              f"model lower on {sum(1 for x in d if x < 0)} of {len(d)}")

print("\nBy teammates-out level (the suspect factor):")
for label, test in (("no listed injuries (level 0)", lambda r: r["bucket"] == 0),
                    ("some listed injuries (level 1+)", lambda r: r["bucket"] > 0)):
    g = [r for r in rows if test(r)]
    if g:
        print(f"  {label}: {len(g)} lines | average gap "
              f"{mean(r['model'] - r['fair'] for r in g) * 100:+.1f} points")

print("\nBiggest disagreements:")
for r in sorted(rows, key=lambda r: abs(r["model"] - r["fair"]), reverse=True)[:10]:
    print(f"  {r['name']} {r['stat']} {r['line']}: model over {r['model'] * 100:.0f}% | "
          f"market fair over {r['fair'] * 100:.0f}% | projected {r['mu']:.1f} | {r['game']}")

print("\nDone. Send me everything above.")