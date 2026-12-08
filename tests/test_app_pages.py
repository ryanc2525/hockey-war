"""
Every page of the app loads without an error, run the way Streamlit runs it (streamlit.testing AppTest).

Through app.py and switch_page, as CLAUDE.md says: testing a page file alone puts app_pages/ on the import path,
and then `import franchise` finds the page instead of src/franchise.py.
Locally this runs with data/ (the full app); on GitHub (and in the no-data copy) it runs without it, like the
live site.
"""
import pytest
from streamlit.testing.v1 import AppTest

from conftest import ROOT

APP = str(ROOT / "app.py")
PAGES = ["app_pages/almanac.py", "app_pages/forecast.py", "app_pages/franchise.py"]


def run_page(page):
    at = AppTest.from_file(APP, default_timeout=180)
    at.run()
    if page != PAGES[0]:
        at.switch_page(page)
        at.run()
    return at


@pytest.mark.parametrize("page", PAGES)
def test_page_loads_without_errors(page):
    at = run_page(page)
    assert not at.exception, [e.value for e in at.exception]
    assert len(at.main.children) > 0


def test_forecast_page_shows_the_latest_forecast():
    at = run_page("app_pages/forecast.py")
    labels = [t.label for t in at.tabs]
    assert "Latest forecast" in labels and "Simulator" in labels
