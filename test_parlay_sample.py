import random
import parlay

random.seed(3)
rows = []
for g in range(8):
    for k in range(4):
        odds = random.choice([1.77, 1.87, 1.91, 1.96, 2.05, 2.2, 2.4, 3.0])
        pm = random.uniform(0.40, 0.62)
        rows.append({"player": "Player %d-%d" % (g, k), "stat": "points", "side": "Over", "line": 10.5 + k,
                     "odds": odds, "game": "Team %d @ Team X" % g, "event_id": "e%d" % g,
                     "commence": "2030-01-01T00:00:00Z", "label": random.choice(["Lean", "Lean", "Slight lean", "Model view"]),
                     "edge": random.uniform(0.02, 0.09), "p_side": pm, "edge_model": pm * odds - 1,
                     "edge_market": random.choice([None, pm * odds - 1.01]), "why": [["x", k == 0]]})
legs = parlay.pool_from_rows(rows, "nba", min_rank=2)
print("pool", len(legs))
combos, capped = parlay.search(legs, 1 + 2000 / 100, tol=0.15, max_legs=6)
print("found", len(combos), "capped", capped)
for c in combos[:3]:
    print(c["american"], "legs", len(c["legs"]), "games", c["n_games"],
          "chance %.1f%% (1 in %.0f)" % (100 * c["p_blend"], c["one_in"]),
          "edge %+.1f%%" % (100 * c["edge"]))
    for l in c["legs"]:
        print("   ", l["player"], l["side"], l["line"], l["odds"])
