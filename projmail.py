from collections import defaultdict
from datetime import datetime, timezone
from html import escape as esc

import emailer
import projlog
import stats_nfl

KEYS = {"nba": ["PTS", "REB", "AST"], "nfl": ["pass_yds", "rush_yds", "reception_yds"]}
NBA_NAMES = {"PTS": "points", "REB": "rebounds", "AST": "assists"}
HEADS = {"PTS": "Points", "REB": "Rebounds", "AST": "Assists", "pass_yds": "Passing yards",
         "rush_yds": "Rushing yards", "reception_yds": "Receiving yards"}
RANGE_TEXT = {"all": "all chances", "safe": "60% and up", "mid": "35% to 60%",
              "plus": "15% to 35%", "long": "under 15%"}
GROUPS = stats_nfl.POSITION_GROUPS
# how many players each team contributes, from most to least detailed
LEVELS = {
    "nba": [5, 4, 3, 2],
    "nfl": [{"QB": 1, "RB": 2, "WR": 3, "TE": 1},
            {"QB": 1, "RB": 1, "WR": 2, "TE": 1},
            {"QB": 1, "RB": 1, "WR": 1, "TE": 0}],
}
LIMIT_BYTES = 80000
CHIP = {"s": ("#166534", "#dcfce7"), "m": ("#1e40af", "#dbeafe"),
        "p": ("#92400e", "#fef3c7"), "l": ("#991b1b", "#fee2e2")}


def stat_name(league, s):
    return NBA_NAMES[s] if league == "nba" else s


def in_range(p, rng):
    if rng == "safe":
        return p >= 0.6
    if rng == "mid":
        return 0.35 <= p < 0.6
    if rng == "plus":
        return 0.15 <= p < 0.35
    if rng == "long":
        return p < 0.15
    return True


def chip_html(r):
    p = r["p"]
    kind = "s" if p >= 0.6 else ("m" if p >= 0.35 else ("p" if p >= 0.15 else "l"))
    fg, bg = CHIP[kind]
    return (f'<span style="display:inline-block;margin:2px 3px 2px 0;padding:2px 8px;border-radius:10px;'
            f'background:{bg};color:{fg};font-size:12px;">{r["k"]}+ {round(p * 100)}% ({esc(str(r["odds"]))})</span>')


def player_blocks(p, league, stat, rng):
    """Returns (html, text) for one player, or None if nothing of his is in view."""
    html_stats, text_stats = [], []
    for s in KEYS[league]:
        st = p["stats"].get(s)
        if not st:
            continue
        if stat != "all" and stat_name(league, s) != stat:
            continue
        rungs = [r for r in st["ladder"] if in_range(r["p"], rng)]
        if not rungs:
            continue
        m = st.get("market")
        mline = ""
        if m and m.get("fair_over") is not None:
            mline = (f"market line {m['line']:g}: model over {round(m['model_over'] * 100)}% vs market "
                     f"{round(m['fair_over'] * 100)}%")
            if abs(m["model_over"] - m["fair_over"]) >= 0.08:
                mline += " (they disagree, check news)"
        head = HEADS[s]
        html_stats.append(
            f'<div style="margin-top:7px;"><span style="font-size:13px;font-weight:bold;">{esc(head)}</span> '
            f'<span style="font-size:12px;color:#6b7280;">projected {st["mu"]:.1f} | last 10 average '
            f'{st["avg10"]:.1f}</span></div>'
            + (f'<div style="font-size:12px;color:{"#b45309" if "disagree" in mline else "#6b7280"};'
               f'margin-top:2px;">{esc(mline)}</div>' if mline else "")
            + f'<div style="margin-top:3px;">{"".join(chip_html(r) for r in rungs)}</div>')
        text_stats.append(
            f"     {head}: projected {st['mu']:.1f} (last 10 avg {st['avg10']:.1f})"
            + (f" | {mline}" if mline else "") + " | "
            + ", ".join(f"{r['k']}+ {round(r['p'] * 100)}% ({r['odds']})" for r in rungs))
    if not html_stats:
        return None

    if league == "nba":
        sub = f"{p['team']} vs {p['opp']} | {round(p['minutes'])} min projected"
    else:
        sub = f"{p['team']} vs {p['opp']} | {p['pos']}"
    notes, text_notes = "", []
    if league == "nba" and p.get("min_flag"):
        msg = (f"minutes {p['min_flag']} lately ({round(p['min_l5'])} last 5 vs "
               f"{round(p['min_season'])} season)")
        notes += f'<div style="font-size:12px;color:#b45309;margin-top:2px;">{esc(msg)}</div>'
        text_notes.append(f"     ! {msg}")
    if p.get("injury"):
        msg = f"injury report: {p['injury']}"
        notes += f'<div style="font-size:12px;color:#b45309;margin-top:2px;">{esc(msg)}</div>'
        text_notes.append(f"     ! {msg}")

    html = (f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" '
            f'style="background:#ffffff;border:1px solid #e5e7eb;border-radius:10px;"><tr>'
            f'<td style="padding:10px 14px;"><div style="font-size:15px;font-weight:bold;">{esc(p["name"])} '
            f'<span style="font-weight:normal;font-size:12px;color:#6b7280;">{esc(sub)}</span></div>'
            f'{notes}{"".join(html_stats)}</td></tr></table>')
    text = "\n".join([f"  {p['name']} ({sub})"] + text_notes + text_stats)
    return html, text


