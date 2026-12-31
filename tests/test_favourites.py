"""
The favourites, in real browsers. WebKit is the engine of Safari.

These need Playwright and its browsers. Any browser that cannot start is skipped:

    .venv/bin/python -m playwright install --with-deps chromium firefox webkit
"""

import json
import threading
from datetime import datetime, timedelta
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

import pytest

from generator.build import generate_site
from generator.guide import UK

playwright = pytest.importorskip("playwright.sync_api")
expect = playwright.expect

DAY = datetime(2026, 12, 25, tzinfo=UK).date()
NOON = "2026-12-25T12:00:00Z"
CATEGORIES = [
    {"id": "popular", "name": "Popular", "channels": ["b", "a"]},
    {"id": "other", "name": "Everything else", "channels": ["c", "n"]},
    {"id": "radio", "name": "Radio", "channels": ["r"]},
]
NAMES = {"a": "Zed", "b": "Alpha & <Co>", "c": "Empty", "n": "Unknown", "r": "Station"}


def _programme(channel, start, minutes, title, description=None, services=(None, None, None)):
    start = datetime.fromisoformat(start).replace(tzinfo=UK)
    return {
        "channel": channel,
        "start": start.isoformat(),
        "stop": (start + timedelta(minutes=minutes)).isoformat(),
        "title": title,
        "description": description,
        "genre": None,
        **dict(zip(("audio_description", "subtitles", "signed"), services)),
    }


PROGRAMMES = [
    _programme("b", "2026-12-24T23:30", 60, "Eve", "Old.", (True, True, True)),
    _programme("b", "2026-12-25T00:30", 60, "Q&A <b>live</b>", None, (False, True, False)),
    _programme("b", "2026-12-25T12:05", 60, "Lunch", "Food.", (True, None, False)),
    _programme("b", "2026-12-26T13:30", 60, "Boxing", "Sport.", (False, False, False)),
    _programme("a", "2026-12-25T10:00", 60, "Morning", "Fun.", (True, True, False)),
    _programme("a", "2026-12-27T10:00", 60, "Sunday service", "Songs.", (False, True, True)),
    _programme("n", "2026-12-25T09:00", 60, "Mystery", "Who knows.", (None, None, None)),
    _programme("r", "2026-12-25T09:00", 60, "Tunes", "Music."),
]


