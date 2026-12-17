import os

import daily
import projlog

print("Status:")
s = daily.status()
for lg, info in s["leagues"].items():
    print(f"  {lg}: lines pulled {info['lines_updated']} | upcoming lines {info['lines_upcoming']} | "
          f"bets waiting {info['bets_pending']} | predictions waiting {info['preds_pending']} | "
          f"graded {info['preds_graded']}")
    print("     next:", [g["game"] for g in info["games"][:2]])
    if info.get("schedule_error"):
        print("     schedule error:", info["schedule_error"])

projlog.LOG_FILE = "predictions_test.json"
if os.path.exists(projlog.LOG_FILE):
    os.remove(projlog.LOG_FILE)
for lg in ("nba", "nfl"):
    print(f"\nTracking {lg.upper()} into a throwaway file...")
    print(" ", daily.track_all(lg))
    print("  Second run (should add 0):", daily.track_all(lg))
entries = projlog.load()
print("\nEntries in the throwaway file:", len(entries))
if entries:
    e = entries[0]
    print("Sample:", e["league"], e["player"], e["stat"], e["k"], round(e["model_p"], 3))
if os.path.exists(projlog.LOG_FILE):
    os.remove(projlog.LOG_FILE)
print("\nDone. Send me everything above.")