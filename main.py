"""Fetch the listings, then generate the website.

Exits with 1 if the website could not be written, and also if it was written but a
source looks broken. The last line of the error output says which.
"""

import argparse
import sys
from datetime import date, datetime
from pathlib import Path

from fetcher.build import fetch_epg
from generator.build import generate_site
from generator.guide import UK

CHANNELS = Path("channels.json")
CATEGORIES = Path("categories.json")
GENRES = Path("genres.json")
EPG = Path("epg.json")
DIST = Path("dist")

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--use-existing", action="store_true", help="use the current epg.json, do not fetch"
    )
    parser.add_argument(
        "--date",
        type=date.fromisoformat,
        default=datetime.now(UK).date(),
        help="day to treat as today, as YYYY-MM-DD",
    )
    args = parser.parse_args()

    if not args.use_existing:
        fetch_epg(CHANNELS, EPG)
    problems = generate_site(EPG, CATEGORIES, GENRES, DIST, args.date)
    if problems:
        sys.exit("The website was written, but a source may be broken. " + " ".join(problems))
