import json
import os
from collections import defaultdict
from statistics import mean

import stats_nfl

LABEL_RANK = {"Strong lean": 4, "Lean": 3, "Slight lean": 2, "No bet": 1, "Check role/news": 1}
GROUPS = stats_nfl.POSITION_GROUPS


def clip(x, lo, hi):
    return max(lo, min(hi, x))


def count_hits(values, line, side):
    if side == "Over":
        return sum(1 for v in values if v > line)
    return sum(1 for v in values if v < line)


def player_pool(index, name, col):
    """A player's games, newest first, across this season and last."""
    rows = [r for r in index.get(stats_nfl.norm(name), []) if r.get(col) is not None]
    if not rows:
        return []
    rows = stats_nfl.newest_first(rows)
    pid = rows[0].get("player_id")
    return [r for r in rows if r.get("player_id") == pid]


def defense_rank(pool, game, col, memo):
    key = (game, stats_nfl.team_of(pool[0]), pool[0].get("position"), col)
    if key not in memo:
        try:
            d = stats_nfl.defense_vs_position(pool, game, col)
            memo[key] = (d["rank"], d["of"]) if d.get("rank") else None
        except Exception:
            memo[key] = None
    return memo[key]


def teammates_out(pool, name, col, injuries):
    """Injured teammates (Out or Doubtful) at the same position, plus QBs for receiving props."""
    if not injuries:
        return []
    team = stats_nfl.team_of(pool[0])
    wanted = {GROUPS.get(pool[0].get("position"))}
    if col == "receiving_yards":
        wanted.add("QB")
    me = stats_nfl.norm(name)
    out = []
    for key, rec in injuries["players"].items():
        if key == me or rec.get("team") != team or rec.get("rank", 0) < 3:
            continue
        group = GROUPS.get(rec.get("position"))
        if group and group in wanted:
            who = rec.get("name") or key.title()
            out.append(f"{who} ({rec.get('position')}, {rec['status']})")
    return out[:4]


def evaluate(lr, pool, col, season, def_rank, injury):
    line = float(lr["line"])
    last10 = [float(r[col]) for r in pool[:10]]
    this_season = [float(r[col]) for r in pool if r.get("season") == season]
    n10 = len(last10)
    avg10 = mean(last10)
    margin = clip((avg10 - line) / line, -0.25, 0.25) if line else 0.0

    # positive score favors the Over, negative favors the Under
    score = 0.45 * (count_hits(last10, line, "Over") / n10 - 0.5) * 100 + 0.35 * margin * 100
    if len(this_season) >= 6:
        score += 0.20 * (count_hits(this_season, line, "Over") / len(this_season) - 0.5) * 100
    if def_rank:
        rank, total = def_rank
        if rank <= 8:
            score += 3      # a defense that allows a lot
        elif rank > total - 8:
            score -= 3      # a stingy defense

    side = "Over" if score >= 0 else "Under"
    strength = abs(score)
    price = lr["over_odds"] if side == "Over" else lr["under_odds"]

    ev = None
    fair_over = lr.get("fair_over")
    if fair_over is not None and (lr.get("books_used") or 0) >= 3:
        fair = fair_over if side == "Over" else 1 - fair_over
        ev = fair * price - 1
        strength += clip(ev * 100, -4, 6)

    hits10 = count_hits(last10, line, side)
    agree = hits10 / n10 >= 0.5 and (avg10 >= line if side == "Over" else avg10 <= line)
    gap = abs(avg10 - line) / max(line, 30) if line else 0

    inj_rank = injury["rank"] if injury else 0
    if inj_rank >= 3:
        label = "Skip (injury)"
    elif n10 < 6:
        label = "Few games"
    elif gap > 0.35:
        label = "Check role/news"
    elif not agree:
        label = "Mixed signals"
    else:
        if inj_rank == 2:
            strength -= 6
        if strength >= 26:
            label = "Strong lean"
        elif strength >= 17:
            label = "Lean"
        elif strength >= 10:
            label = "Slight lean"
        else:
            label = "No bet"

    return {
        "side": side,
        "score": round(strength, 1),
        "label": label,
        "order": LABEL_RANK.get(label, 0) * 1000 + strength,
        "price": price,
        "l10_hits": hits10,
        "l10_n": n10,
        "from_last": sum(1 for r in pool[:10] if r.get("season") != season),
        "season_hits": count_hits(this_season, line, side) if this_season else None,
        "season_n": len(this_season),
        "avg10": round(avg10, 1),
        "ev": ev,
        "def_rank": def_rank[0] if def_rank else None,
        "def_of": def_rank[1] if def_rank else None,
    }


def link_roles(rows):
    """If one prop of a player looks like a role change, don't rate his other props either."""
    flagged = {r["player"] for r in rows if r.get("label") == "Check role/news"}
    for r in rows:
        if r["player"] in flagged and r.get("label") in (
                "Strong lean", "Lean", "Slight lean", "No bet", "Mixed signals"):
            r["label"] = "Check role/news"
            r["order"] = LABEL_RANK["Check role/news"] * 1000 + r.get("score", 0)


def injury_text(injury):
    if not injury:
        return None
    text = injury["status"]
    if injury.get("injury"):
        text += " (" + injury["injury"] + ")"
    return text


def build_board(league):
    if league == "nba":
        import hitrate_nba
        return hitrate_nba.build_board()
    if league != "nfl":
        return {"error": "The hit-rate board is built for NFL so far. NBA is next."}
    path = f"board_{league}.json"
    if not os.path.exists(path):
        return {"error": "No saved lines yet. Go to the main page and click Refresh odds first."}
    with open(path) as f:
        saved = json.load(f)

    season = stats_nfl.current_season()
    cur = stats_nfl.load_season(season)
    try:
        prev = stats_nfl.load_season(season - 1)
    except Exception:
        prev = []

    index = defaultdict(list)
    for r in list(cur) + list(prev):
        key = stats_nfl.norm(r.get("player_display_name") or r.get("player_name"))
        if key:
            index[key].append(r)

    team_weeks = defaultdict(set)   # every week each team played this season
    for r in cur:
        team = stats_nfl.team_of(r)
        if team and r.get("week") is not None and r.get("season_type") in (None, "REG"):
            team_weeks[team].add(r["week"])

    try:
        injuries = stats_nfl.injury_report()
    except Exception:
        injuries = None

    memo = {}
    out = []
    for lr in saved.get("lines", []):
        col = stats_nfl.STAT_COLUMNS.get(lr["market"])
        if col is None:
            continue
        row = {k: lr.get(k) for k in
               ("player", "market", "line", "game", "commence", "book", "over_odds", "under_odds")}
        row["teammates"] = []
        pool = player_pool(index, lr["player"], col)
        if not pool:
            row.update({"side": "-", "label": "No history", "order": 0, "score": 0, "injury": None})
            out.append(row)
            continue

        injury = injuries["players"].get(stats_nfl.norm(lr["player"])) if injuries else None
        rank = defense_rank(pool, lr["game"], col, memo)
        row.update(evaluate(lr, pool, col, season, rank, injury))
        row["injury"] = injury_text(injury)
        row["teammates"] = teammates_out(pool, lr["player"], col, injuries)

        team = stats_nfl.team_of(pool[0])
        played = {r["week"] for r in pool
                  if r.get("season") == season and r.get("season_type") in (None, "REG")}
        row["no_stat_games"] = max(0, len(team_weeks.get(team, ())) - len(played))
        out.append(row)

    return {
        "updated": saved.get("updated"),
        "linked": link_roles(out),
        "season": season,
        "injury_week": injuries["week"] if injuries else None,
        "rows": out,
    }