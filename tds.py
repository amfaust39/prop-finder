"""Touchdown scorer prices: FanDuel's anytime and first-touchdown prices next to the model's chances
and the other books' prices with their fee removed. Research output, not betting advice.

These markets carry a heavy fee, so the page is strict: most rows will say No bet."""
import json
import os
import re
import statistics
from datetime import datetime, timezone

import projections_td

BOOKS = "fanduel,draftkings,betmgm,williamhill_us,betrivers,espnbet,fanatics,hardrockbet"
MARKETS = {"player_anytime_td": "anytime", "player_1st_td": "first"}
FILE = "tds_nfl.json"
FIRST_SUM = 0.91            # how often the first touchdown is scored by a rusher or receiver (checked on past games)
UNKNOWN_P = 0.04            # chance given to a listed player the model doesn't know
BLEND = 0.5
RANK = {"Lean": 3, "Slight lean": 2, "Model view": 1.5, "Check news": 1, "No bet": 0}
SUFFIX = {"jr", "sr", "ii", "iii", "iv", "v"}


def key(name):
    s = re.sub(r"[^a-z ]", "", str(name).lower().replace("-", " "))
    return " ".join(t for t in s.split() if t not in SUFFIX)


def parse_time(s):
    return datetime.fromisoformat(str(s).replace("Z", "+00:00"))


def load():
    if os.path.exists(FILE):
        try:
            with open(FILE) as f:
                return json.load(f)
        except (OSError, ValueError):
            pass
    return {"updated": None, "events": {}}


# ---------- pulling ----------

def parse_event(payload):
    """-> {'anytime': {book: {player: price}}, 'first': {...}}"""
    out = {"anytime": {}, "first": {}}
    for b in payload.get("bookmakers", []):
        for m in b.get("markets", []):
            kind = MARKETS.get(m["key"])
            if not kind:
                continue
            d = out[kind].setdefault(b["key"], {})
            for o in m.get("outcomes", []):
                if o.get("name") == "Yes" and o.get("description") and float(o.get("price") or 0) > 1:
                    d[o["description"]] = float(o["price"])
    return out


def pull(games):
    import requests
    import props_explore
    try:
        n = max(1, min(int(games), 3))
    except (TypeError, ValueError):
        n = 1
    now = datetime.now(timezone.utc)
    try:
        events = props_explore.get_events(projections_td.SPORT)
    except Exception as e:
        return {"ok": False, "error": f"Could not load the schedule: {e}"}
    upcoming = sorted((e for e in events if parse_time(e["commence_time"]) > now),
                      key=lambda e: e["commence_time"])[:n]
    if not upcoming:
        return {"ok": False, "error": "No upcoming games to pull."}
    saved = load()
    stamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    spent, errors = 0, []
    for e in upcoming:
        try:
            r = requests.get(
                f"{props_explore.BASE_URL}/sports/{projections_td.SPORT}/events/{e['id']}/odds",
                params={"apiKey": props_explore.API_KEY, "bookmakers": BOOKS, "markets": ",".join(MARKETS),
                        "oddsFormat": "decimal"}, timeout=30)
            if r.status_code == 401:
                return {"ok": False, "error": "The odds service rejected the key (401). Check your .env file."}
            r.raise_for_status()
            props_explore.record_credits(r)
            try:
                spent += int(r.headers.get("x-requests-last") or 0)
            except ValueError:
                pass
            lists = parse_event(r.json())
        except Exception as ex:
            errors.append(f"{e['away_team']} @ {e['home_team']}: {ex}")
            continue
        saved["events"][e["id"]] = {"game": f"{e['away_team']} @ {e['home_team']}", "commence": e["commence_time"],
                                    "pulled": stamp, "lists": lists}
    saved["events"] = {k: v for k, v in saved["events"].items() if parse_time(v["commence"]) > now}
    saved["updated"] = stamp
    with open(FILE, "w") as f:
        json.dump(saved, f)
    return {"ok": True, "updated": stamp, "games": len(upcoming), "cost": spent, "errors": errors}


# ---------- the market's chances with the fee taken out ----------

def fair_chances(kind, book_list, model_p):
    """book_list: {player: decimal price} for one book. -> {player key: fee-removed chance}."""
    implied = {key(p): 1 / v for p, v in book_list.items() if v > 1}
    total = sum(implied.values())
    if total <= 0:
        return {}
    if kind == "first":
        scale = FIRST_SUM / total
    else:
        expected = sum(model_p.get(k, UNKNOWN_P) for k in implied)
        scale = expected / total
    return {k: min(v * scale, 0.95) for k, v in implied.items()}


