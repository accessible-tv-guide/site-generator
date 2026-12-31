import io
import json
import posixpath
import re
import runpy
from datetime import date, datetime
from pathlib import Path

import pytest
from docx import Document

from generator.build import generate_site
from generator.guide import UK, _programme_genres, build_guide, slug
from generator.render import FORMATS, WORDING, clock, render, render_index, sentence
from generator.site import INDEX_PAGES, channel_list, listing_pages

DAY = date(2026, 12, 25)
CATEGORIES = [
    {"id": "popular", "name": "Popular", "channels": ["b", "a"]},
    {"id": "other", "name": "Everything else", "channels": ["c"]},
    {"id": "radio", "name": "Radio", "channels": ["r"]},
]

GENRES = [
    {"id": "films", "name": "Films", "sky": ["6"], "freeview": ["1"]},
    {"id": "comedy", "name": "Comedy & fun", "sky": ["3.2"]},
    {"id": "other", "name": "Other programmes"},
]


def _programme(start, title, description=None, ad=None, channel="b", stop=None, genre=None):
    return {
        "channel": channel,
        "start": start,
        "stop": stop or start,
        "title": title,
        "description": description,
        "genre": genre,
        "audio_description": ad,
        "subtitles": True,
        "signed": False,
    }


@pytest.fixture
def epg():
    return {
        "updated": datetime(2026, 12, 25, 20, 29, tzinfo=UK),
        "channels": [
            {"id": "a", "name": "Zed", "source": "freeview"},
            {"id": "b", "name": "Alpha & Co", "source": "sky"},
            {"id": "c", "name": "Empty", "source": "sky"},
            {"id": "r", "name": "Station", "source": "rt"},
        ],
        "programmes": [
            _programme("2026-12-24T23:59:00+00:00", "Yesterday", stop="2026-12-25T00:00:00+00:00"),
            _programme("2026-12-25T10:30:00+00:00", "Morning", "Fun &quot;x&quot;", True, genre="3.2"),
            _programme("2026-12-25T13:30:00+00:00", "Q&A <live>", None, False, genre="6.4"),
            _programme("2026-12-26T00:00:00+00:00", "Tomorrow"),
            _programme("2026-12-25T00:00:00+00:00", "Night", "Late.", None, "a", genre="1"),
            _programme("2026-12-24T23:30:00+00:00", "Eve", "Old.", None, "a", "2026-12-25T00:10:00+00:00"),
            _programme("2026-12-25T09:00:00+00:00", "Songs", None, None, "r"),
        ],
    }


@pytest.fixture
def guide(epg):
    return build_guide(epg, CATEGORIES, GENRES, DAY)


@pytest.fixture
def pages(guide):
    return dict(listing_pages(guide))


@pytest.fixture
def tv_day(pages):
    return pages["tv/days/today"]


def test_build_guide_sorts_channels_and_selects_days(guide):
    popular, other = guide["categories"]
    assert [c["name"] for c in popular["channels"]] == ["Alpha & Co", "Zed"]
    assert [c["name"] for c in other["channels"]] == ["Empty"]
    assert [c["name"] for c in guide["stations"]] == ["Station"]
    assert guide["days"] == [DAY, date(2026, 12, 26)]
    assert [p["title"] for p in popular["channels"][0]["schedule"][DAY]] == [
        "Morning",
        "Q&A <live>",
    ]


def test_only_popular_channels_keep_the_listed_order(epg):
    categories = [
        {"id": "popular", "name": "Popular", "channels": ["a", "b"]},
        {"id": "other", "name": "Everything else", "channels": ["r", "c"]},
        {"id": "radio", "name": "Radio", "channels": []},
    ]
    popular, other = build_guide(epg, categories, GENRES, DAY)["categories"]
    assert [c["name"] for c in popular["channels"]] == ["Zed", "Alpha & Co"]
    assert [c["name"] for c in other["channels"]] == ["Empty", "Station"]


def test_days_stop_after_a_week(epg):
    epg["programmes"] = [_programme(f"2026-12-{d}T10:00:00+00:00", "X") for d in range(20, 32)]
    days = build_guide(epg, CATEGORIES, GENRES, date(2026, 12, 21))["days"]
    assert days == [date(2026, 12, d) for d in range(21, 28)]


