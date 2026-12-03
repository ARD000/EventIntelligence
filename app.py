"""EventIntelligence - home page.

Run from the project folder:   streamlit run app.py
Pages in the pages/ folder (e.g. pages/1_Geography.py) appear in the sidebar automatically.
"""
from datetime import timedelta
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

from get_data import describe_changes, fetch_and_store
from shared import colours, get_events

st.set_page_config(page_title="EventIntelligence", page_icon="📈", layout="wide")
C = colours()


def show_events(events):
    """A small table of events (name, date, status...), or a note if there are none."""
    if events.empty:
        st.write("None.")
    else:
        st.dataframe(events.sort_values("local_date"), hide_index=True, width="stretch",
                     column_config={"name": "Event", "local_date": "Date"})


@st.dialog("Fetch new data from Ticketmaster", width="large")
def fetch_dialog():
    """Pop-up: choose what to fetch, run the pipeline, show its progress live."""
    mode = st.radio("What to fetch", ["A calendar month", "Next N days"], horizontal=True)

    today = pd.Timestamp.now(tz="UTC").normalize()
    if mode == "A calendar month":
        this_month = today.tz_localize(None).to_period("M")
        month = st.selectbox("Month", [this_month + i for i in range(12)],
                             format_func=lambda p: p.strftime("%B %Y"))
        start = month.start_time.tz_localize("UTC").to_pydatetime()
        end = (month + 1).start_time.tz_localize("UTC").to_pydatetime()
        estimate = "about 40-60 API calls"
    else:
        days = st.slider("Days ahead", 1, 60, 14)
        start = today.to_pydatetime()
        end = (today + timedelta(days=days + 1)).to_pydatetime()
        estimate = f"about {days}-{days * 2} API calls"

    city = st.text_input("City (leave blank for all of the UK)", placeholder="e.g. Manchester")
    st.caption(f"Fetching {max(start, today):%d %b %Y} to {end - timedelta(days=1):%d %b %Y}"
               + (f" in {city}" if city else " across the UK") + f" - {estimate}.")

    if not st.button("Start fetch", type="primary"):
        return

    lines = []
    with st.status("Fetching from Ticketmaster...", expanded=True) as status:
        log_box = st.empty()

        def log(line):                       # same lines you'd see in the terminal
            lines.append(line)
            log_box.code("\n".join(lines), language=None)

        try:
            s = fetch_and_store(start, end, city=city.strip() or None, log=log)
        except Exception as err:             # quota used up, past dates, API error...
            status.update(label="Fetch failed", state="error")
            st.error(str(err))
            return

        log("")
        log(f"Raw events: {s['raw_events']} | rejected by validation: {s['rejected']}")
        for step, n in s["steps"].items():
            log(f"  {step:45} {n}")
        log(f"Flagged as not live events: {s['flagged'] or 'none'}")
        log(f"Stored {s['stored']} events in {s['seconds']}s")
        log(describe_changes(s["changes"]))
        status.update(label="Fetch complete", state="complete")

    # what changed compared with what was stored before
    c = s["changes"]
    if c["already_stored"]:
        st.markdown("**Compared with the last time this period was fetched:**")
        m1, m2, m3, m4 = st.columns(4)
        m1.metric("New events", c["new"])
        m2.metric("Removed", c["removed"])
        m3.metric("Changed status", c["status_changed"],
                  help="Only changes to 'cancelled' reduce the live count")
        m4.metric("Live events", f"{c['live_after']:,}", delta=c["live_after"] - c["live_before"])
        if c["status_changes"]:
            st.caption("Status changes: " + ", ".join(
                f"{k.replace('->', '→')} ({v})" for k, v in c["status_changes"].items()))
        if c["new"] or c["removed"] or c["status_changed"]:
            with st.expander("See which events changed"):
                tab_new, tab_removed, tab_status = st.tabs([
                    f"New ({c['new']})", f"Removed ({c['removed']})",
                    f"Status changed ({c['status_changed']})"])
                with tab_new:
                    st.caption("Listed on Ticketmaster since the last fetch of this period.")
                    show_events(c["new_events"])
                with tab_removed:
                    st.caption("No longer listed for these dates - taken off Ticketmaster, "
                               "or moved to a date outside this period.")
                    show_events(c["removed_events"])
                with tab_status:
                    st.caption("Still listed, but the ticket status changed. Only a change to "
                               "'cancelled' removes an event from the live count.")
                    show_events(c["changed_events"])
    else:
        st.markdown(f"**New period:** {c['live_after']:,} live events added.")
    st.success(f"Done. API calls left today: {s['calls_left_today']}")
    st.cache_data.clear()                    # next page load reads the new data
    if st.button("Close and show the new data"):
        st.rerun()


