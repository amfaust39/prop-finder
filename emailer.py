import json
import os
import smtplib
import ssl
from collections import Counter
from datetime import datetime, timezone
from email.message import EmailMessage
from html import escape as esc

from dotenv import load_dotenv

load_dotenv()

BETS_FILE = "my_bets.json"
RATING_ORDER = ["Strong lean", "Lean", "Slight lean", "Model view", "No bet",
                "Mixed signals", "Check role/news", "Few games"]
DISCLAIMER = ("Research output, not betting advice. Ratings are a simple formula, any bet "
              "can lose, and lines move. Confirm the player is active and the price at the "
              "sportsbook before betting.")

MARKET_NAMES = {
    "pass_yds": "passing yards", "rush_yds": "rushing yards",
    "reception_yds": "receiving yards", "receptions": "receptions",
    "pass_tds": "passing TDs", "points": "points", "rebounds": "rebounds",
    "assists": "assists",
}

RATING_COLORS = {
    "Strong lean": ("#166534", "#bbf7d0"),
    "Lean": ("#15803d", "#dcfce7"),
    "Slight lean": ("#92400e", "#fef3c7"),
    "Check role/news": ("#92400e", "#fef3c7"),
}
STATUS_COLORS = {
    "won": ("#166534", "#bbf7d0"),
    "lost": ("#991b1b", "#fee2e2"),
    "push": ("#374151", "#e5e7eb"),
}
GREEN = "#15803d"
RED = "#b91c1c"


# ---------- sending ----------

def settings():
    user = os.getenv("EMAIL_ADDRESS", "").strip()
    password = os.getenv("EMAIL_APP_PASSWORD", "").replace(" ", "").strip()
    host = os.getenv("EMAIL_SMTP_HOST", "smtp.gmail.com").strip()
    try:
        port = int(os.getenv("EMAIL_SMTP_PORT", "465"))
    except ValueError:
        port = 465
    to = [a.strip() for a in (os.getenv("EMAIL_TO") or user).split(",") if a.strip()]
    return user, password, host, port, to


def friend_list():
    return [a.strip() for a in (os.getenv("EMAIL_FRIENDS") or "").split(",") if a.strip()]


def send(subject, text_body, html_body=None):
    user, password, host, port, to = settings()
    if not user or not password:
        raise ValueError("Email isn't set up yet. Add EMAIL_ADDRESS and EMAIL_APP_PASSWORD "
                         "to your .env file, then restart the app.")
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = user
    msg["To"] = ", ".join(to)
    bcc = [a for a in friend_list() if a not in to] if not subject.startswith("Bet results") else []
    if bcc:
        msg["Bcc"] = ", ".join(bcc)
    msg.set_content(text_body)
    if html_body:
        msg.add_alternative(html_body, subtype="html")
    context = ssl.create_default_context()
    try:
        if port == 465:
            with smtplib.SMTP_SSL(host, port, context=context, timeout=30) as s:
                s.login(user, password)
                s.send_message(msg)
        else:
            with smtplib.SMTP(host, port, timeout=30) as s:
                s.starttls(context=context)
                s.login(user, password)
                s.send_message(msg)
    except smtplib.SMTPAuthenticationError:
        raise ValueError("The email provider rejected the sign-in. For Gmail you need an app "
                         "password (not your normal password), and 2-Step Verification must be on.")
    return to + bcc


# ---------- small helpers ----------

def american(d):
    if d >= 2:
        return f"+{round((d - 1) * 100)}"
    return f"-{round(100 / (d - 1))}"


def money(x):
    return f"{'-' if x < 0 else '+'}${abs(x):.2f}"


def ordinal(n):
    if 10 <= n % 100 <= 20:
        suffix = "th"
    else:
        suffix = {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suffix}"


def nice_market(m):
    return MARKET_NAMES.get(m, str(m).replace("_", " "))


