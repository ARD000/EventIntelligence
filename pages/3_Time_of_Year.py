"""Page 3 - What times of year are most dense?

Density = live events per day. Weeks and months are shown as a daily average,
so a week or month that's only partly covered still compares fairly.
"""
import altair as alt
import pandas as pd
import streamlit as st

from shared import colours, get_events

st.set_page_config(page_title="Time of year - EventIntelligence", page_icon="📅", layout="wide")
C = colours()
WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
# x-axis label for weekly charts: show the month name on the first week of each month
MONTH_LABEL = "date(datum.value) <= 7 ? timeFormat(datum.value, '%b') : ''"

df = get_events()

st.title("What times of year are most dense?")
st.markdown("**Density = live events per day.** Weeks and months use the average per day, "
            "so partly covered periods still compare fairly.")

if df.empty:
    st.warning("No data yet - fetch some from the home page.")
    st.stop()

# ---------------------------------------------------------------- filters (scope every chart)
segment_counts = df["segment"].value_counts()
segment = st.segmented_control("Segment", ["All"] + list(segment_counts.index), default="All")
segment = segment or "All"                       # clicking the selected option again clears it

pool = df if segment == "All" else df[df["segment"] == segment]
genre_counts = pool["genre"].value_counts()
genre = st.columns([1, 2])[0].selectbox("Genre", ["All genres"] + list(genre_counts.index),
                     format_func=lambda g: g if g == "All genres" else f"{g} ({genre_counts[g]:,})")
data = pool if genre == "All genres" else pool[pool["genre"] == genre]
scope = genre if genre != "All genres" else (segment if segment != "All" else "all live events")

if data.empty:
    st.info("No events for this selection.")
    st.stop()

# ---------------------------------------------------------------- daily counts (empty days = 0)
all_days = pd.date_range(df["local_date"].min(), df["local_date"].max(), freq="D")
daily = (data.groupby("local_date").size()
             .reindex(all_days, fill_value=0)
             .rename_axis("date").reset_index(name="events"))
daily["weekday"] = daily["date"].dt.day_name()
daily["week_start"] = daily["date"] - pd.to_timedelta(daily["date"].dt.day_of_week, unit="D")
daily["month"] = daily["date"].dt.strftime("%Y-%m")

weekly = (daily.groupby("week_start")
               .agg(events=("events", "sum"), days=("date", "size")).reset_index())
weekly["per_day"] = weekly["events"] / weekly["days"]
# a part-week at either end (e.g. Wed-Sun) would be biased by its weekend, so compare full weeks only
if (weekly["days"] == 7).any():
    weekly = weekly[weekly["days"] == 7].reset_index(drop=True)

# ---------------------------------------------------------------- headline numbers
busiest_day = daily.loc[daily["events"].idxmax()]
busiest_week = weekly.loc[weekly["per_day"].idxmax()]
weekend_share = daily.loc[daily["weekday"].isin(["Friday", "Saturday", "Sunday"]), "events"].sum() \
    / daily["events"].sum()

k1, k2, k3, k4 = st.columns(4)
k1.metric("Average per day", f"{daily['events'].mean():,.0f}", border=True,
          help=f"Live events per day, {scope}")
k2.metric("Busiest day", f"{busiest_day['date']:%a %d %b}", border=True,
          delta=f"{busiest_day['events']:,} events", delta_color="off")
k3.metric("Busiest week", f"w/c {busiest_week['week_start']:%d %b}", border=True,
          delta=f"{busiest_week['per_day']:,.0f} per day", delta_color="off")
k4.metric("Fri-Sun share", f"{weekend_share:.0%}", border=True,
          help="Share of events on Fridays, Saturdays and Sundays (3 of 7 days = 43% if spread evenly)")

