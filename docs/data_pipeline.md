# How our data pipeline works

Main two files: `get_data.py` (the whole pipeline) and `models.py` (Pydantic Validation). The dashboard reads the result through `load_events()`.

We call the Ticketmaster API one day at a time, save every response untouched, check each event with Pydantic, flatten the useful features into two tables, clean them with pandas, store them in SQLite, and then join them back into one DataFrame for the dashboard.

```
API  >  raw .json.gz files  >  Pydantic check  >  2 DataFrames  >  clean  >  SQLite (2 tables)  >  one DataFrame
```


## 1. Fetching from the API

One endpoint: the Discovery API events search.

```python
BASE_URL = "https://app.ticketmaster.com/discovery/v2/events.json"
```

Every event already comes with its venue and its attractions bundled inside it.

The call happens in `tm_get()` in `get_data.py`, with these parameters:

```python
params = {"apikey": API_KEY, "countryCode": "GB", "locale": "*", "includeTest": "no",
          "size": 200, "page": page, "sort": "date,asc",
          "startDateTime": "2027-01-01T00:00:00Z",
          "endDateTime": "2027-01-02T00:00:00Z"}
if city:
    params["city"] = city
```

`countryCode=GB` means UK events only. `locale=*` means all languages, so nothing gets hidden. `includeTest=no` skips Ticketmaster's fake test events. `size=200` is the most events the API will give per page. `startDateTime` and `endDateTime` set the time window. `city` is optional. The API key comes from the `.env` file.

### API limits

Paging stops at 1,000 results per search (page × size must stay under 1,000). A month holds 2,000 to 8,000 events and a single day stays under about 550, so `fetch_raw()` loops through the period one day at a time and pages through each day, up to 5 pages of 200.

```python
while day < end:
    page, pages = 0, 1
    while page < min(pages, MAX_PAGES):
        data, calls_left = tm_get(day, day_end, page, city)
        ...
```

One line is printed per day, with a warning if a day ever goes over 1,000:

```
  Sat 12 Dec:  521 events, 3 call(s)
```

Calls are spaced 0.25 seconds apart (limit: 5 per second). The `Rate-Limit-Available` header gives the calls left out of 5,000 per day and is printed at the end of each run. A month costs about 40 to 60 calls.

### Raw files

Every response is saved untouched and gzipped to `data/raw/<period>/<timestamp>/` before any cleaning:

```python
with gzip.open(run_dir / f"{day:%Y%m%d}_p{page}.json.gz", "wt", encoding="utf-8") as f:
    json.dump(data, f)
```

Saved files can be cleaned again without any API calls:

```
python get_data.py --month 2026-12 --from-raw data/raw/<period>/<timestamp>
```

Gzip makes the files about 10 times smaller (a month is about 8 MB).

`remove_old_raw()` keeps only the newest copy of each period. Older copies of the same period are deleted once a new fetch is saved. A fetch that fails halfway deletes its own folder. `--from-raw` never deletes anything.


## 2. Validation (Pydantic)

`validate()` checks every raw event against the `Event` model in `models.py`. The model follows the nesting of the JSON.

```python
class Event(TMModel):
    id: str                              # required
    name: str                            # required
    dates: Dates                         # start.localDate is required
    classifications: list[Classification] = []
    embedded: Embedded = Field(alias="_embedded")   # needs at least one venue with an id
```

Required fields: event id, name, start date and venue id. Everything else is `Optional`, so a missing genre or missing coordinates does not reject the event. Coordinates are converted from text to numbers.

`extra="ignore"` drops every field not in the model (images, seat maps, box office text, links). Each raw event has about 100 fields; about 15 are kept.


## 3. Two tables

`to_tables()` flattens the nested events into two pandas DataFrames.

events: event id, name, url, local date, local time, status (onsale, offsale, cancelled, rescheduled), segment, genre, sub genre, venue id, main attraction id.

venues: venue id, name, city, postcode, latitude, longitude.

Venue details are stored once per venue instead of on every event.

Prices and promoters are not kept. Prices are empty for UK events and promoters are filled in for only 36% of events.


## 4. Cleaning

`clean()` runs before anything is stored, so the database only holds clean data. Steps, in order:

**Repeated ids.** Long running listings match many days and come back more than once. Repeated event ids are dropped.

```python
events = events.drop_duplicates("event_id")
```

**Events outside the period.** Only events whose start date falls inside the requested period are kept. This removes listings that started before the period.

**Spaces and spelling.** `tidy()` strips spaces from the ends of names and city names and collapses double spaces.