def test_listing_pages(pages):
    def outline(sections):
        return [(str(s["heading"]), outline(s["sections"])) for s in sections]

    days = [("2026-12-25", []), ("2026-12-26", [])]
    described = {
        "tv/channels/popular-audio-described": [
            ("2026-12-25", [("Alpha & Co", [])]),
            ("2026-12-26", []),
        ],
        "tv/channels/everything-else-audio-described": days,
        "tv/channels/alpha-and-co-audio-described": days,
        "tv/channels/zed-audio-described": days,
        "tv/channels/empty-audio-described": days,
        "tv/days/today-audio-described": [("Popular", [("Alpha & Co", [])])],
        "tv/days/tomorrow-audio-described": [],
    }
    # Today and tomorrow are also at the name of their weekday.
    for name, weekday in [("today", "friday"), ("tomorrow", "saturday")]:
        for path in (f"tv/days/{name}", f"tv/days/{name}-audio-described", f"radio/days/{name}"):
            copy = pages.pop(path.replace(name, weekday))
            assert copy["sections"] == pages[path]["sections"]
            assert copy["file"] == pages[path]["file"].replace(name, weekday)
    # test_genre_pages checks these.
    pages = {path: page for path, page in pages.items() if not path.startswith("tv/genres/")}
    assert {path: outline(page["sections"]) for path, page in pages.items()} == {
        **described,
        "tv/channels/popular": [
            ("2026-12-25", [("Alpha & Co", []), ("Zed", [])]),
            ("2026-12-26", [("Alpha & Co", [])]),
        ],
        "tv/channels/everything-else": days,
        "tv/channels/alpha-and-co": days,
        "tv/channels/zed": days,
        "tv/channels/empty": days,
        "radio/stations/station": days,
        "tv/days/today": [("Popular", [("Alpha & Co", []), ("Zed", [])])],
        "tv/days/tomorrow": [("Popular", [("Alpha & Co", [])])],
        "radio/days/today": [("Station", [])],
        "radio/days/tomorrow": [],
    }


@pytest.mark.parametrize(
    "name, expected",
    [
        ("U&Drama+1", "u-and-drama-plus-1"),
        ("RTÉ One +1", "rte-one-plus-1"),
        ("That's 60s", "thats-60s"),
        ("ITV1 Central (East) HD", "itv1-central-east-hd"),
    ],
)
def test_slug(name, expected):
    assert slug(name) == expected


@pytest.mark.parametrize(
    "hour, minute, expected",
    [(0, 0, "12:00AM"), (10, 30, "10:30AM"), (12, 5, "12:05PM"), (13, 30, "1:30PM")],
)
def test_clock(hour, minute, expected):
    assert clock(datetime(2026, 1, 1, hour, minute)) == expected


@pytest.mark.parametrize(
    "text, expected",
    [("Hi", "Hi."), ("Hi.", "Hi."), ("(Hi!)", "(Hi!)"), ("Hi [2024]", "Hi [2024].")],
)
def test_sentence(text, expected):
    assert sentence(text) == expected


def test_programme_crossing_midnight_is_on_both_days():
    epg = {
        "updated": None,
        "channels": [{"id": "b", "name": "B", "source": "sky"}],
        "programmes": [
            _programme("2026-12-25T23:30:00+00:00", "Late", stop="2026-12-26T00:30:00+00:00")
        ],
    }
    guide = build_guide(epg, CATEGORIES, GENRES, DAY)
    assert set(guide["categories"][0]["channels"][0]["schedule"]) == {DAY, date(2026, 12, 26)}
    assert guide["days"] == [DAY]


def test_txt(tv_day):
    assert render(tv_day, "txt").decode() == (
        "TV guide for Friday 25 December 2026\n"
        "Last updated: Friday 25 December 2026 at 8:29PM\n"
        "\n"
        "Popular\n"
        "\n"
        "Alpha & Co\n"
        "---\n"
        '10:30AM: Morning. Fun "x". Audio description and subtitles available.\n'
        "1:30PM: Q&A <live>. No description available. Subtitles available.\n"
        "\n"
        "----------------------------------------\n"
        "\n"
        "Zed\n"
        "---\n"
        "11:30PM the day before: Eve. Old. Subtitles available. Audio description not known.\n"
        "12:00AM: Night. Late. Subtitles available. Audio description not known.\n"
    )


@pytest.mark.parametrize(
    "values, expected",
    [
        ((True, True, True), " Audio description, subtitles and signing available."),
        ((False, False, True), " Signing available."),
        ((False, False, False), ""),
        ((None, None, None), " Audio description, subtitles and signing not known."),
    ],
)
def test_txt_access_services(tv_day, values, expected):
    programme = tv_day["sections"][0]["sections"][0]["programmes"][0]
    programme.update(zip(("audio_description", "subtitles", "signed"), values))
    line = render(tv_day, "txt").decode().splitlines()[7]
    assert line == '10:30AM: Morning. Fun "x".' + expected


