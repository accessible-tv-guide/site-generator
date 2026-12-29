from datetime import datetime, timezone

import pytest

pytz = pytest.importorskip("pytz")
requests = pytest.importorskip("requests")
responses = pytest.importorskip("responses")
freeze_time = pytest.importorskip("freezegun").freeze_time

from fetcher.providers.base import Context
from fetcher.providers.freeview import _access_services, fetch_programmes


@freeze_time("2024-01-02 12:00:00", tz_offset=0)
@responses.activate
def test_freeview_fetch_programmes_builds_details():
    session = requests.Session()
    ctx = Context(session=session, tz=pytz.UTC, days=1, caches={})
    channel = {
        "region_id": 123,
        "provider_id": 999,
        "xmltv_id": "freeview.test",
    }

    base = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    epoch = int(base.timestamp())

    responses.get(
        "https://www.freeview.co.uk/api/tv-guide",
        json={
            "data": {
                "programs": [
                    {
                        "service_id": 999,
                        "events": [
                            {
                                "main_title": "Morning News",
                                "secondary_title": "Headlines",
                                "start_time": "2024-01-02T00:00:00+0000",
                                "duration": "PT1H",
                                "program_id": "abc",
                                "genre": "urn:fvc:metadata:cs:ContentSubjectCS:2014-07:2.1",
                                "fallback_image_url": "http://img/fallback",
                            }
                        ],
                    }
                ]
            }
        },
        match=[responses.matchers.query_param_matcher({"nid": "123", "start": str(epoch)})],
    )

    responses.get(
        "https://www.freeview.co.uk/api/program",
        json={
            "data": {
                "programs": [
                    {
                        "synopsis": {"medium": "Detailed synopsis"},
                        "image_url": "http://img/detail",
                        # An earlier broadcast without AD comes first
                        "events": [
                            {
                                "start_time": "2024-01-01T00:00:00+0000",
                                "access_services": {"tv": {"audio_description": False}},
                            },
                            {
                                "start_time": "2024-01-02T00:00:00+0000",
                                "access_services": {
                                    "tv": {
                                        "audio_description": True,
                                        "subtitles": True,
                                        "signing": False,
                                    }
                                },
                            },
                        ],
                    }
                ]
            }
        },
        match=[
            responses.matchers.query_param_matcher(
                {
                    "sid": "999",
                    "nid": "123",
                    "pid": "abc",
                    "start_time": "2024-01-02T00:00:00+0000",
                    "duration": "PT1H",
                }
            )
        ],
    )

    programmes = fetch_programmes(channel, ctx)

    assert len(programmes) == 1
    programme = programmes[0]
    assert programme["title"] == "Morning News"
    assert programme["description"] == "Detailed synopsis"
    assert programme["icon"] == "http://img/detail?w=800"
    assert programme["genre"] == "2.1"
    assert programme["channel"] == "freeview.test"
    assert programme["audio_description"] is True
    assert programme["subtitles"] is True
    assert programme["signed"] is False


def test_access_services_unknown_when_not_reported():
    unknown = {"audio_description": None, "subtitles": None, "signed": None}
    assert _access_services(None, 0) == unknown
    assert _access_services({"events": None}, 0) == unknown
    assert _access_services({"events": [{"start_time": "1970-01-01T00:00:00+0000"}]}, 0) == unknown
    other = {"start_time": "1970-01-02T00:00:00+0000", "access_services": {"tv": {"audio_description": True}}}
    assert _access_services({"events": [other]}, 0) == unknown
