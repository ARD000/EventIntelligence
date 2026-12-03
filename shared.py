"""Shared bits for every Streamlit page: brand colours and the cached data loader.

    from shared import colours, get_events
    C = colours()          # light or dark set, matching the current theme
    df = get_events()      # live events joined with venues

Colour sets were checked with a colour-blindness validator (light on white, dark on black).
"""
import streamlit as st

from get_data import DB_PATH, load_events

# EventIntelligence brand
BRAND = {
    "navy": "#1A3A8F",       # primary
    "purple": "#6B35C8",     # secondary
    "teal": "#00B4C8",       # accent (too light for data marks on white - use for small touches)
    "dark": "#0D1F5C",
    "lavender": "#C8B8F0",
    "neutral": "#F4F4F6",
}

LIGHT = {
    "surface": "#FFFFFF",
    "text": "#0D1F5C",
    "muted": "#5B6275",
    "bar": "#1A3A8F",                                             # normal bars
    "highlight": "#6B35C8",                                       # peaks / the bar that matters
    "heat": ["#E4DAFA", "#B39CEC", "#8361D8", "#5530B0", "#26095E"],  # few -> many events (wide range so busy days stand out)
    "funnel": ["#9DB0E6", "#5C7BD0", "#2F55B5", "#1A3A8F"],       # ordered steps
    "empty": "#ECECF1",                                           # days with no events
    # one colour per segment, the same on every page (checked: every pair distinguishable)
    "segments": {
        "Arts & Theatre": "#2F55B5",    # brand blue
        "Music": "#9B7BE6",             # brand purple
        "Sports": "#00A888",            # brand teal
        "Miscellaneous": "#F47230",
        "Film": "#C2185B",
        "Unclassified": "#9AA0A6",      # grey = unknown
    },
}

DARK = {
    "surface": "#0E1117",
    "text": "#F4F4F6",
    "muted": "#A3A9BA",
    "bar": "#5E6680",
    "highlight": "#A68BE6",
    "heat": ["#3A2278", "#5E3DB4", "#8A6ADB", "#BBA5EE", "#F0EAFD"],
    "funnel": ["#2F55B5", "#5C7BD0", "#8EA4E2", "#C3CEF2"],
    "empty": "#1C2030",
    "segments": {
        "Arts & Theatre": "#4466CC",
        "Music": "#A487EC",
        "Sports": "#00A888",
        "Miscellaneous": "#E76624",
        "Film": "#C2185B",
        "Unclassified": "#6B7280",
    },
}


def colours():
    """The light or dark colour set, matching the theme.

    Uses the base set in .streamlit/config.toml; if none is set, follows the viewer's browser.
    """
    base = st.get_option("theme.base")
    if base in ("light", "dark"):
        return DARK if base == "dark" else LIGHT
    try:
        return DARK if st.context.theme.type == "dark" else LIGHT
    except Exception:          # older Streamlit / no browser context (e.g. tests)
        return LIGHT


def segment_colours():
    """{segment: colour} for charts, e.g. px.bar(..., color="segment", color_discrete_map=segment_colours())."""
    seg = dict(colours()["segments"])
    seg["Unknown"] = seg["Unclassified"]
    return seg


def get_events(live_only=True):
    """THE data source for every page: events joined with their venues, as one DataFrame.

    live_only=True  -> live events only (no attraction slots, add-ons or cancelled events)
    live_only=False -> every stored row, with exclude_reason and status to filter on

    Cached, and refreshed automatically whenever data/events.db changes
    (a terminal fetch or the Fetch button), so every page always shows the same data.
    """
    db_version = DB_PATH.stat().st_mtime if DB_PATH.exists() else 0
    return _load_events_cached(live_only, db_version)


@st.cache_data(max_entries=4)
def _load_events_cached(live_only, db_version):
    """Read the database once per version of the file (db_version = last modified time)."""
    return load_events(live_only=live_only)
