import pandas as pd
import streamlit as st

from shared import BRAND, get_events, segment_colours   # shared data + colours for every page

st.set_page_config(
    page_title="Effects of Genre & Segment",
    layout="wide",
)

# events_df: live events (same set as every other page: no attraction slots, add-ons or cancelled)
# raw_df:    live events + attraction slots/add-ons, for the "Include Add-Ons / Attractions" toggle
events_df = get_events()
raw_df = get_events(live_only=False)
raw_df = raw_df[raw_df["status"] != "cancelled"]   # cancelled events never count


st.title("Segment & Genre Event Activity")

all_months = sorted(events_df["month"].dropna().unique())
chosen_months = st.multiselect("Filter Months", options=all_months, default=all_months)
if not chosen_months:
    st.warning("Please select at least one month.")
    st.stop()

raw_df = raw_df[raw_df["month"].isin(chosen_months)].copy()
events_df = events_df[events_df["month"].isin(chosen_months)].copy()


total_events = len(events_df)
unique_shows = events_df["name"].nunique()

# #1 Segment by Total Event Dates (Volume)
seg_counts = events_df["segment"].value_counts()
top_vol_seg = seg_counts.index[0]
top_vol_count = seg_counts.iloc[0]
top_vol_pct = top_vol_count / total_events * 100

# #1 Segment by Unique Shows/Artists (Variety)
unique_by_seg = events_df.groupby("segment")["name"].nunique().sort_values(ascending=False)
top_var_seg = unique_by_seg.index[0]
top_var_count = unique_by_seg.iloc[0]
top_var_pct = top_var_count / unique_shows * 100

# #1 Individual Genre
genre_counts = events_df["genre"].value_counts()
top_genre = genre_counts.index[0]
top_genre_count = genre_counts.iloc[0]
top_genre_pct = top_genre_count / total_events * 100

# KPI cards (the total live events count is on the home page)
col2, col3, col4 = st.columns(3)

with col2:
    st.metric(
        label="Most Event Dates",
        value=top_vol_seg,
        delta=f"{top_vol_pct:.1f}% ({top_vol_count:,} dates)",
        delta_color="off",
    )

with col3:
    st.metric(
        label="Most Unique Events",
        value=top_var_seg,
        delta=f"{top_var_pct:.1f}% ({top_var_count:,} unique acts)",
        delta_color="off",
    )

with col4:
    st.metric(
        label="Top Individual Genre",
        value=top_genre,
        delta=f"{top_genre_pct:.1f}% ({top_genre_count:,} dates)",
        delta_color="off",
    )

import plotly.express as px
import plotly.graph_objects as go
from plotly.subplots import make_subplots

# Brand colours + one colour per segment, both from shared.py (same on every page)
PALETTE = {
    "primary": BRAND["navy"],
    "secondary": BRAND["purple"],
    "accent": BRAND["teal"],
    "dark": BRAND["dark"],
    "light": BRAND["lavender"],
    "neutral": BRAND["neutral"],
}
SEGMENT_COLORS = segment_colours()

# Subtle brand styling for KPI cards
st.write(
    f"""
    <style>
    div[data-testid="stMetric"] {{
        background-color: {PALETTE["neutral"]};
        border-left: 5px solid {PALETTE["primary"]};
        padding: 12px 16px;
        border-radius: 8px;
    }}
    div[data-testid="stMetric"] label {{
        color: {PALETTE["dark"]} !important;
        font-weight: 600;
    }}
    </style>
    """,
    unsafe_allow_html=True,
)

st.divider()

# --- INTERACTIVE CONTROLS BAR ---
ctrl1, ctrl2, ctrl3, ctrl4 = st.columns([2, 2, 1.5, 1.5])

with ctrl1:
    valid_segments = [
        s for s in sorted(events_df["segment"].unique())
        if s not in ["Unclassified", "Unknown", "Undefined"]
    ]
    segments = ["All Segments"] + valid_segments
    selected_seg = st.selectbox("Drill Down by Segment", segments)

with ctrl2:
    top_n = st.slider("Number of Top Genres to Show", min_value=5, max_value=25, value=15)

with ctrl3:
    hide_unknown = st.toggle("Hide Undefined / Unknown", value=True)

with ctrl4:
    include_excluded = st.toggle("Include Add-Ons / Attractions", value=False)

# Apply interactive filters in memory
active_df = raw_df.copy() if include_excluded else events_df.copy()
active_df[["segment", "genre"]] = active_df[["segment", "genre"]].fillna("Unknown")

if hide_unknown:
    active_df = active_df[~active_df["genre"].isin(["Undefined", "Unknown", "Unclassified"])]

genre_df = active_df if selected_seg == "All Segments" else active_df[active_df["segment"] == selected_seg]

# --- TABBED INTERACTIVE VISUALS ---
tab1, tab2, tab3 = st.tabs([
    "Top Genres Explorer",
    "Volume vs. Variety",
    "Segment Mix by Month",
])

