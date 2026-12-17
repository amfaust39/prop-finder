"""Alternate lines: FanDuel's ladder of prices (20+, 25+, 30+ ...) next to the model's chance
for each rung, and what the other books pay for the same rung.

Research output, not betting advice. FanDuel posts alternates as Over only, so these are all
'reach this number or more' bets. Nothing here has been tested against betting results yet."""
import json
import os
import statistics
from collections import defaultdict
from datetime import datetime, timezone


BOOKS = "fanduel,draftkings,betmgm,williamhill_us,betrivers,espnbet,fanatics,hardrockbet"
MAX_GAMES = 3
ALT_MARGIN = 0.07          # assumed fee in other books' alternate prices (an assumption, not measured)
BLEND = 0.5
SPORT = {"nba": "basketball_nba", "nfl": "americanfootball_nfl"}
MARKETS = {
    "nba": {"player_points_alternate": "PTS", "player_rebounds_alternate": "REB",
            "player_assists_alternate": "AST"},
    "nfl": {"player_pass_yds_alternate": "pass_yds", "player_rush_yds_alternate": "rush_yds",
            "player_reception_yds_alternate": "reception_yds"},
}
STAT_NAME = {"PTS": "points", "REB": "rebounds", "AST": "assists",
             "pass_yds": "pass_yds", "rush_yds": "rush_yds", "reception_yds": "reception_yds"}
RANK = {"Lean": 3, "Slight lean": 2, "Model view": 1.5, "Check news": 1, "No bet": 0}


def path(league):
    return f"alts_{league}.json"


def load(league):
    if os.path.exists(path(league)):
        try:
            with open(path(league)) as f:
                return json.load(f)
        except (OSError, ValueError):
            pass
    return {"updated": None, "events": {}}


def parse_time(s):
    return datetime.fromisoformat(str(s).replace("Z", "+00:00"))


# ---------- pulling ----------

def parse_event(payload, league):
    """-> list of rungs {market_key, stat, player, line, fd, others:{book: price}}"""
    table = defaultdict(lambda: {"fd": None, "others": {}})
    for b in payload.get("bookmakers", []):
        for m in b.get("markets", []):
            stat = MARKETS[league].get(m["key"])
            if not stat:
                continue
            for o in m.get("outcomes", []):
                if o.get("name") != "Over" or o.get("point") is None or not o.get("description"):
                    continue
                key = (stat, o["description"], round(float(o["point"]), 2))
                if b["key"] == "fanduel":
                    table[key]["fd"] = float(o["price"])
                else:
                    table[key]["others"][b["key"]] = float(o["price"])
    out = []
    for (stat, player, line), v in table.items():
        if v["fd"] and v["fd"] > 1:
            out.append({"stat": stat, "player": player, "line": line, "fd": v["fd"], "others": v["others"]})
    return out


def pull(league, games):
    if league not in SPORT:
        return {"ok": False, "error": "Unknown sport."}
    import requests
    import props_explore
    try:
        n = max(1, min(int(games), MAX_GAMES))
    except (TypeError, ValueError):
        n = 1
    now = datetime.now(timezone.utc)
    try:
        events = props_explore.get_events(SPORT[league])      # free
    except Exception as e:
        return {"ok": False, "error": f"Could not load the schedule: {e}"}
    upcoming = sorted((e for e in events if parse_time(e["commence_time"]) > now),
                      key=lambda e: e["commence_time"])[:n]
    if not upcoming:
        return {"ok": False, "error": "No upcoming games to pull."}
    saved = load(league)
    stamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    spent, got, errors = 0, 0, []
    for e in upcoming:
        try:
            r = requests.get(
                f"{props_explore.BASE_URL}/sports/{SPORT[league]}/events/{e['id']}/odds",
                params={"apiKey": props_explore.API_KEY, "bookmakers": BOOKS,
                        "markets": ",".join(MARKETS[league]), "oddsFormat": "decimal"},
                timeout=30)
            if r.status_code == 401:
                return {"ok": False, "error": "The odds service rejected the key (401). Check your .env file."}
            r.raise_for_status()
            props_explore.record_credits(r)
            try:
                spent += int(r.headers.get("x-requests-last") or 0)
            except ValueError:
                pass
            rungs = parse_event(r.json(), league)
        except Exception as ex:
            errors.append(f"{e['away_team']} @ {e['home_team']}: {ex}")
            continue
        saved["events"][e["id"]] = {"game": f"{e['away_team']} @ {e['home_team']}", "commence": e["commence_time"],
                                    "pulled": stamp, "rungs": rungs}
        got += len(rungs)
    # forget games that have started
    saved["events"] = {k: v for k, v in saved["events"].items() if parse_time(v["commence"]) > now}
    saved["updated"] = stamp
    with open(path(league), "w") as f:
        json.dump(saved, f)
    return {"ok": True, "updated": stamp, "games": len(upcoming), "rungs": got, "cost": spent, "errors": errors}


# ---------- rating ----------

def downgrade(label):
    return {"Lean": "Slight lean", "Slight lean": "No bet"}.get(label, label)


def rate(p_model, edge_model, edge_blend, edge_market, gap, n_books):
    if p_model < 0.04 or p_model > 0.96:
        return "No bet"                  # the tails are where the model is least reliable
    if edge_model > 0.35:
        return "Check news"
    if n_books < 2:
        return "Model view" if edge_model >= 0.10 else "No bet"
    if gap >= 0.15:
        return "Check news" if edge_model > 0 else "No bet"
    if edge_market < 0:
        return "Model view" if edge_model >= 0.10 else "No bet"
    if edge_blend >= 0.08 and gap < 0.10 and edge_market >= 0.03 and p_model >= 0.10:
        return "Lean"
    if edge_blend >= 0.04:
        return "Slight lean"
    return "No bet"


