import projections_nba as pj

data = pj.build()
for n in data["notes"]:
    print("Note:", n)
print(f"Games in the next {pj.HOURS_AHEAD} hours: {len(data['games'])}")

for g in data["games"][:2]:
    print("\n" + g["game"], "| starts", g["commence"])
    for team, a in g["absent"].items():
        print(f"  {team}: teammates-out level {a['bucket']} ({a['minutes']} minutes) {a['names']}")
    for o in g["out"]:
        print(f"  OUT: {o['name']} ({o['team']}, about {o['minutes']} min) {o['status']} {o['note']}")
    for p in g["players"][:4]:
        flag = f" | minutes {p['min_flag']}" if p["min_flag"] else ""
        print(f"\n  {p['name']} ({p['team']} vs {p['opp']}) projected {p['minutes']:.0f} min{flag}"
              + (f" | injury: {p['injury']}" if p["injury"] else ""))
        for s in ("PTS", "REB", "AST"):
            st = p["stats"][s]
            ladder = "  ".join(f"{r['k']}+ {r['p'] * 100:.0f}% ({r['odds']})" for r in st["ladder"])
            print(f"     {pj.NAMES[s]:9} projected {st['mu']:5.1f} | last 10 avg {st['avg10']:5.1f} "
                  f"| opponent x{st['opp_factor']:.2f} | teammates x{st['absent_factor']:.2f}")
            print(f"        {ladder}")
            m = st.get("market")
            if m:
                fair = f"{m['fair_over'] * 100:.0f}%" if m.get("fair_over") else "n/a"
                print(f"        market line {m['line']}: model says over {m['model_over'] * 100:.0f}% "
                      f"| the market's fair over {fair}")

print("\nDone. Send me everything above.")