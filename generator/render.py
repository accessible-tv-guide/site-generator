"""
Render guide data through the templates in `templates/`.

All wording and layout lives in the templates. This module only loads them and
provides filters. To add a format, add a template and an entry in ``FORMATS``.
"""

import io
import json
from datetime import date, datetime, timedelta
from functools import lru_cache
from pathlib import Path
from typing import Dict

from docx.oxml.ns import qn
from docxtpl import DocxTemplate
from jinja2 import Environment, FileSystemLoader, StrictUndefined
from lxml import etree
from markupsafe import Markup, escape

__all__ = ["FORMATS", "WORDING", "render", "render_index"]

TEMPLATES = Path(__file__).resolve().parent / "templates"
# Also published with the site, for the pages that are built on the device.
WORDING = json.loads((TEMPLATES / "wording.json").read_text(encoding="utf-8"))

# Word needs paragraph settings in a set order. These come before the numbering.
BEFORE_NUMBERING = {
    qn(f"w:{name}")
    for name in ("pStyle", "keepNext", "keepLines", "pageBreakBefore", "framePr", "widowControl")
}


def clock(value: datetime) -> str:
    """Format a time like 10:30AM or 1:30PM."""
    return f"{value.hour % 12 or 12}:{value:%M}{'AM' if value.hour < 12 else 'PM'}"


def long_date(value: date) -> str:
    """Format a date like Friday 25 December 2026."""
    return f"{value:%A} {value.day} {value:%B %Y}"


def day_name(value: date, today: date) -> str:
    """Name a day as Today, Tomorrow or a weekday such as Sunday."""
    names = {today: WORDING["today"], today + timedelta(days=1): WORDING["tomorrow"]}
    return names.get(value, f"{value:%A}")


def day_file(value: date, today: date) -> str:
    """The file name of a day: today, tomorrow or a weekday such as sunday."""
    return {today: "today", today + timedelta(days=1): "tomorrow"}.get(value, f"{value:%A}".lower())


def fill(text: str, **values: str) -> str:
    """Put values in the places marked like ``{name}``."""
    if any(isinstance(value, Markup) for value in values.values()):
        text = escape(text)  # a value is already HTML, so the result is too
    for name, value in values.items():
        text = text.replace("{" + name + "}", value)
    return text


def sentence(text: str) -> str:
    """End text with a full stop unless it already ends a sentence."""
    text = text.strip()
    if not text or text.rstrip(")]\"'”’").endswith((".", "!", "?", "…")):
        return text
    return text + "."


@lru_cache
def _environment(autoescape: bool) -> Environment:
    env = Environment(
        loader=FileSystemLoader(TEMPLATES),
        autoescape=autoescape,
        undefined=StrictUndefined,
        trim_blocks=True,
        lstrip_blocks=True,
        keep_trailing_newline=True,
    )
    env.filters.update(
        clock=clock,
        long_date=long_date,
        day_name=day_name,
        day_file=day_file,
        sentence=sentence,
        fill=fill,
    )
    env.globals["wording"] = WORDING
    # docxtpl compiles the same template again for every file without this.
    env.from_string = lru_cache(env.from_string)
    return env


def _render_text(template: str, page: Dict, autoescape: bool) -> bytes:
    env = _environment(autoescape)
    return env.get_template(template).render(page).encode("utf-8")


def _render_json(page: Dict) -> bytes:
    """The same facts as the other formats, with times as ISO 8601.

    It also has when each programme stops, which the favourites page needs to
    work out what is on now. There is no template, as there is no layout. The
    headings come from `shared.j2`, so they match the other formats.
    """
    shared = _environment(autoescape=False).get_template("shared.j2").module

    def section(value: Dict) -> Dict:
        content = {"heading": shared.section_heading(value["heading"], page["today"])}
        if not isinstance(value["heading"], str):
            content["date"] = value["heading"].isoformat()
        if value["sections"]:
            content["sections"] = [section(child) for child in value["sections"]]
        else:
            # The genre is only for sorting: no format shows it.
            content["programmes"] = [
                {key: fact for key, fact in programme.items() if key != "genre"}
                for programme in value["programmes"]
            ]
        return content

    content = {"id": page["channel"]} if page["channel"] else {}
    content |= {
        "title": shared.title(page["kind"], page["subject"], page["audio_described"]),
        "updated": page["updated"],
    }
    if note := shared.note(page["kind"], page["not_known"]):
        content["note"] = note
    content["sections"] = [section(value) for value in page["sections"]]
    text = json.dumps(
        content, ensure_ascii=False, separators=(",", ":"), default=datetime.isoformat
    )
    return (text + "\n").encode("utf-8")


def _separate_lists(document) -> None:
    """Make each unbroken run of bullets its own list.

    Word treats every paragraph with the same bullet style as one long list,
    even with headings in between, and a template cannot say otherwise.
    """
    style = document.styles["List Bullet"]
    numbering = document.part.numbering_part.element
    style_num = numbering.num_having_numId(style.element.pPr.numPr.numId.val)
    num_id = None
    # Looked up once, as there can be thousands of bullets.
    p_pr_tag, p_style_tag, val = qn("w:pPr"), qn("w:pStyle"), qn("w:val")
    num_pr_tag, ilvl_tag, num_id_tag = qn("w:numPr"), qn("w:ilvl"), qn("w:numId")
    for paragraph in document.element.body.iterchildren(qn("w:p")):
        p_pr = paragraph.find(p_pr_tag)
        p_style = None if p_pr is None else p_pr.find(p_style_tag)
        if p_style is None or p_style.get(val) != style.style_id:
            num_id = None
            continue
        if num_id is None:
            num = numbering.add_num(style_num.abstractNumId.val)
            num.add_lvlOverride(ilvl=0).add_startOverride(1)
            num_id = num.numId
        if all(setting.tag in BEFORE_NUMBERING for setting in p_pr):
            # The numbering goes last. Writing it directly is much faster than
            # python-docx.
            num_pr = etree.SubElement(p_pr, num_pr_tag)
            etree.SubElement(num_pr, ilvl_tag).set(val, "0")
            etree.SubElement(num_pr, num_id_tag).set(val, str(num_id))
            continue
        # The numbering goes among the other settings, and python-docx knows where.
        num_pr = p_pr.get_or_add_numPr()
        num_pr.get_or_add_ilvl().val = 0
        num_pr.get_or_add_numId().val = num_id


def _render_docx(template: str, page: Dict) -> bytes:
    doc = DocxTemplate(TEMPLATES / template)
    doc.render(page, _environment(autoescape=True))
    _separate_lists(doc.docx)
    buffer = io.BytesIO()
    doc.save(buffer)
    return buffer.getvalue()


FORMATS = {
    "txt": lambda page: _render_text("listing.txt.j2", page, autoescape=False),
    "html": lambda page: _render_text("listing.html.j2", page, autoescape=True),
    "docx": lambda page: _render_docx("listing.docx", page),
    "json": _render_json,
}


def render(page: Dict, fmt: str) -> bytes:
    """Render a listing page in one of ``FORMATS`` and return the file contents."""
    return FORMATS[fmt](page)


def render_index(name: str, guide: Dict) -> bytes:
    """Render an index page, such as ``tv/index.html``."""
    return _render_text(f"pages/{name}.j2", {**guide, "path": name}, autoescape=True)
