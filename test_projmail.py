import emailer
import projlog
import projmail

for league in ("nba", "nfl"):
    print(f"\n=== {league.upper()}, no filters ===")
    try:
        data = projlog.data(league)
        subject, text, html, n_players, n_games = projmail.build(data, league)
    except ValueError as e:
        print("Nothing to build:", e)
        continue
    name = f"email_preview_proj_{league}.html"
    with open(name, "w", encoding="utf-8") as f:
        f.write(html)
    print(subject, f"| {len(html.encode('utf-8')) // 1024} KB | saved {name}")
    print(text[:1200])
    if league == "nba":
        print("\n--- NBA, coin flips on points only ---")
        try:
            s2, t2, h2, n2, g2 = projmail.build(data, "nba", "points", "mid")
            print(s2, f"| {len(h2.encode('utf-8')) // 1024} KB")
        except ValueError as e:
            print("Nothing to build:", e)

print("\nOpen the email_preview_proj_*.html files in this folder to see the layout.")
if input("Send the NBA one to your email too? (y/n) ").strip().lower() == "y":
    print(projmail.run("nba"))