import sys
from datetime import datetime, timedelta
from pathlib import Path

import folium
import numpy as np
import pandas as pd
import plotly.express as px
import streamlit as st
from streamlit_folium import st_folium

sys.path.append(str(Path(__file__).parent.parent))
from shared import colours, get_events, segment_colours   # shared data + colours for every page

C = colours()
SEGMENT_COLOURS = segment_colours()        # same colour per segment as every other page
DEFAULT_MARKER_COLOUR = C["bar"]           # brand navy when no segment is picked
BAR_COLOUR = [C["bar"]]                    # single-colour bar charts
# one colour per compared city (brand-based, checked to be distinguishable from each other)
CITY_COLOURS = [c for seg, c in C["segments"].items() if seg != "Unclassified"]
WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
OTHER_BUCKET = "All other genres"  # deliberately different from any real genre name


# ---------------------------------------------------------------------------
# Data helpers
# ---------------------------------------------------------------------------
def apply_filters(df: pd.DataFrame, segment: str, genre: str) -> pd.DataFrame:
    if segment != "All":
        df = df[df["segment"] == segment]
    if genre != "All":
        df = df[df["genre"] == genre]
    return df


def in_date_range(df: pd.DataFrame, start, end) -> pd.DataFrame:
    """Rows from the start date up to and including the whole of the end date."""
    return df[
        (df["local_date"] >= pd.Timestamp(start))
        & (df["local_date"] < pd.Timestamp(end) + pd.Timedelta(days=1))
    ]


def compute_weekly_density(
    df: pd.DataFrame, start_date, end_date, cities, complete_weeks_only: bool = True
) -> pd.DataFrame:
    """Events per city per week (weeks start on Monday), with zero-filled gaps.

    Every selected city gets a row for every week in the range, so the line chart
    shows real dips to zero instead of drawing a line across missing weeks.

    With complete_weeks_only, the range is trimmed to whole Monday-Sunday weeks so the
    first and last points aren't artificially low because they only cover a few days.
    """
    missing = {"local_date", "city"} - set(df.columns)
    if missing:
        raise KeyError(f"Missing required column(s): {sorted(missing)}")

    start, end = pd.Timestamp(start_date), pd.Timestamp(end_date)
    if start > end:
        raise ValueError("start_date must be before end_date")

    if complete_weeks_only:
        first_monday = start + pd.Timedelta(days=(7 - start.weekday()) % 7)
        last_sunday = end - pd.Timedelta(days=(end.weekday() + 1) % 7)
        if last_sunday >= first_monday + pd.Timedelta(days=6):  # at least one full week
            start, end = first_monday, last_sunday

    df = in_date_range(df, start, end).copy()
    df["week_start"] = df["local_date"].dt.to_period("W").dt.start_time

    counts = df.groupby(["city", "week_start"]).size()
    weeks = pd.date_range(start.to_period("W").start_time, end, freq="W-MON")
    full_index = pd.MultiIndex.from_product([list(cities), weeks], names=["city", "week_start"])
    return counts.reindex(full_index, fill_value=0).rename("event_count").reset_index()


def shannon_diversity(counts: pd.Series) -> float:
    """Higher = events spread across more genres more evenly."""
    p = counts / counts.sum()
    return float(-(p * np.log(p)).sum())


# ---------------------------------------------------------------------------
# Page setup + data
# ---------------------------------------------------------------------------
st.set_page_config(page_title="UK Event Geography", layout="wide")
st.title("🗺️ UK Event Geography")

all_data = get_events()   # live events + venue details (local_date is already a date)
if all_data.empty:
    st.error("No event data found.")
    st.stop()
all_data["city"] = all_data["city"].fillna("Unknown")   # a few venues have no city

with st.sidebar:
    st.header("Data options")
    st.caption(f"{len(all_data):,} events loaded")   # already de-duplicated by the pipeline

# City coordinates: median lat/lon of that city's events (more robust than the first row)
city_coords = (
    all_data.dropna(subset=["latitude", "longitude"])
    .groupby("city")[["latitude", "longitude"]]
    .median()
)
cities = {city: (row["latitude"], row["longitude"]) for city, row in city_coords.iterrows()}

# ---------------------------------------------------------------------------
# Session state
# ---------------------------------------------------------------------------
st.session_state.setdefault("selected_cities", [])
st.session_state.setdefault("last_click", None)  # last map click we've already handled
st.session_state.setdefault("map_version", 0)    # bumping this resets the map component