def downgrade(label):
    return {"Lean": "Slight lean", "Slight lean": "No bet"}.get(label, label)


def rate(edge_model, edge_blend, edge_market, rel_gap, n_books):
    if n_books < 2:
        return "Model view" if edge_model >= 0.15 else "No bet"
    if rel_gap > 0.5:
        return "Check news" if edge_model > 0 else "No bet"
    if edge_blend >= 0.05 and edge_market >= 0.0:
        return "Lean"
    if edge_blend >= 0.02:
        return "Slight lean"
    if edge_model >= 0.15:
        return "Model view"
    return "No bet"


def rows_from(data, saved, kind, now=None):
    now = now or datetime.now(timezone.utc)
    rows = []
    for g in data["games"]:
        ev = saved["events"].get(g["event_id"])
        if not ev or parse_time(g["commence"]) <= now:
            continue
        lists = ev["lists"].get(kind, {})
        fd_list = lists.get("fanduel")
        if not fd_list:
            continue
        model_p = {key(p["name"]): (p["p_any"] if kind == "anytime" else p["p_first"]) for p in g["players"]}
        by_key = {key(p["name"]): p for p in g["players"]}
        fair_by_book = {b: fair_chances(kind, lst, model_p) for b, lst in lists.items() if b != "fanduel"}
        fd_total = sum(1 / v for v in fd_list.values())
        for player, fd in fd_list.items():
            k = key(player)
            p = by_key.get(k)
            if not p:
                continue
            pm = model_p[k]
            others = [f[k] for f in fair_by_book.values() if k in f]
            n_books = len(others)
            pk = statistics.median(others) if n_books >= 2 else None
            edge_model = pm * fd - 1
            if pk is not None:
                p_blend = BLEND * pm + (1 - BLEND) * pk
                edge_blend, edge_market = p_blend * fd - 1, pk * fd - 1
                rel_gap = abs(pm - pk) / max(pk, 1e-6)
            else:
                p_blend, edge_blend, edge_market, rel_gap = pm, edge_model, None, None
            label = rate(edge_model, edge_blend, edge_market if edge_market is not None else 0,
                         rel_gap if rel_gap is not None else 0, n_books)
            if label in ("Lean", "Slight lean") and p.get("injury"):
                label = downgrade(label)
            why = []
            if pk is not None:
                why.append([f"model {pm * 100:.0f}% vs other books about {pk * 100:.0f}% with their fee removed "
                            f"({n_books} books)", rel_gap > 0.3])
            else:
                why.append(["model only: fewer than 2 other books list this player, so there is no market check", True])
            why.append([f"FanDuel's price needs {100 / fd:.0f}% to break even. The fee on its whole list is about "
                        f"{(fd_total - (FIRST_SUM if kind == 'first' else sum(model_p.values()))) * 100:.0f} points "
                        f"of chance spread across the players.", False])
            why.append([f"last 6 games: {p['rz_targets']} red-zone targets, {p['rz_carries']} carries inside the 10, "
                        f"{p['gl_carries']} inside the 5", False])
            why.append([f"expected touchdowns this game: {p['lam']:.2f} (rushing {p['lam_rush']:.2f}, "
                        f"receiving {p['lam_rec']:.2f})", False])
            imp = g["implied"].get(p["team"])
            if imp:
                why.append([f"{p['team']} is expected to score about {imp:.1f} points", False])
            if p.get("injury"):
                why.append([f"injury report: {p['injury']}", True])
            rows.append({
                "kind": kind, "player": p["name"], "pid": p["pid"], "team": p["team"], "opp": p["opp"], "pos": p["pos"],
                "game": g["game"], "game_id": g["game_id"], "event_id": g["event_id"], "commence": g["commence"],
                "odds": fd, "break_even": 1 / fd, "p_model": pm, "p_market": pk, "p_blend": p_blend,
                "edge": edge_blend, "edge_model": edge_model, "edge_market": edge_market, "rel_gap": rel_gap,
                "n_books": n_books, "label": label, "why": why, "pulled": ev["pulled"],
            })
    return rows


