"""
Decide which pages the website has, and what each one lists.

There are two kinds. Index pages only hold text and links, and each has its own
template in `templates/pages/`, at the same path as the page it makes. Listing
pages hold programmes, and all share the `listing` template of each format.
"""

from datetime import date
from typing import Dict, Iterator, List, Tuple

from generator.render import day_name

__all__ = ["INDEX_PAGES", "listing_pages"]

INDEX_PAGES = [
    "index.html",
    "tv/index.html",
    "tv/channels/index.html",
    "tv/days/index.html",
    "radio/index.html",
    "radio/stations/index.html",
    "radio/days/index.html",
]


def _programmes(heading, channel: Dict, day: date) -> Dict:
    """A heading, either a name or a date, with a list of programmes under it."""
    return {
        "heading": heading,
        "day": day,
        "programmes": channel["schedule"].get(day, []),
        "sections": [],
    }


def _channels(channels: List[Dict], day: date) -> List[Dict]:
    """One section for each channel that has something on that day."""
    return [_programmes(ch["name"], ch, day) for ch in channels if ch["schedule"].get(day)]


def _group(heading, sections: List[Dict]) -> Dict:
    """A heading with more headings under it."""
    return {"heading": heading, "day": None, "programmes": [], "sections": sections}


def listing_pages(guide: Dict) -> Iterator[Tuple[str, Dict]]:
    """Yield the path, without an extension, and the contents of each listing page."""
    days = guide["days"]

    def page(path: str, kind: str, subject, sections: List[Dict]) -> Tuple[str, Dict]:
        return path, {
            "kind": kind,
            "subject": subject,
            "file": path.rsplit("/", 1)[-1],
            "today": guide["today"],
            "updated": guide["updated"],
            "sections": sections,
        }

    def channel_page(folder: str, channel: Dict) -> Tuple[str, Dict]:
        sections = [_programmes(day, channel, day) for day in days]
        return page(f"{folder}/{channel['slug']}", "channel", channel["name"], sections)

    for category in guide["categories"]:
        by_day = [_group(day, _channels(category["channels"], day)) for day in days]
        path = f"tv/channels/{category['slug']}"
        yield page(path, "category", category["name"], by_day)
        for channel in category["channels"]:
            yield channel_page("tv/channels", channel)

    for station in guide["stations"]:
        yield channel_page("radio/stations", station)

    for day in days:
        name = day_name(day, guide["today"]).lower()
        by_category = [
            _group(cat["name"], _channels(cat["channels"], day)) for cat in guide["categories"]
        ]
        yield page(f"tv/days/{name}", "tv_day", day, [g for g in by_category if g["sections"]])
        yield page(f"radio/days/{name}", "radio_day", day, _channels(guide["stations"], day))
