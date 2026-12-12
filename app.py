import csv
import json
import os
import uuid
from datetime import datetime
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import urlparse, parse_qs

import props_explore
import props_finder
from config import LEAGUES

PORT = 8000
HERE = os.path.dirname(os.path.abspath(__file__))
PAGE_FILE = os.path.join(HERE, "page.html")

HISTORY_FILE = "history.csv"
HISTORY_FIELDS = [
    "timestamp", "league", "event_id", "commence", "game", "player",
    "market", "market_key", "side", "line", "book", "odds",
    "fair_odds", "books_used", "ev",
]

BETS_FILE = "my_bets.json"
BET_FIELDS = [
    "league", "game", "event_id", "commence", "player", "market",
    "side", "line", "book",
]

# Props the results checker understands, per league
MARKETS_OK = {
    "nba": ["points", "rebounds", "assists"],
    "nfl": ["pass_yds", "rush_yds", "reception_yds", "receptions", "pass_tds"],
}


# ---------- saved leads ----------

def latest_path(league):
    return f"latest_{league}.json"


def load_saved(league):
    path = latest_path(league)
    if os.path.exists(path):
        with open(path) as f:
            return json.load(f)
    return {"league": league, "updated": None, "bets": []}


def prepare_history():
    """If history.csv has the old column layout, set it aside as history_old.csv."""
    if os.path.exists(HISTORY_FILE):
        with open(HISTORY_FILE, newline="") as f:
            header = next(csv.reader(f), [])
        if header != HISTORY_FIELDS:
            os.replace(HISTORY_FILE, "history_old.csv")


def refresh(league):
    """Pull fresh odds (this spends API credits), then save the results."""
    props_finder.SPORT = LEAGUES[league]["sport"]
    props_finder.MARKETS = LEAGUES[league]["markets"]
    bets = props_finder.find_prop_bets()

    stamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    payload = {"league": league, "updated": stamp, "bets": bets}

    with open(latest_path(league), "w") as f:
        json.dump(payload, f)

    prepare_history()
    new_file = not os.path.exists(HISTORY_FILE)
    with open(HISTORY_FILE, "a", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=HISTORY_FIELDS)
        if new_file:
            writer.writeheader()
        for b in bets:
            row = {k: b.get(k) for k in HISTORY_FIELDS}
            row["timestamp"] = stamp
            row["league"] = league
            writer.writerow(row)
    return payload


# ---------- credit meter ----------

def read_credits():
    if os.path.exists(props_explore.CREDITS_FILE):
        try:
            with open(props_explore.CREDITS_FILE) as f:
                return json.load(f)
        except (OSError, ValueError):
            pass
    return None


def credits_info(league):
    data = read_credits()
    if data is None:
        try:
            # a free call (no credits); it also records the balance if the service reports it
            props_explore.get_events(LEAGUES[league]["sport"])
        except Exception:
            pass
        data = read_credits()
    markets = len(LEAGUES[league]["markets"].split(","))
    return {
        "remaining": data["remaining"] if data else None,
        "checked": data["checked"] if data else None,
        "cost": props_finder.MAX_GAMES * markets,
    }


# ---------- player stats and injuries ----------

def get_stats(league, player, market, line, game):
    if league == "nba":
        import stats_nba
        return stats_nba.last_five(player, market, line, game)
    if league == "nfl":
        import stats_nfl
        return stats_nfl.last_five(player, market, line, game)
    return {"error": "No stats for this league."}


def get_injuries(league):
    if league != "nfl":
        return {"players": {}, "note": "Injury reports are only built for NFL."}
    try:
        import stats_nfl
        return stats_nfl.injury_report()
    except Exception as e:
        return {"error": str(e)}


# ---------- my bets log ----------

def load_bets():
    if os.path.exists(BETS_FILE):
        try:
            with open(BETS_FILE) as f:
                return json.load(f)
        except (OSError, ValueError):
            return []
    return []


def save_bets(bets):
    with open(BETS_FILE, "w") as f:
        json.dump(bets, f, indent=1)


def signature(b):
    return "|".join(
        str(b.get(k)) for k in ("event_id", "player", "market", "side", "line", "book")
    )


def add_bet(data):
    manual = bool(data.get("manual"))
    try:
        stake = float(data["stake"])
        odds = float(data["odds"])
        line = float(data["line"])
        fair_odds = None if manual else float(data["fair_odds"])
        ev = None if manual else float(data["ev"])
    except (KeyError, TypeError, ValueError):
        return {"ok": False, "error": "Missing or invalid number in the bet."}
    if stake <= 0 or odds <= 1:
        return {"ok": False, "error": "Stake and odds must be positive."}

    league = data.get("league")
    if league not in LEAGUES:
        return {"ok": False, "error": "Unknown sport."}
    if data.get("side") not in ("Over", "Under"):
        return {"ok": False, "error": "Side must be Over or Under."}
    for k in ("player", "market", "book", "commence"):
        if not str(data.get(k) or "").strip():
            return {"ok": False, "error": f"Missing {k}."}
    try:
        datetime.fromisoformat(str(data["commence"]).replace("Z", "+00:00"))
    except ValueError:
        return {"ok": False, "error": "The game date or time isn't valid."}

    event_id = data.get("event_id")
    if manual:
        if data["market"] not in MARKETS_OK.get(league, []):
            return {"ok": False, "error": "That prop isn't supported for this sport."}
        if league == "nfl" and " @ " not in (data.get("game") or ""):
            return {"ok": False, "error": "For NFL, enter the game as "
                                          "'Away Team @ Home Team' so results can be checked."}
        event_id = "manual-" + str(data["commence"])[:10]

    bets = load_bets()
    candidate = dict(data)
    candidate["event_id"] = event_id
    candidate["line"] = line
    sig = signature(candidate)
    if any(signature(b) == sig for b in bets):
        return {"ok": False, "error": "You already logged this exact bet."}

    bet = {k: data.get(k) for k in BET_FIELDS}
    bet.update(
        {
            "id": uuid.uuid4().hex[:8],
            "event_id": event_id,
            "line": line,
            "logged_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
            "paper": bool(data.get("paper", True)),
            "manual": manual,
            "stake": stake,
            "odds": odds,
            "fair_odds": fair_odds,
            "ev": ev,
            "actual": None,
            "status": "pending",
        }
    )
    bets.append(bet)
    save_bets(bets)
    return {"ok": True}


