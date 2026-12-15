import json
import os
import uuid
from datetime import datetime, timedelta, timezone
from statistics import NormalDist, median

import requests

import config
import props_explore

SPORTS = {"ncaab": "basketball_ncaab", "nba": "basketball_nba", "nfl": "americanfootball_nfl"}
BOOK = "fanduel"
REFERENCE = "pinnacle"

MIN_EDGE = 0.02             # leads checked by Pinnacle need at least +2%
CONSENSUS_ONLY_EDGE = 0.03  # leads with no Pinnacle line need at least +3%
WATCH_EDGE = 0.01           # anything from +1% up is kept as a smaller edge
MAX_EDGE = 0.10             # above +10% is almost always a stale or mismatched price
MIN_CONSENSUS_BOOKS = 5     # other books needed before their median counts
LONGSHOT_MAX = 6.0          # ignore moneyline prices above this (decimal odds)

# Typical spread of results, in points. Used only to price a difference in numbers.
SIGMA = {
    "spreads": {"ncaab": 10.5, "nba": 12.0, "nfl": 13.5},
    "totals": {"ncaab": 14.0, "nba": 18.0, "nfl": 10.0},
}
MAX_GAP = {"spreads": 1.0, "totals": 1.5}   # bigger differences are skipped
EXACT_ONLY = {("nfl", "spreads")}           # key numbers (3, 7) break the model
WAIT_HOURS = {"ncaab": 2.5, "nba": 3.5, "nfl": 3.5}

BETS_FILE = "my_bets.json"
ND = NormalDist()


def clamp(p):
    return min(max(p, 0.001), 0.999)


def parse_time(s):
    return datetime.fromisoformat(str(s).replace("Z", "+00:00"))


def regions():
    return getattr(config, "LINES_REGIONS", "us,eu")


def estimated_cost():
    """Credits per refresh: 3 markets for each region."""
    return len([r for r in regions().split(",") if r.strip()]) * 3


# ---------- the math ----------

def fair_two_way(p1, p2):
    """Take the fee out of two implied probabilities with the power method.
    It puts relatively more of the fee on longshots than an even split does."""
    total = p1 + p2
    if total <= 1.0:
        return p1 / total, p2 / total
    lo, hi = 1.0, 6.0
    for _ in range(60):
        mid = (lo + hi) / 2
        if p1 ** mid + p2 ** mid > 1:
            lo = mid
        else:
            hi = mid
    k = (lo + hi) / 2
    return p1 ** k, p2 ** k


def market_of(book, key):
    for m in book.get("markets", []):
        if m["key"] == key:
            return m["outcomes"]
    return None


def book_fair(outcomes):
    """One book's fair chance for each side: {name: (chance, its line, its price)}, or None."""
    if not outcomes or len(outcomes) != 2:
        return None
    raw = [1 / o["price"] for o in outcomes]
    if not 1.0 <= sum(raw) <= 1.12:
        return None
    p1, p2 = fair_two_way(raw[0], raw[1])
    return {
        outcomes[0]["name"]: (p1, outcomes[0].get("point"), outcomes[0]["price"]),
        outcomes[1]["name"]: (p2, outcomes[1].get("point"), outcomes[1]["price"]),
    }




def shift(p, gap, mkey, name, league):
    if gap == 0:
        return p
    sigma = SIGMA[mkey][league]
    z = ND.inv_cdf(clamp(p))
    if mkey == "spreads":
        z += gap / sigma                                  # more points is better for that team
    else:
        z += (-gap if name == "Over" else gap) / sigma    # a lower total helps the Over
    return ND.cdf(z)


def pick_label(mkey, name, point):
    if mkey == "h2h":
        return f"{name} moneyline"
    if mkey == "spreads":
        return f"{name} {point:+g}"
    return f"{name} {point:g}"