```python
def tidy(s):
    return s.str.strip().str.replace(r"\s+", " ", regex=True)
```

Each city takes its most common spelling, which fixes capitalisation differences. Postcodes are uppercased and the postcode area is extracted (`M1 1AA` gives `M`).

**Cross listings.** A show listed on both Ticketmaster and Universe has two ids. Rows with the same name, venue, date and time count as one show; the copy with a genre is kept.

```python
events = events.drop_duplicates(["name_lower", "venue_id", "local_date", "local_time"])
```

**Non live events.** Attraction entry slots (Sea Life, London Eye, museums) and add ons (VIP packages, parking) make up about a third of all listings. They stay in the database, flagged in `exclude_reason`, and are left out of every chart.

```python
events.loc[(events.segment == "Miscellaneous") & admission_words, "exclude_reason"] = "attraction_admission"
events.loc[slots_per_day >= 5, "exclude_reason"] = "attraction_admission"   # timed entry slots
events.loc[addon_words, "exclude_reason"] = "ticket_addon"
```

A real show runs at most about 3 times a day, so 5 or more slots at the same venue on the same day marks a timed entry attraction.

**Time columns.** Weekday, ISO week and month are added for the density charts.

`check()` stops the run with an error if an event id is duplicated, a required field is empty, or an event points at a missing venue.


## 5. Nulls

Missing id, name, date or venue id: the event is rejected by Pydantic.

Missing or "Undefined" segment or genre: set to `Unclassified`, so the event still counts and appears as its own group.

```python
events["genre"] = events["genre"].replace({"Undefined": None}).fillna("Unclassified")
```

Missing sub genre (about 1 in 5 events), local time (under 1%), coordinates (about 5% of venues) and postcode: left empty. No values are filled in.

Empty `exclude_reason`: the event is a live event.

Empty status: treated as not cancelled when counting live events.


## 6. SQLite

One file, `data/events.db`, with two tables matching the two DataFrames:

```sql
CREATE TABLE IF NOT EXISTS venues (
    venue_id TEXT PRIMARY KEY, name TEXT, city TEXT, postcode TEXT, postcode_area TEXT,
    latitude REAL, longitude REAL);
CREATE TABLE IF NOT EXISTS events (
    event_id TEXT PRIMARY KEY, name TEXT NOT NULL, url TEXT,
    local_date TEXT NOT NULL, local_time TEXT, weekday TEXT, iso_week TEXT, month TEXT,
    status TEXT, segment TEXT, genre TEXT, sub_genre TEXT, venue_id TEXT NOT NULL,
    attraction_id TEXT, exclude_reason TEXT, pulled_at TEXT);
```

`event_id` and `venue_id` are primary keys, so duplicates cannot be stored.

`save()` deletes the stored rows for the fetched dates (only that city's rows when a city was given), then inserts the fresh rows:

```python
con.execute(f"DELETE FROM events WHERE {period}", params)
...
venues.to_sql("venues", con, if_exists="append", index=False)
events.to_sql("events", con, if_exists="append", index=False)
```

Fetching a period again replaces it instead of adding to it. Events removed from Ticketmaster disappear and changed events get their new status. `save()` compares the old and new rows and reports the difference:

```
Already stored - compared with last time: 3 new, 1 removed, 3 changed status (offsale -> onsale: 3). Live events 3,511 -> 3,513 (+2).
```

The home page pop up shows the same comparison, with the new, removed and status changed events listed by name.


## 7. One DataFrame

`load_events()` joins the two tables on `venue_id`, adding venue name, city, postcode and coordinates to every event:

```python
SELECT e.*, v.name AS venue_name, v.city, v.postcode, v.postcode_area,
       v.latitude, v.longitude
FROM events e JOIN venues v USING (venue_id)
WHERE e.exclude_reason IS NULL AND IFNULL(e.status, '') != 'cancelled'
```

The `WHERE` line keeps live events only (no attraction slots, add ons or cancelled events). `load_events(live_only=False)` returns everything.

Every dashboard page uses `get_events()` from `shared.py`, so all pages work from the same data. It is cached and reloads automatically whenever `data/events.db` changes.

```python
from shared import get_events
df = get_events()          # one row per live event, venue details included
```


## 8. Running it

Terminal (venv active):

```
python get_data.py --month 2027-01               # a whole month
python get_data.py --days 14 --city Manchester   # next 14 days, one city
```

Or **Fetch new data** on the home page, which runs the same code and shows progress in a pop up. After a terminal fetch, the pages pick up the new data the next time they load.
