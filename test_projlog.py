import os

import projlog

projlog.LOG_FILE = "predictions_test.json"
if os.path.exists(projlog.LOG_FILE):
    os.remove(projlog.LOG_FILE)

base = {"event_id": "t1", "game": "Test", "commence": "2026-12-12T20:00:00Z", "mu": 10.0}
items = [
    dict(base, player="Anthony Davis", stat="points", k=10, model_p=0.6),
    dict(base, player="Anthony Davis", stat="points", k=15, model_p=0.3),
    dict(base, player="Anthony Davis", stat="rebounds", k=11, model_p=0.5, price=2.1),
    dict(base, player="Anthony Davis", stat="assists", k=3, model_p=0.4, market_p=0.45),
]
print("First track:", projlog.track({"entries": items}))
print("Second track:", projlog.track({"entries": items}))
print("Grade:", projlog.grade_all())
for e in projlog.load():
    print(f"  {e['stat']:9} {e['k']}+ -> {e['status']} (actual {e['actual']})")
r = projlog.report()
print("Report:", r["graded"], "graded, priced:", r.get("priced"))
print("Expect: added 4, then skipped 4, graded 4. Points 10+ hit, points 15+ miss, rebounds 11+ hit,")
print("assists 3+ miss. Priced: 1 rung, profit about +1.1.")
os.remove(projlog.LOG_FILE)