class _Quiet(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    """The address of a small generated website."""
    folder = tmp_path_factory.mktemp("site")
    channels = [{"id": id, "name": name, "source": "sky"} for id, name in NAMES.items()]
    (folder / "epg.json").write_text(json.dumps({"channels": channels, "programmes": PROGRAMMES}))
    (folder / "categories.json").write_text(json.dumps({"categories": CATEGORIES}))
    (folder / "genres.json").write_text(json.dumps({"genres": []}))
    generate_site(folder / "epg.json", folder / "categories.json", folder / "genres.json", folder / "dist", DAY)
    server = ThreadingHTTPServer(("127.0.0.1", 0), partial(_Quiet, directory=folder / "dist"))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()


@pytest.fixture(scope="module", params=["chromium", "firefox", "webkit"])
def browser(request):
    with playwright.sync_playwright() as p:
        try:
            browser = getattr(p, request.param).launch()
        except playwright.Error as error:
            pytest.skip(f"{request.param} cannot start: {str(error).splitlines()[0]}")
        yield browser
        browser.close()


@pytest.fixture
def context(browser, site):
    # A time zone far from the UK, as times must not depend on the device.
    context = browser.new_context(base_url=site, timezone_id="Pacific/Auckland")
    context.set_default_timeout(5000)
    yield context
    context.close()


@pytest.fixture
def page(context):
    page = context.new_page()
    page.clock.set_fixed_time(NOON)
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    yield page
    assert not errors


def _save(page, *ids):
    page.goto("/index.html")
    page.evaluate(
        "ids => localStorage.setItem('favourites', JSON.stringify({version: 1, channels: ids}))",
        list(ids),
    )


def _saved(page):
    return page.evaluate("JSON.parse(localStorage.getItem('favourites'))")


def _open(page, path="/favourites.html"):
    page.goto(path)
    expect(page.locator("#status")).not_to_have_text("Loading your favourites.")


def _headings(page, level):
    return page.locator(f"#listings {level}").all_inner_texts()


# What follows each heading, as (tag, class, role, text), not counting the button.
CONTENTS = """
(selector) => [...document.querySelectorAll(selector)].map((heading) => {
  const found = [];
  let next = heading.nextElementSibling;
  while (next && !/^H\\d$/.test(next.tagName)) {
    for (const e of [next, ...next.querySelectorAll('*')]) {
      if (e.closest('.actions')) continue;
      found.push([e.tagName, e.className, e.getAttribute('role'), e.children.length ? '' : e.textContent]);
    }
    next = next.nextElementSibling;
  }
  return [heading.textContent, found];
})
"""


@pytest.mark.parametrize(
    "path, name, id",
    [
        ("/tv/channels/index.html", "Zed", "a"),
        ("/radio/stations/index.html", "Station", "r"),
        ("/tv/days/today.html", "Alpha & <Co>", "b"),
        ("/tv/days/friday.html", "Alpha & <Co>", "b"),
        ("/tv/days/today-audio-described.html", "Zed", "a"),
        ("/radio/days/today.html", "Station", "r"),
        ("/tv/channels/alpha-and-co.html", "Alpha & <Co>", "b"),
        ("/tv/channels/zed-audio-described.html", "Zed", "a"),
        ("/radio/stations/station.html", "Station", "r"),
    ],
)
def test_add_and_remove(page, path, name, id):
    page.goto(path)
    button = page.locator(f'button[data-channel="{id}"]')
    expect(button).to_have_text(f"Add {name} to favourites")
    button.focus()
    page.keyboard.press("Enter")
    expect(button).to_have_text(f"Remove {name} from favourites")
    expect(button).to_be_focused()
    assert _saved(page) == {"version": 1, "channels": [id]}

    page.reload()
    expect(button).to_have_text(f"Remove {name} from favourites")
    button.focus()
    page.keyboard.press("Space")
    expect(button).to_have_text(f"Add {name} to favourites")
    expect(button).to_be_focused()
    assert _saved(page) == {"version": 1, "channels": []}


def test_button_is_after_the_name_in_focus_order(page):
    page.goto("/tv/channels/index.html")
    order = "[...document.querySelectorAll('a, button')].map(e => e.textContent)"
    texts = page.evaluate(order)
    assert texts[texts.index("Zed") + 1] == "Add Zed to favourites"
    # Anything but inline would put them on separate lines for a screen reader.
    display = "s => getComputedStyle(document.querySelector(s)).display"
    assert page.evaluate(display, ".with-favourite button") == "inline-block"
    assert page.evaluate(display, ".with-favourite a") == "inline-block"


def test_link_and_button_are_on_one_line_when_there_is_room(page):
    page.set_viewport_size({"width": 1280, "height": 800})
    page.goto("/tv/channels/index.html")
    link = page.get_by_role("link", name="Zed").bounding_box()
    button = page.get_by_role("button", name="Add Zed").bounding_box()
    assert button["x"] >= link["x"] + link["width"]
    assert link["y"] < button["y"] + button["height"] / 2 < link["y"] + link["height"]


@pytest.mark.parametrize("width", [320, 640, 1280])
@pytest.mark.parametrize("path", ["/tv/channels/index.html", "/tv/days/today.html", "/tv/channels/zed.html", "/favourites.html"])
def test_no_sideways_scrolling(page, path, width):
    _save(page, "a", "b", "r")
    page.set_viewport_size({"width": width, "height": 700})
    page.goto(path)
    page.locator("button.favourite").first.wait_for()
    assert page.evaluate("document.documentElement.scrollWidth") <= width


def test_favourites_page(page):
    _save(page, "r", "a", "b")
    _open(page)
    assert _headings(page, "h2") == [
        "Today, Friday 25 December 2026",
        "Tomorrow, Saturday 26 December 2026",
        "Sunday 27 December 2026",
    ]
    # The order of the guide, with radio last, not the order they were added.
    assert _headings(page, "h3") == ["Alpha & <Co>", "Zed", "Station"] * 3
    assert "Last updated: " in page.locator("#status").inner_text()
    radio = page.locator("#listings section").first.locator("ul").last
    assert "described" not in radio.inner_text().lower() and "known" not in radio.inner_text()


def test_listings_are_the_same_as_on_the_other_pages(page):
    """The wording and layout are written twice: here, and in the templates."""
    _save(page, *NAMES)
    for described in ("", "-audio-described"):
        _open(page, f"/favourites{described}.html")
        status = page.locator("#status").inner_text()
        days = page.evaluate(
            "(contents) => [...document.querySelectorAll('#listings section')].map("
            "s => { s.id = 'now'; const r = eval(contents)('#now h3'); s.id = ''; return r; })",
            CONTENTS,
        )
        assert len(days) == 3
        for index, day in enumerate(("today", "tomorrow", "sunday")):
            expected = {}
            page.goto(f"/tv/days/{day}{described}.html")
            assert status in page.locator("main > p").first.inner_text()
            expected.update(page.evaluate(CONTENTS, "h3"))
            if not described:
                page.goto(f"/radio/days/{day}.html")
                expected.update(page.evaluate(CONTENTS, "h2"))
            found = dict(days[index])
            empty = {name for name in found if name not in expected}
            assert {n: c for n, c in found.items() if n not in empty} == expected
            text = f"No {'audio described ' if described else ''}programmes listed."
            assert all(found[name] == [["P", "nothing", None, text]] for name in empty)


NOTHING = ": No programmes listed."


def _on_now(page):
    """The paragraphs of each item in the list of what is on now."""
    return page.evaluate(
        "[...document.querySelectorAll('#on-now li')].map(e => [...e.children].map(p => p.textContent))"
    )


@pytest.mark.parametrize(
    "now, time, alpha, zed",
    [
        ("2026-12-25T10:00:00Z", "10:00AM", None, ", 10:00AM: Morning "),
        ("2026-12-25T10:59:59Z", "10:59AM", None, ", 10:00AM: Morning "),
        ("2026-12-25T11:00:00Z", "11:00AM", None, None),
        ("2026-12-25T12:30:00Z", "12:30PM", ", 12:05PM: Lunch ", None),
        ("2026-12-25T00:15:00Z", "12:15AM", ", 11:30PM the day before: Eve ", None),
        # The next day, before the new site is published.
        ("2026-12-26T13:45:00Z", "1:45PM", ", 1:30PM: Boxing ", None),
    ],
)
def test_on_now(page, now, time, alpha, zed):
    page.clock.set_fixed_time(now)
    _save(page, "r", "a", "b")
    _open(page)
    assert page.locator("h2").first.inner_text() == "On now"
    about = page.locator("#on-now h2 + p")
    expect(about).to_contain_text(f"It was correct at {time}.")
    assert [item[0] for item in _on_now(page)] == [
        f"Alpha & <Co>{alpha or NOTHING}",
        f"Zed{zed or NOTHING}",
        f"Station{NOTHING}",
    ]


def test_on_now_is_one_list_with_the_channel_first(page):
    page.clock.set_fixed_time("2026-12-25T10:30:00Z")
    _save(page, "a", "b")
    _open(page)
    assert page.locator("#on-now h3, #on-now button").count() == 0
    assert page.locator("#on-now ul[role=list]").count() == 1
    nothing, morning = _on_now(page)
    assert nothing == [f"Alpha & <Co>{NOTHING}"]
    # After the channel, the same as in the listings below.
    listed = page.locator("#listings section").first.locator("li p").evaluate_all(
        "all => all.map(p => p.textContent)"
    )
    assert morning == ["Zed, " + listed[-3], *listed[-2:]]


def test_on_now_audio_described(page):
    page.clock.set_fixed_time("2026-12-25T00:45:00Z")
    _save(page, "b", "r")
    _open(page, "/favourites-audio-described.html")
    # Eve is described but over, and what followed it is not described.
    assert _on_now(page) == [["Alpha & <Co>: No audio described programmes listed."]]
    page.clock.set_fixed_time("2026-12-25T12:30:00Z")
    _open(page, "/favourites-audio-described.html")
    assert [item[0] for item in _on_now(page)] == ["Alpha & <Co>, 12:05PM: Lunch "]


def test_on_now_is_left_out_when_it_cannot_be_known(page):
    _save(page, "a")
    # The site has not been updated for a long time.
    page.clock.set_fixed_time("2027-01-09T12:00:00Z")
    _open(page)
    expect(page.locator("#on-now")).to_be_hidden()

    # The browser kept a file from before there were stop times.
    def without_stops(route):
        feed = route.fetch().json()
        for section in feed["sections"]:
            for programme in section["programmes"]:
                del programme["stop"]
        route.fulfill(json=feed)

    page.clock.set_fixed_time(NOON)
    page.route("**/zed.json", without_stops)
    _open(page)
    expect(page.locator("#on-now")).to_be_hidden()
    assert len(_headings(page, "h2")) == 3


def test_audio_described(page):
    _save(page, "a", "b", "n", "r")
    _open(page)
    page.get_by_role("link", name="Only show audio described programmes").click()
    expect(page.locator("h1")).to_have_text("Favourites: audio described programmes")
    page.locator("#listings h3").first.wait_for()
    assert _headings(page, "h3")[:3] == ["Alpha & <Co>", "Zed", "Unknown"]
    assert "Station" not in page.locator("#listings").inner_text()
    assert page.locator("#listings .programme").all_inner_texts() == [
        "11:30PM the day before: Eve",
        "12:05PM: Lunch",
        "10:00AM: Morning",
    ]
    expect(page.locator("#messages")).to_have_text(
        "Some programmes on Unknown are not listed, "
        "because it is not known whether they are audio described."
    )
    page.get_by_role("link", name="Show all programmes").click()
    expect(page.locator("h1")).to_have_text("Favourites")


def test_audio_described_with_only_radio(page):
    _save(page, "r")
    _open(page, "/favourites-audio-described.html")
    expect(page.locator("#messages")).to_contain_text("only applies to TV")


def test_removing_on_the_favourites_page(page):
    _save(page, "a", "b")
    _open(page)
    buttons = page.locator('button[data-channel="a"]')
    assert buttons.count() == 3
    buttons.first.focus()
    page.keyboard.press("Enter")
    expect(buttons.first).to_be_focused()
    # The listings stay, so that nothing jumps and it can be undone.
    assert buttons.all_inner_texts() == ["Add Zed to favourites"] * 3
    assert _saved(page)["channels"] == ["b"]
    page.reload()
    page.locator("#listings h3").first.wait_for()
    assert set(_headings(page, "h3")) == {"Alpha & <Co>"}


def test_no_favourites(page):
    page.goto("/favourites.html")
    expect(page.get_by_text("You have no favourites yet.")).to_be_visible()
    expect(page.locator("#switch")).to_be_hidden()
    webkit = page.context.browser.browser_type.name == "webkit"
    expect(page.locator("#deleted")).to_be_visible(visible=webkit)
    page.get_by_role("link", name="TV listings by channel").click()
    expect(page.locator("h1")).to_have_text("TV listings by channel")


def test_only_webkit_is_asked_to_keep_the_data(page):
    page.add_init_script(
        "window.asked = 0; Object.defineProperty(navigator, 'storage', "
        "{value: {persist: async () => { window.asked += 1; return false; }}})"
    )
    page.goto("/tv/channels/index.html")
    page.get_by_role("button", name="Add Zed").click()
    page.get_by_role("button", name="Remove Zed").click()
    assert page.evaluate("asked") == (page.context.browser.browser_type.name == "webkit")


@pytest.mark.parametrize("text", ["", "nonsense", "null", "[]", "3", '{"channels": 3}', '{"channels": [1, null]}'])
def test_damaged_data(page, text):
    page.goto("/index.html")
    page.evaluate("text => localStorage.setItem('favourites', text)", text)
    page.goto("/favourites.html")
    expect(page.locator("#empty")).to_be_visible()
    page.goto("/tv/channels/index.html")
    page.get_by_role("button", name="Add Zed").click()
    assert _saved(page)["channels"] == ["a"]


def test_favourite_no_longer_in_the_guide(page):
    _save(page, "gone", "a")
    _open(page)
    expect(page.locator("#messages")).to_contain_text("Some of your favourites are no longer in the guide.")
    assert set(_headings(page, "h3")) == {"Zed"}
    assert _saved(page)["channels"] == ["gone", "a"]
    page.get_by_role("button", name="Remove favourites that are no longer").click()
    page.wait_for_function("!document.querySelector('#messages p') && document.querySelector('#listings h3')")
    assert _saved(page)["channels"] == ["a"]


def test_one_channel_fails_to_load(page):
    _save(page, "a", "b")
    page.route("**/zed.json", lambda route: route.fulfill(status=404))
    _open(page)
    expect(page.locator("#messages")).to_contain_text("Listings for Zed could not be loaded.")
    assert set(_headings(page, "h3")) == {"Alpha & <Co>"}


@pytest.mark.parametrize("file", ["channels.json", "wording.json", "zed.json"])
def test_nothing_loads(page, file):
    _save(page, "a")
    page.route(f"**/{file}", lambda route: route.abort())
    _open(page)
    expect(page.locator("#status")).to_contain_text("Your favourites could not be loaded.")
    assert not _headings(page, "h2")


BLOCK = """
Object.defineProperty(window, 'localStorage', {get() { throw new DOMException('no', 'SecurityError'); }})
"""


def test_storage_blocked(page):
    page.add_init_script(BLOCK)
    page.goto("/favourites.html")
    expect(page.locator("#status")).to_contain_text("does not let this website save favourites")
    page.goto("/tv/days/today.html")
    button = page.get_by_role("button", name="Add Zed")
    button.click()
    button.click()
    expect(page.get_by_role("alert")).to_have_count(1)
    expect(page.get_by_role("alert")).to_contain_text("did not let this website save")
    expect(button).to_have_text("Add Zed to favourites")


def test_storage_full(page):
    page.goto("/tv/days/today.html")
    page.evaluate("() => { Storage.prototype.setItem = () => { throw new DOMException('', 'QuotaExceededError'); }; }")
    page.get_by_role("button", name="Add Zed").click()
    expect(page.get_by_role("alert")).to_be_visible()


def test_two_tabs(context, page):
    page.goto("/tv/channels/index.html")
    other = context.new_page()
    other.goto("/tv/days/today.html")
    page.get_by_role("button", name="Add Zed").click()
    expect(other.locator('button[data-channel="a"]')).to_have_text("Remove Zed from favourites")
    other.get_by_role("button", name="Add Alpha").click()
    expect(page.locator('button[data-channel="b"]')).to_contain_text("Remove")
    assert _saved(page)["channels"] == ["a", "b"]


def test_going_back(page):
    page.goto("/tv/channels/index.html")
    page.goto("/tv/days/today.html")
    page.get_by_role("button", name="Add Zed").click()
    page.go_back()
    expect(page.locator('button[data-channel="a"]')).to_have_text("Remove Zed from favourites")


@pytest.mark.parametrize(
    "now, first",
    [
        ("2026-12-25T23:59:00Z", "Today, Friday 25 December 2026"),
        # Just after midnight, before the new site is published.
        ("2026-12-26T00:01:00Z", "Today, Saturday 26 December 2026"),
        # The site has not been updated for a long time.
        ("2027-01-09T12:00:00Z", "Friday 25 December 2026"),
    ],
)
def test_the_day_changes(page, now, first):
    page.clock.set_fixed_time(now)
    _save(page, "a")
    _open(page)
    assert _headings(page, "h2")[0] == first


def test_without_javascript(browser, site):
    context = browser.new_context(base_url=site, java_script_enabled=False)
    page = context.new_page()
    for path in ("/tv/channels/index.html", "/tv/days/today.html"):
        page.goto(path)
        assert page.locator("button:visible").count() == 0
        assert page.get_by_text("Zed").first.is_visible()
    page.goto("/favourites.html")
    assert "Favourites need JavaScript" in page.locator("noscript").inner_text()
    context.close()