def settle_bet(data):
    status = data.get("status")
    if status not in ("pending", "won", "lost", "push"):
        return {"ok": False, "error": "Unknown status."}
    bets = load_bets()
    for b in bets:
        if b["id"] == data.get("id"):
            b["status"] = status
            if status == "pending":
                b["actual"] = None
            save_bets(bets)
            return {"ok": True}
    return {"ok": False, "error": "Bet not found."}


def delete_bet(data):
    bets = load_bets()
    kept = [b for b in bets if b["id"] != data.get("id")]
    save_bets(kept)
    return {"ok": len(kept) != len(bets)}


def auto_settle():
    try:
        import settle
        bets = load_bets()
        changed, messages = settle.settle_pending(bets)
        if changed:
            save_bets(bets)
        return {"ok": True, "changed": changed, "messages": messages}
    except Exception as e:
        return {"ok": False, "error": str(e)}


# ---------- demo rows ----------

DEMO_BET = {
    "game": "Indiana Pacers @ Washington Wizards",
    "event_id": "demo",
    "commence": "2030-01-01T00:00:00Z",
    "player": "Anthony Davis",
    "market": "assists",
    "market_key": "player_assists",
    "side": "Over",
    "line": 2.5,
    "book": "Demo Book",
    "odds": 2.34,
    "fair_odds": 2.18,
    "books_used": 5,
    "ev": 0.074,
}

DEMO_NFL = {
    "game": "Kansas City Chiefs @ Cincinnati Bengals",
    "event_id": "demo",
    "commence": "2030-01-01T00:00:00Z",
    "player": "Patrick Mahomes",
    "market": "pass_yds",
    "market_key": "player_pass_yds",
    "side": "Over",
    "line": 250.5,
    "book": "Demo Book",
    "odds": 1.95,
    "fair_odds": 1.85,
    "books_used": 5,
    "ev": 0.054,
}


# ---------- web server ----------

class Handler(BaseHTTPRequestHandler):
    def send(self, code, body, content_type):
        data = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def send_json(self, obj, code=200):
        self.send(code, json.dumps(obj), "application/json")

    def do_GET(self):
        url = urlparse(self.path)
        query = parse_qs(url.query)
        league = query.get("league", ["nba"])[0]
        if league not in LEAGUES:
            league = "nba"

        if url.path == "/":
            try:
                with open(PAGE_FILE, encoding="utf-8") as f:
                    page = f.read()
            except OSError:
                self.send(500, "page.html was not found next to app.py", "text/plain")
                return
            self.send(200, page, "text/html; charset=utf-8")
        elif url.path == "/data":
            self.send_json(load_saved(league))
        elif url.path == "/demo":
            self.send_json(DEMO_NFL if league == "nfl" else DEMO_BET)
        elif url.path == "/credits":
            self.send_json(credits_info(league))
        elif url.path == "/bets":
            self.send_json(load_bets())
        elif url.path == "/injuries":
            self.send_json(get_injuries(league))
        elif url.path == "/stats":
            try:
                player = query.get("player", [""])[0]
                market = query.get("market", [""])[0]
                line = float(query.get("line", ["0"])[0])
                game = query.get("game", [""])[0]
                result = get_stats(league, player, market, line, game)
            except Exception as e:
                result = {"error": str(e)}
            self.send_json(result)
        else:
            self.send(404, "Not found", "text/plain")

    def do_POST(self):
        # Requiring JSON blocks other websites from triggering these actions.
        if "application/json" not in self.headers.get("Content-Type", ""):
            self.send(400, "Expected JSON", "text/plain")
            return
        try:
            length = int(self.headers.get("Content-Length", 0))
            data = json.loads(self.rfile.read(length) or b"{}")
        except (ValueError, TypeError):
            self.send(400, "Bad request", "text/plain")
            return

        path = urlparse(self.path).path
        if path == "/refresh":
            league = data.get("league", "nba")
            if league not in LEAGUES:
                league = "nba"
            try:
                self.send_json(refresh(league))
            except Exception as e:
                self.send(500, str(e), "text/plain")
        elif path == "/bets/add":
            self.send_json(add_bet(data))
        elif path == "/bets/settle":
            self.send_json(settle_bet(data))
        elif path == "/bets/delete":
            self.send_json(delete_bet(data))
        elif path == "/bets/autosettle":
            self.send_json(auto_settle())
        else:
            self.send(404, "Not found", "text/plain")

    def log_message(self, format, *args):
        pass  # keeps the terminal quiet


if __name__ == "__main__":
    server = HTTPServer(("127.0.0.1", PORT), Handler)
    print(f"Open this in your browser: http://localhost:{PORT}")
    print("Press Ctrl+C in this terminal to stop.")
    server.serve_forever()