def test_html(tv_day):
    page = render(tv_day, "html").decode()
    assert page.startswith("<!DOCTYPE html>")
    assert "<p>Last updated: Friday 25 December 2026 at 8:29PM</p>" in page
    assert "<title>TV guide for Friday 25 December 2026</title>" in page
    assert '<h2 class="group">Popular</h2>' in page
    assert "<h3>Alpha &amp; Co</h3>" in page
    assert page.count('<ul role="list">') - 1 == page.count("<h3>") == 2  # one list is the links back
    assert page.count("<li>") == 4 + 3 + 2  # programmes, links to other versions, and links back
    assert '<a href="today.docx">' in page
    assert '<p class="programme">1:30PM: Q&amp;A &lt;live&gt; </p>' in page
    assert '<p class="programme">11:30PM the day before: Eve </p>' in page
    assert '<p class="available">Audio description and subtitles available.</p>' in page
    assert page.count('<p class="not_known">Audio description not known.</p>') == 2


def test_docx(tv_day):
    doc = Document(io.BytesIO(render(tv_day, "docx")))
    paragraphs = [(p.style.name, p.text) for p in doc.paragraphs if p.text]
    assert paragraphs == [
        ("Heading 1", "TV guide for Friday 25 December 2026"),
        ("Normal", "Last updated: Friday 25 December 2026 at 8:29PM"),
        ("Heading 2", "Popular"),
        ("Heading 3", "Alpha & Co"),
        (
            "List Bullet",
            '10:30AM: Morning\nFun "x"\nAudio description and subtitles available.',
        ),
        (
            "List Bullet",
            "1:30PM: Q&A <live>\nNo description available.\nSubtitles available.",
        ),
        ("Heading 3", "Zed"),
        (
            "List Bullet",
            "11:30PM the day before: Eve\nOld.\nSubtitles available.\nAudio description not known.",
        ),
        (
            "List Bullet",
            "12:00AM: Night\nLate.\nSubtitles available.\nAudio description not known.",
        ),
    ]
    assert not doc.tables
    lists = [
        p._p.pPr.numPr.numId.val for p in doc.paragraphs if p.style.name == "List Bullet"
    ]
    assert lists[0] == lists[1] != lists[2] == lists[3]


def test_channel_page_headings_are_days(pages):
    page = pages["tv/channels/zed"]
    html = render(page, "html").decode()
    assert "<h1>Zed listings</h1>" in html
    assert "<h2>Today, Friday 25 December 2026</h2>" in html
    assert "<h2>Tomorrow, Saturday 26 December 2026</h2>\n<p class=\"nothing\">No programmes" in html
    assert render(page, "txt").decode().endswith(
        "----------------------------------------\n"
        "\n"
        "Tomorrow, Saturday 26 December 2026\n"
        "---\n"
        "No programmes listed.\n"
    )
    doc = Document(io.BytesIO(render(page, "docx")))
    assert [p.text for p in doc.paragraphs if p.style.name != "List Bullet"] == [
        "Zed listings",
        "Last updated: Friday 25 December 2026 at 8:29PM",
        "Today, Friday 25 December 2026",
        "Tomorrow, Saturday 26 December 2026",
        "No programmes listed.",
    ]


def test_days_after_tomorrow_are_weekdays(epg):
    epg["programmes"].append(_programme("2026-12-27T10:00:00+00:00", "X"))
    page = render_index("tv/days/index.html", build_guide(epg, CATEGORIES, GENRES, DAY)).decode()
    assert '<a href="sunday.html">Sunday 27 December 2026</a>' in page


