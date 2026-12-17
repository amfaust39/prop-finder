import alternates

# the shape the odds service returns (made-up players and prices)
payload = {"bookmakers": [
    {"key": "fanduel", "markets": [{"key": "player_pass_yds_alternate", "outcomes": [
        {"name": "Over", "description": "Sam Sample", "point": 249.5, "price": 1.68},
        {"name": "Over", "description": "Sam Sample", "point": 299.5, "price": 3.05},
        {"name": "Over", "description": "Sam Sample", "point": 324.5, "price": 4.5}]}]},
    {"key": "draftkings", "markets": [{"key": "player_pass_yds_alternate", "outcomes": [
        {"name": "Over", "description": "Sam Sample", "point": 249.5, "price": 1.70},
        {"name": "Over", "description": "Sam Sample", "point": 299.5, "price": 3.00},
        {"name": "Over", "description": "Sam Sample", "point": 324.5, "price": 4.2}]}]},
    {"key": "betmgm", "markets": [{"key": "player_pass_yds_alternate", "outcomes": [
        {"name": "Over", "description": "Sam Sample", "point": 249.5, "price": 1.66},
        {"name": "Over", "description": "Sam Sample", "point": 299.5, "price": 3.10},
        {"name": "Over", "description": "Sam Sample", "point": 324.5, "price": 4.3}]}]},
]}
rungs = alternates.parse_event(payload, "nfl")
print(len(rungs), "FanDuel rungs parsed")
alts = {"events": {"e1": {"game": "AAA @ BBB", "commence": "2030-01-01T00:00:00Z", "pulled": "2026-12-17 18:00:00", "rungs": rungs}}}
tail = {str(k): max(0.005, min(0.995, 1.0 - (k - 150) / 300.0)) for k in range(100, 400)}   # a fake smooth tail
data = {"games": [{"game": "AAA @ BBB", "event_id": "e1", "commence": "2030-01-01T00:00:00Z",
                   "absent": {}, "players": [{"name": "Sam Sample", "team": "AAA", "opp": "BBB", "injury": None,
                                              "stats": {"pass_yds": {"mu": 262.0, "avg10": 265.0, "tail": tail}}}]}]}
rows = alternates.rows_from(data, alts, lambda s: s.lower(), "nfl")
for r in sorted(rows, key=lambda r: r["line"]):
    print("%s %5.1f+ @ %.2f | model %2.0f%% | market %s | edge model %+.1f%% blend %+.1f%% | %s" % (
        r["player"], r["k"], r["odds"], 100 * r["model_over"],
        "%2.0f%%" % (100 * r["fair_over"]) if r["fair_over"] else "n/a", 100 * r["edge_model"], 100 * r["edge"], r["label"]))
