import json
import os
import smtplib
import ssl
from datetime import datetime, timezone
from email.message import EmailMessage

from dotenv import load_dotenv

load_dotenv()

BETS_FILE = "my_bets.json"
RATING_ORDER = ["Strong lean", "Lean", "Slight lean", "No bet",
                "Mixed signals", "Check role/news", "Few games"]
DISCLAIMER = ("Research output, not betting advice. Ratings are a simple formula, any bet "
              "can lose, and lines move. Confirm the player is active and the price at the "
              "sportsbook before betting.")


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


def send(subject, body):
    user, password, host, port, to = settings()
    if not user or not password:
        raise ValueError("Email isn't set up yet. Add EMAIL_ADDRESS and EMAIL_APP_PASSWORD "
                         "to your .env file, then restart the app.")
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = user
    msg["To"] = ", ".join(to)
    msg.set_content(body)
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
    return to


def american(d):
    if d >= 2:
        return f"+{round((d - 1) * 100)}"
    return f"-{round(100 / (d - 1))}"


def money(x):
    return f"{'-' if x < 0 else '+'}${abs(x):.2f}"


def parse_time(s):
    return datetime.fromisoformat(str(s).replace("Z", "+00:00"))


def start_text(commence):
    try:
        dt = parse_time(commence).astimezone()
    except Exception:
        return ""
    return f"{dt.strftime('%a')} {dt.strftime('%I:%M %p').lstrip('0')}"


# ---------- picks ----------

def pick_text(n, r):
    season = f"{r['season_hits']}/{r['season_n']}" if r.get("season_n") else "n/a"
    lines = [
        f"{n}. [{r['label']}] {r['player']} {r['side']} {r['line']} {r['market']}",
        f"   {r.get('book', 'FanDuel')} {american(r['price'])} | last 10: "
        f"{r['l10_hits']}/{r['l10_n']} | season: {season} | avg last 10: {r['avg10']}",
    ]
    extra = []
    if r.get("def_rank"):
        extra.append(f"Opp defense: {r['def_rank']} of {r['def_of']} (1st = allows most)")
    extra.append(f"Injury: {r.get('injury') or 'none listed'}")
    if r.get("teammates"):
        extra.append("Teammates out: " + "; ".join(r["teammates"]))
    lines.append("   " + " | ".join(extra))
    lines.append(f"   {r['game']} | {start_text(r['commence'])}")
    return "\n".join(lines)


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

    body = [f"Prop Finder picks ({len(rows)}), from lines pulled {board.get('updated')}", ""]
    body += [pick_text(i, r) + "\n" for i, r in enumerate(rows, 1)]
    body.append(DISCLAIMER)
    to = send(f"Prop picks: {len(rows)} leans", "\n".join(body))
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
    return f"{b['player']} {b['side']} {b['line']} {b['market']}"


def group_summary(title, bets):
    settled = [b for b in bets if b.get("status") in ("won", "lost")]
    pushes = sum(1 for b in bets if b.get("status") == "push")
    pending = sum(1 for b in bets if b.get("status") == "pending")
    wins = sum(1 for b in settled if b["status"] == "won")
    profit = sum(profit_of(b) for b in settled)
    risked = sum(b["stake"] for b in settled)

    lines = [title, "-" * len(title)]
    record = f"Record: {wins}-{len(settled) - wins}" + (f" (+{pushes} push)" if pushes else "")
    record += f" | Profit: {money(profit)}"
    if risked:
        record += f" | Return on money risked: {profit / risked * 100:.1f}%"
    lines.append(record + f" | Waiting on results: {pending}")

    by = {}
    for b in settled:
        if b.get("rating"):
            g = by.setdefault(b["rating"], [0, 0, 0.0])
            g[0 if b["status"] == "won" else 1] += 1
            g[2] += profit_of(b)
    parts = [f"{k} {by[k][0]}-{by[k][1]} ({money(by[k][2])})" for k in RATING_ORDER if k in by]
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


def send_results(bets):
    if not bets:
        return {"ok": False, "error": "No bets logged yet."}
    parts = []
    for title, group in (("Paper bets", [b for b in bets if b.get("paper")]),
                         ("Real bets", [b for b in bets if not b.get("paper")])):
        if group:
            parts.append(group_summary(title, group))
    settled = [b for b in bets if b.get("status") in ("won", "lost")]
    wins = sum(1 for b in settled if b["status"] == "won")
    profit = sum(profit_of(b) for b in settled)
    parts.append(DISCLAIMER)
    to = send(f"Bet results: {wins}-{len(settled) - wins} ({money(profit)})",
              "\n\n".join(parts))
    return {"ok": True, "message": f"Emailed your results to {', '.join(to)}."}


def run(kind):
    """Called by the web app. Returns {"ok": ..., "message" or "error": ...}."""
    try:
        if kind == "picks":
            import hitrate
            return send_picks(hitrate.build_board("nfl"))
        bets = []
        if os.path.exists(BETS_FILE):
            with open(BETS_FILE) as f:
                bets = json.load(f)
        return send_results(bets)
    except ValueError as e:
        return {"ok": False, "error": str(e)}
    except Exception as e:
        return {"ok": False, "error": f"Could not send the email: {e}"}