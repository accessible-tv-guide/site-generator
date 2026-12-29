"""Write the whole website, with every listing page in every format."""

import json
import os
import shutil
from concurrent.futures import ProcessPoolExecutor
from datetime import date
from pathlib import Path
from typing import Dict, List

from generator.guide import build_guide, load_categories, load_epg, load_genres
from generator.render import FORMATS, WORDING, render, render_index
from generator.site import INDEX_PAGES, channel_list, listing_pages


MAX_WORKERS = 4  # Word files are slow to make, but each worker needs memory


def _write(path: Path, content: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    # "x" fails if two channels would share a file name.
    with path.open("xb") as f:
        f.write(content)


def _write_json(path: Path, content) -> None:
    _write(path, json.dumps(content, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))


def _write_listing(path: Path, page: Dict) -> None:
    for fmt in FORMATS:
        _write(path.with_name(f"{path.name}.{fmt}"), render(page, fmt))


def generate_site(
    epg_path: Path, categories_path: Path, genres_path: Path, dist: Path, today: date
) -> List[str]:
    """Replace everything in ``dist``, so that no pages for past days are left.

    The site is written beside ``dist`` and swapped in once it is complete, so
    an error leaves the previous one as it was. Returns any problems with the
    sources, which do not stop the site from being written.
    """
    guide = build_guide(
        load_epg(epg_path), load_categories(categories_path), load_genres(genres_path), today
    )
    if not guide["days"]:
        raise SystemExit(f"{epg_path} has no programmes from {today} onwards")

    new = dist.with_name(dist.name + ".tmp")
    shutil.rmtree(new, ignore_errors=True)

    for name in INDEX_PAGES:
        _write(new / name, render_index(name, guide))
    _write_json(new / "channels.json", channel_list(guide))
    _write_json(new / "wording.json", WORDING)
    with ProcessPoolExecutor(min(MAX_WORKERS, os.cpu_count() or 1)) as pool:
        jobs = [
            pool.submit(_write_listing, new / path, page) for path, page in listing_pages(guide)
        ]
        for job in jobs:
            job.result()  # raises the error if the page failed

    if dist.exists():
        shutil.rmtree(dist)
    new.rename(dist)
    formats = ", ".join(FORMATS)
    print(f"Wrote {len(INDEX_PAGES)} index pages and {len(jobs)} listing pages ({formats}) to {dist}")
    return guide["problems"]
