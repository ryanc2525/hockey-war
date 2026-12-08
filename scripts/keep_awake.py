"""Keep the live Streamlit site awake.

Why this exists
---------------
Streamlit Community Cloud puts a free app to sleep after 12 hours with no
visitors (docs: https://docs.streamlit.io/deploy/streamlit-community-cloud/manage-your-app,
section "App hibernation"). A sleeping app shows a page with a button,
"Yes, get this app back up!", and the next visitor has to click it and wait.

This script plays the part of a visitor:
  1. It opens the site in an invisible ("headless") Chrome browser, using the
     Playwright library.
  2. If the app is already running, it says "awake already" and stops.
  3. If the sleep page is showing, it clicks the wake button, waits for the
     app to finish starting, and says "was asleep, clicked wake, now up".
  4. If something goes wrong (site unreachable, app never loads), it prints
     "failed: ..." and exits with code 1, so a GitHub Actions run shows red.

It only visits the page and, if needed, clicks the wake button. It never types
into or submits anything else.

How to run it
-------------
    python scripts/keep_awake.py                       # the default site
    python scripts/keep_awake.py https://example.streamlit.app/
    KEEP_AWAKE_URL=https://example.streamlit.app/ python scripts/keep_awake.py

Setup (once): pip install playwright, then python -m playwright install chromium.
The GitHub Actions workflow .github/workflows/keep_awake.yml runs this on a schedule.
"""

import os
import re
import sys
import time

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import sync_playwright

# The site to visit. A command-line argument wins, then the KEEP_AWAKE_URL
# environment variable, then this default.
DEFAULT_URL = "https://hockey-almanac.streamlit.app/"

# The wake button's text, matched case-insensitively so a small wording change
# ("Yes, get this app back up!" vs "yes, get this app back up") still works.
WAKE_BUTTON_TEXT = re.compile(r"get this app back up", re.IGNORECASE)

# Every Streamlit app has an element marked data-testid="stApp". On Community
# Cloud the app runs inside an iframe (at <site>/~/+/), so we look in every
# frame of the page, not just the outer one.
APP_SELECTOR = '[data-testid="stApp"]'

# How long to wait (seconds) for the first look: either the app or the sleep page.
FIRST_LOOK_TIMEOUT_S = 90
# How long to wait after clicking wake. Restarting a sleeping app can take a
# minute or two (it reinstalls packages), so this is longer.
WAKE_TIMEOUT_S = 180
# Pause between checks while waiting.
POLL_S = 2


def pick_url():
    """Return the URL to visit: argument, then environment variable, then default."""
    if len(sys.argv) > 1 and sys.argv[1].strip():
        return sys.argv[1].strip()
    return os.environ.get("KEEP_AWAKE_URL", "").strip() or DEFAULT_URL


def app_is_up(page):
    """True if any frame of the page shows the Streamlit app element."""
    for frame in page.frames:
        try:
            if frame.locator(APP_SELECTOR).count() > 0:
                return True
        except PlaywrightError:
            # A frame can disappear while we look at it (the page is still
            # loading). That just means "not yet", so keep going.
            continue
    return False


def find_wake_button(page):
    """Return the wake button if the sleep page is showing, else None."""
    for frame in page.frames:
        try:
            button = frame.get_by_role("button", name=WAKE_BUTTON_TEXT)
            if button.count() > 0:
                return button.first
        except PlaywrightError:
            continue
    return None


def main():
    url = pick_url()
    print(f"Visiting {url}")

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        try:
            page = browser.new_page()
            # Load the page. "domcontentloaded" means the HTML has arrived; the
            # app itself loads after that, so we keep checking below.
            page.goto(url, wait_until="domcontentloaded", timeout=60_000)

            # First look: wait until we see either the running app or the
            # sleep page's button.
            deadline = time.monotonic() + FIRST_LOOK_TIMEOUT_S
            while time.monotonic() < deadline:
                if app_is_up(page):
                    print("awake already")
                    return 0
                button = find_wake_button(page)
                if button is not None:
                    break
                page.wait_for_timeout(POLL_S * 1000)
            else:
                # The loop ran out of time without seeing either one.
                print(f"failed: neither the app nor the wake button appeared within "
                      f"{FIRST_LOOK_TIMEOUT_S} s")
                return 1

            # The app is asleep: click the wake button, then wait for the app.
            print("App is asleep; clicking the wake button")
            button.click()
            deadline = time.monotonic() + WAKE_TIMEOUT_S
            while time.monotonic() < deadline:
                if app_is_up(page):
                    print("was asleep, clicked wake, now up")
                    return 0
                page.wait_for_timeout(POLL_S * 1000)
            print(f"failed: clicked wake, but the app did not load within {WAKE_TIMEOUT_S} s")
            return 1

        except PlaywrightError as err:
            # Network errors, timeouts on page.goto, a browser crash, and so on.
            first_line = str(err).strip().splitlines()[0] if str(err).strip() else repr(err)
            print(f"failed: {first_line}")
            return 1
        finally:
            browser.close()


if __name__ == "__main__":
    sys.exit(main())
