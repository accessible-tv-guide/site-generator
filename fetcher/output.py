"""
Functions for assembling the JSON guide from channel and programme data.

This module encapsulates the logic for cleaning text, serialising
channels and programmes to JSON, and writing files atomically.
"""

import json
import os
import re
import unicodedata
from datetime import datetime
from pathlib import Path
from typing import List, Dict

__all__ = [
    "access_from_tags",
    "clean_text",
    "remove_control_characters",
    "build_json",
    "write_atomic",
]


def remove_control_characters(s: str) -> str:
    """Remove all control characters from the given string."""
    return "".join(ch for ch in s if unicodedata.category(ch)[0] != "C")


def clean_text(text: str) -> str:
    """Clean a piece of text for inclusion in the guide.

    This function removes control characters, feature tags (e.g. [AD], [HD])
    and season/episode annotations to improve readability.

    Args:
        text: The text to clean.

    Returns:
        The cleaned text.
    """
    text = remove_control_characters(text)
    # Remove feature tags such as [S], [S,SL], [AD], [HD]
    text = re.sub(r"\[[A-Z,]+\]", "", text)
    # Remove season/episode information like "(Ep 4/10)" or "S3 Ep5"
    text = re.sub(r"\(?[SE]?\d+\s?Ep\s?\d+[\d/]*\)?", "", text)
    return text.strip()


ACCESS_TAGS = {
    "AD": "audio_description",
    "S": "subtitles",
    "SL": "signed",
    "VS": "signed",
}


def access_from_tags(text: str) -> Dict[str, bool]:
    """Read access services from tags ending a description, like [S,AD] or (SL).

    Tags only ever say that a service is present, so absent ones are left out.
    """
    found = {}
    for tags in re.findall(r"[\[(]([A-Z]{1,2}(?:, ?[A-Z]{1,2})*)[\])](?=\s*(?:$|[\[(]))", text):
        for tag in re.split(", ?", tags):
            if tag in ACCESS_TAGS:
                found[ACCESS_TAGS[tag]] = True
    return found


def _safe_int(value) -> int:
    """Safely convert a value to a positive integer or return None."""
    try:
        i = int(value)
        return i if i > 0 else None
    except Exception:
        return None


def build_json(channels: List[Dict], programmes: List[Dict], tz) -> bytes:
    """Construct the JSON guide from channels and programmes.

    Channels and programmes are sorted deterministically to ensure stable
    output between runs. Programmes must already be deduplicated before
    calling this function. Every key is always present; unknown values are
    ``null``. In particular ``audio_description``, ``subtitles`` and ``signed``
    are ``true``, ``false`` or ``null``, where ``null`` means the source does
    not say.

    Args:
        channels: List of channel dictionaries as read from ``channels.json``.
        programmes: List of programme dictionaries produced by providers.
        tz: A timezone object (e.g. from ``pytz.timezone('Europe/London')``)
            used to format timestamps.

    Returns:
        The UTF-8 encoded JSON document.
    """
    guide = {
        "channels": [
            {
                "id": ch.get("xmltv_id"),
                "name": ch.get("name"),
                "lang": ch.get("lang"),
                "icon": ch.get("icon_url") or None,
                "source": ch.get("src"),
            }
            for ch in sorted(channels, key=lambda c: c.get("xmltv_id"))
        ],
        "programmes": [
            _programme_to_json(pr, tz)
            for pr in sorted(
                programmes,
                key=lambda p: (
                    p.get("channel") or "",
                    p.get("start") or 0,
                    p.get("stop") or 0,
                    p.get("title") or "",
                ),
            )
        ],
    }
    return (json.dumps(guide, ensure_ascii=False, indent=1) + "\n").encode("utf-8")


def _programme_to_json(pr: Dict, tz) -> Dict:
    """Convert a provider programme dictionary to its output form."""
    category = pr.get("category") or ""
    # Some channels have the tag but not the flag, so either counts as a yes.
    access = {**pr, **access_from_tags(pr.get("description") or "")}
    return {
        "channel": pr.get("channel"),
        "start": datetime.fromtimestamp(pr.get("start"), tz).isoformat(),
        "stop": datetime.fromtimestamp(pr.get("stop"), tz).isoformat(),
        "title": pr.get("title"),
        "description": clean_text(pr.get("description") or "") or None,
        "icon": pr.get("icon"),
        "premiere": bool(pr.get("premiere")),
        "season": _safe_int(pr.get("season")),
        "episode": _safe_int(pr.get("episode")),
        "categories": [c.strip() for c in category.split(",") if c.strip()],
        "genre": pr.get("genre") or None,
        "audio_description": access.get("audio_description"),
        "subtitles": access.get("subtitles"),
        "signed": access.get("signed"),
    }


def write_atomic(path: str, data: bytes) -> None:
    """Write data to a file atomically.

    Writes to a temporary file and then renames it into place. On POSIX
    systems the rename is atomic, ensuring readers never see a partially
    written file.

    Args:
        path: The destination file path.
        data: The data to write.
    """
    tmp_path = Path(f"{path}.tmp")
    with open(tmp_path, "wb") as f:
        f.write(data)
    os.replace(tmp_path, path)
