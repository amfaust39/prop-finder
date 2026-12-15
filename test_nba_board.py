import hitrate_nba

board = hitrate_nba.build_board()
if board.get("error"):
    print(board["error"])
else:
    rows = board["rows"]
    print("Lines rated:", len(rows), "| injuries from ESPN:", bool(board.get("injury_source")))
    for n in board.get("notes", []):
        print("Note:", n)
    for r in sorted(rows, key=lambda r: r.get("order", 0), reverse=True)[:12]:
        if r.get("side") == "-":
            print("No history:", r["player"], r["market"])
            continue
        print(f"{r['label']:15} {r['player']} {r['side']} {r['line']} {r['market']} | "
              f"L10 {r['l10_hits']}/{r['l10_n']} | avg {r['avg10']} | "
              f"min {r.get('min_l5')}/{r.get('min_season')} | {r.get('rest_text')} | "
              f"def {r.get('def_rank')}/{r.get('def_of')} | inj {r.get('injury')} | "
              f"mates {r.get('teammates')}")