def parse_time(s):
    return datetime.fromisoformat(str(s).replace("Z", "+00:00"))


def start_text(commence):
    try:
        dt = parse_time(commence).astimezone()
    except Exception:
        return ""
    return f"{dt.strftime('%a')} {dt.strftime('%I:%M %p').lstrip('0')}"


def pill(text, fg, bg):
    return (f'<span style="display:inline-block;padding:3px 9px;border-radius:10px;'
            f'background:{bg};color:{fg};font-size:12px;font-weight:bold;">{esc(text)}</span>')


def page(title, subtitle, body_rows, footer_extra=""):
    return f"""<!DOCTYPE html>
<html><body style="margin:0;padding:0;background:#f4f5f7;">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:#f4f5f7;">
<tr><td align="center" style="padding:16px 8px;">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="max-width:600px;font-family:Arial,Helvetica,sans-serif;color:#1a1a1a;">
<tr><td style="padding:4px 4px 10px 4px;">
<div style="font-size:22px;font-weight:bold;">{esc(title)}</div>
<div style="font-size:13px;color:#6b7280;margin-top:3px;">{esc(subtitle)}</div>
</td></tr>
{body_rows}
<tr><td style="padding:14px 4px 4px 4px;font-size:11px;color:#6b7280;line-height:1.5;">{esc(footer_extra)} {esc(DISCLAIMER)}</td></tr>
</table>
</td></tr></table>
</body></html>"""


# ---------- picks ----------

def pick_text(n, r):
    season = f"{r['season_hits']}/{r['season_n']}" if r.get("season_n") else "n/a"
    lines = [
        f"{n}. [{r['label']}] {r['player']} {r['side']} {r['line']} {nice_market(r['market'])}",
        f"   {r.get('book', 'FanDuel')} {american(r['price'])} | last 10: "
        f"{r['l10_hits']}/{r['l10_n']} | season: {season} | avg last 10: {r['avg10']}",
    ]
    extra = []
    if r.get("def_rank"):
        extra.append(f"Opp defense: {ordinal(r['def_rank'])} of {r['def_of']} (1st = allows most)")
    extra.append(f"Injury: {r.get('injury') or 'none listed'}")
    if r.get("teammates"):
        extra.append("Teammates out: " + "; ".join(r["teammates"]))
    lines.append("   " + " | ".join(extra))
    lines.append(f"   {r['game']} | {start_text(r['commence'])}")
    return "\n".join(lines)


def stat_cell(label, value):
    return (f'<td style="padding:6px 4px;background:#f3f4f6;border-radius:6px;text-align:center;">'
            f'<div style="font-size:10px;color:#6b7280;text-transform:uppercase;">{esc(label)}</div>'
            f'<div style="font-size:14px;font-weight:bold;">{esc(value)}</div></td>')


