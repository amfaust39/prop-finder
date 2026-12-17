import json
import os
import time
import unicodedata
from collections import defaultdict
from datetime import datetime, timedelta
from statistics import mean

import requests

import stats_nba

STAT_COLUMNS = {"points": "PTS", "rebounds": "REB", "assists": "AST"}
KEEP = ["PLAYER_ID", "PLAYER_NAME", "TEAM_ABBREVIATION", "GAME_ID",
        "GAME_DATE", "MATCHUP", "MIN", "PTS", "REB", "AST"]
CURRENT_HOURS = 3            # how long this season's game log is reused
PREVIOUS_HOURS = 24 * 30     # last season doesn't change
INJURY_MINUTES = 20
INJURY_URL = "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/injuries"
LABEL_RANK = {"Strong lean": 4, "Lean": 3, "Slight lean": 2, "No bet": 1, "Check role/news": 1}

_injuries = {}


def clip(x, lo, hi):
    return max(lo, min(hi, x))


def count_hits(values, line, side):
    if side == "Over":
        return sum(1 for v in values if v > line)
    return sum(1 for v in values if v < line)


def norm(name):
    s = unicodedata.normalize("NFKD", name or "")
    s = "".join(c for c in s if not unicodedata.combining(c))
    s = s.lower().replace(".", "").replace("'", "").replace("-", " ")
    parts = [p for p in s.split() if p not in ("jr", "sr", "ii", "iii", "iv", "v")]
    return " ".join(parts)


def parse_date(s):
    for fmt in ("%Y-%m-%d", "%b %d, %Y", "%Y-%m-%dT%H:%M:%S"):
        try:
            return datetime.strptime(s, fmt)
        except (ValueError, TypeError):
            pass
    return datetime.min


def season_label(back=0):
    now = datetime.now()
    start = (now.year if now.month >= 10 else now.year - 1) - back
    return f"{start}-{str(start + 1)[-2:]}"


def game_date(commence):
    """The game's US date. Shifting back 8 hours keeps evening games on their own day."""
    try:
        dt = datetime.fromisoformat(str(commence).replace("Z", "+00:00"))
        return (dt - timedelta(hours=8)).date()
    except ValueError:
        return None


# ---------- data ----------

def load_league_log(season, max_age_hours):
    """Every player's games for a season, from one request. Saved to disk and reused."""
    path = f"nba_logs_{season}.json"
    cached = None
    if os.path.exists(path):
        try:
            with open(path) as f:
                cached = json.load(f)
        except (OSError, ValueError):
            cached = None
    if cached and time.time() - cached["time"] < max_age_hours * 3600:
        return cached["rows"], None
    try:
        from nba_api.stats.endpoints import leaguegamelog
        data = leaguegamelog.LeagueGameLog(
            player_or_team_abbreviation="P",
            season=season,
            season_type_all_star="Regular Season",
            timeout=120,
        ).get_normalized_dict()
        rows = data.get("LeagueGameLog") or next(iter(data.values()), [])
        rows = [{k: r.get(k) for k in list(KEEP) + ["FG3M"]} for r in rows]
        with open(path, "w") as f:
            json.dump({"time": time.time(), "rows": rows}, f)
        return rows, None
    except Exception as e:
        if cached:
            return cached["rows"], f"Using older saved game logs for {season} ({e})."
        raise


def load_injuries(fresh=False):
    """Injuries from ESPN's public list (unofficial). Keyed by normalized player name."""
    entry = _injuries.get("data")
    if not fresh and entry and time.time() - entry["time"] < INJURY_MINUTES * 60:
        return entry["data"]
    r = requests.get(INJURY_URL, headers={"User-Agent": "Mozilla/5.0"}, timeout=20)
    r.raise_for_status()
    out = {}
    for team in r.json().get("injuries", []):
        abbr = stats_nba.team_abbr(team.get("displayName", ""))
        for item in team.get("injuries", []):
            name = (item.get("athlete") or {}).get("displayName")
            if not name:
                continue
            status = (item.get("status") or "").strip()
            low = status.lower()
            if "out" in low or "doubt" in low:
                rank = 3
            elif "day" in low or "question" in low:
                rank = 2
            else:
                rank = 1
            details = item.get("details")
            kind = details.get("type") if isinstance(details, dict) else ""
            out[norm(name)] = {
                "name": name,
                "team": abbr,
                "status": status or "Listed",
                "rank": rank,
                "kind": kind if isinstance(kind, str) else "",
                "note": (item.get("shortComment") or "")[:80], "date": item.get("date"),
            }
    _injuries["data"] = {"time": time.time(), "data": out}
    return out


