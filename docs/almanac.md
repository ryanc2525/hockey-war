# Almanac: WAR model, cards, shot maps

Read before touching war_model, player_card, card_html, shot_map/shot_cells, edge_data or cards.csv. Rules and the short map are in CLAUDE.md.

- src/war_model.py: WAR model
- src/player_card.py: percentiles and draw_card (returns a matplotlib figure)
- src/edge_data.py: NHL EDGE and player profile downloads
- data/cards_<label>.csv: full card table per season (gitignored). data/cards_2025-26.csv is the
  fixed reference for notebook 10's regression check; never overwrite it.
- notebooks/01–10: how it was built, step by step

  - src/card_html.py: the Almanac card in HTML (card_html; colors equal player_card.DIVERGING) and compare_html
    (both players, a small up-triangle + bold on the higher whole-number percentile; none on ties or gray rows).
    draw_card stays (notebooks; tests/test_card_html.py checks the HTML shows the same numbers, 1,052 cards).
  - src/shot_map.py (SVG map, embedded as an img data URI because st.html strips inline SVG) + src/shot_cells.py +
    notebook 38: app_data/shot_cells.csv, goal_cells.csv, shot_cells.json (TRACKED), 3 ft squares for every player-
    season, ONLY from NHL play-by-play in xg.game_shots's orientation (never data/shots_2021-2025.parquet).
    check_shot_cells: exact columns, source "NHL play-by-play", no MoneyPuck words, totals equal the play-by-play
    counts exactly. Fixed color bins for all players (league map: its own bins). almanac_season.export_season(
    shots=...) (add-only) rewrites only the 2026-27 rows; notebook 35 passes shots=shots26.

- app_data/cards.csv: slim public card table (committed), one row per player per season, written
  by notebook 10 via player_card.export_app_table(by_season=True). Only columns the card draws;
  no raw MoneyPuck situation stats. (Notebook 09 wrote the earlier 2025-26-only version.)
- player_card.build_season_cards: full card table for one season (same steps as notebook 08).
- season = start year (MoneyPuck convention): 2025 = 2025-26. Display season_label, never the integer.
- player_card.HIDDEN_ROWS: card rows that are computed but not drawn (currently oz_pct_ev).