def pick_card(r):
    fg, bg = RATING_COLORS.get(r["label"], ("#374151", "#e5e7eb"))
    pct = round(100 * r["l10_hits"] / r["l10_n"])
    season = f"{r['season_hits']}/{r['season_n']}" if r.get("season_n") else "n/a"
    stats = [("Last 10", f"{r['l10_hits']}/{r['l10_n']} ({pct}%)"),
             ("Season", season),
             ("Avg last 10", f"{r['avg10']} vs {r['line']}")]
    if r.get("def_rank"):
        stats.append(("Opp. defense", f"{ordinal(r['def_rank'])} of {r['def_of']}"))
    cells = "".join(stat_cell(a, b) for a, b in stats)

    notes = []
    if r.get("injury"):
        notes.append(("#b45309", f"Injury report: {r['injury']}"))
    if r.get("teammates"):
        notes.append(("#b45309", "Teammates out: " + "; ".join(r["teammates"])))
    if r.get("from_last"):
        notes.append(("#6b7280", f"{r['from_last']} of the last 10 games were last season."))
    if r.get("no_stat_games"):
        notes.append(("#6b7280", f"No stats recorded in {r['no_stat_games']} of his team's games "
                                 "(the hit rates leave those games out)."))
    notes += [("#6b7280", r[k]) for k in ("min_note", "rest_note") if r.get(k)]
    notes_html = "".join(
        f'<div style="font-size:12px;color:{c};margin-top:3px;">{esc(t)}</div>' for c, t in notes)

    return f"""<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:#ffffff;border:1px solid #e5e7eb;border-radius:10px;">
<tr><td style="padding:12px 14px 2px 14px;">{pill(r['label'], fg, bg)}</td></tr>
<tr><td style="padding:4px 14px 8px 14px;">
<div style="font-size:17px;font-weight:bold;">{esc(r['player'])} {esc(r['side'].upper())} {esc(str(r['line']))} {esc(nice_market(r['market']))}</div>
<div style="font-size:13px;color:#4b5563;margin-top:2px;">{esc(r.get('book', 'FanDuel'))} pays {esc(american(r['price']))}</div>
</td></tr>
<tr><td style="padding:0 10px 4px 10px;"><table role="presentation" width="100%" cellpadding="0" cellspacing="4"><tr>{cells}</tr></table></td></tr>
<tr><td style="padding:0 14px 12px 14px;">{notes_html}</td></tr>
</table>"""


def picks_html(rows, updated):
    games = {}
    for r in rows:
        games.setdefault(r["game"], []).append(r)
    ordered = sorted(games.items(),
                     key=lambda kv: min(parse_time(x["commence"]) for x in kv[1]))
    counts = Counter(r["label"] for r in rows)
    summary = ", ".join(f"{k} {counts[k]}" for k in RATING_ORDER if counts[k])

    parts = []
    for game, picks in ordered:
        note = " | these picks are in the same game, so they tend to win or lose together" \
            if len(picks) > 1 else ""
        parts.append(
            f'<tr><td style="padding:12px 4px 6px 4px;">'
            f'<div style="font-size:13px;font-weight:bold;color:#374151;">{esc(game)}</div>'
            f'<div style="font-size:12px;color:#6b7280;">{esc(start_text(picks[0]["commence"]))}'
            f'{esc(note)}</div></td></tr>')
        for r in picks:
            parts.append(f'<tr><td style="padding:0 0 10px 0;">{pick_card(r)}</td></tr>')

    return page("Prop picks", f"{len(rows)} picks in {len(ordered)} games | {summary} | "
                              f"lines pulled {updated}", "".join(parts),
                "Opp. defense: 1st means it allows the most to that position.")


def send_picks(board):
    if board.get("error"):
        return {"ok": False, "error": board["error"]}
    now = datetime.now(timezone.utc)
    rows = []
    for r in board.get("rows", []):
        if r.get("label") not in ("Strong lean", "Lean"):
            continue
        try:
            if parse_time(r["commence"]) <= now:
                continue
        except Exception:
            continue
        rows.append(r)
    if not rows:
        return {"ok": False, "error": "No upcoming Strong lean or Lean picks to send."}
    rows.sort(key=lambda r: r.get("order", 0), reverse=True)
    rows = rows[:30]

    text = [f"Prop Finder picks ({len(rows)}), from lines pulled {board.get('updated')}", ""]
    text += [pick_text(i, r) + "\n" for i, r in enumerate(rows, 1)]
    text.append(DISCLAIMER)
    to = send(f"Prop picks: {len(rows)} leans", "\n".join(text),
              picks_html(rows, board.get("updated")))
    return {"ok": True, "message": f"Emailed {len(rows)} picks to {', '.join(to)}."}


# ---------- results ----------

def profit_of(b):
    if b.get("status") == "won":
        return b["stake"] * (b["odds"] - 1)
    if b.get("status") == "lost":
        return -b["stake"]
    return 0.0


