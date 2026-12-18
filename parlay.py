"""Parlay builder: finds combinations of your rated picks whose combined price
lands near a target payout, ranked by the model's combined chance.

Research output, not betting advice. Parlays multiply every leg's fee and every
error in the estimates, so the page shows the combined chance next to the price."""
from collections import defaultdict
from datetime import datetime, timezone


MAX_POOL = 28            # most legs the search will consider
NODE_LIMIT = 1500000     # safety stop for the search
RANK = {"Strong lean": 4, "Lean": 3, "Slight lean": 2, "Model view": 1.5}
SKIP_ANY = ("Stale lines", "Check news")      # never used, even in the widest pool


def american_to_decimal(a):
    a = float(a)
    return 1 + a / 100 if a > 0 else 1 + 100 / abs(a)


def decimal_to_american(d):
    if d >= 2:
        return "+%d" % round((d - 1) * 100)
    return "-%d" % round(100 / (d - 1))


def _parse(t):
    try:
        return datetime.fromisoformat(str(t).replace("Z", "+00:00"))
    except ValueError:
        return None


def leg_from_row(r, league):
    """Turn one Picks row into a parlay leg with three chances for its side."""
    odds = float(r["odds"])
    p_blend = float(r["p_side"])
    p_model = (1 + float(r["edge_model"])) / odds
    p_market = None
    if r.get("edge_market") is not None:
        p_market = (1 + float(r["edge_market"])) / odds
    hist = r.get("hist") or {}
    hist_frac = None
    if hist.get("l10_n"):
        hist_frac = hist["l10_hits"] / hist["l10_n"]
    return {
        "league": league, "player": r["player"], "stat": r["stat"], "side": r["side"],
        "line": r["line"], "odds": odds, "game": r["game"], "event_id": r["event_id"],
        "commence": r["commence"], "label": r["label"], "edge": r["edge"],
        "p_blend": p_blend, "p_model": p_model, "p_market": p_market,
        "hist_frac": hist_frac, "hist": hist or None,
        "warnings": [w[0] for w in r.get("why", []) if len(w) > 1 and w[1]],
    }


def pool_from_rows(rows, league, min_rank=3, skip_history_disagrees=True,
                   max_pool=MAX_POOL, now=None):
    now = now or datetime.now(timezone.utc)
    legs = []
    for r in rows:
        if RANK.get(r.get("label"), 0) < min_rank or r.get("label") in SKIP_ANY:
            continue
        start = _parse(r.get("commence"))
        if start is not None and start <= now:
            continue
        if float(r.get("p_side", 0)) <= 0 or float(r.get("odds", 0)) <= 1:
            continue
        leg = leg_from_row(r, league)
        if skip_history_disagrees and leg["hist_frac"] is not None and leg["hist_frac"] <= 0.3:
            continue
        legs.append(leg)
    legs.sort(key=lambda l: l["edge"], reverse=True)
    return legs[:max_pool]


def limit_per_player(legs, n=2):
    """Alternate rungs come in ladders, so keep each player's best few."""
    count, out = defaultdict(int), []
    for l in sorted(legs, key=lambda l: l["edge"], reverse=True):
        if count[(l["league"], l["player"])] < n:
            count[(l["league"], l["player"])] += 1
            out.append(l)
    return out


def search(legs, target_dec, tol=0.15, min_legs=2, max_legs=6, per_game=1, top=10):
    """Every combination (up to the node limit) whose product of decimal odds is
    within tol of the target, one leg per player and at most per_game per game."""
    lo, hi = target_dec * (1 - tol), target_dec * (1 + tol)
    legs = sorted(legs, key=lambda l: l["odds"])
    n = len(legs)
    found, nodes = [], [0]

    def go(start, chosen, prod, games):
        if nodes[0] > NODE_LIMIT:
            return
        nodes[0] += 1
        if len(chosen) >= min_legs and lo <= prod <= hi:
            found.append(list(chosen))
        if len(chosen) >= max_legs:
            return
        for i in range(start, n):
            leg = legs[i]
            nxt = prod * leg["odds"]
            if nxt > hi:
                break                       # sorted ascending, so later legs only go higher
            if games.get(leg["event_id"], 0) >= per_game:
                continue
            if any(c["player"] == leg["player"] for c in chosen):
                continue
            chosen.append(leg)
            games[leg["event_id"]] = games.get(leg["event_id"], 0) + 1
            go(i + 1, chosen, nxt, games)
            games[leg["event_id"]] -= 1
            chosen.pop()

    go(0, [], 1.0, {})
    out = [summarize(c) for c in found]
    out.sort(key=lambda s: (s["edge"], s["p_blend"]), reverse=True)
    return out[:top], nodes[0] > NODE_LIMIT


