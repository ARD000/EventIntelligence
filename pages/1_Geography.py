import os
import sys
import math
from datetime import datetime, timedelta
from pathlib import Path

import folium
import pandas as pd
import plotly.express as px
import streamlit as st
from dotenv import load_dotenv
from streamlit_folium import st_folium

sys.path.append(str(Path(__file__).parent.parent))
from get_data import load_events

load_dotenv()

CACHE_DIR = Path(__file__).parent.parent / "data" / "cache"

GENRE_COLOURS = {
    "Music":           "#FF4B4B",
    "Sports":          "#4BFF91",
    "Arts & Theatre":  "#FFD700",
    "Film":            "#C084FC",
    "Family":          "#FF9F4B",
    "Other":           "#00BFFF",
}

def compute_weekly_density(
    df: pd.DataFrame, start_date, end_date
) -> pd.DataFrame:

    try:
        # Check required columns exist
        required_columns = ["local_date", "city"]

        for col in required_columns:
            if col not in df.columns:
                raise KeyError(f"Missing required column: {col}")

        # Convert date column to datetime if not already
        df = df.copy()
        if not pd.api.types.is_datetime64_any_dtype(df["local_date"]):
            df["local_date"] = pd.to_datetime(df["local_date"])

        # Convert start and end dates to timestamps
        start_date = pd.Timestamp(start_date)
        end_date = pd.Timestamp(end_date)

        # Check date range is valid
        if start_date > end_date:
            raise ValueError(
                "start_date must be before end_date"
            )

        # Filter events within date range
        mask = (
            (df["local_date"] >= start_date)
            & (df["local_date"] <= end_date)
        )

        filtered = df[mask].copy()

        # Calculate start of each week
        filtered["week_start"] = (
            filtered["local_date"].dt.to_period("W").apply(
                lambda p: p.start_time
            )
        )

        # Count events per city per week
        return (
            filtered.groupby(["city", "week_start"])
            .size()
            .reset_index(name="event_count")
        )

    except (KeyError, ValueError, TypeError):
        raise

    except Exception as e:
        raise RuntimeError(
            "Failed to compute weekly event density"
        ) from e


st.set_page_config(page_title="UK Event Geography", layout="wide")
st.title("🗺️ UK Event Geography")

# Load data
all_data = load_events()

# Build cities from the data — take the first non-null lat/lon per city
city_coords = (
    all_data.dropna(subset=["latitude", "longitude"])
    .groupby("city")[["latitude", "longitude"]]
    .first()
)
cities = {city: (row["latitude"], row["longitude"]) for city, row in city_coords.iterrows()}

# --- session state for selected cities ---
if "selected_cities" not in st.session_state:
    st.session_state.selected_cities = [] # initialise cities list 

# --- controls row ---
today = datetime.today().date()
col_segment, col_genre, col_dates = st.columns([1, 1, 2])

# make a select box with all diff genres
with col_segment:
    segments = sorted(all_data["segment"].unique())
    selected_segment = st.selectbox("Segment", ["All"] + segments)

with col_genre:
    if selected_segment == "All":
        genre_options = sorted(all_data["genre"].unique())
    else:
        genre_options = sorted(
            all_data[all_data["segment"] == selected_segment]["genre"].unique()
        )
    selected_genre = st.selectbox("Genre", ["All"] + genre_options)

# Find min and max of time data
min_date = all_data['local_date'].min().date()
max_date = all_data['local_date'].max().date()

default_start = max(min_date, today)
default_end = min(max_date, today + timedelta(weeks=8))

if default_start > default_end:
    default_start, default_end = min_date, max_date

# make a slider for the time frame to choose from 
with col_dates:
    start_date, end_date = st.slider(
        "Date range",
        min_value=min_date, # always starts from today
        max_value=max_date, # maximum a year of data(???)
        value=(default_start, default_end), # user input
        step=timedelta(weeks=1), 
        format="DD MMM YYYY",
    )

# --- compute marker sizes from density ---
date_mask = (
    (all_data["local_date"] >= pd.Timestamp(start_date)) &
    (all_data["local_date"] <= pd.Timestamp(end_date))
) # masking the data already received from cache/api
filtered = all_data[date_mask].copy()

if selected_segment != "All":
    filtered = filtered[filtered["segment"] == selected_segment]
if selected_genre != "All":
    filtered = filtered[filtered["genre"] == selected_genre]

city_counts = filtered.groupby("city").size().reset_index(name="count")
count_map = dict(zip(city_counts["city"], city_counts["count"]))
max_count = max(count_map.values(), default=1)
import math

def marker_radius(city):
    count = count_map.get(city, 0)
    return 1 + (math.sqrt(count) / math.sqrt(max_count)) * 24

marker_colour = GENRE_COLOURS.get(selected_segment, "#00BFFF") if selected_segment != "All" else "#00BFFF"

