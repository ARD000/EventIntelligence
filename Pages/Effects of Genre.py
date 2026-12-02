import streamlit as st
import sqlite3
from pathlib import Path
import pandas as pd
import streamlit as st

@st.cache_data
def load_events():
    root_dir = Path(__file__).resolve().parent.parent
    db_path = root_dir / "data" / "events.db"
    if not db_path.exists():
        db_path = root_dir / "events.db"

    conn = sqlite3.connect(db_path)
    raw_df = pd.read_sql("SELECT * FROM events;", conn)
    conn.close()

    events_df = raw_df[raw_df["exclude_reason"].isna()].copy()
    events_df[["segment", "genre"]] = events_df[["segment", "genre"]].fillna("Unknown")
    return raw_df, events_df

raw_df, events_df = load_events()

st.title("Segment & Genre Event Activity")

total_events = len(events_df)
excluded_count = raw_df["exclude_reason"].notna().sum() if "raw_df" in locals() else 10286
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

# 2. Render all 4 KPI cards in a single row
col1, col2, col3, col4 = st.columns(4)

with col1:
    st.metric(
        label="Total Clean Live Events",
        value=f"{total_events:,}",
        delta=f"-{excluded_count:,} add-ons/attractions excluded",
        delta_color="off",
    )

with col2:
    st.metric(
        label="#1 Calendar Volume Segment",
        value=top_vol_seg,
        delta=f"{top_vol_pct:.1f}% ({top_vol_count:,} dates)",
        delta_color="off",
    )

with col3:
    st.metric(
        label="#1 Audience Variety Segment",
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
