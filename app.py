"""
Hockey WAR app: three pages.

- Almanac (app_pages/almanac.py): Baseball Savant-style player cards, 2021-22 to 2025-26. The default page,
  served at the site's root URL, so the live site opens on it exactly as before.
- Forecast (app_pages/forecast.py): the Latest forecast (app_data/forecast/), 2026-27 OVR ratings and projections
  (Players and Teams tabs, local only: they need data/forecast_table_2026-27.csv) and the season simulator
  (Simulator tab, app_pages/simulator.py). Locally the Simulator reads the private bundle (data/simulator_2026-27/);
  on the live site (no data/ folder) it reads the public bundle app_data/simulator/ (notebook 29's last cell).
- Franchise (app_pages/franchise.py): a lineup builder, a season with box scores, a calendar and season-end
  rating changes, on top of notebooks 30-32. Same bundle as the Simulator, so it runs on the live site too, except
  the Progression tab (its engine needs private history: "runs locally for now").
- Player photos on every page come from app_data/headshots.csv (NHL URLs, or a built-in silhouette).

    /opt/anaconda3/envs/hockey/bin/python -m streamlit run app.py

This file only sets up the page and the navigation. Streamlit runs it on every click, then runs the page
that's open.
"""

import streamlit as st

# Called once, here, for the whole app (the page files never call it). "centered" is the Almanac's layout.
st.set_page_config(page_title="Hockey WAR", layout="centered")

pages = [
    st.Page("app_pages/almanac.py", title="Almanac", default=True),   # default = shown at the root URL
    st.Page("app_pages/forecast.py", title="Forecast"),
    st.Page("app_pages/franchise.py", title="Franchise"),
]
# Every page: less empty space between the top menu and the page title (Streamlit's default is about 6rem).
st.html("<style>[data-testid='stMainBlockContainer'] {padding-top:3.5rem;}</style>")
st.navigation(pages, position="top").run()     # a menu across the top; runs the page that's open