def analyze_game(game, league):
    """Returns (rows, compared): flagged FanDuel prices, and how many prices had a usable reference."""
    rows = []
    compared = 0
    matchup = f"{game['away_team']} @ {game['home_team']}"
    kinds = {"h2h": "moneyline", "spreads": "spread", "totals": "total"}
    books = game.get("bookmakers", [])
    fd_book = next((b for b in books if b["key"] == BOOK), None)
    if not fd_book:
        return rows, compared

    for mkey in ("h2h", "spreads", "totals"):
        fd = market_of(fd_book, mkey)
        if not fd or len(fd) != 2:
            continue
        refs = []
        for b in books:
            if b["key"] == BOOK:
                continue
            fair = book_fair(market_of(b, mkey))
            if fair:
                refs.append((b["key"], fair))
        if not refs:
            continue

        market_rows = []
        for o in fd:
            name, price, point = o["name"], o["price"], o.get("point")
            if mkey == "h2h":
                if price > LONGSHOT_MAX or price < 1.05:
                    continue
            elif point is None:
                continue

            pin = pin_line = pin_price = None
            others = []
            n_shift = 0
            for key, fair in refs:
                if name not in fair:
                    continue
                p, q, their_price = fair[name]
                gap = 0.0
                if mkey != "h2h":
                    if q is None:
                        continue
                    gap = point - q
                    if gap != 0:
                        if (league, mkey) in EXACT_ONLY or abs(gap) > MAX_GAP[mkey]:
                            continue
                        p = shift(p, gap, mkey, name, league)
                        n_shift += 1
                if key == REFERENCE:
                    pin, pin_line, pin_price = p, q, their_price
                else:
                    others.append(p)

            cons = median(others) if len(others) >= MIN_CONSENSUS_BOOKS else None
            if pin is None and cons is None:
                continue
            compared += 1

            ev_pin = pin * price - 1 if pin is not None else None
            ev_cons = cons * price - 1 if cons is not None else None
            if pin is not None and cons is not None:
                fair_p, source, need = min(pin, cons), "both", MIN_EDGE
            elif pin is not None:
                fair_p, source, need = pin, "pinnacle", MIN_EDGE
            else:
                fair_p, source, need = cons, "consensus", CONSENSUS_ONLY_EDGE
            ev = fair_p * price - 1
            if ev < WATCH_EDGE or ev > MAX_EDGE:
                continue

            market_rows.append({
                "league": league,
                "game": matchup,
                "event_id": game["id"],
                "commence": game["commence_time"],
                "market": kinds[mkey],
                "selection": name,
                "line": point,
                "pick": pick_label(mkey, name, point),
                "odds": price,
                "pin_price": pin_price,
                "pin_line": pin_line,
                "fair_prob": fair_p,
                "fair_odds": 1 / fair_p,
                "ev": ev,
                "ev_pin": ev_pin,
                "ev_cons": ev_cons,
                "n_cons": len(others),
                "n_shift": n_shift,
                "source": source,
                "watch": ev < need,
            })
        if len(market_rows) > 1:
            continue    # both sides look good: the books disagree too much to trust
        rows.extend(market_rows)
    return rows, compared


def analyze(games, league):
    rows = []
    compared = 0
    for g in games:
        r, c = analyze_game(g, league)
        rows.extend(r)
        compared += c
    rows.sort(key=lambda x: x["ev"], reverse=True)
    return rows, compared


# ---------- pulling lines ----------

def fetch(league):
    r = requests.get(
        f"{props_explore.BASE_URL}/sports/{SPORTS[league]}/odds",
        params={
            "apiKey": props_explore.API_KEY,
            "regions": regions(),
            "markets": "h2h,spreads,totals",
            "oddsFormat": "decimal",
        },
        timeout=60,
    )
    r.raise_for_status()
    props_explore.record_credits(r)
    return r.json(), r.headers.get("x-requests-last")


def refresh(league):
    if league not in SPORTS:
        return {"error": "Unknown sport."}
    try:
        games, cost = fetch(league)
    except requests.HTTPError as e:
        code = e.response.status_code if e.response is not None else "?"
        if code == 401:
            return {"error": "The odds service rejected the key (401). Check the key in your .env file."}
        return {"error": f"The odds service returned an error ({code})."}
    except Exception as e:
        return {"error": f"Could not reach the odds service: {e}"}

    now = datetime.now(timezone.utc)
    upcoming = [g for g in games if parse_time(g["commence_time"]) > now]
    rows, compared = analyze(upcoming, league)
    titles = sorted({b["title"] for g in upcoming for b in g.get("bookmakers", [])})
    saved = {
        "league": league,
        "updated": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "games": len(upcoming),
        "compared": compared,
        "cost": cost,
        "regions": regions(),
        "books": titles,
        "rows": rows,
    }
    with open(f"lines_{league}.json", "w") as f:
        json.dump(saved, f)
    return saved


def load_saved(league):
    path = f"lines_{league}.json"
    if league in SPORTS and os.path.exists(path):
        with open(path) as f:
            return json.load(f)
    return {"error": "No saved lines yet. Click Refresh lines."}


def read_page():
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "lines.html")
    try:
        with open(path, encoding="utf-8") as f:
            return f.read().replace("__COST__", str(estimated_cost()))
    except OSError:
        return "lines.html was not found next to gamelines.py"


# ---------- logging a bet ----------

def load_bets():
    if os.path.exists(BETS_FILE):
        try:
            with open(BETS_FILE) as f:
                return json.load(f)
        except (OSError, ValueError):
            return []
    return []