def bet_name(b):
    if b.get("type") == "parlay":
        return f"Parlay ({len(b.get('legs', []))} legs)"
    return f"{b['player']} {b['side']} {b['line']} {nice_market(b['market'])}"


def leg_text(b):
    return "; ".join(f"{l['player']} {l['side']} {l['line']} {nice_market(l['market'])}"
                     for l in b.get("legs", []))


def group_stats(bets):
    settled = [b for b in bets if b.get("status") in ("won", "lost")]
    wins = sum(1 for b in settled if b["status"] == "won")
    profit = sum(profit_of(b) for b in settled)
    risked = sum(b["stake"] for b in settled)
    by = {}
    for b in settled:
        if b.get("rating"):
            g = by.setdefault(b["rating"], [0, 0, 0.0])
            g[0 if b["status"] == "won" else 1] += 1
            g[2] += profit_of(b)
    return {
        "wins": wins,
        "losses": len(settled) - wins,
        "pushes": sum(1 for b in bets if b.get("status") == "push"),
        "pending": sum(1 for b in bets if b.get("status") == "pending"),
        "profit": profit,
        "ret": (profit / risked * 100) if risked else None,
        "by": by,
    }


def group_summary(title, bets):
    s = group_stats(bets)
    lines = [title, "-" * len(title)]
    record = f"Record: {s['wins']}-{s['losses']}" + (f" (+{s['pushes']} push)" if s["pushes"] else "")
    record += f" | Profit: {money(s['profit'])}"
    if s["ret"] is not None:
        record += f" | Return on money risked: {s['ret']:.1f}%"
    lines.append(record + f" | Waiting on results: {s['pending']}")
    parts = [f"{k} {s['by'][k][0]}-{s['by'][k][1]} ({money(s['by'][k][2])})"
             for k in RATING_ORDER if k in s["by"]]
    if parts:
        lines.append("By rating: " + " | ".join(parts))
    recent = [b for b in bets if b.get("status") != "pending"][-20:]
    if recent:
        lines.append("")
        lines.append("Recent results:")
        for b in reversed(recent):
            actual = f" (result {b['actual']:g})" if b.get("actual") is not None else ""
            lines.append(f"  {b['status'].upper():5} {bet_name(b)} at {american(b['odds'])}, "
                         f"${b['stake']:.2f}{actual}")
    return "\n".join(lines)


def stat_box(label, value, color="#1a1a1a"):
    return (f'<td style="padding:10px 4px;background:#ffffff;border:1px solid #e5e7eb;'
            f'border-radius:8px;text-align:center;">'
            f'<div style="font-size:10px;color:#6b7280;text-transform:uppercase;">{esc(label)}</div>'
            f'<div style="font-size:20px;font-weight:bold;color:{color};">{esc(value)}</div></td>')


