import io
import json
import re
from datetime import date, datetime

import pytest
from docx import Document

from generator.build import generate_site
from generator.guide import UK, build_guide, slug
from generator.render import FORMATS, clock, render, render_index, sentence
from generator.site import INDEX_PAGES, listing_pages

DAY = date(2026, 12, 25)
CATEGORIES = [
    {"id": "popular", "name": "Popular", "channels": ["a", "b"]},
    {"id": "other", "name": "Everything else", "channels": ["c"]},
    {"id": "radio", "name": "Radio", "channels": ["r"]},
]


def _programme(start, title, description=None, ad=None, channel="b", stop=None):
    return {
        "channel": channel,
        "start": start,
        "stop": stop or start,
        "title": title,
        "description": description,
        "audio_description": ad,
        "subtitles": True,
        "signed": False,
    }


@pytest.fixture
def epg():
    return {
        "updated": datetime(2026, 12, 25, 20, 29, tzinfo=UK),
        "channels": [
            {"id": "a", "name": "Zed"},
            {"id": "b", "name": "Alpha & Co"},
            {"id": "c", "name": "Empty"},
            {"id": "r", "name": "Station"},
        ],
        "programmes": [
            _programme("2026-12-24T23:59:00+00:00", "Yesterday", stop="2026-12-25T00:00:00+00:00"),
            _programme("2026-12-25T10:30:00+00:00", "Morning", "Fun &quot;x&quot;", True),
            _programme("2026-12-25T13:30:00+00:00", "Q&A <live>", None, False),
            _programme("2026-12-26T00:00:00+00:00", "Tomorrow"),
            _programme("2026-12-25T00:00:00+00:00", "Night", "Late.", None, "a"),
            _programme("2026-12-24T23:30:00+00:00", "Eve", "Old.", None, "a", "2026-12-25T00:10:00+00:00"),
            _programme("2026-12-25T09:00:00+00:00", "Songs", None, None, "r"),
        ],
    }


@pytest.fixture
def guide(epg):
    return build_guide(epg, CATEGORIES, DAY)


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


def test_days_stop_after_a_week(epg):
    epg["programmes"] = [_programme(f"2026-12-{d}T10:00:00+00:00", "X") for d in range(20, 32)]
    days = build_guide(epg, CATEGORIES, date(2026, 12, 21))["days"]
    assert days == [date(2026, 12, d) for d in range(21, 28)]


def test_listing_pages(pages):
    def outline(sections):
        return [(str(s["heading"]), outline(s["sections"])) for s in sections]

    days = [("2026-12-25", []), ("2026-12-26", [])]
    assert {path: outline(page["sections"]) for path, page in pages.items()} == {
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
        "channels": [{"id": "b", "name": "B"}],
        "programmes": [
            _programme("2026-12-25T23:30:00+00:00", "Late", stop="2026-12-26T00:30:00+00:00")
        ],
    }
    guide = build_guide(epg, CATEGORIES, DAY)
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
    assert page.count('<ul role="list">') == page.count("<h3>") == 2
    assert page.count("<li>") == 4 + 2  # programmes, and links to the other formats
    assert '<a href="today.docx">' in page
    assert '<p class="programme">1:30PM: Q&amp;A &lt;live&gt;</p>' in page
    assert '<p class="programme">11:30PM the day before: Eve</p>' in page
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
    page = render_index("tv/days/index.html", build_guide(epg, CATEGORIES, DAY)).decode()
    assert '<a href="sunday.html">Sunday 27 December 2026</a>' in page


def test_generate_site(epg, tmp_path):
    del epg["updated"]
    (tmp_path / "epg.json").write_text(json.dumps(epg))
    (tmp_path / "categories.json").write_text(json.dumps({"categories": CATEGORIES}))
    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "old.html").touch()

    def generate():
        generate_site(tmp_path / "epg.json", tmp_path / "categories.json", dist, DAY)

    generate()
    files = {str(f.relative_to(dist)) for f in dist.rglob("*") if f.is_file()}
    listings = [path for path, _ in listing_pages(build_guide({**epg, "updated": None}, CATEGORIES, DAY))]
    assert files == {*INDEX_PAGES, *(f"{path}.{fmt}" for path in listings for fmt in FORMATS)}

    linked = {"index.html"}
    for page in dist.rglob("*.html"):
        text = page.read_text(encoding="utf-8")
        assert text.count("<footer>") == 1 and text.index("</main>") < text.index("<footer>")
        for link in re.findall(r'href="(.*?)"', text):
            linked.add(str((page.parent / link).relative_to(dist)))
    assert linked == {f for f in files if not f.endswith(".json")}, "a broken link, or a page nothing links to"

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
        "title": "Eve",
        "description": "Old.",
        "audio_description": None,
        "subtitles": True,
        "signed": False,
    }


@pytest.mark.parametrize("path", ["radio/days/today", "radio/stations/station"])
def test_radio_has_no_access_services(pages, path):
    page = pages[path]
    assert b"9:00AM: Songs. No description available.\n" in render(page, "txt")
    assert json.loads(render(page, "json"))["sections"][0]["programmes"] == [
        {"start": "2026-12-25T09:00:00+00:00", "title": "Songs", "description": None}
    ]
    html = render(page, "html").decode()
    assert 'class="available"' not in html and 'class="not_known"' not in html
    doc = Document(io.BytesIO(render(page, "docx")))
    assert "9:00AM: Songs\nNo description available." in [p.text for p in doc.paragraphs]
