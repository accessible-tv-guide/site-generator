"""
Turn the contents of `epg.json` into the data the templates need.

Nothing here knows about output formats, and nothing here decides wording.
"""

import json
import logging
import re
import unicodedata
from collections import Counter
from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Dict, List, Optional, Set
from zoneinfo import ZoneInfo

from generator.tidy import tidy_description, tidy_title

__all__ = ["UK", "MAX_DAYS", "load_epg", "load_categories", "load_genres", "slug", "build_guide"]

UK = ZoneInfo("Europe/London")
MAX_DAYS = 7
ACCESS_SERVICES = ("audio_description", "subtitles", "signed")
RADIO = "radio"  # id of the category that holds the radio stations
FILMS = "films"  # id of the genre that the rules never move a programme out of
LONG = timedelta(minutes=75)  # long enough to be a film, where a channel is in ``long_on_channels``
OTHER_GENRE = "other"  # id of the genre for programmes that fit no other, which has no page
GENRE_SOURCES = ("sky", "freeview")  # RadioTimes only says what is a film
TOO_MANY_MISSING = 0.1  # share of programmes with no genre that means a source has changed. Normally 0
ENOUGH_AGREE = 0.8  # share of codes that fit the channel, below which they have changed. Normally 0.98
REGIONAL = "regional"  # id of the category left out of the genres, as it repeats other channels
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


def load_genres(path: str) -> List[Dict]:
    """Read `genres.json`."""
    return json.loads(Path(path).read_text(encoding="utf-8"))["genres"]


def _genre_ids(genres: List[Dict], source: str) -> Dict[str, str]:
    """The genre id for each of a source's codes."""
    return {code: genre["id"] for genre in genres for code in genre.get(source, [])}


def _genre(code: Optional[str], channel: str, ids: Dict[str, str]) -> str:
    """The genre id for a code like "3.4": its own if it has one, or else that of "3".

    "TG4.ie:3.8" is what a code means on one channel, and comes first.
    """
    code = code or ""
    return ids.get(f"{channel}:{code}") or ids.get(code) or ids.get(code.split(".")[0]) or OTHER_GENRE


def _plain_title(title: str) -> str:
    """The title for comparing, without what some sources put before it."""
    title = re.sub(r"^(\*\* ?visually signed ?\*\* ?|(new|live|film): *)+", "", (title or "").lower())
    return title.strip(" .")


def _length(pr: Dict) -> timedelta:
    return datetime.fromisoformat(pr["stop"]) - datetime.fromisoformat(pr["start"])


def _programme_genres(epg: Dict, genres: List[Dict], radio: Set[str]) -> List[Optional[str]]:
    """The genre id of each programme, in the same order.

    ``None`` is for radio, and for titles listed under ``OTHER_GENRE``, which are
    not really programmes, such as "Off Air".

    The source's own code decides, unless one of these applies, first one first:

    * It is a film, by its code or by "FILM:" before the title. Series can share a
      film's name, so films stay films.
    * A genre lists the title, or the words the title starts with.
    * A genre lists the channel.
    * A genre lists the exact title. This is only for sources other than Sky, and
      programmes with no genre, as many of these are short names of old films.
    * It has no genre, is long, and a genre lists the channel for that. Together TV
      shows many old films and never says what they are.
    * Sky has a programme with the same title. Its codes are the most exact, so
      other sources, and programmes with no genre, get the one it uses most.
    """
    sources = {ch["id"]: ch["source"] for ch in epg["channels"]}
    ids = {source: _genre_ids(genres, source) for source in set(sources.values())}
    by_channel = _genre_ids(genres, "channels")
    by_title = {_plain_title(title): id for title, id in _genre_ids(genres, "titles").items()}
    by_length = _genre_ids(genres, "long_on_channels")
    by_exact = {_plain_title(t): id for t, id in _genre_ids(genres, "exact_titles").items()}
    starts = re.compile(
        "(" + "|".join(re.escape(t) for t in sorted(by_title, key=len, reverse=True)) + r")(?!\w)"
    )

    found = []
    on_sky: Dict[str, Counter] = {}
    for pr in epg["programmes"]:
        if pr["channel"] in radio:
            found.append(None)
            continue
        source, title = sources[pr["channel"]], _plain_title(pr["title"])
        genre = _genre(pr["genre"], pr["channel"], ids[source])
        if re.match(r"(new: *)?film:", pr["title"] or "", re.IGNORECASE):
            genre = FILMS
        fixed = genre == FILMS
        if not fixed and by_title and (match := starts.match(title)):
            genre, fixed = by_title[match[1]], True
            if genre == OTHER_GENRE:
                found.append(None)
                continue
        elif not fixed and pr["channel"] in by_channel:
            genre, fixed = by_channel[pr["channel"]], True
        elif not fixed and title in by_exact and (source != "sky" or genre == OTHER_GENRE):
            genre, fixed = by_exact[title], True
        elif genre == OTHER_GENRE and pr["channel"] in by_length and _length(pr) >= LONG:
            genre, fixed = by_length[pr["channel"]], True
        if source == "sky" and genre != OTHER_GENRE:
            on_sky.setdefault(title, Counter())[genre] += 1
            fixed = True
        found.append((title, genre, fixed))

    return [
        entry and (
            on_sky[entry[0]].most_common(1)[0][0]
            if not entry[2] and entry[0] in on_sky
            else entry[1]
        )
        for entry in found
    ]