# TAB 1: Interactive Top Genres Bar Chart
with tab1:
    st.subheader(f"Top {top_n} Genres — {selected_seg}")
    top_genres = (
        genre_df.groupby(["genre", "segment"])
        .size()
        .reset_index(name="event_dates")
        .sort_values("event_dates", ascending=False)
        .head(top_n)
    )
    top_genres["share_pct"] = (top_genres["event_dates"] / len(genre_df) * 100).round(1)

    fig_genre = px.bar(
        top_genres.iloc[::-1],
        x="event_dates",
        y="genre",
        color="segment",
        color_discrete_map=SEGMENT_COLORS,
        orientation="h",
        text="event_dates",
        hover_data={"share_pct": True, "segment": True},
        labels={"event_dates": "Scheduled Event Dates", "genre": "Genre", "share_pct": "Share (%)"},
    )
    fig_genre.update_traces(
        texttemplate="%{x:,}",
        textposition="outside",
        textfont=dict(size=14, color=PALETTE["dark"]),
        cliponaxis=False,
    )
    fig_genre.update_layout(
        height=550,
        plot_bgcolor="rgba(0,0,0,0)",
        paper_bgcolor="rgba(0,0,0,0)",
        font=dict(size=14, color=PALETTE["dark"]),
        # sort bars by size across all segments (biggest at the top), not grouped by segment
        yaxis=dict(automargin=True, tickfont=dict(size=14), categoryorder="total ascending"),
        xaxis=dict(
            range=[0, top_genres["event_dates"].max() * 1.15],
            tickfont=dict(size=13),
        ),
        margin=dict(l=20, r=60, t=20, b=20),
    )

    st.plotly_chart(fig_genre, width="stretch")

# TAB 2: Interactive Volume vs. Variety
with tab2:
    st.subheader("Calendar Volume vs. Audience Variety by Segment")
    st.caption("Compare total scheduled dates (daily repetition) against unique productions/artists (audience variety).")

    vol_var = (
        active_df.groupby("segment")
        .agg(total_dates=("event_id", "count"), unique_shows=("name", "nunique"))
        .sort_values("total_dates", ascending=True)
        .reset_index()
    )
    vol_var["dates_per_show"] = (vol_var["total_dates"] / vol_var["unique_shows"]).round(1)

    fig_vv = make_subplots(
        rows=1, cols=2, shared_yaxes=True,
        subplot_titles=("Total Event Dates (Calendar Volume)", "Unique Shows & Tours (Audience Variety)")
    )
    fig_vv.add_trace(
        go.Bar(
            y=vol_var["segment"], x=vol_var["total_dates"], orientation="h",
            name="Total Dates", marker_color=PALETTE["primary"],
            text=vol_var["total_dates"], textposition="outside"
        ),
        row=1, col=1
    )
    fig_vv.add_trace(
        go.Bar(
            y=vol_var["segment"], x=vol_var["unique_shows"], orientation="h",
            name="Unique Shows", marker_color=PALETTE["secondary"],
            customdata=vol_var["dates_per_show"],
            hovertemplate="%{y}: %{x:,} unique shows (avg %{customdata} dates/show)<extra></extra>",
            text=vol_var["unique_shows"], textposition="outside"
        ),
        row=1, col=2
    )
    fig_vv.update_layout(
        height=420,
        showlegend=False,
        plot_bgcolor="rgba(0,0,0,0)",
        paper_bgcolor="rgba(0,0,0,0)",
        font_color=PALETTE["dark"],
        margin=dict(l=10, r=40, t=40, b=20),
    )
    st.plotly_chart(fig_vv, width="stretch")

# TAB 3: Segment share per month (monthly volume lives on the Time of Year page)
with tab3:
    st.subheader(f"How the Segment Mix Shifts ({chosen_months[0]} to {chosen_months[-1]})")
    st.caption("Each segment's share of that month's events. Shares aren't skewed by later months "
               "having fewer events announced yet. For how busy each month is, see the Time of Year page.")

    trend_df = active_df.copy()
    trend_df["month"] = pd.to_datetime(trend_df["local_date"]).dt.to_period("M").astype(str)
    monthly = trend_df.groupby(["month", "segment"]).size().reset_index(name="count")
    monthly["value"] = (
        monthly["count"] / monthly.groupby("month")["count"].transform("sum") * 100
    ).round(1)
    y_label = "Share of Monthly Events (%)"

    fig_trend = px.line(
        monthly,
        x="month",
        y="value",
        color="segment",
        color_discrete_map=SEGMENT_COLORS,
        markers=True,
        labels={"month": "Month", "value": y_label, "segment": "Segment"},
    )
    fig_trend.update_traces(line=dict(width=3), marker=dict(size=8))
    fig_trend.update_layout(
        height=430,
        plot_bgcolor="rgba(0,0,0,0)",
        paper_bgcolor="rgba(0,0,0,0)",
        font_color=PALETTE["dark"],
        margin=dict(l=10, r=20, t=20, b=20),
    )
    st.plotly_chart(fig_trend, width="stretch")
