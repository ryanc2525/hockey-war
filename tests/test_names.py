"""
Step 3 of Autonomous Run 1: NHL spellings instead of MoneyPuck's accent-damaged ones ("Tim Sttzle" -> "Tim Stützle").

Checks:
  - app_data/names.csv passes its allowlist, and the allowlist accepts letters from any alphabet;
  - the rule fixes only accent damage (deleted or stripped accented letters), never a real name difference;
  - before/after over every name: every change is an accent fix, and every other name stays exactly the same;
  - export_app_table's default output is byte for byte what it wrote before;
  - every page shows Stützle and Brandsegg-Nygård correctly, and no page shows a broken spelling.
"""
import io
import re

import pandas as pd
import pytest

from conftest import APP_DATA, DATA, ROOT, need

import public_headshots as PH
import public_names as PN

NAMES = APP_DATA / "names.csv"
STUTZLE, NYGARD = 8482116, 8484794


@pytest.fixture(scope="module")
def names():
    return PN.load_names(NAMES)


def test_names_file_passes_allowlist():
    assert PN.check_public_names(NAMES, page_ids=PH.page_players(APP_DATA))


def test_allowlist_accepts_letters_from_any_alphabet():
    t = pd.read_csv(NAMES, keep_default_na=False)
    scandinavian = t[t["name"].str.contains("[åöÖÅøØä]", regex=True)]["name"]
    assert len(scandinavian), "expected at least one Scandinavian name with å, ö or ä"
    ok = pd.DataFrame({"playerId": [1, 2, 3], "name": ["Tim Stützle", "Michael Brandsegg-Nygård", scandinavian.iloc[0]],
                       "variants": ["", "", ""]})
    assert PN.check_public_names(ok)
    for bad in ["Tim St1tzle", "Tim <b>Stützle</b>", "x@y.com"]:
        with pytest.raises(ValueError, match="aren't letters"):
            PN.check_public_names(ok.assign(name=[bad, "a", "b"]))
    with pytest.raises(ValueError, match="columns"):
        PN.check_public_names(ok.assign(team="OTT"))
    with pytest.raises(ValueError, match="no page lists"):
        PN.check_public_names(ok, page_ids=[1, 2])


def test_names_file_has_the_nhl_spellings(names):
    assert names[STUTZLE][0] == "Tim Stützle"
    assert names[NYGARD][0] == "Michael Brandsegg-Nygård"


@pytest.mark.parametrize("mp, nhl, variants, expected", [
    ("Tim Sttzle", "Tim Stützle", [], True),                      # accented letter deleted
    ("Tim Stutzle", "Tim Stützle", [], True),                     # accent removed (older seasons)
    ("Michael Brandsegg-Nygrd", "Michael Brandsegg-Nygård", [], True),
    ("Matj  Blmel", "Matěj Blümel", [], True),                     # double space too
    ("Olli Mtt", "Olli Maatta", ["Olli Määttä"], True),           # the accented spelling is a variant
    ("Olli Maatta", "Olli Maatta", ["Olli Määttä"], False),       # already the NHL name
    ("Mitchell Marner", "Mitch Marner", [], False),               # a real difference: left alone
    ("Max Comtois", "Maxime Comtois", [], False),
    ("Cameron Hillis", "Cam Hillis", ["Cameron Hillis"], False),  # a plain (unaccented) variant doesn't count
])
def test_rule_fixes_only_accent_damage(mp, nhl, variants, expected):
    assert PN.is_accent_damage(mp, nhl, variants) is expected


def _check_before_after(df, names):
    fixed = PN.fix_names(df, names)
    changed = fixed["name"] != df["name"]
    for pid, old, new in zip(df.loc[changed, "playerId"], df.loc[changed, "name"], fixed.loc[changed, "name"]):
        nhl, variants = names[int(pid)]
        assert new == nhl
        assert PN.is_accent_damage(old, nhl, variants), (old, new)
        assert any(" ".join(old.split()) in (" ".join(PN.strip_accented(v).split()), " ".join(PN.fold(v).split()))
                   for v in [nhl, *variants] if PN.fold(v) != v)
    assert (fixed.loc[~changed, "name"] == df.loc[~changed, "name"]).all()
    assert (fixed.drop(columns="name").equals(df.drop(columns="name")))
    return set(df.loc[changed, "playerId"])


def test_before_after_on_the_public_cards(names):
    cards = pd.read_csv(APP_DATA / "cards.csv")
    ids = _check_before_after(cards, names)
    assert {STUTZLE, NYGARD} <= ids
    assert len(ids) <= 40          # about 20 accent-damaged players today; a jump would mean the rule is too loose


@pytest.mark.private
def test_before_after_on_the_private_tables():
    ft, rt = DATA / "forecast_table_2026-27.csv", DATA / "ratings_2026-27.csv"
    need(ft, rt, *PN.profile_dirs(ROOT))
    for path in [ft, rt]:
        t = pd.read_csv(path)
        names = {**PN.local_names(t["playerId"], PN.profile_dirs(ROOT)), **PN.load_names(NAMES)}
        ids = _check_before_after(t[["playerId", "name"]], names)
        assert STUTZLE in ids or (t.loc[t["playerId"] == STUTZLE, "name"] == "Tim Stützle").all()