def test_generate_site(epg, tmp_path):
    del epg["updated"]
    (tmp_path / "epg.json").write_text(json.dumps(epg))
    (tmp_path / "categories.json").write_text(json.dumps({"categories": CATEGORIES}))
    (tmp_path / "genres.json").write_text(json.dumps({"genres": GENRES}))
    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "old.html").touch()

    def generate():
        generate_site(tmp_path / "epg.json", tmp_path / "categories.json", tmp_path / "genres.json", dist, DAY)

    generate()
    files = {str(f.relative_to(dist)) for f in dist.rglob("*") if f.is_file()}
    listings = [path for path, _ in listing_pages(build_guide({**epg, "updated": None}, CATEGORIES, GENRES, DAY))]
    assert files == {*INDEX_PAGES, *(f"{path}.{fmt}" for path in listings for fmt in FORMATS)} | {
        "channels.json",
        "wording.json",
    }
    assert json.loads((dist / "wording.json").read_text(encoding="utf-8")) == WORDING
    for channel in json.loads((dist / "channels.json").read_text(encoding="utf-8")):
        assert json.loads((dist / f"{channel['path']}.json").read_text())["id"] == channel["id"]

    linked = {"index.html"}
    for page in dist.rglob("*.html"):
        text = page.read_text(encoding="utf-8")
        assert text.count("<footer>") == 1 and text.index("</main>") < text.index("<footer>")
        # The links back are left out, or every page above another would count as linked.
        # test_links_home_and_back checks them.
        text = re.sub(r"<nav>.*?</nav>", "", text, flags=re.S)
        for link in re.findall(r'href="(.*?)"', text):
            if link.startswith(("https:", "mailto:")):
                continue
            linked.add(str((page.parent / link).relative_to(dist)))
    # The weekday pages of today and tomorrow are for links from elsewhere.
    unlinked = {f for f in files - linked if not f.endswith(".json")}
    unlinked -= {f for f in unlinked if re.search(r"days/(friday|saturday)\b", f)}
    assert linked <= files and not unlinked, "a broken link, or a page nothing links to"

    # An error, here two channels with the same file name, keeps the old site.
    epg["channels"][0]["name"] = "Alpha and Co"
    (tmp_path / "epg.json").write_text(json.dumps(epg))
    with pytest.raises(FileExistsError):
        generate()
    assert {str(f.relative_to(dist)) for f in dist.rglob("*") if f.is_file()} == files


def test_json(tv_day):
    page = json.loads(render(tv_day, "json"))
    assert list(page) == ["title", "updated", "sections"]
    assert page["title"] == "TV guide for Friday 25 December 2026"
    assert page["updated"] == "2026-12-25T20:29:00+00:00"
    (popular,) = page["sections"]
    assert popular["heading"] == "Popular"
    assert [c["heading"] for c in popular["sections"]] == ["Alpha & Co", "Zed"]
    assert popular["sections"][1]["programmes"][0] == {
        "start": "2026-12-24T23:30:00+00:00",
        "stop": "2026-12-25T00:10:00+00:00",
        "title": "Eve",
        "description": "Old.",
        "audio_description": None,
        "subtitles": True,
        "signed": False,
    }


def test_stop_times_are_only_in_the_json(tv_day):
    """Eve stops at 12:10AM, and nothing else has that time."""
    assert "T00:10:00" in render(tv_day, "json").decode()
    doc = Document(io.BytesIO(render(tv_day, "docx")))
    shown = [render(tv_day, "html").decode(), render(tv_day, "txt").decode()]
    for text in shown + ["\n".join(p.text for p in doc.paragraphs)]:
        assert "Eve" in text and "12:10" not in text and "00:10" not in text


@pytest.mark.parametrize("path", ["radio/days/today", "radio/stations/station"])
def test_radio_has_no_access_services(pages, path):
    page = pages[path]
    assert b"9:00AM: Songs. No description available.\n" in render(page, "txt")
    assert json.loads(render(page, "json"))["sections"][0]["programmes"] == [
        {"start": "2026-12-25T09:00:00+00:00", "stop": "2026-12-25T09:00:00+00:00", "title": "Songs", "description": None}
    ]
    html = render(page, "html").decode()
    assert 'class="available"' not in html and 'class="not_known"' not in html
    doc = Document(io.BytesIO(render(page, "docx")))
    assert "9:00AM: Songs\nNo description available." in [p.text for p in doc.paragraphs]


def test_links_home_and_back(guide, pages):
    html = {name: render_index(name, guide).decode() for name in INDEX_PAGES}
    html |= {f"{path}.html": render(page, "html").decode() for path, page in pages.items()}

    def title(name):
        return re.search(r"<h1>(.*?)</h1>", html[name])[1]

    for name, text in html.items():
        if name == "index.html":
            assert "<nav>" not in text
            continue
        nav = re.search(r"<body>\s*<nav>(.*?)</nav>\s*<main>", text, re.S)[1]
        links = [
            (posixpath.normpath(posixpath.join(posixpath.dirname(name), link)), words)
            for link, words in re.findall(r'<a href="(.*?)">(.*?)</a>', nav)
        ]
        folder = posixpath.dirname(name)
        if name.endswith("/index.html"):
            folder = posixpath.dirname(folder)
        expected = [("index.html", "Home")]
        if folder:  # otherwise the page is one level below the home page
            back = f"{folder}/index.html"
            expected.append((back, f"Back to {title(back)}"))
        assert links == expected, name


