"""
Turn the contents of `epg.json` into the data the templates need.

Nothing here knows about output formats, and nothing here decides wording.
"""

import json
import logging
import re
import unicodedata
from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Dict, List, Set
from zoneinfo import ZoneInfo

from generator.tidy import tidy_description, tidy_title

__all__ = ["UK", "MAX_DAYS", "load_epg", "load_categories", "slug", "build_guide"]

UK = ZoneInfo("Europe/London")
MAX_DAYS = 7
ACCESS_SERVICES = ("audio_description", "subtitles", "signed")
RADIO = "radio"  # id of the category that holds the radio stations
POPULAR = "popular"  # id of the category that keeps the order in `categories.json`


def load_epg(path: str) -> Dict:
    """Read `epg.json`, adding when the file was written as ``updated``."""
    path = Path(path)
    epg = json.loads(path.read_text(encoding="utf-8"))
    epg["updated"] = datetime.fromtimestamp(path.stat().st_mtime, UK)
    return epg


def load_categories(path: str) -> List[Dict]:
    """Read `categories.json`."""
    return json.loads(Path(path).read_text(encoding="utf-8"))["categories"]


def slug(name: str) -> str:
    """Turn a name into a file name: "U&Drama+1" becomes "u-and-drama-plus-1"."""
    name = name.replace("&", " and ").replace("+", " plus ")
    name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", name.lower().replace("'", "")).strip("-")


def _schedules(epg: Dict, radio: Set[str]) -> Dict[str, Dict[date, List[Dict]]]:
    """Programmes in time order, by channel id and then by day.

    A programme that crosses midnight is on both days. One that stops exactly
    at midnight is only on the day it started. Those on ``radio`` channels do
    not have the access services, which only make sense for TV.
    """
    schedules = {}
    for pr in epg["programmes"]:
        start = datetime.fromisoformat(pr["start"]).astimezone(UK)
        stop = datetime.fromisoformat(pr["stop"]).astimezone(UK)
        programme = {
            "start": start,
            "title": tidy_title(pr["title"]),
            "description": tidy_description(pr["description"]) or None,
        }
        if pr["channel"] not in radio:
            programme.update({key: pr[key] for key in ACCESS_SERVICES})
        days = schedules.setdefault(pr["channel"], {})
        day = start.date()
        days.setdefault(day, []).append(programme)
        while datetime.combine(day := day + timedelta(days=1), time.min, UK) < stop:
            days.setdefault(day, []).append(programme)

    for days in schedules.values():
        for programmes in days.values():
            programmes.sort(key=lambda p: p["start"])
    return schedules


def build_guide(epg: Dict, categories: List[Dict], today: date) -> Dict:
    """Sort the week that starts ``today`` into categories, channels and days.

    ``days`` leaves out days on which nothing starts, so an old `epg.json`
    gives fewer of them. Every channel is included, even one with no
    programmes. Channels are sorted by name, except popular ones, which stay in
    the order they are listed. ``audio_description``, ``subtitles`` and ``signed``
    stay ``True``, ``False`` or ``None`` (unknown).
    """
    radio_ids = {ch for cat in categories if cat["id"] == RADIO for ch in cat["channels"]}
    schedules = _schedules(epg, radio_ids)
    starts = {
        day
        for days in schedules.values()
        for day, programmes in days.items()
        if any(p["start"].date() == day for p in programmes)
    }
    week = [today + timedelta(days=n) for n in range(MAX_DAYS)]

    names = {ch["id"]: ch["name"] for ch in epg["channels"]}
    unsorted = set(names) - {ch for cat in categories for ch in cat["channels"]}
    if unsorted:
        logging.warning("In no category, so left out: %s", ", ".join(sorted(unsorted)))

    built = {
        cat["id"]: {
            "name": cat["name"],
            "slug": slug(cat["name"]),
            "channels": [
                {"id": ch, "name": names[ch], "slug": slug(names[ch]), "schedule": schedules.get(ch, {})}
                for ch in sorted(
                    (ch for ch in cat["channels"] if ch in names),
                    key=lambda ch: "" if cat["id"] == POPULAR else names[ch].casefold(),
                )
            ],
        }
        for cat in categories
    }
    radio = built.pop(RADIO)
    return {
        "today": today,
        "updated": epg["updated"],
        "days": [day for day in week if day in starts],
        "categories": list(built.values()),
        "stations": radio["channels"],
    }