def find_page(*keywords):
    """The page file whose name contains one of the keywords (teammates name their own files)."""
    for f in sorted((Path(__file__).parent / "pages").glob("*.py")):
        if any(k in f.stem.lower() for k in keywords):
            return f"pages/{f.name}"
    return None


df = get_events()

# ---------------------------------------------------------------- header
st.title("EventIntelligence")
st.markdown("#### Where, when and in what categories is the UK live events calendar busiest?")
st.markdown("A data-backed map of the UK live events calendar for **Cipher & Co**'s brand "
            "sponsorship campaign, built on the Ticketmaster Discovery API.")

if df.empty:
    st.warning("No data yet - fetch a month to get started.")
    if st.button("Fetch new data", type="primary"):
        fetch_dialog()
    st.stop()

all_rows = get_events(live_only=False)
first_day, last_day = df["local_date"].min(), df["local_date"].max()
n_days = (last_day - first_day).days + 1
last_pulled = pd.to_datetime(df["pulled_at"]).max()
st.caption(f"Covering **{first_day:%d %b %Y} to {last_day:%d %b %Y}** · "
           f"data last pulled {last_pulled:%d %b %Y, %H:%M} UTC")

# ---------------------------------------------------------------- headline numbers
k = st.columns(5)
k[0].metric("Live events", f"{len(df):,}", border=True)
k[1].metric("Days covered", f"{n_days:,}", border=True)
k[2].metric("Average per day", f"{len(df) / n_days:,.0f}", border=True,
            help="Live events per day across the whole period")
k[3].metric("Venues", f"{df['venue_id'].nunique():,}", border=True)
k[4].metric("Cities and towns", f"{df['city'].nunique():,}", border=True)

# ---------------------------------------------------------------- how the data was built + coverage
left, right = st.columns(2, gap="large")

with left:
    st.subheader("From listings to live events")
    admission = (all_rows["exclude_reason"] == "attraction_admission").sum()
    addons = (all_rows["exclude_reason"] == "ticket_addon").sum()
    cancelled = (all_rows["exclude_reason"].isna() & (all_rows["status"] == "cancelled")).sum()
    total = len(all_rows)
    steps = ["All listings stored", "Minus attraction time slots",
             "Minus ticket add-ons", "Minus cancelled = live events"]
    funnel = pd.DataFrame({"step": steps,
                           "events": [total, total - admission, total - admission - addons,
                                      total - admission - addons - cancelled]})
    funnel["label"] = funnel.apply(lambda r: f"{r['events']:,}  ({r['events'] / total:.0%})", axis=1)

    y = alt.Y("step:N", sort=steps, title=None, axis=alt.Axis(ticks=False, domain=False,
                                                                labelLimit=260))
    bars = alt.Chart(funnel).mark_bar(cornerRadiusEnd=4, height=28).encode(
        x=alt.X("events:Q", title=None, axis=None, scale=alt.Scale(domain=[0, total * 1.22])),
        y=y,
        color=alt.Color("step:N", scale=alt.Scale(domain=steps, range=C["funnel"]), legend=None),
        tooltip=[alt.Tooltip("step:N", title="Step"), alt.Tooltip("events:Q", title="Events", format=",")])
    labels = alt.Chart(funnel).mark_text(align="left", dx=6, fontSize=12, color=C["text"]).encode(
        x="events:Q", y=y, text="label:N")
    st.altair_chart((bars + labels).properties(height=190), width="stretch")
    st.caption(f"{admission + addons:,} listings ({(admission + addons) / total:.0%}) aren't live events "
               "(museum and attraction entry slots, VIP and parking add-ons), so they're kept in the "
               "database but left out of every chart. Cancelled events are left out too.")