def reset_map_click():
    """Forget the stale click so removed cities aren't re-added by the old map state."""
    st.session_state.last_click = None
    st.session_state.map_version += 1


def remove_city(city: str):
    st.session_state.selected_cities.remove(city)
    reset_map_click()


def clear_cities():
    st.session_state.selected_cities = []
    reset_map_click()


# ---------------------------------------------------------------------------
# Controls
# ---------------------------------------------------------------------------
today = datetime.today().date()
col_segment, col_genre, col_dates = st.columns([1, 1, 2])

with col_segment:
    segments = sorted(all_data["segment"].unique())
    selected_segment = st.selectbox("Segment", ["All"] + segments)

with col_genre:
    segment_scope = apply_filters(all_data, selected_segment, "All")
    genre_options = sorted(segment_scope["genre"].unique())
    selected_genre = st.selectbox("Genre", ["All"] + genre_options)

min_date = all_data["local_date"].min().date()
max_date = all_data["local_date"].max().date()
if min_date >= max_date:
    st.error("The data only covers a single day, so there is no date range to explore.")
    st.stop()

default_start = max(min_date, today)
default_end = min(max_date, today + timedelta(weeks=8))
if default_start > default_end:
    default_start, default_end = min_date, max_date

with col_dates:
    start_date, end_date = st.slider(
        "Date range",
        min_value=min_date,
        max_value=max_date,
        value=(default_start, default_end),
        step=timedelta(weeks=1),
        format="DD MMM YYYY",
    )

# ---------------------------------------------------------------------------
# Filtered data + marker sizes
# ---------------------------------------------------------------------------
in_range = in_date_range(all_data, start_date, end_date)          # date filter only
filtered = apply_filters(in_range, selected_segment, selected_genre)  # + segment/genre

city_counts = filtered.groupby("city").size().reset_index(name="count")
count_map = dict(zip(city_counts["city"], city_counts["count"]))
max_count = max(count_map.values(), default=1) or 1


def marker_radius(city: str) -> float:
    count = count_map.get(city, 0)
    if count == 0:
        return 0
    # sqrt scaling so marker *area* is proportional to event count
    return 0 + 22 * np.sqrt(count / max_count)


marker_colour = SEGMENT_COLOURS.get(selected_segment, DEFAULT_MARKER_COLOUR)

# ---------------------------------------------------------------------------
# Map
# ---------------------------------------------------------------------------
m = folium.Map(
    location=[54.5, -3.5],
    zoom_start=6,
    tiles="https://tiles.stadiamaps.com/tiles/stamen_toner_lite/{z}/{x}/{y}.png",
    attr="Stadia Maps / Stamen Design / OpenStreetMap",
)
for city, (lat, lon) in cities.items():
    r = marker_radius(city)
    if r == 0:
        continue
    folium.CircleMarker(
        location=[lat, lon],
        radius=r,
        color=marker_colour,
        fill=True,
        fill_opacity=0.75,
        tooltip=f"{city}: {count_map.get(city, 0)} events",
    ).add_to(m)

map_data = st_folium(
    m,
    width="100%",
    height=520,
    key=f"map_{st.session_state.map_version}",
    returned_objects=["last_object_clicked_tooltip"],  # don't rerun on every pan/zoom
)

# A click is only acted on if it's different from the last one we handled
clicked = (map_data or {}).get("last_object_clicked_tooltip")
if clicked and clicked != st.session_state.last_click:
    st.session_state.last_click = clicked
    city_name = clicked.split(":")[0].strip()
    if city_name in cities and city_name not in st.session_state.selected_cities:
        st.session_state.selected_cities.append(city_name)
        st.rerun()

# Selected city tags
selected = st.session_state.selected_cities
if selected:
    st.markdown("**Comparing:**")
    tag_cols = st.columns(len(selected) + 1)
    for i, city in enumerate(selected):
        tag_cols[i].button(f"✕ {city}", key=f"remove_{city}", on_click=remove_city, args=(city,))
    tag_cols[-1].button("Clear all", on_click=clear_cities)

# ---------------------------------------------------------------------------
# Tabs
# ---------------------------------------------------------------------------
tab_compare, tab_insights = st.tabs(["Compare cities", "UK-wide insights"])