def allowed_table(rows, col):
    """What each team allows per game of one stat (the other team's total), ranked."""
    per_game = defaultdict(lambda: defaultdict(float))
    for r in rows:
        if r.get(col) is not None:
            per_game[r["GAME_ID"]][r["TEAM_ABBREVIATION"]] += r[col]
    allowed = defaultdict(list)
    for teams in per_game.values():
        if len(teams) != 2:
            continue
        (a, ta), (b, tb) = teams.items()
        allowed[a].append(tb)
        allowed[b].append(ta)
    avg = {t: mean(v) for t, v in allowed.items() if v}
    ranked = sorted(avg, key=lambda t: avg[t], reverse=True)   # 1st = allows the most
    return avg, ranked


# ---------- rating ----------

def rate(lr, last10, season_vals, def_rank, inj_rank, min_flag, big_min_change):
    line = float(lr["line"])
    n10 = len(last10)
    avg10 = mean(last10)
    margin = clip((avg10 - line) / line, -0.25, 0.25) if line else 0.0

    # positive score favors the Over, negative favors the Under
    score = 0.45 * (count_hits(last10, line, "Over") / n10 - 0.5) * 100 + 0.35 * margin * 100
    if len(season_vals) >= 6:
        score += 0.20 * (count_hits(season_vals, line, "Over") / len(season_vals) - 0.5) * 100
    if def_rank:
        rank, total = def_rank
        if rank <= 8:
            score += 2
        elif rank > total - 8:
            score -= 2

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
    gap = abs(avg10 - line) / max(line, 5)

    if min_flag == "down" and side == "Over":
        strength -= 6
    if min_flag == "up" and side == "Under":
        strength -= 6
    if inj_rank == 2:
        strength -= 6

    if inj_rank >= 3:
        label = "Skip (injury)"
    elif n10 < 6:
        label = "Few games"
    elif gap > 0.35 or big_min_change:
        label = "Check role/news"
    elif not agree:
        label = "Mixed signals"
    elif strength >= 26:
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
        "avg10": round(avg10, 1),
        "ev": ev,
    }


# ---------- the board ----------

