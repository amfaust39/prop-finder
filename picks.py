import json
import os
from datetime import datetime, timezone

import config
import props_explore
import props_finder

SPORT = {"nba": "basketball_nba", "nfl": "americanfootball_nfl"}
RANK = {"Strong lean": 4, "Lean": 3, "Slight lean": 2, "Model view": 1.5,
        "Check news": 1, "Stale lines": 1, "No bet": 0}
BLEND = 0.5            # share of the model in the blended chance
GAP_WARN = 0.08        # model and market this far apart gets a warning
GAP_CAP = 0.09         # this far apart: it can't be a Strong lean
GAP_CHECK = 0.12       # this far apart: don't rate it, ask for a news check
STRONG_MARKET = 0.03   # a Strong lean needs FanDuel to beat the market's own price by this much alone
MAX_GAMES = 8


def parse_time(s):
    return datetime.fromisoformat(str(s).replace("Z", "+00:00"))


def parse_time_safe(s):
    try:
        return parse_time(s)
    except (TypeError, ValueError):
        return datetime.min.replace(tzinfo=timezone.utc)


def local_dt(stamp):
    """A saved 'YYYY-MM-DD HH:MM:SS' stamp (this computer's local time) as an aware time."""
    try:
        return datetime.strptime(str(stamp), "%Y-%m-%d %H:%M:%S").astimezone()
    except (TypeError, ValueError):
        return None


def espn_dt(s):
    try:
        return datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None


def clock(dt):
    return dt.astimezone().strftime("%I:%M %p").lstrip("0")


def board_path(league):
    return f"board_{league}.json"


def load_board(league):
    path = board_path(league)
    if os.path.exists(path):
        try:
            with open(path) as f:
                return json.load(f)
        except (OSError, ValueError):
            pass
    return {"updated": None, "lines": []}


def credits_left():
    try:
        with open(props_explore.CREDITS_FILE) as f:
            return json.load(f).get("remaining")
    except (OSError, ValueError):
        return None


# ---------- pulling FanDuel's lines ----------

def pull(league, games):
    """Pull FanDuel's standard lines for the next few games that haven't started."""
    if league not in SPORT:
        return {"ok": False, "error": "Unknown sport."}
    try:
        n = max(1, min(int(games), MAX_GAMES))
    except (TypeError, ValueError):
        n = 3
    sport = SPORT[league]
    markets = config.LEAGUES[league]["markets"]
    props_finder.MIN_BOOKS = config.LEAGUES[league].get("min_books", config.MIN_BOOKS)
    now = datetime.now(timezone.utc)
    try:
        events = props_explore.get_events(sport)      # free
    except Exception as e:
        return {"ok": False, "error": f"Could not load the schedule: {e}"}
    upcoming = sorted((e for e in events if parse_time(e["commence_time"]) > now),
                      key=lambda e: e["commence_time"])
    chosen = upcoming[:n]
    if not chosen:
        return {"ok": False, "error": "No upcoming games to pull."}

    stamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    before = credits_left()
    new_lines, errors, done = [], [], set()
    for e in chosen:
        matchup = f"{e['away_team']} @ {e['home_team']}"
        try:
            data = props_explore.get_props(sport, e["id"], markets)
        except Exception as ex:
            code = getattr(getattr(ex, "response", None), "status_code", None)
            if code == 401:
                return {"ok": False, "error": "The odds service rejected the key (401). "
                                              "Check the key in your .env file."}
            errors.append(f"{matchup}: {ex}")
            continue
        props_finder.leads_for_game(data, e, matchup, new_lines)
        done.add(e["id"])
    for l in new_lines:
        l["pulled"] = stamp

    old = load_board(league)
    keep = [l for l in old.get("lines", [])
            if l.get("event_id") not in done and parse_time_safe(l.get("commence")) > now]
    with open(board_path(league), "w") as f:
        json.dump({"updated": stamp, "lines": keep + new_lines}, f)
    after = credits_left()
    cost = (before - after) if before is not None and after is not None else None
    return {"ok": True, "updated": stamp, "games": len(done), "lines": len(new_lines),
            "cost": cost, "errors": errors}


# ---------- rating ----------

def downgrade(label):
    return {"Strong lean": "Lean", "Lean": "Slight lean", "Slight lean": "No bet"}.get(label, label)


