import json
import unittest

import pytest

pytz = pytest.importorskip("pytz")

from fetcher.output import access_from_tags, build_json, clean_text, remove_control_characters


class TestOutputHelpers(unittest.TestCase):
    def test_remove_control_characters(self):
        self.assertEqual(remove_control_characters("Hello\x00World\n"), "HelloWorld")

    def test_clean_text_removes_tags_and_episode_info(self):
        self.assertEqual(clean_text("Show [HD]"), "Show")
        self.assertEqual(clean_text("Show S3 Ep5"), "Show")

    def test_access_from_tags(self):
        everything = {"subtitles": True, "audio_description": True, "signed": True}
        self.assertEqual(access_from_tags("Fun. [2024] [S,AD,SL] [HD]"), everything)
        self.assertEqual(access_from_tags("Fun. (SL,HD)"), {"signed": True})
        self.assertEqual(access_from_tags("Fun. (VS) (Ep16)"), {"signed": True})
        self.assertEqual(access_from_tags("Fun. (Ep2) (S)"), {"subtitles": True})
        self.assertEqual(access_from_tags("The (S) train. (PG) [HD]"), {})


class TestBuildJson(unittest.TestCase):
    def test_build_json_sorting_and_structure(self):
        tz = pytz.timezone("Europe/London")
        channels = [
            {"xmltv_id": "b", "name": "Bravo", "lang": "en", "icon_url": None},
            {"xmltv_id": "a", "name": "Alpha", "lang": "en", "icon_url": "http://img/a.png"},
        ]
        programmes = [
            {
                "channel": "b",
                "start": 20,
                "stop": 40,
                "title": "Late",
                "description": "Drama [S] [HD]",
                "subtitles": False,
                "signed": False,
                "icon": None,
                "premiere": False,
            },
            {
                "channel": "a",
                "start": 10,
                "stop": 20,
                "title": "Early",
                "description": "Intro\n",
                "icon": "http://img/show.png",
                "premiere": True,
                "season": "2",
                "episode": "3",
                "category": "Film, Drama",
                "audio_description": True,
            },
            {
                "channel": "a",
                "start": 5,
                "stop": 15,
                "title": "Earlier",
                "description": None,
                "icon": None,
                "premiere": False,
            },
        ]

        guide = json.loads(build_json(channels, programmes, tz))

        self.assertEqual([c["id"] for c in guide["channels"]], ["a", "b"])
        earlier, early, late = guide["programmes"]
        self.assertEqual(
            [earlier["title"], early["title"], late["title"]],
            ["Earlier", "Early", "Late"],
        )
        self.assertEqual(late["description"], "Drama")
        self.assertEqual((early["season"], early["episode"]), (2, 3))
        self.assertEqual(early["categories"], ["Film", "Drama"])
        self.assertTrue(early["premiere"])
        self.assertEqual(early["start"], "1970-01-01T01:00:10+01:00")
        self.assertIs(early["audio_description"], True)
        # The tag wins over a flag that says no
        self.assertIs(late["subtitles"], True)
        self.assertIs(late["signed"], False)
        # Not reported by the source: present, but null
        self.assertIsNone(early["signed"])
        self.assertIsNone(late["audio_description"])
        self.assertIsNone(earlier["description"])


if __name__ == "__main__":
    unittest.main()