def build(kind):
    if kind not in ("anytime", "first"):
        return {"error": "Unknown market."}
    saved = load()
    if not saved["events"]:
        return {"error": "No touchdown prices are saved yet. Click Pull FanDuel TD prices.", "rows": []}
    try:
        data = projections_td.build()
    except Exception as e:
        return {"error": str(e), "rows": []}
    rows = rows_from(data, saved, kind)
    rows.sort(key=lambda r: (RANK.get(r["label"], 0), r["edge"]), reverse=True)
    notes = list(data.get("notes", []))
    notes.append("Touchdown markets carry a much heavier fee than yardage lines, so even a good model rarely beats the "
                 "price. The other books' chances have the fee removed by scaling each book's list.")
    return {"updated": datetime.now().strftime("%Y-%m-%d %H:%M:%S"), "prices_updated": saved.get("updated"),
            "notes": notes, "games": [{"game": g["game"], "rz": g["rz_notes"], "implied": g["implied"], "out": g["out"]}
                                      for g in data["games"]], "rows": rows}


# ---------- tracking and grading (touchdown bets can't go through the normal grader) ----------

LOG = "td_log.json"


def log_load():
    if os.path.exists(LOG):
        try:
            with open(LOG) as f:
                return json.load(f)
        except (OSError, ValueError):
            pass
    return []


def track(entries):
    """entries: [{kind, player, pid, team, game, game_id, commence, odds, p_model, p_market, label, stake}]"""
    log = log_load()
    have = {(e["game_id"], e["pid"], e["kind"]) for e in log}
    added = 0
    for e in entries:
        k = (e.get("game_id"), e.get("pid"), e.get("kind"))
        if k in have or not all(k):
            continue
        log.append({"kind": e["kind"], "player": e["player"], "pid": e["pid"], "team": e.get("team"),
                    "game": e.get("game"), "game_id": e["game_id"], "commence": e["commence"],
                    "odds": float(e["odds"]), "p_model": float(e["p_model"]),
                    "p_market": e.get("p_market"), "label": e.get("label"), "stake": float(e.get("stake") or 1),
                    "paper": bool(e.get("paper", True)), "result": None})
        have.add(k)
        added += 1
    with open(LOG, "w") as f:
        json.dump(log, f)
    return {"ok": True, "added": added, "skipped": len(entries) - added}


def grade():
    import td_data
    log = log_load()
    now = datetime.now(timezone.utc)
    todo = [e for e in log if e["result"] is None and parse_time(e["commence"]) < now]
    if not todo:
        return {"ok": True, "graded": 0, "message": "Nothing to grade yet."}
    seasons = sorted({int(e["game_id"][:4]) for e in todo})
    plays, sched, first, _ = td_data.load(seasons, with_injuries=False)
    done_games = {r["game_id"] for r in sched if r.get("result") is not None}
    scorers = {}
    for p in plays:
        if p["game_id"] in done_games and p.get("touchdown") == 1 and p.get("td_team") == p.get("posteam"):
            scorers.setdefault(p["game_id"], set()).add(p.get("td_player_id"))
    n = 0
    for e in todo:
        if e["game_id"] not in done_games:
            continue
        if e["kind"] == "anytime":
            win = e["pid"] in scorers.get(e["game_id"], set())
        else:
            f = first.get(e["game_id"])
            win = bool(f and f.get("td_player_id") == e["pid"] and f.get("td_team") == f.get("posteam"))
        e["result"] = "won" if win else "lost"
        e["profit"] = e["stake"] * (e["odds"] - 1) if win else -e["stake"]
        n += 1
    with open(LOG, "w") as f:
        json.dump(log, f)
    return {"ok": True, "graded": n}


def report():
    log = log_load()
    out = {"pending": sum(1 for e in log if e["result"] is None), "groups": []}
    for kind in ("anytime", "first"):
        for lab in ("Lean", "Slight lean", "Model view", "Check news", "No bet", None):
            rows = [e for e in log if e["kind"] == kind and e["result"] and (lab is None or e.get("label") == lab)]
            if not rows:
                continue
            w = sum(1 for e in rows if e["result"] == "won")
            exp = sum(e["p_model"] for e in rows)
            out["groups"].append({"kind": kind, "label": lab or "All", "n": len(rows), "won": w,
                                  "model_expected": round(exp, 2),
                                  "profit": round(sum(e["profit"] for e in rows), 2),
                                  "staked": round(sum(e["stake"] for e in rows), 2)})
    return out