def rate(edge, has_market, gap, edge_market):
    if gap is not None and gap >= GAP_CHECK:
        return "Check news"
    if not has_market:
        return "Model view" if edge >= 0.08 else "No bet"
    if edge_market < 0:
        # FanDuel's price is worse than the market's own fair price, so this rests on the model
        return "Model view" if edge >= 0.02 else "No bet"
    if edge >= 0.06 and gap < GAP_CAP and edge_market >= STRONG_MARKET:
        return "Strong lean"
    if edge >= 0.035:
        return "Lean"
    if edge >= 0.02:
        return "Slight lean"
    return "No bet"


def make_row(g, p, s, name, st, m, line_info):
    line = float(m["line"])
    if line == int(line):
        return None                      # whole-number lines can push, so they are skipped
    over_odds, under_odds = float(m["over_odds"]), float(m["under_odds"])
    if over_odds <= 1 or under_odds <= 1:
        return None
    model_over = float(m["model_over"])
    fair_over = m.get("fair_over")
    books = (line_info or {}).get("books_used") or 0
    has_market = fair_over is not None and books >= 3
    fair_over = float(fair_over) if has_market else None
    blend = BLEND * model_over + (1 - BLEND) * fair_over if has_market else model_over

    cand = {"Over": (blend, over_odds, model_over), "Under": (1 - blend, under_odds, 1 - model_over)}
    side = max(cand, key=lambda k: cand[k][0] * cand[k][1] - 1)
    p_side, odds, p_model_side = cand[side]
    edge = p_side * odds - 1
    edge_model = p_model_side * odds - 1
    gap = abs(model_over - fair_over) if has_market else None
    fair_side = (fair_over if side == "Over" else 1 - fair_over) if has_market else None
    edge_market = fair_side * odds - 1 if has_market else None

    label = rate(edge, has_market, gap, edge_market)
    if label in ("Strong lean", "Lean", "Slight lean"):
        if p.get("injury"):
            label = downgrade(label)
        flag = p.get("min_flag")
        if (flag == "down" and side == "Over") or (flag == "up" and side == "Under"):
            label = downgrade(label)

    why = []
    if has_market:
        why.append([f"model {round(100 * p_model_side)}% vs market {round(100 * fair_side)}% "
                    f"for the {side}", gap >= GAP_WARN])
    else:
        why.append(["model only: too few books price this line, so there is no market check", True])
    if label == "Model view" and has_market:
        why.append(["the market's own price doesn't favor this side, so this rests on the model "
                    "beating the market (unproven)", True])
    why.append([f"projects {st['mu']:.1f} vs line {line:g} (last 10 average {st['avg10']:.1f})", False])
    if p.get("min_flag"):
        why.append([f"minutes {p['min_flag']} lately", True])
    if p.get("injury"):
        why.append([f"injury report: {p['injury']}", True])
    names = (g.get("absent", {}).get(p["team"], {}) or {}).get("names", [])
    if names:
        why.append(["teammates out: " + "; ".join(names[:3]), True])
    factor = st.get("opp_factor")
    if factor and abs(factor - 1) >= 0.05:
        why.append([f"opponent adjustment x{factor:.2f}", False])
    if label == "Check news":
        why.append(["model and market disagree a lot: check the news before trusting either", True])

    return {
        "player": p["name"], "team": p["team"], "opp": p["opp"], "game": g["game"],
        "event_id": g["event_id"], "commence": g["commence"], "stat": name,
        "line": line, "k": int(line) + 1, "side": side, "odds": odds,
        "book": (line_info or {}).get("book") or "FanDuel", "books_used": books,
        "p_side": p_side, "model_over": model_over, "fair_over": fair_over,
        "gap": gap, "edge": edge, "edge_model": edge_model, "edge_market": edge_market,
        "label": label, "mu": st["mu"], "avg10": st["avg10"], "why": why, "has_market": has_market,
    }


# ---------- the old hit-rate board's numbers, now shown inside each pick ----------

def history_index(league, norm):
    if league == "nba":
        import hitrate_nba
        board = hitrate_nba.build_board()
    else:
        import hitrate
        board = hitrate.build_board("nfl")
    out = {}
    for r in board.get("rows", []):
        try:
            out[(norm(r["player"]), r["market"], float(r["line"]))] = r
        except Exception:
            continue
    return out