def test_export_app_table_default_is_unchanged(tmp_path):
    import player_card as PC
    cards = pd.read_csv(APP_DATA / "cards.csv").head(300)
    before = cards[PC.app_columns(by_season=True)].to_csv(index=False)      # what the old code wrote
    PC.export_app_table(cards, tmp_path / "a.csv", by_season=True)
    PC.export_app_table(cards, tmp_path / "b.csv", by_season=True, names=None)
    assert (tmp_path / "a.csv").read_text() == before == (tmp_path / "b.csv").read_text()
    PC.export_app_table(cards, tmp_path / "c.csv", by_season=True, names=PN.load_names(NAMES))
    c = pd.read_csv(tmp_path / "c.csv")
    a = pd.read_csv(tmp_path / "a.csv")
    assert c.drop(columns="name").equals(a.drop(columns="name"))             # only names can change


# ---------------------------------------------------------------------------
# Every page: the right spellings, and no broken ones
# ---------------------------------------------------------------------------
def _page_text(page):
    from test_app_pages import run_page
    at = run_page(page)
    assert not at.exception
    out = []
    for kind in ["selectbox", "multiselect", "radio"]:
        for w in getattr(at, kind):
            out += [str(o) for o in (w.options or [])]
    out += [m.value for m in at.markdown]
    for d in at.dataframe:
        out.append(d.value.to_csv() if hasattr(d.value, "to_csv") else str(d.value))
    return "\n".join(out)


def _broken_spellings(names):
    """Every accent-damaged spelling the source tables hold (the public cards, plus the private tables if present)."""
    frames = [pd.read_csv(APP_DATA / "cards.csv", usecols=["playerId", "name"])]
    for f in [DATA / "forecast_table_2026-27.csv", DATA / "ratings_2026-27.csv"]:
        if f.exists():
            frames.append(pd.read_csv(f, usecols=["playerId", "name"]))
    t = pd.concat(frames).drop_duplicates()
    return sorted({n for p, n in zip(t["playerId"], t["name"])
                   if int(p) in names and PN.is_accent_damage(n, *names[int(p)])})


@pytest.mark.parametrize("page", ["app_pages/almanac.py", "app_pages/forecast.py", "app_pages/franchise.py"])
def test_pages_show_nhl_spellings(page, names):
    text = _page_text(page)
    # the search list adds the plain-letter spelling after an accented name ("  ·  Tim Stutzle", PN.search_alias) on
    # purpose, so plain-letter search still works; that alias is not a broken name, so it is left out of the scan
    text = re.sub(r"  ·  [^\n]*", "", text)
    assert "Tim Stützle" in text
    assert "Brandsegg-Nygård" in text
    # whole names only: "Jani Hakanp" is a broken spelling, but it is also the start of the right one, "Jani Hakanpää"
    broken = [b for b in _broken_spellings(names) if re.search(r"(?<!\w)" + re.escape(b) + r"(?!\w)", text)]
    assert not broken, f"broken spellings on {page}: {broken}"


class _Stop(Exception):
    pass


@pytest.mark.parametrize("with_file", [True, False])
def test_export_season_passes_names_csv_only_when_it_exists(tmp_path, monkeypatch, with_file):
    """almanac_season.export_season hands app_dir/names.csv to the card exporter; without the file it hands {}, which
    export_app_table treats like names=None (the old output, tested above). The exporter is replaced by a spy that
    stops the export right there, so nothing is written."""
    import shutil
    import almanac_season
    import player_card
    import public_names as PN
    if with_file:
        shutil.copy(APP_DATA / "names.csv", tmp_path / "names.csv")
    seen = {}

    def spy(cards, path, by_season=False, names=None):
        seen["names"] = names
        raise _Stop

    monkeypatch.setattr(player_card, "export_app_table", spy)
    with pytest.raises(_Stop):
        almanac_season.export_season(None, None, None, {"season": 2026}, tmp_path, [], tmp_path / "slim.csv")
    assert seen["names"] == (PN.load_names(APP_DATA / "names.csv") if with_file else {})
    assert sorted(p.name for p in tmp_path.iterdir()) == (["names.csv"] if with_file else [])


def test_search_alias_keeps_plain_letter_search_working():
    assert PN.search_alias("Tim Stützle") == "  ·  Tim Stutzle"
    assert PN.search_alias("Michael Brandsegg-Nygård") == "  ·  Michael Brandsegg-Nygard"
    assert PN.search_alias("Connor McDavid") == ""


def test_almanac_search_finds_stutzle_by_plain_letters():
    """Run 1's check, made stricter in Run 2: the plain-letter alias is gone from the list; typing the plain letters
    into the accent-blind search box finds the accented name (tests/test_search.py covers every page)."""
    from test_app_pages import run_page
    at = run_page("app_pages/almanac.py")
    at.text_input(key="a_player_q").input("Stutzle").run()
    labels = [str(o) for o in at.selectbox(key="a_player").options]
    assert labels and all("Tim Stützle" in l for l in labels)
    assert not any("Tim Stutzle" in l for l in labels)
