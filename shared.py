"""Shared bits for every Streamlit page: brand colours and the cached data loader.

    from shared import colours, get_events
    C = colours()          # light or dark set, matching the current theme
    df = get_events()      # live events joined with venues

Colour sets were checked with a colour-blindness validator (light on white, dark on black).
"""
import streamlit as st

from get_data import load_events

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
    "heat": ["#B4A0EC", "#9273DF", "#7350CF", "#5730B4", "#3B1A80"],  # few -> many events
    "funnel": ["#9DB0E6", "#5C7BD0", "#2F55B5", "#1A3A8F"],       # ordered steps
    "empty": "#ECECF1",                                           # days with no events
}

DARK = {
    "surface": "#0E1117",
    "text": "#F4F4F6",
    "muted": "#A3A9BA",
    "bar": "#5E6680",
    "highlight": "#A68BE6",
    "heat": ["#5835B5", "#7553CC", "#9473DC", "#B49CEA", "#D6CAF5"],
    "funnel": ["#2F55B5", "#5C7BD0", "#8EA4E2", "#C3CEF2"],
    "empty": "#1C2030",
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


@st.cache_data
def get_events(live_only=True):
    """Events joined with venues, loaded once and cached. live_only=False includes non-events."""
    return load_events(live_only=live_only)
