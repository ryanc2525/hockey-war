"""
Accent-blind player search for every page (Autonomous Run 2, step 1).

Streamlit's own selectbox search matches only the exact letters of a label, so typing "Stutzle" can't find
"Tim Stützle". This module matches a typed query against names with the accents removed on BOTH sides:
  fold("Tim Stützle") == fold("tim STUTZLE") == "tim stutzle"
fold = Unicode NFKD (split "ü" into "u" + a combining mark), drop the combining marks, then casefold (a stronger
lowercase). A few letters that NFKD can't split ("ø", "ł", "æ", ...) use public_names.FOLD_EXTRA first, so
"Nygard" finds "Nygård" and "Hoglander"-style plain spellings work too.

Names are only folded for matching: the page always shows the real spelling.

Safe for the live site: standard library + streamlit only (streamlit is imported inside player_search, so the
matching functions also work in plain Python and in tests).
"""

import unicodedata

import public_names as PN


def fold(text):
    """Lowercase, accents removed: 'STÜTZLE' -> 'stutzle', 'Lafrenière' -> 'lafreniere'."""
    text = "".join(PN.FOLD_EXTRA.get(c, c) for c in str(text))
    plain = "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))
    return plain.casefold()


def matches(query, text):
    """True if every word of the query appears in the text, ignoring accents and case.
    'stu' -> 'Tim Stützle' yes; 'tim stu' yes; 'stutzle tim' yes; '' -> yes (an empty query matches everything)."""
    words = fold(query).split()
    hay = fold(text)
    return all(w in hay for w in words)


def filter_options(query, options, text_of):
    """The options whose text (text_of(option)) matches the query, in their original order."""
    if not str(query or "").strip():
        return list(options)
    return [o for o in options if matches(query, text_of(o))]


def player_search(label, options, format_func, key, placeholder="Type part of a name", text_of=None,
                  pick_label="Pick from the matches", pick_placeholder="Pick a player", on_change=None, args=None,
                  container=None):
    """
    A search box that filters a list of players, then a list to pick from. Returns the picked option, or None.

    - label: the search box's label ("Player"); placeholder: its grey hint.
    - options: the choices (usually playerIds) in the page's order (best first, say).
    - format_func: how a choice is shown (its real spelling, plus team and position).
    - text_of: the text a query is matched against (default: format_func).
    - key: the pick list's widget key; the search box uses key + "_q".
    - container: where to draw (default: the page); a pair (search box's place, list's place) puts them side by side.
    States: empty search = the whole list (Streamlit's own type-to-search still works in it); no match = a short
    note and no list; exactly one match = picked for you.
    """
    import streamlit as st
    where, pick_where = (container if isinstance(container, tuple) else (container or st, container or st))
    text_of = text_of or format_func
    query = where.text_input(label, key=f"{key}_q", placeholder=placeholder)
    found = filter_options(query, options, text_of)
    if not found:
        where.caption(f"No player matches “{query.strip()}”. Try part of the last name, e.g. “stu” "
                      "for Stützle (accents and capitals don't matter).")
        return None
    if len(found) == 1 and on_change is None and st.session_state.get(f"{key}_auto") != query:
        st.session_state[key] = found[0]              # a single match is picked for you, once per query
        st.session_state[f"{key}_auto"] = query      # (so clearing the pick sticks until the query changes)
    elif st.session_state.get(key) is not None and st.session_state.get(key) not in found:
        st.session_state[key] = None                  # the old pick is no longer in the list
    kwargs = {}
    if on_change is not None:
        kwargs = {"on_change": on_change, "args": args or ()}
    if str(query).strip():
        pick_placeholder = f"{len(found):,} match" + ("" if len(found) == 1 else "es") + ": pick one"
    # the label stays the same while the list changes, so Streamlit keeps it as the same widget
    return pick_where.selectbox(pick_label, found, format_func=format_func, index=None, key=key,
                           placeholder=pick_placeholder, **kwargs)
