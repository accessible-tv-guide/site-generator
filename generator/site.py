"""
Decide which pages the website has, and what each one lists.

There are two kinds. Index pages only hold text and links, and each has its own
template in `templates/pages/`, at the same path as the page it makes. Listing
pages hold programmes, and all share the `listing` template of each format.

Days are at `today`, `tomorrow` and then weekdays. Today and tomorrow are also at
their weekday, so a link to `tuesday` always works.

The favourites pages are built on the device, from the JSON of each channel.

Every TV listing page has a second version, which lists only the audio described
programmes. The two link to each other.
"""

from datetime import date
from typing import Callable, Dict, Iterator, List, Tuple

from generator.guide import REGIONAL
from generator.render import day_file

__all__ = ["INDEX_PAGES", "channel_list", "listing_pages"]

INDEX_PAGES = [
    "index.html",
    "favourites.html",
    "favourites-audio-described.html",
    "tv/index.html",
    "tv/channels/index.html",
    "tv/days/index.html",
    "tv/genres/index.html",
    "radio/index.html",
    "radio/stations/index.html",
    "radio/days/index.html",
]
AUDIO_DESCRIBED = "-audio-described"  # added to the path of a page to name its second version


def _programmes(heading, channel: Dict, day: date) -> Dict:
    """A heading, either a name or a date, with a list of programmes under it."""
    return {
        "channel": channel["id"],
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
    return {"channel": None, "heading": heading, "day": None, "programmes": [], "sections": sections}


def _only(channel: Dict, wanted: Callable[[Dict], bool]) -> Dict:
    """The channel with only the programmes that are wanted."""
    schedule = {
        day: [p for p in programmes if wanted(p)]
        for day, programmes in channel["schedule"].items()
    }
    return {**channel, "schedule": schedule}


def _audio_described(channel: Dict) -> Dict:
    """The channel with only the programmes known to be audio described."""
    return _only(channel, lambda p: p["audio_description"])


def _not_known(channels: List[Dict], days: List[date]) -> List[str]:
    """Names of channels where a programme may or may not be audio described."""
    return [
        ch["name"]
        for ch in channels
        if any(p["audio_description"] is None for day in days for p in ch["schedule"].get(day, []))
    ]


def channel_list(guide: Dict) -> List[Dict]:
    """Every channel and station in the order of the guide, for `channels.json`.

    This is how the favourites pages turn a saved id into a name and a file.
    """
    groups = [("tv", "tv/channels", cat["channels"]) for cat in guide["categories"]]
    groups.append(("radio", "radio/stations", guide["stations"]))
    return [
        {"id": ch["id"], "name": ch["name"], "type": kind, "path": f"{folder}/{ch['slug']}"}
        for kind, folder, channels in groups
        for ch in channels
    ]


def listing_pages(guide: Dict) -> Iterator[Tuple[str, Dict]]:
    """Yield the path, without an extension, and the contents of each listing page.

    ``other_version`` is the file name of the page to switch to, all programmes
    or only the audio described ones. It is ``None`` if there is only one version.
    ``not_known`` names the channels that an audio described page may be missing
    programmes from, because the source does not say.
    """
    days = guide["days"]

    def page(path: str, kind: str, subject, sections: List[Dict], **version) -> Tuple[str, Dict]:
        return path, {
            "audio_described": False,
            "other_version": None,
            "not_known": [],
            "channel": None,
            "kind": kind,
            "subject": subject,
            "path": path,
            "file": path.rsplit("/", 1)[-1],
            "today": guide["today"],
            "updated": guide["updated"],
            "sections": sections,
            **version,
        }

    def channel_page(path: str, channel: Dict, **version) -> Tuple[str, Dict]:
        sections = [_programmes(day, channel, day) for day in days]
        return page(path, "channel", channel["name"], sections, channel=channel["id"], **version)

    def category_page(path: str, category: Dict, kind="category", **version) -> Tuple[str, Dict]:
        by_day = [_group(day, _channels(category["channels"], day)) for day in days]
        return page(path, kind, category["name"], by_day, **version)

    def tv_day_page(path: str, day: date, categories: List[Dict], **version) -> Tuple[str, Dict]:
        groups = [_group(cat["name"], _channels(cat["channels"], day)) for cat in categories]
        return page(path, "tv_day", day, [g for g in groups if g["sections"]], **version)

    def versions(path: str, not_known: List[str]) -> Tuple[Dict, Dict]:
        """What sets the two versions of a page apart: all programmes, then audio described."""
        name = path.rsplit("/", 1)[-1]
        return {"other_version": name + AUDIO_DESCRIBED}, {
            "audio_described": True,
            "other_version": name,
            "not_known": not_known,
        }

    described = [
        {**cat, "channels": [_audio_described(ch) for ch in cat["channels"]]}
        for cat in guide["categories"]
    ]

    for category, described_category in zip(guide["categories"], described):
        path = f"tv/channels/{category['slug']}"
        everything, audio_described = versions(path, _not_known(category["channels"], days))
        yield category_page(path, category, **everything)
        yield category_page(path + AUDIO_DESCRIBED, described_category, **audio_described)
        for channel, only in zip(category["channels"], described_category["channels"]):
            path = f"tv/channels/{channel['slug']}"
            everything, audio_described = versions(path, _not_known([channel], days))
            yield channel_page(path, channel, **everything)
            yield channel_page(path + AUDIO_DESCRIBED, only, **audio_described)

    tv_channels = [ch for cat in guide["categories"] for ch in cat["channels"]]
    # Regional channels show mostly the same programmes as each other.
    genre_channels = [
        ch for cat in guide["categories"] if cat["id"] != REGIONAL for ch in cat["channels"]
    ]
    for genre in guide["genres"]:
        path = f"tv/genres/{genre['slug']}"
        channels = [_only(ch, lambda p: p["genre"] == genre["id"]) for ch in genre_channels]
        only = [_audio_described(ch) for ch in channels]
        everything, audio_described = versions(path, _not_known(channels, days))
        yield category_page(path, {**genre, "channels": channels}, "genre", **everything)
        yield category_page(
            path + AUDIO_DESCRIBED, {**genre, "channels": only}, "genre", **audio_described
        )

    for station in guide["stations"]:
        yield channel_page(f"radio/stations/{station['slug']}", station)

    for day in days:
        # The same name twice, except for today and tomorrow.
        for name in dict.fromkeys([day_file(day, guide["today"]), f"{day:%A}".lower()]):
            path = f"tv/days/{name}"
            everything, audio_described = versions(path, _not_known(tv_channels, [day]))
            yield tv_day_page(path, day, guide["categories"], **everything)
            yield tv_day_page(path + AUDIO_DESCRIBED, day, described, **audio_described)
            yield page(
                f"radio/days/{name}", "radio_day", day, _channels(guide["stations"], day)
            )