ONLY_DESCRIBED = '<li><a href="{}-audio-described.html">Only show audio described programmes</a></li>\n</ul>'
SHOW_ALL = '<li><a href="{}.html">Show all programmes</a></li>\n</ul>'


@pytest.mark.parametrize("path", ["tv/days/today", "tv/channels/zed", "tv/channels/empty", "tv/channels/popular"])
def test_the_two_versions_link_to_each_other(pages, path):
    name = path.rsplit("/", 1)[-1]
    plain = '<li><a href="{}.txt">Plain text version</a></li>\n'
    full = render(pages[path], "html").decode()
    assert plain.format(name) + ONLY_DESCRIBED.format(name) in full
    assert "Show all programmes" not in full
    described = render(pages[path + "-audio-described"], "html").decode()
    assert plain.format(name + "-audio-described") + SHOW_ALL.format(name) in described
    assert f'<a href="{name}-audio-described.docx">Word version</a>' in described
    assert "Only show audio described programmes" not in described


@pytest.mark.parametrize("path", ["radio/days/today", "radio/stations/station"])
def test_radio_pages_have_one_version(pages, path):
    assert path + "-audio-described" not in pages
    assert "audio described" not in render(pages[path], "html").decode()


def test_audio_described_day(pages):
    page = pages["tv/days/today-audio-described"]
    note = (
        "Some programmes on Zed are not listed, because it is not known whether they are audio "
        "described."
    )
    title = "Audio described TV guide for Friday 25 December 2026"
    assert render(page, "txt").decode() == (
        f"{title}\n"
        "Last updated: Friday 25 December 2026 at 8:29PM\n"
        f"{note}\n"
        "\n"
        "Popular\n"
        "\n"
        "Alpha & Co\n"
        "---\n"
        '10:30AM: Morning. Fun "x". Audio description and subtitles available.\n'
    )
    html = render(page, "html").decode()
    assert f"<title>{title}</title>" in html and f"<h1>{title}</h1>" in html
    assert f"</ul>\n<p>{note}</p>" in html
    assert html.count('<p class="programme">') == 1 and "Zed</h3>" not in html
    doc = Document(io.BytesIO(render(page, "docx")))
    assert [p.text for p in doc.paragraphs] == [
        title,
        "Last updated: Friday 25 December 2026 at 8:29PM",
        note,
        "Popular",
        "Alpha & Co",
        '10:30AM: Morning\nFun "x"\nAudio description and subtitles available.',
    ]
    content = json.loads(render(page, "json"))
    assert content["title"] == title and content["note"] == note
    ((channel,),) = [s["sections"] for s in content["sections"]]
    assert [p["title"] for p in channel["programmes"]] == ["Morning"]


def test_audio_described_category(pages):
    page = pages["tv/channels/popular-audio-described"]
    title = "Popular: audio described programmes on all channels"
    note = (
        "Some programmes on Alpha & Co and Zed are not listed, because it is not known whether they "
        "are audio described."
    )
    empty = "No audio described programmes listed."
    text = render(page, "txt").decode()
    assert text.startswith(f"{title}\n") and note in text
    assert text.endswith(f"Tomorrow, Saturday 26 December 2026\n---\n{empty}\n")
    html = render(page, "html").decode()
    assert f"<h1>{title}</h1>" in html and html.count('<p class="programme">') == 1
    doc = Document(io.BytesIO(render(page, "docx")))
    assert [p.text for p in doc.paragraphs] == [
        title,
        "Last updated: Friday 25 December 2026 at 8:29PM",
        note,
        "Today, Friday 25 December 2026",
        "Alpha & Co",
        '10:30AM: Morning\nFun "x"\nAudio description and subtitles available.',
        "Tomorrow, Saturday 26 December 2026",
        empty,
    ]
    assert json.loads(render(page, "json"))["title"] == title


def test_audio_described_channel_with_nothing_known(pages):
    page = pages["tv/channels/zed-audio-described"]
    empty = "No audio described programmes listed."
    text = render(page, "txt").decode()
    assert text.startswith("Zed audio described listings\n")
    assert "Some programmes on Zed are not listed" in text
    assert text.count(empty) == 2 and "Night" not in text
    assert render(page, "html").decode().count(f'<p class="nothing">{empty}</p>') == 2
    doc = Document(io.BytesIO(render(page, "docx")))
    assert [p.text for p in doc.paragraphs].count(empty) == 2


