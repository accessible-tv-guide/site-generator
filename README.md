# Accessible TV guide

UK TV and radio listings as a website designed for screen reader users and partially sighted readers. Every listing page
is also available as a Word document, plain text and JSON.

This is a modified copy of [Freeview-EPG](https://github.com/dp247/Freeview-EPG) by dp247, changed since December 2026.
The original builds a guide file for TV apps. This version keeps its way of fetching listings, and adds the website.

## What it does

1. Fetches 7 days of listings from Sky, Freeview and RadioTimes into `epg.json`.
2. Turns `epg.json` into a website in `dist/`, with pages by channel, by category and by day.

Each TV programme says whether audio description, subtitles and signing are available, where the source provides that.
Each TV channel, category and day also has a page with only the audio described programmes.

## Usage

This is tested with Python 3.12. Run everything from the project folder.

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python main.py
```

The website is then in `dist/`. Its links are relative, so it can be opened straight from disk or copied to any web server.
Nothing publishes it or updates it automatically.

To make the website again from the `epg.json` you already have, for example after changing some text:

```bash
.venv/bin/python main.py --use-existing
```

## Changing the text

All wording is in `generator/templates/`:

- `pages/`: the introduction and links on each index page
- `footer.html.j2`: the footer of every page
- `shared.j2`: wording used by every format, such as "No programmes listed."
- `listing.html.j2`, `listing.txt.j2` and `listing.docx`: the listing pages. Edit `listing.docx` in Word.

Leave anything inside `{{ }}` or `{% %}` as it is.

## Changing the channels

Channels are in `channels.json`, and the category of each one is in `categories.json`. A channel must be in both.

## Tests

```bash
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/python -m pytest -q
```

## Credits

- [Freeview-EPG](https://github.com/dp247/Freeview-EPG), which this is based on, and its contributors
- iptv-org's [EPG](https://github.com/iptv-org/epg) project, which influenced it
- [tv-logos](https://github.com/tv-logo/tv-logos) and
  [mediaportal-uk-logos](https://github.com/Jasmeet181/mediaportal-uk-logos), for the channel icons listed in `channels.json`

## Licence and disclaimer

[GNU General Public License v3.0](LICENSE), the same as the original.

The software and listings are provided as they are, with no guarantee that they are correct. This project is not owned by,
related to or affiliated with the BBC, ITV plc, Channel Four Television Corporation, Sky Group, Everyone TV, DTV Services Ltd
or RadioTimes.
