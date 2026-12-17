import emailer
import picks
import picksmail

print("Building the picks email from the saved NBA lines (started games allowed for this preview)...")
rated = None
try:
    rated = picksmail.build_rated(picks.build("nba"), "nba", allow_started=True)
    subject, text, html, n = rated
    with open("email_preview_picks.html", "w", encoding="utf-8") as f:
        f.write(html)
    print("Subject:", subject, "| picks:", n, "|", len(html.encode("utf-8")) // 1024, "KB")
    print(text[:1500])
except ValueError as e:
    print("Picks email:", e)

print("\nBuilding the results email...")
results = None
try:
    results = picksmail.build_results()
    with open("email_preview_results.html", "w", encoding="utf-8") as f:
        f.write(results[2])
    print("Subject:", results[0])
    print(results[1][:1800])
except ValueError as e:
    print("Results email:", e)

print("\nSaved email_preview_picks.html and email_preview_results.html in this folder.")
if input("Send both to your email too? (y/n) ").strip().lower() == "y":
    if rated:
        print("Picks:", emailer.send(rated[0], rated[1], rated[2]))
    if results:
        print("Results:", emailer.send(*results))