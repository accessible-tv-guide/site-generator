import json

import pytest

from fetcher import build


class Response:
    def __init__(self, status=200, content=b"{}"):
        self.status_code, self.content, self.ok = status, content, status < 400


class Provider:
    """Makes one request per channel, and like the real ones ignores failures."""

    @staticmethod
    def fetch_programmes(channel, ctx):
        try:
            if not ctx.session.get(channel["xmltv_id"]).ok:
                return []
        except ConnectionError:
            return []
        return [{"channel": channel["xmltv_id"], "start": 0, "stop": 60, "title": "News"}]


@pytest.mark.parametrize(
    "bad",
    [
        Response(429),
        Response(403),
        Response(content=b"<html>"),
        Response(content=b""),
        ConnectionError(),
    ],
)
@pytest.mark.parametrize("recovers", [True, False])
def test_failed_channels_are_fetched_again(monkeypatch, tmp_path, caplog, bad, recovers):
    calls = []

    class Session:
        def request(self, method, url, **kwargs):
            calls.append(url)
            if url == "b" and (calls.count("b") == 1 or not recovers):
                if isinstance(bad, Exception):
                    raise bad
                return bad
            return Response()

    monkeypatch.setattr(build, "make_session", Session)
    monkeypatch.setattr(build, "_thread", build.threading.local())
    monkeypatch.setattr(build, "PROVIDERS", {"sky": Provider})
    channels = tmp_path / "channels.json"
    channels.write_text(json.dumps([{"src": "sky", "xmltv_id": i, "name": i} for i in "abc"]))
    build.fetch_epg(channels, tmp_path / "epg.json")

    assert sorted(calls) == ["a", "b", "b", "c"]
    assert ("b is incomplete" in caplog.text) is not recovers
    found = {p["channel"] for p in json.loads((tmp_path / "epg.json").read_text())["programmes"]}
    assert {"a", "c"} <= found
    assert not recovers or "b" in found


def test_a_source_that_is_down_is_given_up_on(monkeypatch, tmp_path):
    calls = []

    class Session:
        def request(self, method, url, **kwargs):
            calls.append(url)
            return Response(503)

    monkeypatch.setattr(build, "make_session", Session)
    monkeypatch.setattr(build, "_thread", build.threading.local())
    monkeypatch.setattr(build, "PROVIDERS", {"sky": Provider})
    channels = tmp_path / "channels.json"
    ids = [str(i) for i in range(10)]
    channels.write_text(json.dumps([{"src": "sky", "xmltv_id": i, "name": i} for i in ids]))
    epg = tmp_path / "epg.json"
    epg.write_text("previous")

    with pytest.raises(SystemExit):
        build.fetch_epg(channels, epg)
    assert len(calls) == len(ids) + build.GIVE_UP_AFTER
    assert epg.read_text() == "previous"
