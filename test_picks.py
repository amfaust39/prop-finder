from collections import Counter

import picks

data = picks.build("nba")
if data.get("error"):
    print(data["error"])
    raise SystemExit
print("Lines pulled:", data["lines_updated"], "| games:", data["games"],
      "| lines saved:", data["n_lines"], "| rows:", len(data["rows"]))
for n in data["notes"]:
    print("Note:", n)
print(dict(Counter(r["label"] for r in data["rows"])))
rows = sorted(data["rows"], key=lambda r: (picks.RANK[r["label"]], r["edge"]), reverse=True)
for r in rows[:10]:
    mk = f"{r['fair_over'] * 100:.0f}%" if r["fair_over"] is not None else "n/a"
    print(f"{r['label']:12} {r['edge'] * 100:+5.1f}% (model alone {r['edge_model'] * 100:+5.1f}%) | "
          f"{r['player']} {r['side']} {r['line']:g} {r['stat']} @ {r['odds']:.2f} | "
          f"model over {r['model_over'] * 100:.0f}%, market {mk} | {r['game']}")
    for text, warn in r["why"]:
        print("      -", text, "(!)" if warn else "")
print("\nDone. Send me everything above.")