# ===== Compare cities =====
with tab_compare:
    if not selected:
        st.info("Click a city on the map to add it to the comparison.")
    else:
        combined = in_date_range(
            apply_filters(all_data[all_data["city"].isin(selected)], selected_segment, selected_genre),
            start_date,
            end_date,
        )
        complete_only = st.checkbox(
            "Only show complete weeks",
            value=True,
            help="Drops partial weeks at the start and end of the range, which otherwise look artificially low.",
        )
        density = compute_weekly_density(combined, start_date, end_date, selected, complete_only)

        # Assign a consistent colour to each city across all charts on this page
        city_colour_map = {city: CITY_COLOURS[i % len(CITY_COLOURS)] for i, city in enumerate(selected)}

        if density["event_count"].sum() == 0:
            st.warning("No events found for the selected cities, filters, and date range.")
        else:
            # Summary table
            peak = density.loc[density.groupby("city")["event_count"].idxmax()].set_index("city")
            summary = (
                density.groupby("city")["event_count"]
                .agg(total_events="sum", avg_per_week="mean")
                .round(1)
                .join(peak["week_start"].dt.strftime("%d %b %Y").rename("busiest_week"))
                .join(peak["event_count"].rename("events_that_week"))
                .reset_index()
            )
            st.dataframe(summary, hide_index=True, width="stretch")

            # Weekly trend
            st.subheader("Events per week")
            fig_line = px.line(
                density,
                x="week_start",
                y="event_count",
                color="city",
                markers=True,
                labels={"week_start": "Week starting", "event_count": "Events", "city": "City"},
                color_discrete_map=city_colour_map,
            )
            fig_line.update_layout(hovermode="x unified", xaxis_title=None)
            st.plotly_chart(fig_line, width="stretch", key="compare_weekly")
            st.caption(
                "Weeks run Monday to Sunday. Events far in the future are often not on sale yet, "
                "so counts can tail off towards the end of the dataset even when whole weeks are shown."
            )

            # Segment breakdown (only meaningful when not filtered to one segment)
            if selected_segment == "All":
                st.subheader("Segment breakdown")
                segment_df = combined.groupby(["city", "segment"]).size().reset_index(name="event_count")
                fig_segment = px.bar(
                    segment_df,
                    x="segment",
                    y="event_count",
                    color="city",
                    barmode="group",
                    labels={"segment": "Segment", "event_count": "Events", "city": "City"},
                    color_discrete_map=city_colour_map,
                )
                fig_segment.update_layout(xaxis_title=None)
                st.plotly_chart(fig_segment, width="stretch", key="compare_segment")

            # Genre breakdown (only meaningful when not filtered to one genre)
            if selected_genre == "All":
                st.subheader("Genre breakdown")
                genre_df = combined.groupby(["city", "genre"]).size().reset_index(name="event_count")

                n_genres = st.slider("Number of genres to show", min_value=3, max_value=20, value=10)
                top_genres = genre_df.groupby("genre")["event_count"].sum().nlargest(n_genres).index

                bucketed = genre_df.assign(
                    genre=genre_df["genre"].where(genre_df["genre"].isin(top_genres), OTHER_BUCKET)
                )
                bucketed = bucketed.groupby(["city", "genre"], as_index=False)["event_count"].sum()

                fig_genre = px.bar(
                    bucketed,
                    x="genre",
                    y="event_count",
                    color="city",
                    barmode="group",
                    labels={"genre": "Genre", "event_count": "Events", "city": "City"},
                    color_discrete_map=city_colour_map,
                )
                fig_genre.update_layout(xaxis_title=None)
                st.plotly_chart(fig_genre, width="stretch", key="compare_genre")

                # Dominant genre per city, from the un-bucketed data so "other" can't win
                for city in selected:
                    city_genres = genre_df[genre_df["city"] == city]
                    if city_genres.empty:
                        continue
                    top = city_genres.loc[city_genres["event_count"].idxmax()]
                    pct = round(top["event_count"] / city_genres["event_count"].sum() * 100)
                    st.caption(f"**{city}:** {top['genre']} — {pct}% of events")


