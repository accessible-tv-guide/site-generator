"""
Make titles and descriptions pleasanter to read, without a human checking.

The guide is published unattended, so the rules are deliberately timid:

* A rule matches one exact, known shape. Anything else is left as it is.
* Codes that carry information are spelled out, unless a field already has it.
* ``_is_safe`` checks every result independently of the rules. If a word or
  number went missing, or an unexpected word appeared, the original is used.

``find_unknown`` lists code-like text that no rule covers, so that new kinds of
mess in a new `epg.json` are noticed. Run `python -m generator.check_text`
to see it.
"""

import html
import logging
import re
from collections import Counter
from functools import lru_cache
from typing import List

__all__ = ["tidy_title", "tidy_description", "find_unknown"]

SIGNED = "Visually signed: "

# n/m at the start of a sentence that is more likely to be a phrase or a date.
NOT_EPISODES = {("7", "7"), ("9", "11"), ("20", "20"), ("50", "50")}


def _series(m) -> str:
    total = f" of {int(m[3])}" if m[3] else ""
    return f"Series {int(m[1])}, episode {int(m[2])}{total}"


def _episode(m) -> str:
    return f"Episode {int(m[1])}" + (f" of {int(m[2])}" if m[2] else "")


def _part_of_run(m) -> str:
    n, total = m[1], m[2]
    if (n, total) in NOT_EPISODES or not 1 <= int(n) <= int(total):
        return m[0]
    return f"Episode {n} of {total}."


# (pattern, replacement), applied in order.
SPACING = [
    (r"\s+", " "),
    (r" ?\. \. \.(?= |$)", "..."),
    (r"\.{4,}", "..."),
    (r" ([.,;!?])(?= |$)", r"\1"),
    (r"^ | $", ""),
]
TITLE_RULES = [
    (r"^\*\* ?Visually Signed ?\*\* ?", SIGNED),
    (r",$", ""),
]
DESCRIPTION_RULES = [
    (r"^: (?=\S)", ""),
    # HD is picture quality only. The others are in the subtitles and signed
    # fields, which fetcher/output.py sets from these same codes.
    (r" ?\((?:HD|S|SL|SL,HD|VS)\)(?=$| ?\()", ""),
    # S1, Ep3 / S1 E3 / S12EP13 / S1, Ep26/30 / S2, ep 5
    (r"\bS(\d{1,4}),? ?[Ee][Pp]? ?(\d{1,4})(?:/(\d{1,4}))?(?![\w/])", _series),
    # (Ep6) / (Ep1/5) / (Ep 1/3)
    (r"(?<=\()Ep ?(\d{1,4})(?:/(\d{1,4}))?(?=\))", _episode),
    (r"(?<=\(Part )(\d{1,3})/(\d{1,3})(?=\))", r"\1 of \2"),
    # 3/6. as a sentence of its own
    (r"(?:^|(?<=[.!?] ))(\d{1,3})/(\d{1,3})\.(?= |$)", _part_of_run),
]

MAY_VANISH = re.compile(r"(?:hd|vs|sl|ep?|s)", re.IGNORECASE)
MAY_APPEAR = {"series", "episode", "of", "visually", "signed"}


def _words(text: str) -> Counter:
    return Counter(w.lower() for w in re.findall(r"[^\W\d_]+", text))


def _numbers(text: str) -> List[int]:
    return [int(n) for n in re.findall(r"\d+", text)]


def _is_safe(before: str, after: str) -> bool:
    """Check that only known codes went and only their meanings arrived."""
    old, new = _words(before), _words(after)
    return (
        _numbers(before) == _numbers(after)
        and all(MAY_VANISH.fullmatch(w) for w in old - new)
        and set(new - old) <= MAY_APPEAR
        and bool(after or not before.strip())
    )


def _apply(text: str, rules) -> str:
    before = html.unescape(text or "")
    after = before
    for pattern, replacement in SPACING + rules + SPACING:
        after = re.sub(pattern, replacement, after)
    if not _is_safe(before, after):
        logging.warning("Tidying was unsafe, so kept the original: %r", before)
        return before
    return after


@lru_cache(maxsize=None)  # most texts are repeated
def tidy_title(title: str) -> str:
    return _apply(title, TITLE_RULES)


@lru_cache(maxsize=None)
def tidy_description(description: str) -> str:
    return _apply(description, DESCRIPTION_RULES)


# Shapes that look like codes or damage. Broad on purpose: it only reports.
SUSPECT = re.compile(
    r"""
      \([A-Z]{1,4}(?:,\ ?[A-Z]{1,4})*\)      # (HD) (S,SL)
    | \[[^\]]*\]                             # [AD]
    | \*{2,}[^*]*\*{0,2}                     # **Signed**
    | \b[SE]\d+\b | \b[Ee]p\.?\ ?\d+         # S1 E2 Ep3
    | (?<![\d/])\d+/\d+(?![\d/])             # 3/6
    | &\#?\w+; | </?[a-z][^>]*>              # HTML
    | \w*_\w* | \ufffd | â€.? | Ã.           # file names, broken encoding
    | ^[^\w\s'"‘“(.¡¿#*&\[]+ | \s[,:;-]$      # stray punctuation at either end
    """,
    re.VERBOSE,
)
# Looked at and left alone on purpose.
ACCEPTED = re.compile(r"\((?:U|PG|ISL|BSL)\)|\[\d{4}\]|\[adult swim\]|24/7")


def find_unknown(tidied: str) -> List[str]:
    """Return code-like fragments still in a tidied text, digits as 9."""
    found = [m[0] for m in SUSPECT.finditer(tidied)]
    return [re.sub(r"\d+", "9", f) for f in found if not ACCEPTED.fullmatch(f)]
