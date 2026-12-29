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
