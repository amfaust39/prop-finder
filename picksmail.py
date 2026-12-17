import json
import os
from datetime import datetime, timezone
from html import escape as esc
from math import sqrt
from statistics import mean

import emailer

BETS_FILE = "my_bets.json"
SHOW = ("Strong lean", "Lean", "Slight lean", "Model view")
RANK = {"Strong lean": 4, "Lean": 3, "Slight lean": 2, "Model view": 1}
COLORS = dict(emailer.RATING_COLORS)
COLORS["Model view"] = ("#1e40af", "#dbeafe")
GROUPS = [
    ("Picks: leans", lambda b: b.get("src") == "picks"
     and b.get("rating") in ("Strong lean", "Lean", "Slight lean")),
    ("Picks: model views", lambda b: b.get("src") == "picks" and b.get("rating") == "Model view"),
    ("Picks: other ratings", lambda b: b.get("src") == "picks"),
    ("Hit-rate board bets (older formula)", lambda b: bool(b.get("rating"))),
    ("Bets without a rating", lambda b: True),
]


def sp(x):
    return f"{x * 100:+.1f}%"


def load_bets():
    if os.path.exists(BETS_FILE):
        try:
            with open(BETS_FILE) as f:
                return json.load(f)
        except (OSError, ValueError):
            return []
    return []


# ---------- the picks email ----------

def banner(text):
    return (f'<tr><td style="padding:4px 4px 10px 4px;font-size:13px;color:#b45309;">'
            f'{esc(text)}</td></tr>')


def section(title, note):
    return (f'<tr><td style="padding:12px 4px 6px 4px;"><div style="font-size:15px;font-weight:bold;">'
            f'{esc(title)}</div><div style="font-size:12px;color:#6b7280;">{esc(note)}</div></td></tr>')


def card(r):
    fg, bg = COLORS.get(r["label"], ("#374151", "#e5e7eb"))
    name = f"{r['player']} {r['side'].upper()} {r['line']:g} {r['stat'].replace('_', ' ')}"
    edge = f"Edge {sp(r['edge'])} on the blend | model alone {sp(r['edge_model'])} | "
    edge += (f"market alone {sp(r['edge_market'])}" if r.get("edge_market") is not None
             else "no market check")
    why = "".join(
        f'<div style="font-size:12px;color:{"#b45309" if w[1] else "#6b7280"};margin-top:3px;">{esc(w[0])}</div>'
        for w in r["why"])
    return f"""<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:#ffffff;border:1px solid #e5e7eb;border-radius:10px;">
<tr><td style="padding:12px 14px 2px 14px;">{emailer.pill(r['label'], fg, bg)}</td></tr>
<tr><td style="padding:4px 14px 12px 14px;">
<div style="font-size:17px;font-weight:bold;">{esc(name)}</div>
<div style="font-size:13px;color:#4b5563;margin-top:2px;">{esc(r['book'])} pays {esc(emailer.american(r['odds']))} (needs {100 / r['odds']:.1f}% to break even)</div>
<div style="font-size:12px;color:#6b7280;margin-top:2px;">{esc(r['game'])} | {esc(emailer.start_text(r['commence']))}</div>
<div style="font-size:13px;color:{emailer.GREEN};margin-top:4px;">{esc(edge)}</div>
{why}
</td></tr>
</table>"""


def pick_text(n, r):
    lines = [
        f"{n}. [{r['label']}] {r['player']} {r['side']} {r['line']:g} {r['stat'].replace('_', ' ')} | "
        f"{r['book']} {emailer.american(r['odds'])}",
        f"   edge {sp(r['edge'])} (model alone {sp(r['edge_model'])}, "
        + (f"market alone {sp(r['edge_market'])}" if r.get("edge_market") is not None else "no market check") + ")",
        f"   {r['game']} | {emailer.start_text(r['commence'])}",
    ]
    for text, warn in r["why"]:
        lines.append(f"   {'(!) ' if warn else '- '}{text}")
    return "\n".join(lines)