with right:
    st.subheader("Data coverage")
    coverage = (df.groupby("month")
                  .agg(events=("event_id", "size"), days=("local_date", "nunique"),
                       pulled=("pulled_at", "max"))
                  .reset_index())
    coverage["month"] = pd.to_datetime(coverage["month"]).dt.strftime("%b %Y")
    coverage["pulled"] = pd.to_datetime(coverage["pulled"]).dt.strftime("%d %b %H:%M")
    st.dataframe(
        coverage, hide_index=True, width="stretch",
        column_config={
            "month": "Month",
            "events": st.column_config.ProgressColumn("Live events", format="%d", min_value=0,
                                                      max_value=int(coverage["events"].max())),
            "days": "Days",
            "pulled": "Last pulled (UTC)",
        })
    st.caption("Months further ahead have fewer events partly because they haven't all been "
               "announced yet.")

# ---------------------------------------------------------------- explore the analysis pages
st.subheader("Explore the analysis")
cards = [   # same order as the sidebar
    ("🗺️", "Geography", "Where are the events? Compare cities on the map.",
     f"{df['city'].nunique():,} cities and towns · {df['venue_id'].nunique():,} venues",
     find_page("geo", "map", "where", "location", "city")),
    ("🎭", "Genres & segments", "Which genres and segments are most dense?",
     f"{df['segment'].nunique()} segments · {df['genre'].nunique()} genres",
     find_page("genre", "segment", "categor")),
    ("📅", "Time of year", "What times of year are most dense?",
     f"{n_days} days · {df['iso_week'].nunique()} weeks",
     find_page("time", "year", "calendar", "when")),
]
for col, (icon, title, question, teaser, page) in zip(st.columns(3), cards):
    with col.container(border=True):
        st.markdown(f"**{icon} {title}**")
        st.markdown(question)
        st.caption(teaser)
        if page:
            st.page_link(page, label=f"Open {title}", icon=":material/arrow_forward:")
        else:
            st.caption("Page coming soon")

# ---------------------------------------------------------------- data notes + refresh
with st.expander("About the data"):
    st.markdown(
        "**Source:** Ticketmaster Discovery API, all UK events (`countryCode=GB`), fetched one day "
        "at a time and saved raw before any cleaning.  \n"
        "**Live events only:** attraction entry slots, ticket add-ons and cancelled events are "
        "left out of the charts (they stay in the database, flagged).  \n"
        "**Density** means live events per day; weeks and months use the daily average.  \n"
        "**Announcement lag:** months further ahead look quieter partly because events "
        "haven't been announced yet.  \n"
        "Full details: `docs/data_pipeline.md`."
    )

with st.container(border=True):
    st.markdown("**Keep the data fresh**")
    st.caption("Fetch a month (or the next few days) straight from Ticketmaster. A fetch from the "
               "terminal (`python get_data.py`) shows up automatically when a page next loads; "
               "Reload data forces it now.")
    b1, b2, _ = st.columns([1, 1, 3])
    if b1.button("Fetch new data", type="primary"):
        fetch_dialog()
    if b2.button("Reload data"):
        st.cache_data.clear()      # forget the cached DataFrame so the new data is read
        st.rerun()
