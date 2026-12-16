import json
import os
import uuid
from datetime import datetime, timedelta, timezone
from statistics import mean

LOG_FILE = "predictions.json"
MAX_ENTRIES = 120000
STATS = {"nba": ("points", "rebounds", "assists"), "nfl": ("pass_yds", "rush_yds", "reception_yds")}
BINS = [0.0, 0.05, 0.10, 0.15, 0.20, 0.30, 0.40, 0.50, 0.60, 0.70, 0.80, 0.90, 1.0001]


def parse_time(s):
    return datetime.fromisoformat(str(s).replace("Z", "+00:00"))


def load():
    if os.path.exists(LOG_FILE):
        try:
            with open(LOG_FILE) as f:
                return json.load(f)
        except (OSError, ValueError):
            return []
    return []


def save(entries):
    with open(LOG_FILE, "w") as f:
        json.dump(entries, f)


def data(league="nba"):
    try:
        if league == "nfl":
            import projections_nfl as engine
        else:
            import projections_nba as engine
        return engine.build()
    except Exception as e:
        return {"error": str(e)}


def key_of(e):
    return (e.get("league", "nba"), e["event_id"], e["player"], e["stat"], e["k"])


def track(payload):
    items = payload.get("entries")
    if not isinstance(items, list) or not items:
        return {"ok": False, "error": "Nothing to track."}
    entries = load()
    index = {key_of(e): e for e in entries}
    added = skipped = 0
    stamp = datetime.now().strftime("%Y-%m-%d %H:%M")
    for it in items:
        try:
            league = it.get("league", "nba")
            stat = it["stat"]
            if league not in STATS or stat not in STATS[league]:
                raise ValueError("bad stat")
            k = int(it["k"])
            p = float(it["model_p"])
            if k < 1 or not 0 < p < 1:
                raise ValueError("bad entry")
            parse_time(it["commence"])
            price = it.get("price")
            price = float(price) if price else None
            if price is not None and price <= 1:
                raise ValueError("bad price")
            market = it.get("market_p")
            e = {
                "id": uuid.uuid4().hex[:8],
                "logged_at": stamp,
                "league": league,
                "player": str(it["player"]),
                "stat": stat,
                "k": k,
                "model_p": p,
                "mu": float(it["mu"]),
                "market_p": float(market) if market is not None else None,
                "price": price,
                "game": str(it.get("game", "")),
                "event_id": str(it["event_id"]),
                "commence": str(it["commence"]),
                "status": "pending",
                "actual": None,
            }
        except (KeyError, TypeError, ValueError):
            skipped += 1
            continue
        old = index.get(key_of(e))
        if old:
            if price is not None and old.get("price") is None:
                old["price"] = price
            skipped += 1
            continue
        if len(entries) >= MAX_ENTRIES:
            return {"ok": False, "error": "The prediction log is full."}
        entries.append(e)
        index[key_of(e)] = e
        added += 1
    save(entries)
    return {"ok": True, "added": added, "skipped": skipped}


def grade_all(league=None):
    try:
        import settle
    except Exception as e:
        return {"ok": False, "error": f"Could not load the grader: {e}"}
    entries = load()
    now = datetime.now(timezone.utc)
    caches = {"nba": {}, "nfl": {}}
    graded = void = waiting = problems = 0
    for e in entries:
        if e["status"] != "pending":
            continue
        lg = e.get("league", "nba")
        if league and lg != league:
            continue
        try:
            start = parse_time(e["commence"])
        except ValueError:
            continue
        if now < start + timedelta(hours=3.5):
            waiting += 1
            continue
        leg = {"league": lg, "market": e["stat"], "player": e["player"],
               "commence": e["commence"], "game": e.get("game", "")}
        try:
            if lg == "nfl":
                value = settle.nfl_value(leg, caches["nfl"])
            else:
                value = settle.nba_value(leg, caches["nba"])
        except (settle.DidNotPlay, settle.NoRow):
            e["status"] = "void"      # didn't play, or played without recording this stat
            void += 1
            continue
        except Exception:
            problems += 1
            continue
        if value is None:
            waiting += 1
            continue
        e["actual"] = value
        e["status"] = "hit" if value >= e["k"] else "miss"
        graded += 1
    save(entries)
    return {"ok": True, "graded": graded, "void": void, "waiting": waiting, "problems": problems}


def y(e):
    return 1 if e["status"] == "hit" else 0


def brier_of(es, field):
    return mean((e[field] - y(e)) ** 2 for e in es)


def report(league="nba"):
    entries = [e for e in load() if e.get("league", "nba") == league]
    done = [e for e in entries if e["status"] in ("hit", "miss")]
    out = {
        "total": len(entries),
        "pending": sum(1 for e in entries if e["status"] == "pending"),
        "void": sum(1 for e in entries if e["status"] == "void"),
        "graded": len(done),
    }
    if not done:
        return out
    out["brier"] = brier_of(done, "model_p")
    out["avg_model"] = mean(e["model_p"] for e in done)
    out["hit_rate"] = mean(y(e) for e in done)

    bins = []
    for lo, hi in zip(BINS, BINS[1:]):
        g = [e for e in done if lo <= e["model_p"] < hi]
        if g:
            bins.append({"lo": lo, "hi": min(hi, 1.0), "n": len(g),
                         "model": mean(e["model_p"] for e in g), "actual": mean(y(e) for e in g)})
    out["bins"] = bins

    by = []
    for s in STATS.get(league, ()):
        g = [e for e in done if e["stat"] == s]
        if g:
            by.append({"stat": s, "n": len(g), "model": mean(e["model_p"] for e in g),
                       "actual": mean(y(e) for e in g)})
    out["by_stat"] = by

    both = [e for e in done if e.get("market_p") is not None]
    if len(both) >= 20:
        out["vs_market"] = {
            "n": len(both),
            "model": brier_of(both, "model_p"),
            "market": brier_of(both, "market_p"),
            "blend": mean((((e["model_p"] + e["market_p"]) / 2) - y(e)) ** 2 for e in both),
        }
    priced = [e for e in done if e.get("price")]
    if priced:
        profit = sum((e["price"] - 1) if y(e) else -1.0 for e in priced)
        out["priced"] = {"n": len(priced), "profit": profit, "ret": profit / len(priced)}
    return out