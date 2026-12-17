from datetime import datetime

import picksmail

why1 = [["model 55% vs market 50% for the Over", False],
        ["projects 26.1 vs line 24.5 (last 10 average 25.0)", False],
        ["teammates out: Sample Guy (Out, 30 min)", True]]
why2 = [["the market's own price doesn't favor this side, so this rests on the model beating the market (unproven)", True],
        ["projects 4.9 vs line 5.5 (last 10 average 5.7)", False]]


def row(label, player, side, line, stat, odds, edge, em, why):
    return {"label": label, "player": player, "team": "AAA", "opp": "BBB", "game": "Team A @ Team B",
            "event_id": "x", "commence": "2030-01-01T00:00:00Z", "stat": stat, "line": line,
            "k": int(line) + 1, "side": side, "odds": odds, "book": "FanDuel", "books_used": 8,
            "p_side": 0.52, "model_over": 0.55, "fair_over": 0.50, "gap": 0.05, "edge": edge,
            "edge_model": 0.13, "edge_market": em, "mu": 26.1, "avg10": 25.0, "why": why, "has_market": True}


data = {"rows": [row("Lean", "Sample Player", "Over", 24.5, "points", 2.05, 0.066, 0.025, why1),
                 row("Model view", "Other Player", "Under", 5.5, "rebounds", 1.77, 0.034, -0.02, why2)],
        "news": [], "lines_updated": datetime.now().strftime("%Y-%m-%d %H:%M:%S")}
subject, text, html, n = picksmail.build_rated(data, "nba", allow_started=True)
with open("email_preview_picks.html", "w", encoding="utf-8") as f:
    f.write(html)
print(subject, "|", n, "picks")
print(text)
print("\nSaved email_preview_picks.html. Double-click it to see the layout.")