def search_chance(legs, target_p, tol=0.25, min_legs=2, max_legs=6, per_game=1, top=10):
    """Combinations whose combined chance of winning is within tol of the target
    (tol 0.25 around 20% means 15% to 25%). Ranked by expected profit per $1."""
    lo, hi = target_p * (1 - tol), target_p * (1 + tol)
    legs = sorted([l for l in legs if l["p_blend"] >= lo], key=lambda l: l["p_blend"], reverse=True)
    n = len(legs)
    found, nodes = [], [0]

    def go(start, chosen, prod, games):
        if nodes[0] > NODE_LIMIT:
            return
        nodes[0] += 1
        if len(chosen) >= min_legs and lo <= prod <= hi:
            found.append(list(chosen))
        if len(chosen) >= max_legs:
            return
        for i in range(start, n):
            leg = legs[i]
            nxt = prod * leg["p_blend"]
            if nxt < lo:
                break                       # sorted by chance, so later legs only lower it
            if games.get(leg["event_id"], 0) >= per_game:
                continue
            if any(c["player"] == leg["player"] for c in chosen):
                continue
            chosen.append(leg)
            games[leg["event_id"]] = games.get(leg["event_id"], 0) + 1
            go(i + 1, chosen, nxt, games)
            games[leg["event_id"]] -= 1
            chosen.pop()

    go(0, [], 1.0, {})
    out = [summarize(c) for c in found]
    out.sort(key=lambda s: (s["edge"], s["decimal"]), reverse=True)
    return out[:top], nodes[0] > NODE_LIMIT


def summarize(chosen):
    dec = 1.0
    pb = pm = 1.0
    pk = 1.0
    all_market = True
    for l in chosen:
        dec *= l["odds"]
        pb *= l["p_blend"]
        pm *= l["p_model"]
        if l["p_market"] is None:
            all_market = False
        else:
            pk *= l["p_market"]
    return {
        "legs": chosen, "decimal": dec, "american": decimal_to_american(dec),
        "p_blend": pb, "p_model": pm, "p_market": pk if all_market else None,
        "edge": pb * dec - 1, "edge_model": pm * dec - 1,
        "edge_market": pk * dec - 1 if all_market else None,
        "one_in": 1 / pb if pb > 0 else None,
        "fair_american": decimal_to_american(1 / pb) if pb > 0 and 1 / pb > 1 else None,
        "n_games": len({l["event_id"] for l in chosen}),
    }


def build(params):
    """params: target (american, e.g. 2000), tol (0.1-0.3), min_legs, max_legs,
    leagues (['nba','nfl']), pool ('leans'|'models'|'slight'), per_game, skip_hist"""
    import picks
    by_chance = params.get("mode") == "chance"
    try:
        target = float(params.get("win_pct" if by_chance else "target", 2000))
    except (TypeError, ValueError):
        return {"error": "Enter a number."}
    if by_chance:
        if not 1 <= target <= 90:
            return {"error": "Enter a chance of winning between 1 and 90 percent, like 20."}
        target_p = target / 100
    elif target <= 0:
        return {"error": "Enter a positive target like 500 or 2000."}
    target_dec = 1 + target / 100
    tol = min(0.4, max(0.05, float(params.get("tol", 0.15))))
    min_legs = max(2, min(8, int(params.get("min_legs", 2))))
    max_legs = max(min_legs, min(8, int(params.get("max_legs", 6))))
    per_game = max(1, min(3, int(params.get("per_game", 1))))
    min_rank = {"leans": 3, "slight": 2, "models": 1.5, "any": 0}.get(params.get("pool", "leans"), 3)
    leagues = [l for l in params.get("leagues", ["nba", "nfl"]) if l in ("nba", "nfl")]
    skip_hist = bool(params.get("skip_hist", True))
    include_alts = bool(params.get("alts"))

    legs, notes, lines_updated = [], [], {}
    for lg in leagues:
        data = picks.build(lg)
        if data.get("error"):
            notes.append("%s: %s" % (lg.upper(), data["error"]))
            continue
        lines_updated[lg] = data.get("lines_updated")
        legs += pool_from_rows(data["rows"], lg, min_rank, skip_hist)
        if include_alts:
            try:
                import alternates
                legs += pool_from_rows(alternates.rows(lg), lg, min_rank, False)
            except Exception as e:
                notes.append("%s: could not add alternate rungs (%s)." % (lg.upper(), e))
        for n in data.get("news") or []:
            notes.append("%s: new injury news in %s since your lines were pulled. Those picks are left out." % (lg.upper(), n["game"]))
    legs = limit_per_player(legs)[:MAX_POOL + (12 if by_chance else 0)]
    result = {"pool": len(legs), "notes": notes, "lines_updated": lines_updated,
              "target": target, "combos": [], "capped": False, "mode": "chance" if by_chance else "payout"}
    if len(legs) < min_legs:
        result["error"] = ("Only %d eligible picks right now, so there is nothing to combine. "
                           "Pull FanDuel lines, or widen the pool to include Slight leans or Model views." % len(legs))
        return result
    if by_chance:
        combos, capped = search_chance(legs, target_p, tol, min_legs, max_legs, per_game)
        result["combos"], result["capped"] = combos, capped
        if not combos:
            result["error"] = ("No combination of %d to %d legs lands between %.0f%% and %.0f%% chance with these picks. "
                               "Try a wider range, a different number of legs, or a bigger pool."
                               % (min_legs, max_legs, target * (1 - tol), target * (1 + tol)))
        return result
    combos, capped = search(legs, target_dec, tol, min_legs, max_legs, per_game)
    result["combos"] = combos
    result["capped"] = capped
    if not combos:
        lo = decimal_to_american(target_dec * (1 - tol))
        hi = decimal_to_american(target_dec * (1 + tol))
        result["error"] = ("No combination of %d to %d legs lands between %s and %s with these picks. "
                           "Try a wider tolerance, more legs, or a bigger pool." % (min_legs, max_legs, lo, hi))
    return result
