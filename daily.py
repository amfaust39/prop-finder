import json
import math
from datetime import datetime, timedelta, timezone

import gamelines
import picks
import projlog
import props_explore

SPORT = {"nba": "basketball_nba", "nfl": "americanfootball_nfl"}
WINDOW_HOURS = {"nba": 12, "nfl": 30}
NBA_NAMES = {"PTS": "points", "REB": "rebounds", "AST": "assists"}


def status():
    """What the Today page shows. Cheap: reads saved files plus one free schedule call per sport."""
    now = datetime.now(timezone.utc)
    bets = gamelines.load_bets()
    preds = projlog.load()
    out = {"leagues": {}}
    for lg, sport in SPORT.items():
        board = picks.load_board(lg)
        upcoming = [l for l in board.get("lines", [])
                    if picks.parse_time_safe(l.get("commence")) > now]
        mine = [e for e in preds if e.get("league", "nba") == lg]
        info = {
            "lines_updated": board.get("updated"),
            "lines_upcoming": len(upcoming),
            "bets_pending": sum(1 for b in bets if b.get("league") == lg and b.get("status") == "pending"),
            "preds_pending": sum(1 for e in mine if e["status"] == "pending"),
            "preds_graded": sum(1 for e in mine if e["status"] in ("hit", "miss")),
            "games": [],
        }
        try:
            events = props_explore.get_events(sport)      # free
            coming = sorted((e for e in events if picks.parse_time_safe(e["commence_time"]) > now),
                            key=lambda e: e["commence_time"])
            info["games"] = [{"game": f"{e['away_team']} @ {e['home_team']}",
                              "commence": e["commence_time"]} for e in coming[:6]]
        except Exception as e:
            info["schedule_error"] = str(e)
        out["leagues"][lg] = info
    out["bets_pending"] = sum(1 for b in bets if b.get("status") == "pending")
    out["preds_pending"] = sum(1 for e in preds if e["status"] == "pending")
    return out


def make_entry(league, g, p, stat, st, k, prob, market_p):
    return {
        "league": league, "player": p["name"], "stat": stat, "k": int(k),
        "model_p": prob, "mu": st["mu"], "market_p": market_p,
        "game": g["game"], "event_id": g["event_id"], "commence": g["commence"],
    }


def track_all(league):
    """Track every rung for games starting soon, with no filters, so the sample isn't cherry-picked."""
    if league not in SPORT:
        return {"ok": False, "error": "Unknown sport."}
    d = projlog.data(league)
    if d.get("error"):
        return {"ok": False, "error": d["error"]}
    limit = datetime.now(timezone.utc) + timedelta(hours=WINDOW_HOURS[league])
    entries = []
    for g in d.get("games", []):
        if picks.parse_time_safe(g["commence"]) > limit:
            continue
        for p in g.get("players", []):
            for s, st in p["stats"].items():
                stat = NBA_NAMES.get(s, s) if league == "nba" else s
                main = None
                m = st.get("market")
                if m and m.get("fair_over") is not None:
                    main = (int(math.floor(m["line"])) + 1, m["model_over"], m["fair_over"])
                have = set()
                for r in st["ladder"]:
                    mp = main[2] if main and main[0] == r["k"] else None
                    entries.append(make_entry(league, g, p, stat, st, r["k"], r["p"], mp))
                    have.add(r["k"])
                if main and main[0] not in have:
                    entries.append(make_entry(league, g, p, stat, st, main[0], main[1], main[2]))
    if not entries:
        return {"ok": False, "error": f"No {league.upper()} games start within the next "
                                      f"{WINDOW_HOURS[league]} hours."}
    res = projlog.track({"entries": entries})
    res["sent"] = len(entries)
    return res


def grade_everything():
    """Settle your bets (props, parlays, game lines) and grade the prediction log."""
    try:
        bets = gamelines.load_bets()
        changed, messages = gamelines.settle_all(bets)
        with open(gamelines.BETS_FILE, "w") as f:
            json.dump(bets, f, indent=1)
    except Exception as e:
        return {"ok": False, "error": f"Grading your bets failed: {e}"}
    preds = projlog.grade_all(None)
    return {"ok": True, "bets_changed": changed, "messages": messages, "preds": preds}