def slug(name: str) -> str:
    """Turn a name into a file name: "U&Drama+1" becomes "u-and-drama-plus-1"."""
    name = name.replace("&", " and ").replace("+", " plus ")
    name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", name.lower().replace("'", "")).strip("-")


def _log_missing_genres(epg: Dict, genre_ids: List[Optional[str]], ignore: Set[str]) -> None:
    """Name the programmes that are on no genre page, except those known not to be programmes."""
    titles = {
        pr["title"] or ""
        for pr, genre in zip(epg["programmes"], genre_ids)
        if genre == OTHER_GENRE and pr["channel"] not in ignore
    }
    if titles:
        logging.warning("No genre, so on no genre page: %s", "; ".join(sorted(titles)))


def _source_problems(
    epg: Dict, genres: List[Dict], genre_ids: List[Optional[str]], ignore: Set[str]
) -> List[str]:
    """Signs that a source has stopped working or changed its genres, for a person to look into.

    Nobody watches the build, so these must not be raised by an ordinary week.
    """
    sources = {ch["id"]: ch["source"] for ch in epg["channels"]}
    working = {sources[pr["channel"]] for pr in epg["programmes"]}
    problems = [
        f"There are no programmes from {source}." for source in sorted(set(sources.values()) - working)
    ]

    for source in GENRE_SOURCES:
        found = [
            genre
            for pr, genre in zip(epg["programmes"], genre_ids)
            if genre and sources[pr["channel"]] == source and pr["channel"] not in ignore
        ]
        missing = found.count(OTHER_GENRE)
        if missing > len(found) * TOO_MANY_MISSING:
            problems.append(f"{missing} of {len(found)} programmes from {source} have no genre.")

    # Everything on a sports channel is sport, so Sky's codes for them should say so too.
    codes = _genre_ids(genres, "sky")
    expected = {ch: id for ch, id in _genre_ids(genres, "channels").items() if sources.get(ch) == "sky"}
    total, agree = Counter(), Counter()
    for pr in epg["programmes"]:
        if genre := expected.get(pr["channel"]):
            total[genre] += 1
            agree[genre] += _genre(pr["genre"], pr["channel"], codes) == genre
    problems += [
        f"Only {agree[genre]} of {count} programmes on Sky's {genre} channels have a {genre} code."
        for genre, count in total.items()
        if agree[genre] < count * ENOUGH_AGREE
    ]
    return problems


def _schedules(
    epg: Dict, radio: Set[str], genre_ids: List[Optional[str]]
) -> Dict[str, Dict[date, List[Dict]]]:
    """Programmes in time order, by channel id and then by day.

    A programme that crosses midnight is on both days. One that stops exactly
    at midnight is only on the day it started. Those on ``radio`` channels do
    not have a genre or the access services, which only make sense for TV.
    """
    schedules = {}
    for pr, genre in zip(epg["programmes"], genre_ids):
        start = datetime.fromisoformat(pr["start"]).astimezone(UK)
        stop = datetime.fromisoformat(pr["stop"]).astimezone(UK)
        programme = {
            "start": start,
            "stop": stop,
            "title": tidy_title(pr["title"]),
            "description": tidy_description(pr["description"]) or None,
        }
        if pr["channel"] not in radio:
            programme.update({key: pr[key] for key in ACCESS_SERVICES})
            programme["genre"] = genre
        days = schedules.setdefault(pr["channel"], {})
        day = start.date()
        days.setdefault(day, []).append(programme)
        while datetime.combine(day := day + timedelta(days=1), time.min, UK) < stop:
            days.setdefault(day, []).append(programme)

    for days in schedules.values():
        for programmes in days.values():
            programmes.sort(key=lambda p: p["start"])
    return schedules


def build_guide(epg: Dict, categories: List[Dict], genres: List[Dict], today: date) -> Dict:
    """Sort the week that starts ``today`` into categories, channels and days.

    ``days`` leaves out days on which nothing starts, so an old `epg.json`
    gives fewer of them. Every channel is included, even one with no
    programmes. Channels are sorted by name, except popular ones, which stay in
    the order they are listed. Genres are sorted by name. ``audio_description``, ``subtitles`` and ``signed``
    stay ``True``, ``False`` or ``None`` (unknown). ``problems`` describes anything
    wrong with the sources, in sentences.
    """
    radio_ids = {ch for cat in categories if cat["id"] == RADIO for ch in cat["channels"]}
    genre_ids = _programme_genres(epg, genres, radio_ids)
    regional = {ch for cat in categories if cat["id"] == REGIONAL for ch in cat["channels"]}
    _log_missing_genres(epg, genre_ids, regional)
    schedules = _schedules(epg, radio_ids, genre_ids)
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
            "id": cat["id"],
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
        "problems": _source_problems(epg, genres, genre_ids, regional),
        "genres": [
            {"id": g["id"], "name": g["name"], "slug": slug(g["name"])}
            for g in sorted(genres, key=lambda g: g["name"].casefold())
            if g["id"] != OTHER_GENRE
        ],
    }
