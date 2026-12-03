# EventIntelligence

UK live events density analysis for Cipher & Co, using the Ticketmaster Discovery API.

## Setup

```bash
git clone git@github.com:ARD000/EventIntelligence.git
cd EventIntelligence
py -m venv .venv                 # Mac/Linux: python3 -m venv .venv
.venv\Scripts\activate           # Mac/Linux: source .venv/bin/activate
pip install -r requirements.txt
```

Copy `.env.example` to `.env` and add your own Ticketmaster API key. Never commit `.env`.

## Getting data

```bash
py get_data.py                              # next 30 days
py get_data.py --month 2027-01              # one calendar month (~35-60 API calls)
py get_data.py --days 14 --city Manchester  # next 14 days, one city
py get_data.py --month 2026-12 --from-raw data/raw/<period>/<timestamp>   # re-clean saved raw files, no API calls
```

Each run: fetch one day at a time -> save raw `.json.gz` -> validate (Pydantic) -> clean -> check
-> replace that period in `data/events.db` (tables: `events`, `venues`).
Re-fetching a period replaces it, so nothing is duplicated.

In Streamlit pages (cached, plus brand colours that match the theme):

```python
from shared import colours, get_events
df = get_events()             # live events joined with venues, as a DataFrame
C = colours()                 # C["bar"], C["highlight"], C["heat"]...
```

Full explanation of the fetching, cleaning, nulls and database: [docs/data_pipeline.md](docs/data_pipeline.md).

## Dashboard

```bash
streamlit run app.py
```

## Structure

```
get_data.py                      the whole pipeline: fetch, validate, clean, store, load_events()
models.py                        Pydantic models (what a valid event looks like)
shared.py                        cached data loader + brand colours for every page
app.py                           dashboard home page (overview + Fetch new data pop-up)
pages/3_Time_of_Year.py          page 3: what times of year are most dense?
.streamlit/config.toml           brand theme (white now; black version commented in the file)
docs/data_pipeline.md            how the data is fetched, cleaned and stored
notebooks/                       exploration (01) and step-by-step pipeline (02)
data/raw/, data/events.db        raw responses + database (not committed)
```

## Working on branches

```bash
git checkout main && git pull
git checkout -b your-name/feature
# ...work, commit...
git push -u origin your-name/feature   # then open a Pull Request into main
```