# --- map ---
m = folium.Map(
    location=[54.5, -3.5],
    zoom_start=6,
    tiles="https://tiles.stadiamaps.com/tiles/stamen_toner_lite/{z}/{x}/{y}.png",
    attr="Stadia Maps / Stamen Design / OpenStreetMap",
)
for city, (lat, lon) in cities.items():
    count = count_map.get(city, 0)
    folium.CircleMarker(
        location=[lat, lon],
        radius=marker_radius(city),
        color=marker_colour,
        fill=True,
        fill_opacity=0.75,
        tooltip=f"{city}: {count} events",
    ).add_to(m)

map_data = st_folium(m, width="100%", height=520)

# --- capture click → add to comparison ---
clicked = (map_data or {}).get("last_object_clicked_tooltip")
if clicked:
    city_name = clicked.split(":")[0].strip()
    if city_name in cities and city_name not in st.session_state.selected_cities:
        st.session_state.selected_cities.append(city_name)
        st.rerun()

# --- selected city tags ---
if st.session_state.selected_cities:
    st.markdown("**Comparing:**")
    cols = st.columns(len(st.session_state.selected_cities) + 1)
    for i, city in enumerate(st.session_state.selected_cities):
        if cols[i].button(f"✕ {city}", key=f"remove_{city}"):
            st.session_state.selected_cities.remove(city)
            st.rerun()
    if cols[-1].button("Clear all"):
        st.session_state.selected_cities = []
        st.rerun()
else:
    st.info("Click a city on the map to add it to the comparison below.")
    st.stop()

# --- comparison charts ---
combined = all_data[all_data["city"].isin(st.session_state.selected_cities)].copy()

if selected_segment != "All":
    combined = combined[combined["segment"] == selected_segment]
if selected_genre != "All":
    combined = combined[combined["genre"] == selected_genre]

density = compute_weekly_density(combined, start_date, end_date)

if density.empty:
    st.warning("No events found for the selected cities, genre, and date range.")
    st.stop()

st.subheader("Events per week")
fig_line = px.line(
    density,
    x="week_start",
    y="event_count",
    color="city",
    markers=True,
    labels={"week_start": "Week", "event_count": "Events", "city": "City"},
)
fig_line.update_layout(hovermode="x unified", xaxis_title=None)
st.plotly_chart(fig_line, width="stretch")

# --- segment breakdown (always shown) ---
st.subheader("Segment breakdown")
date_mask_comp = (
    (combined["local_date"] >= pd.Timestamp(start_date)) &
    (combined["local_date"] <= pd.Timestamp(end_date))
)
segment_df = (
    combined[date_mask_comp]
    .groupby(["city", "segment"])
    .size()
    .reset_index(name="event_count")
)
fig_segment = px.bar(
    segment_df,
    x="segment",
    y="event_count",
    color="city",
    barmode="group",
    labels={"segment": "Segment", "event_count": "Events", "city": "City"},
)
st.plotly_chart(fig_segment, width="stretch")


# --- genre breakdown (only shown when "All" selected) ---
if selected_genre == "All":
    st.subheader("Genre breakdown")
    date_mask_comp = (
        (combined["local_date"] >= pd.Timestamp(start_date)) &
        (combined["local_date"] <= pd.Timestamp(end_date))
    )
    genre_df = (
        combined[date_mask_comp]
        .groupby(["city", "genre"])
        .size()
        .reset_index(name="event_count")
    )

    # top 10 genres, rest bucketed into "Other"
    n_genres = st.slider("Number of genres to show", min_value=3, max_value=20, value=10, step=1)

    top_genres = (
        genre_df.groupby("genre")["event_count"]
        .sum()
        .nlargest(n_genres)
        .index
    )

    genre_df["genre"] = genre_df["genre"].where(
        genre_df["genre"].isin(top_genres), "Other"
    )

    # re-aggregate after bucketing (some rows now share "Other")
    genre_df = (
        genre_df.groupby(["city", "genre"])["event_count"]
        .sum()
        .reset_index()
    )

    fig_bar = px.bar(
        genre_df,
        x="genre",
        y="event_count",
        color="city",
        barmode="group",
        labels={"genre": "Genre", "event_count": "Events", "city": "City"},
        color_discrete_map=GENRE_COLOURS,
    )
    fig_bar.update_layout(xaxis_title=None)
    st.plotly_chart(fig_bar, use_container_width=True)

    for city in st.session_state.selected_cities:
        city_genres = genre_df[genre_df["city"] == city]
        if city_genres.empty:
            continue
        total = city_genres["event_count"].sum()
        top = city_genres.loc[city_genres["event_count"].idxmax()]
        pct = round(top["event_count"] / total * 100)
        st.caption(f"**{city}:** {top['genre']} — {pct}%")
