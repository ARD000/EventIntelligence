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

## Structure

```
notebooks/01_explore_api.ipynb   API exploration + Pydantic model
app.py                           Streamlit dashboard (placeholder)
data/raw/                        raw API responses (not committed)
```

## Working on branches

```bash
git checkout main && git pull
git checkout -b your-name/feature
# ...work, commit...
git push -u origin your-name/feature   # then open a Pull Request into main
```
