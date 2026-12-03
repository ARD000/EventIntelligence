"""Save the cleaned dataset (the same DataFrame the dashboard uses) as a CSV file.

    python export_csv.py           # live events only -> data/events_clean.csv
    python export_csv.py --all     # every stored row, with exclude_reason -> data/events_all.csv
"""
import argparse

from get_data import ROOT, load_events

parser = argparse.ArgumentParser(description="Export the cleaned events to CSV")
parser.add_argument("--all", action="store_true",
                    help="include attraction slots, add-ons and cancelled events")
args = parser.parse_args()

df = load_events(live_only=not args.all)
out = ROOT / "data" / ("events_all.csv" if args.all else "events_clean.csv")
df.to_csv(out, index=False)

print(f"Saved {len(df):,} rows x {df.shape[1]} columns to {out.relative_to(ROOT)} "
      f"({out.stat().st_size / 1e6:.1f} MB)")
print(f"Dates: {df['local_date'].min():%d %b %Y} to {df['local_date'].max():%d %b %Y}")
