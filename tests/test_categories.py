import json
from collections import Counter
from pathlib import Path

from generator.guide import slug

ROOT = Path(__file__).resolve().parents[1]


def load(name):
    return json.loads((ROOT / name).read_text(encoding="utf-8"))[Path(name).stem]


def test_every_channel_is_in_exactly_one_category():
    known = {ch["xmltv_id"] for ch in load("channels.json")}
    listed = Counter(ch for cat in load("categories.json") for ch in cat["channels"])

    assert sorted(known - set(listed)) == [], "in channels.json but in no category"
    assert sorted(set(listed) - known) == [], "in a category but not in channels.json"
    assert sorted(ch for ch, n in listed.items() if n > 1) == [], "listed more than once"


def test_every_channel_has_its_own_file_name():
    # Category pages and the index page are in the same folder as the channels.
    named = load("channels.json") + load("categories.json") + [{"name": "index"}]
    names = Counter(slug(item["name"]) for item in named)
    assert sorted(name for name, n in names.items() if n > 1 or not name) == []