def build_rated(data, league, allow_started=False):
    """Returns (subject, text, html, number of picks). Raises ValueError if there is nothing to send."""
    if data.get("error"):
        raise ValueError(data["error"])
    import picks
    now = datetime.now(timezone.utc)
    rows, held = [], 0
    for r in data.get("rows", []):
        if not allow_started:
            try:
                if emailer.parse_time(r["commence"]) <= now:
                    continue
            except Exception:
                continue
        if r["label"] == "Stale lines":
            held += 1
        elif r["label"] in SHOW:
            rows.append(r)
    if not rows:
        msg = "No upcoming rated picks to send."
        if held:
            msg += f" {held} were held back because of injury news after the lines were pulled."
        raise ValueError(msg + " Pull FanDuel lines first.")
    rows.sort(key=lambda r: (-RANK[r["label"]], -r["edge"]))
    rows = rows[:40]
    leans = [r for r in rows if r["label"] != "Model view"]
    views = [r for r in rows if r["label"] == "Model view"]

    notes = []
    dt = picks.local_dt(data.get("lines_updated"))
    if dt:
        mins = int((datetime.now(timezone.utc) - dt).total_seconds() // 60)
        if mins > 120:
            notes.append(f"The lines were pulled {mins} minutes ago, so prices may have moved. "
                         "Confirm each price in the FanDuel app.")
    for n in data.get("news", []):
        notes.append(f"New injury news in {n['game']} since the lines were pulled. Picks there are held back.")
    if held:
        notes.append(f"{held} picks were held back because of injury news after the lines were pulled.")

    body = "".join(banner(t) for t in notes)
    if leans:
        body += section("Leans", "FanDuel's price is at least as good as the other books' fair price, "
                                 "and the model agrees.")
        body += "".join(f'<tr><td style="padding:0 0 10px 0;">{card(r)}</td></tr>' for r in leans)
    if views:
        body += section("Model views", "The model likes these, but FanDuel's price is not better than the "
                                       "market's fair price. They rest on the model beating the market, "
                                       "which is unproven.")
        body += "".join(f'<tr><td style="padding:0 0 10px 0;">{card(r)}</td></tr>' for r in views)
    subtitle = f"{len(rows)} picks | FanDuel lines pulled {data.get('lines_updated') or 'unknown'}"
    html = emailer.page(f"{league.upper()} picks", subtitle, body,
                        "Edge = chance x price - 1, using the model and the other books averaged.")

    text = [f"{league.upper()} picks ({len(rows)}), FanDuel lines pulled {data.get('lines_updated')}", ""]
    text += [f"NOTE: {t}" for t in notes] + ([""] if notes else [])
    for i, r in enumerate(rows, 1):
        text.append(pick_text(i, r))
        text.append("")
    text.append(emailer.DISCLAIMER)
    subject = f"{league.upper()} picks: {len(leans)} leans, {len(views)} model views"
    return subject, "\n".join(text), html, len(rows)


def send_rated(data, league):
    subject, text, html, n = build_rated(data, league)
    to = emailer.send(subject, text, html)
    return {"ok": True, "message": f"Emailed {n} picks to {', '.join(to)}."}


# ---------- the results email ----------

def stats_of(lst):
    settled = [b for b in lst if b.get("status") in ("won", "lost")]
    wins = sum(1 for b in settled if b["status"] == "won")
    profit = sum(emailer.profit_of(b) for b in settled)
    risked = sum(b["stake"] for b in settled)
    var = sum(b["stake"] ** 2 * (b["odds"] - 1) for b in settled)
    return {
        "n": len(settled), "wins": wins, "losses": len(settled) - wins,
        "pushes": sum(1 for b in lst if b.get("status") == "push"),
        "pending": sum(1 for b in lst if b.get("status") == "pending"),
        "profit": profit, "ret": (profit / risked) if risked else None,
        "be": mean(1 / b["odds"] for b in settled) if settled else None,
        "z": (profit / sqrt(var)) if var > 0 else 0.0,
    }


def verdict(s):
    if s["n"] < 30:
        return f"Too few settled bets to say anything ({s['n']} so far; 100 or more is a better target)."
    if abs(s["z"]) < 2:
        return f"Not distinguishable from luck yet (luck score {s['z']:.1f})."
    if s["z"] > 0:
        return f"Ahead by more than luck usually explains (luck score +{s['z']:.1f}). Streaks fade, so keep watching."
    return f"Behind by more than luck usually explains (luck score {s['z']:.1f})."


def group_line(s):
    if not s["n"]:
        return f"nothing settled yet ({s['pending']} waiting)"
    rec = f"{s['wins']}-{s['losses']}" + (f" +{s['pushes']}P" if s["pushes"] else "")
    line = (f"{rec} | win rate {s['wins'] / s['n'] * 100:.0f}% (needs {s['be'] * 100:.0f}% to break even) | "
            f"profit {emailer.money(s['profit'])}")
    if s["ret"] is not None:
        line += f" | return {s['ret'] * 100:.1f}%"
    return line + f" | {s['pending']} waiting"


def group_block(name, s):
    col = "#4b5563" if not s["n"] else (emailer.GREEN if s["profit"] >= 0 else emailer.RED)
    return f"""<tr><td style="padding:0 0 10px 0;"><table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:#ffffff;border:1px solid #e5e7eb;border-radius:10px;"><tr><td style="padding:10px 14px;">
<div style="font-size:15px;font-weight:bold;">{esc(name)}</div>
<div style="font-size:14px;color:{col};margin-top:3px;">{esc(group_line(s))}</div>
<div style="font-size:12px;color:#6b7280;margin-top:3px;">{esc(verdict(s))}</div>
</td></tr></table></td></tr>"""


def prediction_lines():
    out = []
    try:
        import projlog
    except Exception:
        return out
    for lg in ("nba", "nfl"):
        try:
            r = projlog.report(lg)
        except Exception:
            continue
        if not r.get("graded"):
            if r.get("total"):
                out.append(f"{lg.upper()}: {r['total']} tracked, {r['pending']} waiting, none graded yet.")
            continue
        s = (f"{lg.upper()}: {r['graded']} graded. The model averaged {r['avg_model'] * 100:.1f}% and "
             f"{r['hit_rate'] * 100:.1f}% happened (Brier {r['brier']:.4f}, lower is better).")
        v = r.get("vs_market")
        if v:
            s += (f" On {v['n']} lines with a market price: model {v['model']:.4f}, market "
                  f"{v['market']:.4f}, average {v['blend']:.4f}.")
        out.append(s)
    return out


def build_results():
    """Returns (subject, text, html). Raises ValueError if no bets are logged."""
    bets = load_bets()
    if not bets:
        raise ValueError("No bets logged yet.")
    buckets = {name: [] for name, _ in GROUPS}
    for b in bets:
        for name, test in GROUPS:
            if test(b):
                buckets[name].append(b)
                break
    shown = [(name, stats_of(lst)) for name, lst in buckets.items() if lst]
    preds = prediction_lines()

    body = '<tr><td style="padding:10px 4px 6px 4px;font-size:16px;font-weight:bold;">Results by group</td></tr>'
    body += "".join(group_block(n, s) for n, s in shown)
    if preds:
        body += ('<tr><td style="padding:10px 4px 6px 4px;font-size:16px;font-weight:bold;">'
                 'Prediction accuracy</td></tr>')
        body += "".join(f'<tr><td style="padding:2px 4px 6px 4px;font-size:13px;color:#374151;">{esc(p)}</td></tr>'
                        for p in preds)
    detail = [("Paper bets", [b for b in bets if b.get("paper")]),
              ("Real bets", [b for b in bets if not b.get("paper")])]
    detail = [(t, g) for t, g in detail if g]
    body += "".join(emailer.group_html(t, g) for t, g in detail)

    settled = [b for b in bets if b.get("status") in ("won", "lost")]
    wins = sum(1 for b in settled if b["status"] == "won")
    profit = sum(emailer.profit_of(b) for b in settled)

    text = ["RESULTS BY GROUP", ""]
    for name, s in shown:
        text += [name, "  " + group_line(s), "  " + verdict(s), ""]
    if preds:
        text += ["PREDICTION ACCURACY", ""] + preds + [""]
    text += [emailer.group_summary(t, g) + "\n" for t, g in detail]
    text.append(emailer.DISCLAIMER)

    html = emailer.page("Bet results", f"{len(bets)} bets logged | {wins}-{len(settled) - wins} settled", body)
    subject = f"Bet results: {wins}-{len(settled) - wins} ({emailer.money(profit)})"
    return subject, "\n".join(text), html


def send_results():
    subject, text, html = build_results()
    to = emailer.send(subject, text, html)
    return {"ok": True, "message": f"Emailed your results to {', '.join(to)}."}


# ---------- entry points used by the web app ----------

def run(kind, league="nfl"):
    try:
        if kind == "rated":
            import picks
            return send_rated(picks.build(league), league)
        if kind == "results":
            return send_results()
        return emailer.run("picks:" + league)     # the older hit-rate board email
    except ValueError as e:
        return {"ok": False, "error": str(e)}
    except Exception as e:
        return {"ok": False, "error": f"Could not send the email: {e}"}


def grade(email=False):
    import daily
    result = daily.grade_everything()
    if email and result.get("ok"):
        result["email"] = run("results")
    return result