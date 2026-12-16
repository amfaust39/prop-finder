import hitrate_nba
import picks
from collections import Counter

data = picks.build("nba")
print("Lines pulled:", data.get("lines_updated"))
for n in data.get("notes", []):
    print("Note:", n)
pulled = picks.local_dt(data.get("lines_updated"))
inj = hitrate_nba.load_injuries(fresh=True)
print("\nInjury entries updated after your lines were pulled:")
found = False
for rec in inj.values():
    d = picks.espn_dt(rec.get("date"))
    if d and pulled and d > pulled:
        found = True
        print(f"  {rec['name']} ({rec['team']}): {rec['status']}, updated {picks.clock(d)}")
if not found:
    print("  none")
print("\nBanners:", data["news"])
print("Labels:", dict(Counter(r["label"] for r in data["rows"])))