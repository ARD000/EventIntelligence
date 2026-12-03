"""Fetch UK events from Ticketmaster, clean them, and store them in SQLite.

Usage:
    py get_data.py                              # next 30 days
    py get_data.py --month 2027-01              # one calendar month
    py get_data.py --days 14 --city Manchester  # next 14 days, one city
    py get_data.py --month 2026-12 --from-raw data/raw/20261202_20270101/20261202_171049
                                                # re-clean saved raw files, no API calls

Steps: fetch (one day at a time) -> save raw .json.gz -> validate (Pydantic)
       -> clean -> check -> replace that period in data/events.db
"""
import argparse
import gzip
import json
import os
import shutil
import sqlite3
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd
import requests
from dotenv import load_dotenv
from pydantic import ValidationError

from models import Classification, Event

ROOT = Path(__file__).resolve().parent
RAW_DIR = ROOT / "data" / "raw"
DB_PATH = ROOT / "data" / "events.db"

load_dotenv(ROOT / ".env")
API_KEY = os.getenv("TM_API_KEY")
BASE_URL = "https://app.ticketmaster.com/discovery/v2/events.json"
PAGE_SIZE = 200
MAX_PAGES = 5   # the API refuses page * size > 1000, so at most 5 pages of 200 per query


# ---------------------------------------------------------------- 1. Fetch

def tm_get(start, end, page, city=None):
    """One API call. Returns (json, calls_left_today)."""
    params = {"apikey": API_KEY, "countryCode": "GB", "locale": "*", "includeTest": "no",
              "size": PAGE_SIZE, "page": page, "sort": "date,asc",
              "startDateTime": f"{start:%Y-%m-%dT%H:%M:%SZ}",
              "endDateTime": f"{end:%Y-%m-%dT%H:%M:%SZ}"}
    if city:
        params["city"] = city

    resp = requests.get(BASE_URL, params=params, timeout=30)
    time.sleep(0.25)                                   # API limit: 5 calls per second
    if resp.status_code == 429:
        raise RuntimeError("API limit reached - the daily quota is probably used up.")
    if not resp.ok:                                    # don't print the URL: it contains the key
        raise RuntimeError(f"API error {resp.status_code}: {resp.text[:300]}")
    return resp.json(), resp.headers.get("Rate-Limit-Available")


