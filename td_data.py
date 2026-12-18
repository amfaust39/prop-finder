"""Loads NFL play-by-play, schedules (with betting lines) and injury reports for the touchdown model.
All free, from the same nflverse data the rest of the tool uses."""
from collections import defaultdict

import nflreadpy
import polars as pl

COLS = ["game_id", "season", "week", "posteam", "defteam", "yardline_100", "play_type", "rusher_player_id",
        "receiver_player_id", "rush_touchdown", "pass_touchdown", "touchdown", "td_player_id", "td_team",
        "play_id", "two_point_attempt", "season_type"]


def load(seasons, with_injuries=True):
    """-> plays (run/pass plays), schedule rows, first touchdown of each game, players out by (season, week, team)."""
    df = nflreadpy.load_pbp(seasons).select(COLS)
    df = df.filter(pl.col("season_type") == "REG")
    allplays = df.filter(pl.col("two_point_attempt") == 0)
    off = allplays.filter(pl.col("play_type").is_in(["run", "pass"]) & pl.col("posteam").is_not_null()
                          & pl.col("yardline_100").is_not_null())
    plays = off.to_dicts()
    tds = (allplays.filter(pl.col("touchdown") == 1).sort(["game_id", "play_id"])
           .group_by("game_id", maintain_order=True).first())
    first = {r["game_id"]: r for r in tds.to_dicts()}
    sched = nflreadpy.load_schedules(seasons).filter(pl.col("game_type") == "REG").to_dicts()
    outs = defaultdict(set)
    if with_injuries:
        try:
            inj = nflreadpy.load_injuries(seasons).filter(pl.col("report_status").is_in(["Out", "Doubtful"])).to_dicts()
            for r in inj:
                outs[(r["season"], r["week"], r["team"])].add(r["gsis_id"])
        except Exception:
            pass
    return plays, sched, first, outs


def player_names():
    """gsis id -> (display name, position)."""
    df = nflreadpy.load_players().select(["gsis_id", "display_name", "position"])
    return {r["gsis_id"]: (r["display_name"], r["position"]) for r in df.to_dicts() if r["gsis_id"]}