# ---------------------------------------------------------------- calendar heatmap
st.subheader(f"Calendar: {scope}")
calendar = alt.Chart(daily).mark_rect(cornerRadius=3, stroke=C["surface"], strokeWidth=2).encode(
    x=alt.X("yearmonthdate(week_start):O", title=None,
            axis=alt.Axis(labelExpr=MONTH_LABEL, labelAngle=0, ticks=False, domain=False)),
    y=alt.Y("weekday:O", sort=WEEKDAYS, title=None,
            axis=alt.Axis(labelExpr="slice(datum.value, 0, 3)", ticks=False, domain=False)),
    color=alt.when(alt.datum.events == 0).then(alt.value(C["empty"])).otherwise(
        alt.Color("events:Q", title="Live events per day",
                  scale=alt.Scale(range=C["heat"]),
                  legend=alt.Legend(orient="right", gradientLength=150))),
    tooltip=[alt.Tooltip("date:T", title="Date", format="%a %d %b %Y"),
             alt.Tooltip("events:Q", title="Live events")],
).properties(height=alt.Step(26))                # 26px per weekday row
st.altair_chart(calendar, width="stretch")
st.caption("Each square is a day. Darker = more live events. Grey = no events.")

# ---------------------------------------------------------------- weekly density
st.subheader("Week by week")
peak_weeks = weekly.nlargest(3, "per_day")["week_start"]
weekly["peak"] = weekly["week_start"].isin(peak_weeks)
week_x = alt.X("yearmonthdate(week_start):O", title=None,
               axis=alt.Axis(labelExpr=MONTH_LABEL, labelAngle=0, ticks=False),
               scale=alt.Scale(paddingInner=0.15))
week_bars = alt.Chart(weekly).mark_bar(cornerRadiusTopLeft=4, cornerRadiusTopRight=4).encode(
    x=week_x,
    y=alt.Y("per_day:Q", title="Live events per day"),
    color=alt.when(alt.datum.peak).then(alt.value(C["highlight"])).otherwise(alt.value(C["bar"])),
    tooltip=[alt.Tooltip("week_start:T", title="Week starting", format="%d %b %Y"),
             alt.Tooltip("per_day:Q", title="Events per day", format=",.0f"),
             alt.Tooltip("events:Q", title="Events that week", format=",")],
)
week_labels = alt.Chart(weekly).transform_filter(alt.datum.peak).mark_text(
    dy=-7, fontSize=11, color=C["text"]).encode(
    x=week_x, y="per_day:Q", text=alt.Text("per_day:Q", format=",.0f"))
st.altair_chart((week_bars + week_labels).properties(height=260), width="stretch")
st.caption("Full Monday-Sunday weeks only. The 3 densest weeks are highlighted. Weeks further "
           "ahead look quieter partly because events haven't been announced yet - compare nearby "
           "weeks with each other.")

# ---------------------------------------------------------------- weekday rhythm + months
left, right = st.columns(2)

with left:
    st.subheader("Day of the week")
    by_weekday = daily.groupby("weekday")["events"].mean().reindex(WEEKDAYS).reset_index()
    by_weekday.columns = ["weekday", "per_day"]
    top_day = by_weekday.loc[by_weekday["per_day"].idxmax(), "weekday"]
    by_weekday["peak"] = by_weekday["weekday"] == top_day

    wd_x = alt.X("weekday:O", sort=WEEKDAYS, title=None,
                 axis=alt.Axis(labelExpr="slice(datum.value, 0, 3)", labelAngle=0, ticks=False))
    wd_bars = alt.Chart(by_weekday).mark_bar(cornerRadiusTopLeft=4, cornerRadiusTopRight=4).encode(
        x=wd_x, y=alt.Y("per_day:Q", title="Average live events"),
        color=alt.when(alt.datum.peak).then(alt.value(C["highlight"])).otherwise(alt.value(C["bar"])),
        tooltip=["weekday", alt.Tooltip("per_day:Q", title="Average events", format=",.0f")])
    wd_labels = alt.Chart(by_weekday).transform_filter(alt.datum.peak).mark_text(
        dy=-7, fontSize=11, color=C["text"]).encode(
        x=wd_x, y="per_day:Q", text=alt.Text("per_day:Q", format=",.0f"))
    st.altair_chart((wd_bars + wd_labels).properties(height=240), width="stretch")

    # how predictable: in how many complete weeks was the top day also that week's busiest?
    full = daily.groupby("week_start").filter(lambda w: len(w) == 7 and w["events"].sum() > 0)
    winners = full.loc[full.groupby("week_start")["events"].idxmax(), "weekday"]
    st.markdown(f"**{top_day} was the busiest day in {(winners == top_day).sum()} of "
                f"{len(winners)} full weeks** - the weekly rhythm is "
                f"{'very predictable' if (winners == top_day).mean() >= 0.8 else 'fairly predictable' if (winners == top_day).mean() >= 0.5 else 'not very predictable'}.")