def fetch_raw(start, end, city, run_dir, log=print):
    """Fetch one day at a time and save every response, untouched, to run_dir.

    One day is well under the 1,000-result ceiling (busiest day so far: ~500 events).
    """
    run_dir.mkdir(parents=True, exist_ok=True)
    calls_left = None
    day = start
    while day < end:
        next_midnight = (day + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
        day_end = min(next_midnight, end)

        page, pages = 0, 1
        while page < min(pages, MAX_PAGES):
            data, calls_left = tm_get(day, day_end, page, city)
            pages = data["page"]["totalPages"]
            total = data["page"]["totalElements"]
            with gzip.open(run_dir / f"{day:%Y%m%d}_p{page}.json.gz", "wt", encoding="utf-8") as f:
                json.dump(data, f)
            page += 1

        warning = "  <-- TRUNCATED: over 1,000 events" if total > PAGE_SIZE * MAX_PAGES else ""
        log(f"  {day:%a %d %b}: {total:>4} events, {page} call(s){warning}")
        day = day_end
    return calls_left


def remove_old_raw(run_dir):
    """Keep only the newest raw copy of a period: delete older fetches of the SAME period.

    Folders look like data/raw/<period>/<timestamp>/, and timestamps sort in time order.
    Only called after a fetch has been saved successfully, so nothing is lost.
    """
    removed = 0
    for old in Path(run_dir).parent.iterdir():
        if old.is_dir() and old.name < Path(run_dir).name:
            shutil.rmtree(old)
            removed += 1
    return removed


def read_raw(run_dir):
    """Load every event from the saved raw files."""
    events = []
    for f in sorted(Path(run_dir).glob("*.json.gz")):
        with gzip.open(f, "rt", encoding="utf-8") as fh:
            events += json.load(fh).get("_embedded", {}).get("events", [])
    return events


# ---------------------------------------------------------------- 2. Validate + flatten

def validate(raw_events):
    """Check each event against the Pydantic model. Returns (valid, rejects)."""
    valid, rejects = [], []
    for raw in raw_events:
        try:
            valid.append(Event.model_validate(raw))
        except ValidationError as err:
            rejects.append({"id": raw.get("id"), "name": raw.get("name"), "error": str(err)[:200]})
    return valid, rejects


def to_tables(valid):
    """Turn nested events into two flat tables: events and venues."""
    events, venues = [], []
    for e in valid:
        c = e.classifications[0] if e.classifications else Classification()
        v = e.embedded.venues[0]
        events.append({
            "event_id": e.id,
            "name": e.name,
            "url": e.url,
            "local_date": e.dates.start.localDate,
            "local_time": e.dates.start.localTime,
            "status": e.dates.status.code if e.dates.status else None,
            "segment": c.segment.name if c.segment else None,
            "genre": c.genre.name if c.genre else None,
            "sub_genre": c.subGenre.name if c.subGenre else None,
            "venue_id": v.id,
            "attraction_id": e.embedded.attractions[0].id if e.embedded.attractions else None,
        })
        venues.append({
            "venue_id": v.id,
            "name": v.name,
            "city": v.city.name if v.city else None,
            "postcode": v.postalCode,
            "latitude": v.location.latitude if v.location else None,
            "longitude": v.location.longitude if v.location else None,
        })
    return pd.DataFrame(events), pd.DataFrame(venues)


# ---------------------------------------------------------------- 3. Clean + check

def tidy(s):
    """Strip and collapse whitespace: '  London  ' -> 'London'."""
    return s.str.strip().str.replace(r"\s+", " ", regex=True)


def clean(events, venues, first_day, end_day, pulled_at):
    """Clean both tables. Keeps events with first_day <= local_date < end_day."""
    steps = {"valid events": len(events)}

    # 1. same event saved twice
    events = events.drop_duplicates("event_id")
    steps["after removing repeated ids"] = len(events)

    # 2. only events starting inside the period (drops long-running listings from e.g. 2024)
    events = events[(events.local_date >= first_day) & (events.local_date < end_day)].copy()
    steps["after removing events outside the period"] = len(events)

    # 3. tidy names; "Undefined" or missing classification -> "Unclassified"
    events["name"] = tidy(events["name"])
    events["segment"] = events["segment"].replace({"Undefined": None}).fillna("Unclassified")
    events["genre"] = events["genre"].replace({"Undefined": None}).fillna("Unclassified")
    events["sub_genre"] = events["sub_genre"].replace({"Undefined": None})

    # 4. same show listed twice (e.g. Ticketmaster + Universe): keep the copy with a genre
    events["name_lower"] = events["name"].str.lower()
    events["has_genre"] = events["genre"] != "Unclassified"
    events = events.sort_values(["has_genre", "event_id"], ascending=[False, True])
    events = events.drop_duplicates(["name_lower", "venue_id", "local_date", "local_time"])
    steps["after removing cross-listings"] = len(events)

    # 5. flag listings that aren't live events (kept in the table, excluded in analysis)
    slots_per_day = events.groupby(["name_lower", "venue_id", "local_date"])["event_id"].transform("count")
    admission_words = events["name"].str.contains(
        r"standard|admission|entry|experience|museum|frameless", case=False)
    addon_words = events["name"].str.contains(
        r"\b(?:vip|premium|hospitality|parking|upgrade|gift card)\b", case=False)
    events["exclude_reason"] = None
    events.loc[(events.segment == "Miscellaneous") & admission_words, "exclude_reason"] = "attraction_admission"
    events.loc[slots_per_day >= 5, "exclude_reason"] = "attraction_admission"  # timed entry slots
    events.loc[addon_words, "exclude_reason"] = "ticket_addon"

    # 6. time columns for density analysis
    dates = pd.to_datetime(events["local_date"])
    iso = dates.dt.isocalendar()
    events["weekday"] = dates.dt.day_name()
    events["iso_week"] = iso.year.astype(str) + "-W" + iso.week.astype(str).str.zfill(2)
    events["month"] = dates.dt.strftime("%Y-%m")
    events["pulled_at"] = pulled_at
    events = events.drop(columns=["name_lower", "has_genre"])

    # venues: one row per venue used by a kept event; tidy text, standard postcodes
    venues = venues.drop_duplicates("venue_id")
    venues = venues[venues.venue_id.isin(events.venue_id)].copy()
    venues["name"] = tidy(venues["name"])
    venues["city"] = tidy(venues["city"])
    # same city, different capitals ('Newcastle Upon Tyne' / 'upon Tyne') -> most common spelling
    spelling = venues.groupby(venues["city"].str.lower())["city"].agg(lambda s: s.mode().iloc[0])
    venues["city"] = venues["city"].str.lower().map(spelling)
    venues["postcode"] = tidy(venues["postcode"]).str.upper()
    venues["postcode_area"] = venues["postcode"].str.extract(r"^([A-Z]{1,2})", expand=False)

    return events, venues, steps


def check(events, venues):
    """Stop with an error if the cleaned data breaks a basic rule."""
    if not events.event_id.is_unique:
        raise ValueError("Duplicate event ids")
    if events[["event_id", "name", "local_date", "venue_id"]].isna().any().any():
        raise ValueError("Missing values in required event fields")
    if not venues.venue_id.is_unique:
        raise ValueError("Duplicate venue ids")
    if not set(events.venue_id) <= set(venues.venue_id):
        raise ValueError("An event points to a venue that isn't in the venues table")


# ---------------------------------------------------------------- 4. Store in SQLite

SCHEMA = """
CREATE TABLE IF NOT EXISTS venues (
    venue_id TEXT PRIMARY KEY, name TEXT, city TEXT, postcode TEXT, postcode_area TEXT,
    latitude REAL, longitude REAL);
CREATE TABLE IF NOT EXISTS events (
    event_id TEXT PRIMARY KEY, name TEXT NOT NULL, url TEXT,
    local_date TEXT NOT NULL, local_time TEXT, weekday TEXT, iso_week TEXT, month TEXT,
    status TEXT, segment TEXT, genre TEXT, sub_genre TEXT, venue_id TEXT NOT NULL,
    attraction_id TEXT, exclude_reason TEXT, pulled_at TEXT);
"""


def count_live(df):
    """Live events = not flagged as a non-event and not cancelled."""
    return int((df["exclude_reason"].isna() & (df["status"].fillna("") != "cancelled")).sum())


def save(events, venues, first_day, end_day, city=None):
    """Replace the fetched period in the database with the fresh rows.

    Returns what changed compared with what was stored for that period before.
    """
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(DB_PATH)
    con.executescript(SCHEMA)

    # the period we're replacing (only this city if one was given)
    period = "local_date >= ? AND local_date < ?"
    params = [first_day, end_day]
    if city:
        period += " AND venue_id IN (SELECT venue_id FROM venues WHERE lower(city) = lower(?))"
        params.append(city)

    # remember what was stored before, so we can report what changed
    before = pd.read_sql(f"SELECT event_id, name, local_date, status, exclude_reason "
                         f"FROM events WHERE {period}", con, params=params)
    all_ids_before = set(pd.read_sql("SELECT event_id FROM events", con)["event_id"])

    # 1. delete the period, plus any event/venue we're about to insert again
    #    (e.g. an event that moved date into this period)
    con.execute(f"DELETE FROM events WHERE {period}", params)
    con.executemany("DELETE FROM events WHERE event_id = ?", [[i] for i in events.event_id])
    con.executemany("DELETE FROM venues WHERE venue_id = ?", [[i] for i in venues.venue_id])

    # 2. insert the fresh rows
    venues.to_sql("venues", con, if_exists="append", index=False)
    events.to_sql("events", con, if_exists="append", index=False)
    con.commit()
    con.close()

    # 3. compare before vs after
    fresh_ids, old_ids = set(events["event_id"]), set(before["event_id"])
    new_ids = fresh_ids - all_ids_before                 # never seen before
    both = before.merge(events[["event_id", "status"]], on="event_id", suffixes=("_old", "_new"))
    both = both[both["status_old"].fillna("") != both["status_new"].fillna("")]
    transitions = (both["status_old"].fillna("none") + " -> " + both["status_new"].fillna("none"))
    removed = before[~before["event_id"].isin(fresh_ids)]   # stored before, no longer listed here
    return {
        "already_stored": len(before) > 0,
        "new": len(new_ids),
        "removed": len(removed),
        "status_changed": len(both),
        "status_changes": transitions.value_counts().to_dict(),   # e.g. {"onsale -> cancelled": 2}
        # the actual events behind each number, for "see which events changed"
        "new_events": events[events["event_id"].isin(new_ids)][["name", "local_date", "status"]],
        "removed_events": removed[["name", "local_date", "status"]],
        "changed_events": both.rename(columns={"status_old": "was", "status_new": "now"})
                              [["name", "local_date", "was", "now"]],
        "live_before": count_live(before),
        "live_after": count_live(events),
    }


def describe_changes(c):
    """One readable line about what a fetch changed."""
    if not c["already_stored"]:
        return f"First time this period was stored: {c['live_after']:,} live events."
    diff = c["live_after"] - c["live_before"]
    statuses = ", ".join(f"{k}: {v}" for k, v in c["status_changes"].items())
    return (f"Already stored - compared with last time: {c['new']} new, {c['removed']} removed, "
            f"{c['status_changed']} changed status" + (f" ({statuses})" if statuses else "") + ". "
            f"Live events {c['live_before']:,} -> {c['live_after']:,} ({diff:+,}).")


def load_events(live_only=True):
    """All events joined with their venue, as one DataFrame (this is what Streamlit uses).

    live_only=True leaves out attraction admissions, ticket add-ons and cancelled events.
    """
    if not DB_PATH.exists():
        return pd.DataFrame()
    where = ""
    if live_only:
        where = "WHERE e.exclude_reason IS NULL AND IFNULL(e.status, '') != 'cancelled'"
    con = sqlite3.connect(DB_PATH)
    df = pd.read_sql(f"""
        SELECT e.*, v.name AS venue_name, v.city, v.postcode, v.postcode_area,
               v.latitude, v.longitude
        FROM events e JOIN venues v USING (venue_id)
        {where}
    """, con, parse_dates=["local_date"])
    con.close()
    return df


# ---------------------------------------------------------------- 5. Run everything

def fetch_and_store(start, end, city=None, from_raw=None, log=print):
    """Fetch -> save raw -> validate -> clean -> check -> store. Returns a summary dict.

    start/end: UTC datetimes, end exclusive.
    """
    t0 = time.time()
    pulled_at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    calls_left = None

    if from_raw:                                       # re-use saved files: no API calls
        run_dir = Path(from_raw)
        log(f"Re-cleaning saved raw files in {run_dir}")
    else:
        today = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
        start = max(start, today)                      # don't ask for past days
        if start >= end:
            raise ValueError("That period is in the past - nothing to fetch.")
        folder = f"{start:%Y%m%d}_{end:%Y%m%d}" + (f"_{city.replace(' ', '-')}" if city else "")
        run_dir = RAW_DIR / folder / datetime.now().strftime("%Y%m%d_%H%M%S")
        log(f"Fetching {start:%d %b %Y} to {end:%d %b %Y}" + (f" in {city}" if city else ""))
        try:
            calls_left = fetch_raw(start, end, city, run_dir, log)
        except Exception:
            shutil.rmtree(run_dir, ignore_errors=True)   # don't leave half-fetched raw files behind
            raise

    raw_events = read_raw(run_dir)
    valid, rejects = validate(raw_events)
    if not valid:
        raise ValueError(f"No valid events found ({len(raw_events)} raw) - nothing to store.")

    first_day, end_day = f"{start:%Y-%m-%d}", f"{end:%Y-%m-%d}"
    events, venues = to_tables(valid)
    events, venues, steps = clean(events, venues, first_day, end_day, pulled_at)
    check(events, venues)
    changes = save(events, venues, first_day, end_day, city)

    if not from_raw:                                   # saved fine, so older copies can go
        old_copies = remove_old_raw(run_dir)
        if old_copies:
            log(f"Tidied raw files: removed {old_copies} older copy/copies of this period")

    return {"raw_events": len(raw_events), "rejected": len(rejects), "steps": steps,
            "stored": len(events), "new": changes["new"], "changes": changes,
            "flagged": events["exclude_reason"].value_counts().to_dict(),
            "calls_left_today": calls_left, "seconds": round(time.time() - t0)}


def parse_period(args):
    """Turn the command-line options into (start, end) UTC datetimes."""
    def day(s):
        return datetime.strptime(s, "%Y-%m-%d").replace(tzinfo=timezone.utc)

    if args.month:
        start = datetime.strptime(args.month, "%Y-%m").replace(tzinfo=timezone.utc)
        return start, (start + timedelta(days=32)).replace(day=1)
    if args.start:
        return day(args.start), day(args.end) if args.end else day(args.start) + timedelta(days=30)
    today = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    return today, today + timedelta(days=args.days + 1)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description="Fetch UK events from Ticketmaster into SQLite.")
    p.add_argument("--month", help="calendar month, e.g. 2027-01")
    p.add_argument("--start", help="first day, e.g. 2027-01-01")
    p.add_argument("--end", help="day after the last day, e.g. 2027-02-01")
    p.add_argument("--days", type=int, default=30, help="next N days (default 30)")
    p.add_argument("--city", help="only this city, e.g. Manchester")
    p.add_argument("--from-raw", help="re-clean this raw folder instead of calling the API")
    args = p.parse_args()

    start, end = parse_period(args)
    s = fetch_and_store(start, end, city=args.city, from_raw=args.from_raw)

    print(f"\nRaw events: {s['raw_events']} | rejected by validation: {s['rejected']}")
    for step, n in s["steps"].items():
        print(f"  {step:45} {n}")
    print(f"Flagged as not live events (kept, excluded from analysis): {s['flagged']}")
    print(f"\nStored {s['stored']} events in {s['seconds']}s")
    print(describe_changes(s["changes"]))
    if s["calls_left_today"] is not None:
        print(f"API calls left today: {s['calls_left_today']}")