def test_no_note_when_the_source_says_there_is_none(pages):
    page = pages["tv/channels/alpha-and-co-audio-described"]
    assert page["not_known"] == ["Alpha & Co"]  # because of the programme on the second day
    page = pages["tv/channels/empty-audio-described"]
    assert page["not_known"] == []
    for fmt in ("txt", "html", "json"):
        assert b"not known" not in render(page, fmt)
    doc = Document(io.BytesIO(render(page, "docx")))
    assert "not known" not in "".join(p.text for p in doc.paragraphs)


def test_page_without_sections_says_so(pages):
    for path, text in [
        ("tv/days/tomorrow-audio-described", "No audio described programmes listed."),
        ("radio/days/tomorrow", "No programmes listed."),
    ]:
        assert render(pages[path], "txt").decode().endswith(f"\n\n{text}\n")
        assert f"<p>{text}</p>" in render(pages[path], "html").decode()
        assert Document(io.BytesIO(render(pages[path], "docx"))).paragraphs[-1].text == text


def test_note_names_every_channel(pages):
    page = {**pages["tv/channels/zed-audio-described"], "not_known": ["A & B", "C", "D"]}
    assert "<p>Some programmes on A &amp; B, C and D are not" in render(page, "html").decode()
    assert "Some programmes on A & B, C and D are not" in render(page, "txt").decode()


def test_audio_described_programme_crossing_midnight_is_on_both_days(epg):
    late = _programme("2026-12-25T23:30:00+00:00", "Late", None, True, "b", "2026-12-26T00:30:00+00:00")
    epg["programmes"].append(late)
    pages = dict(listing_pages(build_guide(epg, CATEGORIES, GENRES, DAY)))
    assert b"11:30PM: Late" in render(pages["tv/days/today-audio-described"], "txt")
    assert b"11:30PM the day before: Late" in render(pages["tv/days/tomorrow-audio-described"], "txt")


def test_channel_list_is_in_the_order_of_the_guide(guide):
    assert channel_list(guide) == [
        {"id": "b", "name": "Alpha & Co", "type": "tv", "path": "tv/channels/alpha-and-co"},
        {"id": "a", "name": "Zed", "type": "tv", "path": "tv/channels/zed"},
        {"id": "c", "name": "Empty", "type": "tv", "path": "tv/channels/empty"},
        {"id": "r", "name": "Station", "type": "radio", "path": "radio/stations/station"},
    ]


def test_channel_json_has_what_the_favourites_need(pages):
    page = json.loads(render(pages["tv/channels/zed"], "json"))
    assert page["id"] == "a"
    assert [s["date"] for s in page["sections"]] == ["2026-12-25", "2026-12-26"]


@pytest.mark.parametrize(
    "path, buttons",
    [
        ("tv/days/today", ["b", "a"]),
        ("tv/days/today-audio-described", ["b"]),
        ("radio/days/today", ["r"]),
        ("tv/channels/popular", []),
        ("tv/channels/zed", ["a"]),
        ("tv/channels/zed-audio-described", ["a"]),
        ("radio/stations/station", ["r"]),
    ],
)
def test_favourite_buttons_on_listing_pages(pages, path, buttons):
    html = render(pages[path], "html").decode()
    assert re.findall(r'<button .*?data-channel="(.*?)"', html) == buttons
    assert html.count("<script>") == bool(buttons)
    if len(re.findall("<h1>.* listings</h1>", html)):
        assert re.search(r"</p>\n<div class=\"actions\"><button .*</button></div>\n<ul", html)
    elif buttons:
        assert re.search(r"</h[23]>\n<div class=\"actions\"><button .*</button></div>\n<ul", html)


def test_names_are_escaped_once(pages):
    html = render(pages["tv/days/today"], "html").decode()
    assert ">Add Alpha &amp; Co to favourites</button>" in html
    page = {**pages["tv/channels/zed-audio-described"], "not_known": ["Alpha & Co", "Zed"]}
    assert "Some programmes on Alpha &amp; Co and Zed are not" in render(page, "html").decode()


def _titles(page):
    return [
        (str(day["heading"]), ch["heading"], [p["title"] for p in ch["programmes"]])
        for day in page["sections"]
        for ch in day["sections"]
    ]


