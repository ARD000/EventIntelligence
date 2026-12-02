"""EventIntelligence - home page.

Run from the project folder:   streamlit run app.py
Pages in the pages/ folder (e.g. pages/1_Geography.py) appear in the sidebar automatically.
"""
from datetime import timedelta

import pandas as pd
import streamlit as st

from get_data import describe_changes, fetch_and_store, load_events

st.set_page_config(page_title="EventIntelligence", page_icon="📈", layout="wide")


@st.cache_data
def get_events():
    """Load live events once; every page interaction after that is instant."""
    return load_events()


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
        if c["new"]:
            with st.expander(f"See the {c['new']} new events"):
                st.dataframe(c["new_events"], hide_index=True)
    else:
        st.markdown(f"**New period:** {c['live_after']:,} live events added.")
    st.success(f"Done. API calls left today: {s['calls_left_today']}")
    st.cache_data.clear()                    # next page load reads the new data
    if st.button("Close and show the new data"):
        st.rerun()


df = get_events()

# ---------------------------------------------------------------- header
st.title("EventIntelligence")
st.markdown(
    "**Where, when and in what categories is the UK live events calendar busiest?**  \n"
    "A data-backed view for Cipher & Co's brand sponsorship campaign, "
    "built on the Ticketmaster Discovery API."
)

if df.empty:
    st.warning("No data yet - fetch a month to get started.")
    if st.button("Fetch new data", type="primary"):
        fetch_dialog()
    st.stop()

# ---------------------------------------------------------------- headline numbers
c1, c2, c3, c4 = st.columns(4)
c1.metric("Live events", f"{len(df):,}")
c2.metric("Months covered", df["month"].nunique())
c3.metric("Cities", df["city"].nunique())
c4.metric("Venues", df["venue_id"].nunique())

# ---------------------------------------------------------------- data coverage
left, right = st.columns(2)

with left:
    st.subheader("Data coverage")
    coverage = df.groupby("month").agg(
        live_events=("event_id", "size"),
        days=("local_date", "nunique"),
    )
    coverage["events_per_day"] = (coverage["live_events"] / coverage["days"]).round()
    st.dataframe(coverage)

with right:
    st.subheader("Live events by segment")
    segments = (df.pivot_table(index="segment", columns="month", values="event_id",
                               aggfunc="count", fill_value=0))
    st.dataframe(segments)

# ---------------------------------------------------------------- navigation + data notes
st.subheader("Explore")
st.markdown(
    "Use the sidebar to open each analysis page:\n"
    "- **Geography** - where in the UK event density is highest\n"
    "- **Genres** - which segments and genres account for the most activity"
)

with st.expander("About the data"):
    st.markdown(
        "- Source: Ticketmaster Discovery API, UK events (`countryCode=GB`).\n"
        "- **Live events only:** attraction time slots (museums, Sea Life, London Eye...), "
        "ticket add-ons (VIP, parking) and cancelled events are excluded.\n"
        "- Far-off months look quieter partly because events haven't been announced yet.\n"
        "- Refresh: press **Fetch new data** below, or run `python get_data.py --month YYYY-MM` "
        "in the terminal and press **Reload data**."
    )

last_pulled = pd.to_datetime(df["pulled_at"]).max()
st.caption(f"Data last pulled: {last_pulled:%d %b %Y, %H:%M} UTC")

b1, b2, _ = st.columns([1, 1, 4])
if b1.button("Fetch new data", type="primary"):
    fetch_dialog()
if b2.button("Reload data"):
    st.cache_data.clear()      # forget the cached DataFrame so the new data is read
    st.rerun()
