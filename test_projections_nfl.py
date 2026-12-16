import projections_nfl as pj

data = pj.build()
for n in data["notes"]:
    print("Note:", n)
print(f"Games in the next {pj.HOURS_AHEAD} hours: {len(data['games'])}")

for g in data["games"][:1]:
    print("\n" + g["game"], "| starts", g["commence"])
    for team, a in g["absent"].items():
        if a["names"]:
            print(f"  {team} key players out: {a['names']}")
    for p in g["players"][:8]:
        print(f"\n  {p['name']} ({p['team']} {p['pos']} vs {p['opp']})"
              + (f" | injury: {p['injury']}" if p["injury"] else ""))
        for s, st in p["stats"].items():
            ladder = "  ".join(f"{r['k']}+ {r['p'] * 100:.0f}% ({r['odds']})" for r in st["ladder"])
            print(f"     {s:14} projected {st['mu']:6.1f} | last 10 avg {st['avg10']:6.1f} "
                  f"| opponent x{st['opp_factor']:.2f}")
            print(f"        {ladder}")
print("\nDone. Send me everything above.")