def pick_players(game, league, level, unlimited):
    players = game["players"]
    if unlimited:
        return players
    count = defaultdict(int)
    out = []
    if league == "nba":
        per = LEVELS["nba"][level]
        for p in players:                       # already sorted by minutes
            if count[p["team"]] < per:
                out.append(p)
                count[p["team"]] += 1
        return out
    caps = LEVELS["nfl"][level]
    for p in players:                           # already sorted by position, then by projection
        grp = GROUPS.get(p["pos"])
        if grp and count[(p["team"], grp)] < caps.get(grp, 0):
            out.append(p)
            count[(p["team"], grp)] += 1
    return out


def render(games, league, stat, rng, query, level):
    rows, text = "", []
    n_players = n_games = 0
    for g in games:
        players = pick_players(g, league, level, bool(query))
        blocks = []
        for p in players:
            if query and query not in p["name"].lower():
                continue
            b = player_blocks(p, league, stat, rng)
            if b:
                blocks.append(b)
        if not blocks:
            continue
        n_games += 1
        n_players += len(blocks)
        start = emailer.start_text(g["commence"])
        out_notes = ""
        text.append(f"{g['game']} | {start}")
        for team, a in g.get("absent", {}).items():
            if a.get("names"):
                label = "rotation players out" if league == "nba" else "key players out"
                msg = f"{team} {label}: " + "; ".join(a["names"])
                out_notes += f'<div style="font-size:12px;color:#b45309;">{esc(msg)}</div>'
                text.append(f"  ! {msg}")
        rows += (f'<tr><td style="padding:14px 4px 6px 4px;"><div style="font-size:15px;font-weight:bold;">'
                 f'{esc(g["game"])}</div><div style="font-size:12px;color:#6b7280;">{esc(start)}</div>'
                 f'{out_notes}</td></tr>')
        for html_b, text_b in blocks:
            rows += f'<tr><td style="padding:0 0 8px 0;">{html_b}</td></tr>'
            text.append(text_b)
        text.append("")
    return rows, text, n_players, n_games


def build(data, league, stat="all", rng="all", search=""):
    """Returns (subject, text, html, players, games). Raises ValueError when there is nothing to send."""
    if league not in KEYS:
        raise ValueError("Unknown sport.")
    if data.get("error"):
        raise ValueError(data["error"])
    now = datetime.now(timezone.utc)
    games = [g for g in data.get("games", []) if emailer.parse_time(g["commence"]) > now]
    if not games:
        raise ValueError("No games that haven't started yet.")
    query = (search or "").strip().lower()
    levels = 1 if query else len(LEVELS[league])
    for level in range(levels):
        rows, text, n_players, n_games = render(games, league, stat, rng, query, level)
        if len(rows.encode("utf-8")) + 12000 <= LIMIT_BYTES:
            break
    if n_players == 0:
        raise ValueError("Nothing matches the current filters.")

    stat_text = "all stats" if stat == "all" else stat.replace("_", " ")
    trimmed = ""
    if not query and level > 0:
        trimmed = " To keep the email a readable size it covers each team's top players. Search for a player to include anyone."
    elif not query:
        trimmed = " It covers each team's top players. Search for a player to include anyone."
    sub = (f"{n_games} games | {n_players} players | {stat_text}, {RANGE_TEXT.get(rng, 'all chances')} | "
           f"updated {data.get('updated', '')}")
    foot = ("Each chip is the model's chance he reaches that number, with the price that chance makes fair. "
            "Green is 60% and up, blue 35 to 60%, amber 15 to 35%, red under 15%." + trimmed)
    if league == "nfl":
        foot += (" Every NFL chance means 'if he plays and records a stat'. In tests, rungs the model put "
                 "under 10% hit more often than that.")
    html = emailer.page(f"{league.upper()} projections", sub, rows, foot)
    subject = f"{league.upper()} projections: {n_players} players in {n_games} games"
    body = [f"{league.upper()} projections | {sub}", ""] + text + [foot, "", emailer.DISCLAIMER]
    return subject, "\n".join(body), html, n_players, n_games


def run(league, stat="all", rng="all", search=""):
    """Called by the web app."""
    try:
        data = projlog.data(league)
        subject, text, html, n_players, n_games = build(data, league, stat, rng, search)
        to = emailer.send(subject, text, html)
        return {"ok": True, "message": f"Emailed {n_players} players in {n_games} games to {', '.join(to)}."}
    except ValueError as e:
        return {"ok": False, "error": str(e)}
    except Exception as e:
        return {"ok": False, "error": f"Could not send the email: {e}"}