def log_bet(data):
    try:
        stake = float(data["stake"])
        odds = float(data["odds"])
        fair_prob = float(data["fair_prob"])
        ev = float(data["ev"])
    except (KeyError, TypeError, ValueError):
        return {"ok": False, "error": "Missing or invalid number in the bet."}
    if stake <= 0 or odds <= 1 or not 0 < fair_prob < 1:
        return {"ok": False, "error": "Stake, odds, or chance isn't valid."}
    league, mkt = data.get("league"), data.get("market")
    if league not in SPORTS or mkt not in ("moneyline", "spread", "total"):
        return {"ok": False, "error": "Unknown sport or bet type."}
    for k in ("event_id", "commence", "game", "pick", "selection"):
        if not str(data.get(k) or "").strip():
            return {"ok": False, "error": f"Missing {k}."}
    try:
        parse_time(data["commence"])
    except ValueError:
        return {"ok": False, "error": "The game time isn't valid."}

    gl = {"market": mkt, "selection": data["selection"], "line": data.get("line")}
    bets = load_bets()
    for b in bets:
        if b.get("type") == "game" and b.get("event_id") == data["event_id"] and b.get("gl") == gl:
            return {"ok": False, "error": "You already logged this exact bet."}

    bets.append({
        "id": uuid.uuid4().hex[:8],
        "type": "game",
        "logged_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "paper": bool(data.get("paper", True)),
        "manual": False,
        "league": league,
        "game": data["game"],
        "event_id": data["event_id"],
        "commence": data["commence"],
        "player": data["pick"],      # shows as the bet's name in My bets
        "market": "",
        "side": "",
        "line": "",
        "book": "FanDuel",
        "stake": stake,
        "odds": odds,
        "fair_odds": 1 / fair_prob,
        "ev": ev,
        "actual": None,
        "status": "pending",
        "rating": None,
        "score": None,
        "gl": gl,
    })
    with open(BETS_FILE, "w") as f:
        json.dump(bets, f, indent=1)
    return {"ok": True}


# ---------- grading ----------

def fetch_scores(league):
    r = requests.get(
        f"{props_explore.BASE_URL}/sports/{SPORTS[league]}/scores",
        params={"apiKey": props_explore.API_KEY, "daysFrom": 3},
        timeout=30,
    )
    r.raise_for_status()
    props_explore.record_credits(r)
    return {e["id"]: e for e in r.json()}


def settle_game_bet(b, now, scores):
    gl = b.get("gl") or {}
    label = f"{b['player']} ({b['league'].upper()})"
    try:
        start = parse_time(b["commence"])
    except Exception:
        return None, None, f"{label}: no game time saved, so mark it by hand."
    if now < start + timedelta(hours=WAIT_HOURS.get(b["league"], 3.5)):
        return None, None, f"{label}: the game hasn't finished yet."
    if now - start > timedelta(hours=72):
        return None, None, (f"{label}: too old for the automatic score lookup, which covers "
                            "about 3 days. Mark it by hand.")

    league = b["league"]
    if league not in scores:
        try:
            scores[league] = fetch_scores(league)
        except Exception as e:
            scores[league] = str(e)
    data = scores[league]
    if isinstance(data, str):
        return None, None, f"{label}: could not get scores ({data})."
    ev = data.get(b["event_id"])
    if ev is None:
        return None, None, f"{label}: that game isn't in the score feed yet. Try again later."
    if not ev.get("completed"):
        return None, None, f"{label}: the game isn't marked final yet."
    try:
        by_name = {s["name"]: float(s["score"]) for s in ev["scores"]}
        home, away = ev["home_team"], ev["away_team"]
        h, a = by_name[home], by_name[away]
    except (KeyError, TypeError, ValueError):
        return None, None, f"{label}: the final score isn't complete yet."

    mkt, sel, line = gl.get("market"), gl.get("selection"), gl.get("line")
    if mkt == "total":
        total = h + a
        if total == float(line):
            status = "push"
        elif (total > float(line)) == (sel == "Over"):
            status = "won"
        else:
            status = "lost"
        actual = total
    else:
        margin = (h - a) if sel == home else (a - h)
        adj = margin if mkt == "moneyline" else margin + float(line)
        status = "won" if adj > 0 else ("push" if adj == 0 else "lost")
        actual = margin
    return status, actual, f"{label}: final {away} {a:g}, {home} {h:g}, so {status.upper()}."


def settle_all(bets):
    """Grades props and parlays (settle.py) and game bets (final scores)."""
    import settle
    rest = [b for b in bets if b.get("type") != "game"]
    changed, messages = settle.settle_pending(rest)
    now = datetime.now(timezone.utc)
    scores = {}
    for b in bets:
        if b.get("type") == "game" and b.get("status") == "pending":
            status, actual, msg = settle_game_bet(b, now, scores)
            messages.append(msg)
            if status:
                b["status"] = status
                b["actual"] = actual
                changed += 1
    return changed, messages
    

def read_static(name):
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), name)
    try:
        with open(path, encoding="utf-8") as f:
            return f.read()
    except OSError:
        return f"{name} was not found next to gamelines.py"