def test_genre_pages(pages):
    # A sub-genre without an entry of its own is in the main genre. "1" is only films on Freeview.
    assert _titles(pages["tv/genres/films"]) == [
        ("2026-12-25", "Alpha & Co", ["Q&A <live>"]),
        ("2026-12-25", "Zed", ["Night"]),
    ]
    assert _titles(pages["tv/genres/comedy-and-fun"]) == [("2026-12-25", "Alpha & Co", ["Morning"])]
    # Programmes with no genre, and radio, are on no genre page.
    assert {path for path in pages if path.startswith("tv/genres/")} == {
        f"tv/genres/{name}{end}" for name in ("films", "comedy-and-fun") for end in ("", "-audio-described")
    }
    assert _titles(pages["tv/genres/films-audio-described"]) == []
    assert pages["tv/genres/films-audio-described"]["not_known"] == ["Zed"]


def test_genres_are_sorted_by_name(guide):
    page = render_index("tv/genres/index.html", guide).decode()
    main = page[page.index("<main>") :]
    assert re.findall(r'<li><a href="(.*?)"', main) == ["comedy-and-fun.html", "films.html"]


def test_genre_page_headings(pages):
    html = render(pages["tv/genres/films"], "html").decode()
    assert "<h1>Films: TV listings</h1>" in html
    headings = re.findall(r"<h([23]).*?>(.*?)</h", html)
    assert headings[:3] == [("2", "Today, Friday 25 December 2026"), ("3", "Alpha &amp; Co"), ("3", "Zed")]


def test_genre_is_not_published(pages):
    assert '"genre"' not in render(pages["tv/genres/films"], "json").decode()


RULES = [
    {"id": "films", "sky": ["6"], "freeview": ["1"], "exact_titles": ["Away"], "long_on_channels": ["old"]},
    {"id": "fun", "sky": ["3"], "freeview": ["3", "old:5"], "titles": ["Gogglebox", "A League of Their Own"]},
    {"id": "soaps", "sky": ["3.7"]},
    {"id": "factual", "sky": ["5"]},
    {"id": "shopping", "channels": ["shop"]},
    {"id": "other", "titles": ["Off Air"]},
]


@pytest.mark.parametrize(
    "channel, title, code, expected",
    [
        ("sky", "Gogglebox", "5", "fun"),
        ("sky", "New: Gogglebox 2026", "5", "fun"),
        ("sky", "Goggleboxers", "5", "factual"),
        ("sky", "A League Of Their Own", "6.4", "films"),  # not the series
        ("sky", "FILM: Gogglebox", "3.4", "films"),
        ("free", "Away", None, "films"),
        ("free", "Away", "3", "films"),
        ("free", "Away Days", "3", "fun"),
        ("sky", "Away", "5", "factual"),
        ("sky", "Away", None, "films"),
        ("shop", "Kitchen Hour", "3", "shopping"),
        ("free", "New: Emmerdale", "3", "soaps"),  # what Sky uses most
        ("free", "Emmerdale", "1", "films"),
        ("free", "Not on Sky", "3", "fun"),
        ("free", "Not on Sky", None, "other"),
        ("sky", "Emmerdale", None, "soaps"),
        ("sky", "Emmerdale", "5", "factual"),  # Sky's own codes are kept
        ("old", "Long", None, "films"),
        ("old", "Short", None, "other"),
        ("free", "Long", None, "other"),
        ("old", "Long", "5", "fun"),  # what 5 means on that channel
        ("radio", "Emmerdale", None, None),
        ("sky", "Off Air", "3.7", None),
    ],
)
def test_genre_rules(channel, title, code, expected):
    hours = 2 if title == "Long" else 1
    times = {"start": "2026-12-25T10:00:00+00:00", "stop": f"2026-12-25T{10 + hours}:00:00+00:00"}
    soap = {"channel": "sky", "title": "Emmerdale", "genre": "3.7"}
    epg = {
        "channels": [
            {"id": "sky", "source": "sky"},
            {"id": "free", "source": "freeview"},
            {"id": "shop", "source": "freeview"},
            {"id": "old", "source": "freeview"},
            {"id": "radio", "source": "rt"},
        ],
        "programmes": [{"channel": channel, "title": title, "genre": code, **times}, soap, soap],
    }
    assert _programme_genres(epg, RULES, {"radio"})[0] == expected


GENRE_NOTE = WORDING["genre_note"]


