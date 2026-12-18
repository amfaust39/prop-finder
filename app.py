import csv
import json
import os
import sys
import threading
import uuid
import webbrowser
from datetime import datetime
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import urlparse, parse_qs

import config
import emailer
import gamelines
import picks
import daily
import picksmail
import parlay
import alternates
import projlog
import streaks
import projmail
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


def parse_time(s):
    return datetime.fromisoformat(str(s).replace("Z", "+00:00"))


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


def refresh(league, games=None):
    """Pull fresh odds (this spends API credits), then save the results."""
    props_finder.SPORT = LEAGUES[league]["sport"]
    props_finder.MARKETS = LEAGUES[league]["markets"]
    props_finder.MIN_BOOKS = LEAGUES[league].get("min_books", config.MIN_BOOKS)
    props_finder.MAX_GAMES = clamp_games(games)
    bets = props_finder.find_prop_bets()

    stamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    payload = {"league": league, "updated": stamp, "bets": bets}

    with open(latest_path(league), "w") as f:
        json.dump(payload, f)
    with open(f"board_{league}.json", "w") as f:
        json.dump({"updated": stamp, "lines": props_finder.LAST_BOARD}, f)

    prepare_history()
    new_file = not os.path.exists(HISTORY_FILE)
    with open(HISTORY_FILE, "a", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=HISTORY_FIELDS)
        if new_file:
            writer.writeheader()
        for b in bets:
            if b.get("watch"):
                continue   # smaller edges are not logged for the closing-price tracker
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


def clamp_games(value):
    """How many games to search: the number from the page, kept between 1 and 10."""
    try:
        n = int(value)
    except (TypeError, ValueError):
        return props_finder.MAX_GAMES
    return max(1, min(n, 10))


def credits_info(league, games=None):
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
        "cost": (games or props_finder.MAX_GAMES) * markets,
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


def leg_signature(b):
    return "|".join(
        str(b.get(k)) for k in ("event_id", "player", "market", "side", "line", "book")
    )


def signature(b):
    if b.get("type") == "parlay":
        return "PARLAY|" + "|".join(sorted(leg_signature(leg) for leg in b["legs"]))
    return leg_signature(b)


def add_parlay(data):
    legs = data.get("legs")
    if not isinstance(legs, list) or not 2 <= len(legs) <= 8:
        return {"ok": False, "error": "A parlay needs 2 to 8 legs."}
    try:
        stake = float(data["stake"])
    except (KeyError, TypeError, ValueError):
        return {"ok": False, "error": "Missing or invalid stake."}
    if stake <= 0:
        return {"ok": False, "error": "Stake must be above 0."}

    clean = []
    for leg in legs:
        try:
            item = {
                "league": leg["league"],
                "game": leg.get("game") or "",
                "event_id": str(leg["event_id"]),
                "commence": leg["commence"],
                "player": leg["player"],
                "market": leg["market"],
                "side": leg["side"],
                "line": float(leg["line"]),
                "book": leg["book"],
                "odds": float(leg["odds"]),
                "fair_odds": float(leg["fair_odds"]),
                "result": None,
                "actual": None,
            }
            parse_time(item["commence"])
        except (KeyError, TypeError, ValueError):
            return {"ok": False, "error": "One of the legs is missing information."}
        if item["league"] not in LEAGUES or item["side"] not in ("Over", "Under"):
            return {"ok": False, "error": "One of the legs has an invalid sport or side."}
        if item["odds"] <= 1 or item["fair_odds"] <= 1:
            return {"ok": False, "error": "One of the legs has invalid odds."}
        clean.append(item)

    if len({leg["league"] for leg in clean}) > 1:
        return {"ok": False, "error": "All legs must be in the same sport."}
    if len({leg["book"] for leg in clean}) > 1:
        return {"ok": False, "error": "A parlay has to be at one sportsbook."}
    events = [leg["event_id"] for leg in clean]
    if len(set(events)) < len(events):
        return {"ok": False, "error": "Legs from the same game aren't allowed. "
                                      "They move together, so the math would be wrong."}

    odds = 1.0
    p = 1.0
    for leg in clean:
        odds *= leg["odds"]
        p *= 1 / leg["fair_odds"]
    ev = p * odds - 1
    latest = max(clean, key=lambda leg: parse_time(leg["commence"]))["commence"]

    bet = {
        "id": uuid.uuid4().hex[:8],
        "type": "parlay",
        "logged_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "paper": bool(data.get("paper", True)),
        "manual": False,
        "league": clean[0]["league"],
        "game": f"Parlay of {len(clean)} legs",
        "event_id": "parlay-" + uuid.uuid4().hex[:8],
        "commence": latest,
        "player": f"Parlay ({len(clean)} legs)",
        "market": "parlay",
        "side": "-",
        "line": None,
        "book": clean[0]["book"],
        "stake": stake,
        "odds": odds,
        "listed_odds": odds,
        "fair_odds": 1 / p,
        "ev": ev,
            "rating": data.get("rating"),
            "score": data.get("score"),
            "src": data.get("src"),
        "actual": None,
        "status": "pending",
        "legs": clean,
    }

    bets = load_bets()
    sig = signature(bet)
    if any(signature(b) == sig for b in bets):
        return {"ok": False, "error": "You already logged this exact parlay."}
    bets.append(bet)
    save_bets(bets)
    return {"ok": True}