# ===== UK-wide insights =====
with tab_insights:
    st.caption(
        "These use the date range and segment/genre filters above. "
        "Data likely covers ticketed events only, so small venues and free events are under-represented."
    )

    # 1. Busiest cities
    st.subheader("Busiest cities")
    if city_counts.empty:
        st.info("No events match the current filters.")
    else:
        top_cities = city_counts.nlargest(15, "count").sort_values("count")
        fig_top = px.bar(
            top_cities,
            x="count",
            y="city",
            orientation="h",
            labels={"count": "Events", "city": ""},
            color_discrete_sequence=BAR_COLOUR,
        )
        st.plotly_chart(fig_top, width="stretch", key="busiest_cities")

    # Genre-level insights compare genres, so ignore the genre filter (segment filter still applies)
    genre_scope = apply_filters(in_range, selected_segment, "All")
    genre_scope = genre_scope[genre_scope["genre"] != "Unclassified"]   # the pipeline's label for no genre

    # 2. Genre diversity
    st.subheader("Genre diversity")
    if selected_genre != "All":
        st.caption(f"Showing all genres in the range (the '{selected_genre}' genre filter is ignored here).")
    min_events = st.number_input("Minimum events per city", min_value=5, max_value=500, value=30, step=5)

    genre_counts = genre_scope.groupby(["city", "genre"]).size()
    if genre_counts.empty:
        st.info("No events match the current segment and date range.")
    else:
        diversity = pd.DataFrame(
            {
                "diversity": genre_counts.groupby(level=0).apply(shannon_diversity),
                "events": genre_counts.groupby(level=0).sum(),
            }
        )
        diversity = diversity[diversity["events"] >= min_events].sort_values("diversity", ascending=False)

        # top and bottom lists must not share cities (with under 20 cities, split them in half)
        n_show = min(10, len(diversity) // 2)
        if n_show == 0:
            st.info("Not enough cities meet the minimum event count to compare (lower it above).")
        else:
            col_hi, col_lo = st.columns(2)
            with col_hi:
                st.markdown("**Most varied scenes**")
                st.plotly_chart(
                    px.bar(
                        diversity.head(n_show).reset_index().sort_values("diversity"),
                        x="diversity", y="city", orientation="h",
                        labels={"diversity": "Diversity (Shannon entropy)", "city": ""},
                        color_discrete_sequence=BAR_COLOUR,
                    ),
                    width="stretch",
                    key="diversity_high",
                )
            with col_lo:
                st.markdown("**Most one-note scenes**")
                st.plotly_chart(
                    px.bar(
                        diversity.tail(n_show).reset_index().sort_values("diversity", ascending=False),
                        x="diversity", y="city", orientation="h",
                        labels={"diversity": "Diversity (Shannon entropy)", "city": ""},
                        color_discrete_sequence=[C["highlight"]],   # purple, to contrast with "most varied"
                    ),
                    width="stretch",
                    key="diversity_low",
                )

    # 3. Specialisation (location quotient)
    st.subheader("What is a city known for?")
    st.caption(
        "Location quotient = a genre's share of the city's events ÷ its share of all UK events. "
        "Above 1 means the city has more of that genre than average."
    )
    if genre_scope.empty:
        st.info("No events match the current segment and date range.")
    else:
        city_choice = st.selectbox("City", sorted(genre_scope["city"].unique()), key="spec_city")
        min_genre_events = st.number_input("Minimum events in genre", min_value=1, max_value=50, value=3)

        city_genre = genre_scope.loc[genre_scope["city"] == city_choice, "genre"].value_counts()
        uk_genre = genre_scope["genre"].value_counts()

        spec = pd.DataFrame({"city_events": city_genre, "uk_events": uk_genre}).dropna()
        spec["location_quotient"] = (spec["city_events"] / city_genre.sum()) / (
            spec["uk_events"] / uk_genre.sum()
        )
        spec = (
            spec[spec["city_events"] >= min_genre_events]
            .sort_values("location_quotient", ascending=False)
            .head(10)
            .rename_axis("genre")
            .reset_index()
        )

        if spec.empty:
            st.info("Not enough events in this city to measure specialisation.")
        else:
            fig_spec = px.bar(
                spec.sort_values("location_quotient"),
                x="location_quotient",
                y="genre",
                orientation="h",
                hover_data=["city_events", "uk_events"],
                labels={"location_quotient": "Location quotient", "genre": ""},
                color_discrete_sequence=BAR_COLOUR,
            )
            fig_spec.add_vline(x=1, line_dash="dash", annotation_text="UK average")
            st.plotly_chart(fig_spec, width="stretch", key="known_for")