def rows_from(data, alts, norm, league, now=None):
    """data: the projections engine's output. alts: the saved pull. One row per FanDuel rung."""
    now = now or datetime.now(timezone.utc)
    events = alts.get("events", {})
    rows = []
    for g in data.get("games", []):
        ev = events.get(g["event_id"])
        if not ev or parse_time(g["commence"]) <= now:
            continue
        by_player = defaultdict(list)
        for r in ev["rungs"]:
            by_player[(norm(r["player"]), r["stat"])].append(r)
        for p in g["players"]:
            for stat, st in p["stats"].items():
                tail = st.get("tail")
                if not tail:
                    continue
                for r in by_player.get((norm(p["name"]), stat), []):
                    k = int(r["line"]) + 1               # O249.5 means 250 or more
                    pm = tail.get(str(k))
                    if pm is None:
                        continue
                    row = make_row(g, p, stat, st, r, k, pm, ev["pulled"], league)
                    if row:
                        rows.append(row)
    return rows


def make_row(g, p, stat, st, r, k, p_model, pulled, league):
    fd = r["fd"]
    others = [v for v in r["others"].values() if v > 1]
    n_books = len(others)
    p_market = None
    rel = None
    if n_books >= 2:
        med_price = statistics.median(others)
        p_market = statistics.median([1 / v for v in others]) * (1 - ALT_MARGIN)
        rel = fd / med_price - 1                       # + means FanDuel pays more than the middle of the others
    edge_model = p_model * fd - 1
    if p_market is not None:
        p_blend = BLEND * p_model + (1 - BLEND) * p_market
        edge_blend = p_blend * fd - 1
        edge_market = p_market * fd - 1
        gap = abs(p_model - p_market)
    else:
        p_blend, edge_blend, edge_market, gap = p_model, edge_model, None, None
    label = rate(p_model, edge_model, edge_blend, edge_market if edge_market is not None else 0,
                 gap if gap is not None else 0, n_books)
    if label in ("Lean", "Slight lean"):
        if p.get("injury"):
            label = downgrade(label)
        flag = p.get("min_flag")
        if flag == "down":
            label = downgrade(label)

    why = []
    if p_market is not None:
        why.append([f"model {round(100 * p_model)}% vs other books about {round(100 * p_market)}% "
                    f"({n_books} books, assuming about {round(100 * ALT_MARGIN)}% fee)", gap >= 0.10])
        if rel is not None:
            why.append([f"FanDuel pays {rel * 100:+.0f}% vs the middle of the other books on this rung", rel < -0.03])
    else:
        why.append(["model only: fewer than 2 other books post this exact rung, so there is no market check", True])
    why.append([f"projects {st['mu']:.1f} (last 10 average {st['avg10']:.1f}) to reach {k}+", False])
    if p_model < 0.10:
        why.append(["long shot: the model's small chances are its least reliable", True])
    if p.get("min_flag"):
        why.append([f"minutes {p['min_flag']} lately", True])
    if p.get("injury"):
        why.append([f"injury report: {p['injury']}", True])
    names = (g.get("absent", {}).get(p["team"], {}) or {}).get("names", [])
    if names:
        why.append(["teammates out: " + "; ".join(names[:3]), True])
    if edge_model > 0.35:
        why.append(["the model says this is worth far more than FanDuel's price. That is more often a model error in the tail than a real bargain", True])
    if label == "Check news":
        why.append(["model and market disagree a lot: check the news before trusting either", True])

    name = STAT_NAME[stat]
    return {
        "player": p["name"], "team": p["team"], "opp": p["opp"], "game": g["game"],
        "event_id": g["event_id"], "commence": g["commence"], "stat": name, "line": r["line"], "k": k,
        "side": "Over", "odds": fd, "book": "FanDuel", "books_used": n_books, "pulled": pulled,
        "p_side": p_blend, "model_over": p_model, "fair_over": p_market, "mu": st["mu"], "avg10": st["avg10"],
        "edge": edge_blend, "edge_model": edge_model, "edge_market": edge_market, "gap": gap,
        "rel": rel, "label": label, "why": why, "has_market": p_market is not None, "src": "alts",
    }


def build(league):
    if league not in SPORT:
        return {"error": "Unknown sport."}
    alts = load(league)
    if not alts["events"]:
        return {"error": "No alternate lines are saved yet. Click Pull FanDuel alternates.", "rows": []}
    try:
        if league == "nba":
            import hitrate_nba
            import projections_nba as engine
            norm = hitrate_nba.norm
        else:
            import projections_nfl as engine
            import stats_nfl
            norm = stats_nfl.norm
        data = engine.build()
    except Exception as e:
        return {"error": str(e), "rows": []}
    rows = rows_from(data, alts, norm, league)
    rows.sort(key=lambda r: (RANK.get(r["label"], 0), r["edge"]), reverse=True)
    notes = list(data.get("notes", []))
    notes.append("FanDuel posts alternates as Over only. The other books' fee is assumed to be about "
                 f"{round(100 * ALT_MARGIN)}%, which is a guess, so treat the market column as rough.")
    return {"updated": datetime.now().strftime("%Y-%m-%d %H:%M:%S"), "alts_updated": alts.get("updated"),
            "notes": notes, "n_games": len(alts["events"]), "rows": rows}


def rows(league):
    """Rated rungs, for the parlay builder. Same shape as the Picks rows."""
    data = build(league)
    return data.get("rows", [])
