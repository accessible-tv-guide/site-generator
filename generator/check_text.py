"""
Report what `generator/tidy.py` does to the text in `epg.json`. Changes nothing.

Run it after downloading a new `epg.json`:
    python -m generator.check_text              # summary, and code-like text no rule covers
    python -m generator.check_text --changes    # also every distinct before and after
"""

import json
import sys
from collections import defaultdict

from generator.tidy import find_unknown, tidy_description, tidy_title


def main() -> None:
    with open("epg.json", encoding="utf-8") as f:
        programmes = json.load(f)["programmes"]
    unknown = defaultdict(list)
    for field, tidy in (("title", tidy_title), ("description", tidy_description)):
        texts = sorted({p[field] for p in programmes if p[field]})
        changed = 0
        for before in texts:
            after = tidy(before)
            if after != before:
                changed += 1
                if "--changes" in sys.argv:
                    print(f"- {before}\n+ {after}\n")
            for shape in find_unknown(after):
                unknown[field, shape].append(after)
        print(f"{field}: {changed} of {len(texts)} distinct texts tidied")

    print("\nCode-like text that no rule covers (digits shown as 9):")
    for (field, shape), texts in sorted(unknown.items(), key=lambda kv: -len(kv[1])):
        print(f"{len(texts):5} {field} {shape!r}, e.g. {texts[0][:110]!r}")


if __name__ == "__main__":
    main()