def group_html(title, bets):
    s = group_stats(bets)
    record = f"{s['wins']}-{s['losses']}" + (f" +{s['pushes']}P" if s["pushes"] else "")
    boxes = "".join([
        stat_box("Record", record),
        stat_box("Profit", money(s["profit"]), GREEN if s["profit"] >= 0 else RED),
        stat_box("Return", f"{s['ret']:.1f}%" if s["ret"] is not None else "-",
                 GREEN if (s["ret"] or 0) >= 0 else RED),
        stat_box("Waiting", str(s["pending"])),
    ])
    out = [f'<tr><td style="padding:14px 4px 6px 4px;font-size:16px;font-weight:bold;">{esc(title)}</td></tr>',
           f'<tr><td><table role="presentation" width="100%" cellpadding="0" cellspacing="6"><tr>{boxes}</tr></table></td></tr>']

    if s["by"]:
        rows = ""
        for k in RATING_ORDER:
            if k in s["by"]:
                w, l, p = s["by"][k]
                rows += (f'<tr><td style="padding:5px 0;font-size:13px;">{esc(k)}</td>'
                         f'<td style="padding:5px 0;font-size:13px;text-align:center;">{w}-{l}</td>'
                         f'<td style="padding:5px 0;font-size:13px;text-align:right;'
                         f'color:{GREEN if p >= 0 else RED};">{esc(money(p))}</td></tr>')
        out.append('<tr><td style="padding:8px 4px 0 4px;font-size:12px;font-weight:bold;color:#374151;">By rating</td></tr>')
        out.append(f'<tr><td style="padding:2px 8px;"><table role="presentation" width="100%" cellpadding="0" cellspacing="0">{rows}</table></td></tr>')

    recent = [b for b in bets if b.get("status") != "pending"][-20:]
    if recent:
        rows = ""
        for b in reversed(recent):
            fg, bg = STATUS_COLORS.get(b["status"], ("#374151", "#e5e7eb"))
            detail = f"{american(b['odds'])} | ${b['stake']:.2f} stake"
            if b.get("actual") is not None:
                detail += f" | result {b['actual']:g}"
            sub = leg_text(b) if b.get("type") == "parlay" else ""
            sub_html = f'<div style="font-size:11px;color:#6b7280;">{esc(sub)}</div>' if sub else ""
            p = profit_of(b)
            rows += (f'<tr>'
                     f'<td style="padding:8px 6px;border-top:1px solid #f1f5f9;width:60px;">{pill(b["status"].upper(), fg, bg)}</td>'
                     f'<td style="padding:8px 6px;border-top:1px solid #f1f5f9;">'
                     f'<div style="font-size:14px;font-weight:bold;">{esc(bet_name(b))}</div>'
                     f'<div style="font-size:12px;color:#6b7280;">{esc(detail)}</div>{sub_html}</td>'
                     f'<td style="padding:8px 6px;border-top:1px solid #f1f5f9;text-align:right;'
                     f'font-size:14px;font-weight:bold;color:{GREEN if p > 0 else (RED if p < 0 else "#6b7280")};">'
                     f'{esc(money(p)) if b["status"] != "push" else "push"}</td></tr>')
        out.append('<tr><td style="padding:10px 4px 0 4px;font-size:12px;font-weight:bold;color:#374151;">Recent results</td></tr>')
        out.append(f'<tr><td><table role="presentation" width="100%" cellpadding="0" cellspacing="0" '
                   f'style="background:#ffffff;border:1px solid #e5e7eb;border-radius:10px;">{rows}</table></td></tr>')
    return "".join(out)


def send_results(bets):
    if not bets:
        return {"ok": False, "error": "No bets logged yet."}
    groups = [("Paper bets", [b for b in bets if b.get("paper")]),
              ("Real bets", [b for b in bets if not b.get("paper")])]
    groups = [(t, g) for t, g in groups if g]

    settled = [b for b in bets if b.get("status") in ("won", "lost")]
    wins = sum(1 for b in settled if b["status"] == "won")
    profit = sum(profit_of(b) for b in settled)

    text = "\n\n".join([group_summary(t, g) for t, g in groups] + [DISCLAIMER])
    html = page("Bet results", f"{len(bets)} bets logged | {wins}-{len(settled) - wins} settled",
                "".join(group_html(t, g) for t, g in groups))
    to = send(f"Bet results: {wins}-{len(settled) - wins} ({money(profit)})", text, html)
    return {"ok": True, "message": f"Emailed your results to {', '.join(to)}."}


def run(kind):
    """Called by the web app. Returns {"ok": ..., "message" or "error": ...}."""
    try:
        if kind.startswith("picks"):
            import hitrate
            return send_picks(hitrate.build_board(kind.split(":")[1] if ":" in kind else "nfl"))
        bets = []
        if os.path.exists(BETS_FILE):
            with open(BETS_FILE) as f:
                bets = json.load(f)
        return send_results(bets)
    except ValueError as e:
        return {"ok": False, "error": str(e)}
    except Exception as e:
        return {"ok": False, "error": f"Could not send the email: {e}"}