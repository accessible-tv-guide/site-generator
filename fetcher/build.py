"""Fetch every channel's programmes and write them to `epg.json`.

Channels are fetched at the same time, as nearly all of the work is waiting for
the network. The providers are ordinary blocking code, so each channel runs in a
thread. Any channel with a failed request is fetched again, alone, at the end.
"""

import asyncio
import logging
import threading
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Dict, List, Tuple

import pytz

from fetcher.config import load_channels
from fetcher.dedupe import dedupe_programmes
from fetcher.http import make_session
from fetcher.output import build_json, write_atomic
from fetcher.providers import freeview, radiotimes, sky
from fetcher.providers.base import Context

UK = pytz.timezone("Europe/London")

# Keyed by a channel's "src" in channels.json
PROVIDERS = {
    "sky": sky,
    "freeview": freeview,
    "rt": radiotimes,
}


# Channels fetched at once from each source. Each has one request open at a time.
MAX_AT_ONCE = {"sky": 10, "freeview": 10, "rt": 5}
DEFAULT_AT_ONCE = 2

# Stop fetching a source's channels again once this many in a row still fail.
# If a source is down or refusing us, trying them all could take hours.
GIVE_UP_AFTER = 3

_thread = threading.local()


class _CheckedSession:
    """Makes requests for one channel and records the ones that failed.

    Providers skip failed requests without saying so, which would hide a source
    refusing us for asking too quickly.
    """

    def __init__(self):
        # A requests session is not safe to share, so each thread has its own.
        if not hasattr(_thread, "session"):
            _thread.session = make_session()
        self.failures: List[str] = []

    def get(self, url: str, **kwargs):
        return self._request("GET", url, **kwargs)

    def post(self, url: str, **kwargs):
        return self._request("POST", url, **kwargs)

    def _request(self, method: str, url: str, **kwargs):
        try:
            resp = _thread.session.request(method, url, **kwargs)
        except Exception as exc:
            self.failures.append(type(exc).__name__)
            raise
        # 404 is an answer: the source has nothing for this programme.
        if not resp.ok and resp.status_code != 404:
            self.failures.append(f"HTTP {resp.status_code}")
        elif resp.ok and method == "GET" and resp.content.lstrip()[:1] in (b"", b"<"):
            self.failures.append("empty or a web page instead of data")
        return resp


def _fetch_channel(channel: Dict, days: int, caches: Dict) -> Tuple[List[Dict], List[str]]:
    """Return the channel's programmes, and what went wrong."""
    session = _CheckedSession()
    ctx = Context(session=session, tz=UK, days=days, caches=caches)
    try:
        programmes = PROVIDERS[channel["src"]].fetch_programmes(channel, ctx)
    except Exception as exc:
        # One misbehaving source should not take down the whole build.
        return [], session.failures + [f"{type(exc).__name__}: {exc}"]
    return programmes, session.failures


async def _fetch_all(channels: List[Dict], days: int) -> List[Tuple[List[Dict], List[str]]]:
    """Fetch every channel, with a separate limit for each source."""
    loop = asyncio.get_running_loop()
    sources = {channel["src"] for channel in channels}
    pools = {src: ThreadPoolExecutor(MAX_AT_ONCE.get(src, DEFAULT_AT_ONCE)) for src in sources}
    caches: Dict = {}
    try:
        return await asyncio.gather(
            *(
                loop.run_in_executor(pools[ch["src"]], _fetch_channel, ch, days, caches)
                for ch in channels
            )
        )
    finally:
        for pool in pools.values():
            pool.shutdown(cancel_futures=True)


def fetch_epg(channels_path: Path, epg_path: Path, days: int = 7) -> None:
    channels = load_channels(channels_path)
    known = []
    for channel in channels:
        if channel.get("src") in PROVIDERS:
            known.append(channel)
        else:
            logging.warning(
                "Unknown source '%s' for channel %s; skipping.",
                channel.get("src"),
                channel.get("name"),
            )

    print(f"Fetching programmes for {len(known)} channels")
    results = asyncio.run(_fetch_all(known, days))

    programmes = []
    still_failing: Counter = Counter()  # by source, reset when a channel recovers
    for channel, (found, failures) in zip(known, results):
        name, src = channel.get("name"), channel["src"]
        if failures and still_failing[src] < GIVE_UP_AFTER:
            logging.warning("Fetching %s again: %s", name, dict(Counter(failures)))
            # New caches, as they remember failed requests.
            again, failures_again = _fetch_channel(channel, days, {})
            if len(failures_again) <= len(failures):
                found, failures = again, failures_again
            still_failing[src] = still_failing[src] + 1 if failures else 0
        if failures:
            logging.error("%s is incomplete: %s", name, dict(Counter(failures)))
        if not found:
            logging.warning("No programmes for %s", name)
        programmes.extend(found)

    if not programmes:
        raise SystemExit(f"No programmes from any source, so {epg_path} was not changed")
    write_atomic(epg_path, build_json(channels, dedupe_programmes(programmes), tz=UK))