def add_bet(data):
    if data.get("type") == "parlay":
        return add_parlay(data)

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
        parse_time(data["commence"])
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
            "rating": data.get("rating"),
            "score": data.get("score"),
            "src": data.get("src"),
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
                if b.get("type") == "parlay":
                    for leg in b["legs"]:
                        leg["result"] = None
                        leg["actual"] = None
                    if b.get("listed_odds"):
                        b["odds"] = b["listed_odds"]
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
        changed, messages = gamelines.settle_all(bets)
        save_bets(bets)
        return {"ok": True, "changed": changed, "messages": messages}
    except Exception as e:
        return {"ok": False, "error": str(e)}


# ---------- demo rows ----------

def demo_row(game, event_id, player, market, side, line, odds, fair_odds):
    return {
        "game": game,
        "event_id": event_id,
        "commence": "2030-01-01T00:00:00Z",
        "player": player,
        "market": market,
        "market_key": "player_" + market,
        "side": side,
        "line": line,
        "book": "Demo Book",
        "odds": odds,
        "fair_odds": fair_odds,
        "books_used": 5,
        "ev": odds / fair_odds - 1,
        "demo": True,
    }


DEMOS = {
    "nba": [
        demo_row("Indiana Pacers @ Washington Wizards", "demo1",
                 "Anthony Davis", "assists", "Over", 2.5, 2.34, 2.18),
        demo_row("New York Knicks @ Charlotte Hornets", "demo2",
                 "Jalen Brunson", "points", "Over", 27.5, 1.93, 1.85),
        demo_row("New York Knicks @ Charlotte Hornets", "demo2",
                 "Mikal Bridges", "assists", "Under", 2.5, 2.05, 1.96),
        demo_row("Detroit Pistons @ Philadelphia 76ers", "demo3",
                 "VJ Edgecombe", "rebounds", "Under", 5.5, 2.05, 1.96),
    ],
    "nfl": [
        demo_row("Kansas City Chiefs @ Cincinnati Bengals", "demo1",
                 "Patrick Mahomes", "pass_yds", "Over", 250.5, 1.95, 1.85),
        demo_row("Chicago Bears @ Miami Dolphins", "demo2",
                 "Caleb Williams", "pass_yds", "Under", 215.5, 1.95, 1.87),
        demo_row("Denver Broncos @ New York Jets", "demo3",
                 "Bo Nix", "pass_yds", "Over", 225.5, 2.0, 1.9),
    ],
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
        if self.path.split("?")[0] in ("/tds", "/tdsdata", "/tdreport"):  # TD page
                    import tds, urllib.parse
                    _p = self.path.split("?")[0]
                    if _p == "/tds":
                        self.send(200, gamelines.read_static("tds.html"), "text/html; charset=utf-8")
                    elif _p == "/tdsdata":
                        _q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
                        try:
                            self.send_json(tds.build((_q.get("kind") or ["anytime"])[0]))
                        except Exception as _e:
                            self.send_json({"error": "Touchdown page error: " + str(_e), "rows": []})
                    else:
                        self.send_json(tds.report())
                    return
        url = urlparse(self.path)
        query = parse_qs(url.query)
        league = query.get("league", ["nba"])[0]
        if league not in LEAGUES:
            league = "nba"

        if url.path == "/":
            self.send(200, gamelines.read_static("projections.html"), "text/html; charset=utf-8")
        elif url.path == "/pricecheck":
            try:
                with open(PAGE_FILE, encoding="utf-8") as f:
                    page = f.read()
            except OSError:
                self.send(500, "page.html was not found next to app.py", "text/plain")
                return
            self.send(200, page, "text/html; charset=utf-8")
        elif url.path == "/board":
            try:
                with open(os.path.join(HERE, "board.html"), encoding="utf-8") as f:
                    self.send(200, f.read(), "text/html; charset=utf-8")
            except OSError:
                self.send(500, "board.html was not found next to app.py", "text/plain")
        elif url.path == "/boarddata":
            try:
                import hitrate
                self.send_json(hitrate.build_board(league))
            except Exception as e:
                self.send_json({"error": str(e)})
        elif url.path == "/lines":
            self.send(200, gamelines.read_page(), "text/html; charset=utf-8")
        elif url.path == "/linesdata":
            self.send_json(gamelines.load_saved(query.get("league", ["ncaab"])[0]))
        elif url.path == "/app.css":
            self.send(200, gamelines.read_static("app.css"), "text/css; charset=utf-8")
        elif url.path == "/common.js":
            self.send(200, gamelines.read_static("common.js"), "application/javascript; charset=utf-8")
        elif url.path == "/mybets":
            self.send(200, gamelines.read_static("bets.html"), "text/html; charset=utf-8")
        elif url.path == "/parlay":
            self.send(200, gamelines.read_static("parlay.html"), "text/html; charset=utf-8")
        elif url.path == "/streaks":
            self.send(200, gamelines.read_static("streaks.html"), "text/html; charset=utf-8")
        elif url.path == "/alts":
            self.send(200, gamelines.read_static("alts.html"), "text/html; charset=utf-8")
        elif url.path == "/altsdata":
            self.send_json(alternates.build(league))
        elif url.path == "/picks":
            self.send(200, gamelines.read_static("picks.html"), "text/html; charset=utf-8")
        elif url.path == "/picksdata":
            self.send_json(picks.build(league))
        elif url.path == "/today":
            self.send(200, gamelines.read_static("today.html"), "text/html; charset=utf-8")
        elif url.path == "/results":
            self.send(200, gamelines.read_static("results.html"), "text/html; charset=utf-8")
        elif url.path == "/todaydata":
            self.send_json(daily.status())
        elif url.path == "/projections":
            self.send(200, gamelines.read_static("projections.html"), "text/html; charset=utf-8")
        elif url.path == "/projdata":
            self.send_json(projlog.data(league))
        elif url.path == "/projreport":
            self.send_json(projlog.report(league))
        elif url.path == "/settings":
            self.send_json({"my_books": list(getattr(config, "MY_BOOKS", []))})
        elif url.path == "/data":
            self.send_json(load_saved(league))
        elif url.path == "/demo":
            self.send_json({"bets": DEMOS[league]})
        elif url.path == "/credits":
            self.send_json(credits_info(league, clamp_games(query.get("games", [None])[0])))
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
        if self.path.split("?")[0] in ("/tds/pull", "/tds/track", "/tds/grade"):  # TD page
                    import tds, json as _json
                    _n = int(self.headers.get("Content-Length") or 0)
                    _d = _json.loads(self.rfile.read(_n) or b"{}")
                    _p = self.path.split("?")[0]
                    try:
                        if _p == "/tds/pull":
                            self.send_json(tds.pull(_d.get("games", 1)))
                        elif _p == "/tds/track":
                            self.send_json(tds.track(_d.get("entries", [])))
                        else:
                            self.send_json(tds.grade())
                    except Exception as _e:
                        self.send_json({"ok": False, "error": str(_e)})
                    return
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
                self.send_json(refresh(league, data.get("games")))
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
        elif path == "/email/picks":
            self.send_json(picksmail.run(str(data.get("kind", "picks")), str(data.get("league", "nfl"))))
        elif path == "/email/results":
            self.send_json(picksmail.run("results"))
        elif path == "/lines/refresh":
            self.send_json(gamelines.refresh(data.get("league", "ncaab")))
        elif path == "/lines/log":
            self.send_json(gamelines.log_bet(data))
        elif path == "/email/projections":
            self.send_json(projmail.run(str(data.get("league", "nba")), str(data.get("stat", "all")), str(data.get("range", "all")), str(data.get("search", ""))))
        elif path == "/grade/all":
            self.send_json(picksmail.grade(bool(data.get("email"))))
        elif path == "/proj/trackall":
            self.send_json(daily.track_all(data.get("league", "nba")))
        elif path == "/parlay/build":
            self.send_json(parlay.build(data))
        elif path == "/streaks/build":
            self.send_json(streaks.build(data))
        elif path == "/alts/pull":
            self.send_json(alternates.pull(data.get("league", "nba"), data.get("games", 1)))
        elif path == "/picks/pull":
            self.send_json(picks.pull(data.get("league", "nba"), data.get("games", 3)))
        elif path == "/proj/track":
            self.send_json(projlog.track(data))
        elif path == "/proj/grade":
            self.send_json(projlog.grade_all(data.get("league")))
        elif path == "/shutdown":
            self.send_json({"ok": True})
            threading.Thread(target=self.server.shutdown, daemon=True).start()
        else:
            self.send(404, "Not found", "text/plain")

    def log_message(self, format, *args):
        pass  # keeps the terminal quiet


if __name__ == "__main__":
    url = f"http://localhost:{PORT}/today"
    open_browser = "--no-browser" not in sys.argv
    try:
        server = HTTPServer(("127.0.0.1", PORT), Handler)
    except OSError:
        print(f"Port {PORT} is busy. The Prop Finder is probably already running.")
        print(f"Opening {url} ...")
        if open_browser:
            webbrowser.open(url)
        sys.exit(0)

    print(f"Prop Finder is running at {url}")
    print("Use the Stop app button on the page, or close this window, to stop it.")
    if open_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    server.server_close()
    print("Stopped.")