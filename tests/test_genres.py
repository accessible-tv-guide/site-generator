import json
from collections import Counter
from pathlib import Path

from generator.guide import OTHER_GENRE, load_genres, slug

ROOT = Path(__file__).resolve().parents[1]
GENRES = load_genres(ROOT / "genres.json")


def test_each_code_is_in_one_genre():
    codes = Counter((src, code) for g in GENRES for src in ("sky", "freeview", "rt") for code in g[src])
    assert [code for code, n in codes.items() if n > 1] == []


def test_genres_have_their_own_file_names():
    names = Counter(slug(g["name"]) for g in GENRES + [{"name": "index"}])
    assert [name for name, n in names.items() if n > 1 or not name] == []


def test_there_is_a_genre_for_everything_else():
    assert OTHER_GENRE in {g["id"] for g in GENRES}


def test_channels_and_titles_are_listed_once_and_exist():
    for key in ("channels", "titles", "exact_titles", "long_on_channels"):
        listed = Counter(item for g in GENRES for item in g.get(key, []))
        assert [item for item, n in listed.items() if n > 1] == []
    channels = json.loads((ROOT / "channels.json").read_text(encoding="utf-8"))["channels"]
    known = {ch["xmltv_id"] for ch in channels}
    used = {c for g in GENRES for key in ("channels", "long_on_channels") for c in g.get(key, [])}
    # Codes for one channel, like "TG4.ie:3.8".
    used |= {c.split(":")[0] for g in GENRES for src in ("sky", "freeview") for c in g[src] if ":" in c}
    assert used <= known