def build_board():
    path = "board_nba.json"
    if not os.path.exists(path):
        return {"error": "No saved NBA lines yet. On the main page choose NBA and click "
                         "Refresh odds first."}
    with open(path) as f:
        saved = json.load(f)

    notes = []
    cur, note = load_league_log(season_label(), CURRENT_HOURS)
    if note:
        notes.append(note)
    try:
        prev, note = load_league_log(season_label(1), PREVIOUS_HOURS)
        if note:
            notes.append(note)
    except Exception:
        prev = []
        notes.append("Last season's games could not be loaded.")

    for r in cur:
        r["_cur"] = True
    for r in cur + prev:
        r["_d"] = parse_date(r["GAME_DATE"])

    team_games = defaultdict(set)
    minutes = defaultdict(list)
    for r in cur:
        team_games[r["TEAM_ABBREVIATION"]].add(r["GAME_ID"])
        if r.get("MIN") is not None:
            minutes[norm(r["PLAYER_NAME"])].append(r["MIN"])
    mpg = {k: mean(v) for k, v in minutes.items() if v}

    index = defaultdict(list)
    for r in cur + prev:
        key = norm(r["PLAYER_NAME"])
        if key:
            index[key].append(r)
    for rows in index.values():
        rows.sort(key=lambda r: r["_d"], reverse=True)

    try:
        injuries = load_injuries()
    except Exception:
        injuries = None
        notes.append("Injuries are unavailable right now (ESPN didn't respond).")

    allowed_memo = {}
    out = []
    for lr in saved.get("lines", []):
        col = STAT_COLUMNS.get(lr["market"])
        if col is None:
            continue
        row = {k: lr.get(k) for k in
               ("player", "market", "line", "game", "commence", "book", "over_odds", "under_odds")}
        row["teammates"] = []

        key = norm(lr["player"])
        pool = [r for r in index.get(key, []) if r.get(col) is not None]
        if pool:
            pid = pool[0]["PLAYER_ID"]
            pool = [r for r in pool if r["PLAYER_ID"] == pid]
        if not pool:
            row.update({"side": "-", "label": "No history", "order": 0, "score": 0, "injury": None})
            out.append(row)
            continue

        team = pool[0]["TEAM_ABBREVIATION"]
        this_season = [r for r in pool if r.get("_cur")]
        last10 = [float(r[col]) for r in pool[:10]]
        season_vals = [float(r[col]) for r in this_season]

        # minutes: last 5 games against the season average
        mins_season = [r["MIN"] for r in this_season if r.get("MIN") is not None]
        mins_l5 = [r["MIN"] for r in pool[:5] if r.get("MIN") is not None]
        min_season = mean(mins_season) if len(mins_season) >= 8 else None
        min_l5 = mean(mins_l5) if len(mins_l5) >= 3 else None
        min_flag = None
        big_change = False
        if min_season and min_l5:
            if min_l5 < 0.85 * min_season:
                min_flag = "down"
            elif min_l5 > 1.15 * min_season:
                min_flag = "up"
            big_change = abs(min_l5 - min_season) / min_season > 0.25

        # opponent defense (team-level, per game of this stat)
        def_rank = None
        try:
            away_name, home_name = lr["game"].split(" @ ", 1)
            away, home = stats_nba.team_abbr(away_name), stats_nba.team_abbr(home_name)
            opp = home if team == away else (away if team == home else None)
        except (ValueError, AttributeError):
            opp = None
        if opp:
            if col not in allowed_memo:
                allowed_memo[col] = allowed_table(cur, col)
            avg, ranked = allowed_memo[col]
            if opp in avg:
                def_rank = (ranked.index(opp) + 1, len(ranked))
                row["def_note"] = f"allows {avg[opp]:.1f} {lr['market']} per game"

        # injury
        inj = injuries.get(key) if injuries else None
        inj_rank = inj["rank"] if inj else 0

        row.update(rate(lr, last10, season_vals, def_rank, inj_rank, min_flag, big_change))
        row["def_rank"] = def_rank[0] if def_rank else None
        row["def_of"] = def_rank[1] if def_rank else None
        row["season_hits"] = count_hits(season_vals, float(lr["line"]), row["side"]) if season_vals else None
        row["season_n"] = len(season_vals)
        row["from_last"] = sum(1 for r in pool[:10] if not r.get("_cur"))
        row["missed_games"] = max(0, len(team_games.get(team, ())) - len(this_season))
        row["min_l5"] = round(min_l5) if min_l5 else None
        row["min_season"] = round(min_season) if min_season else None
        row["min_flag"] = min_flag
        if min_l5 and min_season:
            row["min_note"] = (f"Minutes: last 5 games {min_l5:.0f} vs {min_season:.0f} "
                               "season average.")

        if inj:
            detail = inj["kind"] or inj["note"]
            row["injury"] = inj["status"] + (f": {detail}" if detail else "")
        else:
            row["injury"] = None

        # rest
        gd = game_date(lr["commence"])
        row["rest_days"] = None
        if gd:
            days = (gd - pool[0]["_d"].date()).days
            if days >= 1:
                row["rest_days"] = days - 1
        if row["rest_days"] is None:
            row["rest_text"] = None
        elif row["rest_days"] == 0:
            row["rest_text"] = "Back-to-back"
            row["rest_note"] = "Back-to-back: he played yesterday."
        else:
            row["rest_text"] = f"{row['rest_days']} day(s) rest"

        # teammates who are out (rotation players only)
        if injuries:
            ids10 = {r["GAME_ID"] for r in pool[:10]}
            mates = []
            for k2, rec in injuries.items():
                if k2 == key or rec["team"] != team:
                    continue
                m = mpg.get(k2, 0)
                if (rec["rank"] >= 3 and m >= 15) or (rec["rank"] == 2 and m >= 24):
                    together = sum(1 for r in index.get(k2, []) if r["GAME_ID"] in ids10)
                    mates.append((m, f"{rec['name']} ({rec['status']}, {m:.0f} min, played "
                                     f"{together} of this player's last 10)"))
            mates.sort(reverse=True)
            row["teammates"] = [t for _, t in mates[:4]]

        out.append(row)

    return {
        "updated": saved.get("updated"),
        "season": season_label(),
        "injury_source": "ESPN" if injuries else None,
        "notes": notes,
        "rows": out,
    }