def test_genre_pages_have_a_note(pages):
    films, described = pages["tv/genres/films"], pages["tv/genres/films-audio-described"]
    assert f"<p>{GENRE_NOTE}</p>" in render(films, "html").decode()
    assert json.loads(render(films, "json"))["note"] == GENRE_NOTE
    both = GENRE_NOTE + " Some programmes on Zed are not listed"
    assert both in render(described, "html").decode()
    assert both in render(described, "txt").decode()
    text = "\n".join(p.text for p in Document(io.BytesIO(render(described, "docx"))).paragraphs)
    assert both in text
    assert GENRE_NOTE not in render(pages["tv/channels/popular"], "txt").decode()


def test_regional_channels_are_not_on_genre_pages(epg):
    categories = [
        {"id": "popular", "name": "Popular", "channels": ["b"]},
        {"id": "regional", "name": "Regional", "channels": ["a"]},
        {"id": "radio", "name": "Radio", "channels": ["r"]},
    ]
    pages = dict(listing_pages(build_guide(epg, categories, GENRES, DAY)))
    assert _titles(pages["tv/genres/films"]) == [("2026-12-25", "Alpha & Co", ["Q&A <live>"])]
    assert pages["tv/genres/films-audio-described"]["not_known"] == []
    assert "Zed" in render(pages["tv/days/today"], "txt").decode()


def test_programmes_without_a_genre_are_logged(epg, caplog):
    genres = [*GENRES[:2], {**GENRES[2], "titles": ["Tomorrow"]}]
    build_guide(epg, CATEGORIES, genres, DAY)
    # "Tomorrow" is known not to be a programme, and "Songs" is on the radio.
    assert caplog.messages == ["No genre, so on no genre page: Eve; Yesterday"]


def _source_check(programmes):
    genres = [
        {"id": "sport", "name": "Sport", "sky": ["7"], "freeview": ["4"], "channels": ["b"]},
        {"id": "other", "name": "No page"},
    ]
    epg = {
        "updated": None,
        "channels": [
            {"id": "a", "name": "A", "source": "freeview"},
            {"id": "b", "name": "B", "source": "sky"},
            {"id": "c", "name": "C", "source": "sky"},
        ],
        "programmes": [
            _programme("2026-12-25T10:00:00+00:00", f"P{n}", channel=channel, genre=genre)
            for n, (channel, genre) in enumerate(programmes)
        ],
    }
    return build_guide(epg, CATEGORIES, genres, DAY)["problems"]


@pytest.mark.parametrize(
    "programmes, expected",
    [
        ([("a", "4")] * 9 + [("a", None)] + [("b", "7")] * 8 + [("b", None)] * 2, []),
        ([("b", "7")] * 5, ["There are no programmes from freeview."]),
        ([("a", "4")] * 8 + [("a", None)] * 2 + [("b", "7")] * 50,
         ["2 of 10 programmes from freeview have no genre."]),
        ([("a", "4"), ("c", None), ("c", "7")], ["1 of 2 programmes from sky have no genre."]),
        ([("a", "4")] + [("b", "7")] * 7 + [("b", "6")] * 3,
         ["Only 7 of 10 programmes on Sky's sport channels have a sport code."]),
    ],
)
def test_source_problems(programmes, expected):
    assert _source_check(programmes) == expected


@pytest.mark.parametrize("genre, status", [("3.2", None), (None, 1)])
def test_main_exits_with_1_after_writing_the_site(epg, tmp_path, monkeypatch, capsys, genre, status):
    del epg["updated"]
    epg["programmes"] = [
        _programme("2026-12-25T10:00:00+00:00", "Show", channel=channel, genre=genre)
        for channel in ("a", "b", "r")
    ]
    genres = [{**GENRES[1], "freeview": ["3.2"]}, GENRES[2]]
    for name, content in [
        ("epg", epg), ("categories", {"categories": CATEGORIES}), ("genres", {"genres": genres})
    ]:
        (tmp_path / f"{name}.json").write_text(json.dumps(content))
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("sys.argv", ["main.py", "--use-existing", "--date", str(DAY)])
    main = Path(__file__).resolve().parents[1] / "main.py"
    if status is None:
        runpy.run_path(str(main), run_name="__main__")
    else:
        with pytest.raises(SystemExit) as exit:
            runpy.run_path(str(main), run_name="__main__")
        # A message, which Python prints before exiting with 1.
        assert exit.value.code.startswith("The website was written, but a source may be broken.")
    assert (tmp_path / "dist" / "index.html").exists()