with right:
    st.subheader("Month by month")
    monthly = daily.groupby("month").agg(events=("events", "sum"), days=("date", "size")).reset_index()
    monthly["per_day"] = monthly["events"] / monthly["days"]
    monthly["peak"] = monthly["per_day"] == monthly["per_day"].max()
    monthly["label"] = pd.to_datetime(monthly["month"]).dt.strftime("%b %y")

    m_x = alt.X("label:O", sort=list(monthly["label"]), title=None,
                axis=alt.Axis(labelAngle=0, ticks=False))
    m_bars = alt.Chart(monthly).mark_bar(cornerRadiusTopLeft=4, cornerRadiusTopRight=4).encode(
        x=m_x, y=alt.Y("per_day:Q", title="Live events per day"),
        color=alt.when(alt.datum.peak).then(alt.value(C["highlight"])).otherwise(alt.value(C["bar"])),
        tooltip=[alt.Tooltip("label:N", title="Month"),
                 alt.Tooltip("per_day:Q", title="Events per day", format=",.0f"),
                 alt.Tooltip("events:Q", title="Events", format=","),
                 alt.Tooltip("days:Q", title="Days covered")])
    m_labels = alt.Chart(monthly).transform_filter(alt.datum.peak).mark_text(
        dy=-7, fontSize=11, color=C["text"]).encode(
        x=m_x, y="per_day:Q", text=alt.Text("per_day:Q", format=",.0f"))
    st.altair_chart((m_bars + m_labels).properties(height=240), width="stretch")
    st.caption("Later months are still filling up as events get announced.")

# ---------------------------------------------------------------- densest weeks table
st.subheader("The 10 densest weeks")
data_weeks = data.assign(
    week_start=data["local_date"] - pd.to_timedelta(data["local_date"].dt.day_of_week, unit="D"))
breakdown = "genre" if segment != "All" else "segment"
top_cat = (data_weeks.groupby(["week_start", breakdown]).size().reset_index(name="n")
                     .sort_values("n", ascending=False).drop_duplicates("week_start")
                     .set_index("week_start")[breakdown])
top10 = weekly.nlargest(10, "per_day").copy()
top10[f"Biggest {breakdown}"] = top10["week_start"].map(top_cat)
top10 = top10.rename(columns={"week_start": "Week starting", "events": "Live events",
                              "per_day": "Events per day"})
st.dataframe(
    top10[["Week starting", "Events per day", "Live events", f"Biggest {breakdown}"]],
    hide_index=True, width="stretch",
    column_config={
        "Week starting": st.column_config.DateColumn(format="ddd D MMM YYYY"),
        "Events per day": st.column_config.ProgressColumn(
            format="%.0f", min_value=0, max_value=float(weekly["per_day"].max())),
    })

with st.expander("See the numbers behind the calendar (every day)"):
    st.dataframe(daily[["date", "weekday", "events"]].rename(columns={"events": "live events"}),
                 hide_index=True, width="stretch",
                 column_config={"date": st.column_config.DateColumn(format="ddd D MMM YYYY")})
