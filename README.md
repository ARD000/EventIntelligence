# EventIntelligence

UK live events density analysis for Cipher & Co, using the Ticketmaster Discovery API.

## Setup

```bash
git clone https://github.com/ARD000/EventIntelligence.git
cd EventIntelligence
py -m venv .venv                 # Mac/Linux: python3 -m venv .venv
.venv\Scripts\activate           # Mac/Linux: source .venv/bin/activate
pip install -r requirements.txt
```

Copy `.env.example` to `.env` and add your own Ticketmaster API key. Never commit `.env`.

## Getting data

```bash
py get_data.py                              # next 30 days
py get_data.py --month 2027-01              # one calendar month (~40-60 API calls)
py get_data.py --days 14 --city Manchester  # next 14 days, one city
py get_data.py --month 2026-12 --from-raw data/raw/<period>/<timestamp>   # re-clean saved raw files, no API calls
```

Each run: fetch one day at a time -> save raw `.json.gz` -> validate (Pydantic) -> clean -> check
-> replace that period in `data/events.db` (tables: `events`, `venues`).
Re-fetching a period replaces it, so nothing is duplicated. Only the newest raw copy of each period is kept.

## Cleaned dataset (CSV)

```bash
py export_csv.py           # live events -> data/events_clean.csv (22 columns, events joined with venues)
py export_csv.py --all     # every stored row, incl. attraction slots, add-ons, cancelled -> data/events_all.csv
```

Same data the dashboard uses. Run it again after a fetch to refresh the file. The CSV is not committed.

## Using the data in a page

Every page loads data and colours from `shared.py`, so all pages show the same numbers and colours:

```python
from shared import colours, get_events, segment_colours
df = get_events()             # live events joined with venues, as a DataFrame
C = colours()                 # C["bar"], C["highlight"], C["heat"]... (light or dark, matching the theme)
seg = segment_colours()       # {segment: colour}, e.g. px.bar(..., color_discrete_map=seg)
```

`get_events()` is cached and reloads by itself whenever `data/events.db` changes.

Full explanation of the fetching, cleaning, nulls and database: [docs/data_pipeline.md](docs/data_pipeline.md).

## Dashboard

```bash
streamlit run app.py
```

Live data demo: click **Fetch new data** on the home page (progress shows in a pop up), or run
`py get_data.py ...` in a terminal and refresh the page. The new data appears without restarting.

## Structure

```
get_data.py                      the whole pipeline: fetch, validate, clean, store, load_events()
models.py                        Pydantic models (what a valid event looks like)
shared.py                        cached data loader + brand colours for every page
export_csv.py                    save the cleaned dataset as CSV
app.py                           home page: overview, data funnel, coverage, Fetch new data pop up
pages/1_Geography.py             page 1: where? map, busiest cities, city comparison
pages/2_Genre.py                 page 2: what? top genres, volume vs variety, segment mix by month
pages/3_Time_of_Year.py          page 3: when? calendar, weeks, weekdays, months
.streamlit/config.toml           brand theme (white now; black version commented in the file)
docs/data_pipeline.md            how the data is fetched, cleaned and stored
notebooks/                       API exploration (01), step-by-step pipeline (02), genre analysis (ir2)
data/raw/, data/events.db        raw responses + database (not committed)
data/events_clean.csv            cleaned dataset export (not committed)
```

## Working on branches

```bash
git checkout main && git pull
git checkout -b your-name/feature
# ...work, commit...
git push -u origin your-name/feature   # then open a Pull Request into main
```