def attach_history(row, hist_rows, norm):
    h = hist_rows.get((norm(row["player"]), row["stat"], row["line"]))
    if not h or h.get("side") in (None, "-") or not h.get("l10_n"):
        return
    same = h["side"] == row["side"]
    n = h["l10_n"]
    hits = h["l10_hits"] if same else n - h["l10_hits"]
    sn = h.get("season_n") or 0
    sh = h.get("season_hits")
    season_hits = None
    if sn and sh is not None:
        season_hits = sh if same else sn - sh
    row["hist"] = {
        "l10_hits": hits, "l10_n": n, "season_hits": season_hits, "season_n": sn,
        "avg10": h.get("avg10"), "min_l5": h.get("min_l5"), "min_season": h.get("min_season"),
        "rest": h.get("rest_text"), "from_last": h.get("from_last") or 0,
        "missed": h.get("no_stat_games") or h.get("missed_games") or 0,
    }
    frac = hits / n
    if frac >= 0.7:
        row["why"].insert(1, [f"history agrees: {row['side']} in {hits} of his last {n}", False])
    elif frac <= 0.3:
        row["why"].insert(1, [f"history disagrees: only {hits} of his last {n} went {row['side']}", True])


def build(league):
    if league not in SPORT:
        return {"error": "Unknown sport."}
    injuries_now = None
    try:
        if league == "nba":
            import hitrate_nba
            import projections_nba as engine
            norm = hitrate_nba.norm
            names = {"PTS": "points", "REB": "rebounds", "AST": "assists"}
            try:
                injuries_now = hitrate_nba.load_injuries(fresh=True)    # fresh, to catch new news
            except Exception:
                injuries_now = None
        else:
            import projections_nfl as engine
            import stats_nfl
            norm = stats_nfl.norm
            names = {"pass_yds": "pass_yds", "rush_yds": "rush_yds", "reception_yds": "reception_yds"}
        data = engine.build()
    except Exception as e:
        return {"error": str(e)}

    try:
        hist_rows = history_index(league, norm)
    except Exception:
        hist_rows = {}

    board = load_board(league)
    lines = board.get("lines", [])
    board_dt = local_dt(board.get("updated"))
    idx = {}
    pulled_by_event = {}
    for l in lines:
        idx.setdefault((l.get("event_id"), norm(l.get("player", "")), l.get("market")), l)
        dt = local_dt(l.get("pulled")) or board_dt
        ev = l.get("event_id")
        if dt and (ev not in pulled_by_event or dt < pulled_by_event[ev]):
            pulled_by_event[ev] = dt

    # injury news that is newer than the lines (NBA only)
    news = []
    news_events = {}
    if injuries_now:
        for g in data["games"]:
            pulled = pulled_by_event.get(g["event_id"])
            if not pulled:
                continue
            candidates = [(o["name"], o["status"]) for o in g.get("out", [])]
            candidates += [(p["name"], p["injury"].split(":")[0]) for p in g["players"] if p.get("injury")]
            items, seen = [], set()
            for name, status in candidates:
                key = norm(name)
                if key in seen:
                    continue
                seen.add(key)
                rec = injuries_now.get(key)
                d = espn_dt(rec.get("date")) if rec else None
                if d and d > pulled:
                    items.append(f"{name} ({status}), updated {clock(d)}")
            if items:
                news_events[g["event_id"]] = items
                news.append({"game": g["game"], "pulled": clock(pulled), "items": items})

    rows = []
    for g in data["games"]:
        for p in g["players"]:
            for s, st in p["stats"].items():
                m = st.get("market")
                if not m:
                    continue
                name = names.get(s, s)
                row = make_row(g, p, s, name, st, m,
                               idx.get((g["event_id"], norm(p["name"]), name)))
                if not row:
                    continue
                attach_history(row, hist_rows, norm)
                if g["event_id"] in news_events and RANK.get(row["label"], 0) >= 1.5:
                    row["label"] = "Stale lines"
                    row["why"].insert(0, ["injury news since your lines were pulled: " +
                                          "; ".join(news_events[g["event_id"]]) +
                                          ". Pull the lines again before trusting this.", True])
                rows.append(row)

    notes = list(data.get("notes", []))
    if not lines:
        notes.append("No FanDuel lines are saved yet. Click Pull FanDuel lines.")
    if league == "nfl":
        notes.append("NFL: the inactive list comes out about 90 minutes before kickoff. This page "
                     "doesn't check it, so look before you bet.")
    return {"updated": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "lines_updated": board.get("updated"), "notes": notes, "news": news,
            "games": len(data["games"]), "n_lines": len(lines), "rows": rows}