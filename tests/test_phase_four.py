from datetime import date, datetime, timezone
from io import BytesIO
from urllib.error import HTTPError
import unittest
from unittest.mock import patch

from shorts import youtube
from shorts.cost import check_free_conditions
from shorts.editorial import TOPICS


class FreeConditionsTests(unittest.TestCase):
    def test_unknown_private_and_unconfirmed_live_fail_closed(self):
        day = date(2026, 12, 1)
        for visibility, mode, expires in (
            (None, "demo", ""), ("private", "trial", "2026-12-30"),
            ("public", "trial", ""), ("public", "research", "2026-11-30"),
            ("public", "trial", "2027-01-01"),
        ):
            with self.subTest(visibility=visibility, mode=mode, expires=expires):
                with self.assertRaisesRegex(ValueError, "FREE_"):
                    check_free_conditions(visibility, mode, expires, day)
        check_free_conditions("public", "trial", "2026-12-30", day)
        check_free_conditions("public", "demo", "", day)


class OpenResearchTests(unittest.TestCase):
    @patch("shorts.youtube.video_details")
    @patch("shorts.youtube.youtube_get")
    def test_open_search_is_unfiltered_and_routes_only_matching_sources(self, get, details):
        get.return_value = {"items": [{"id": {"videoId": "a"}}, {"id": {"videoId": "b"}}]}
        details.return_value = [
            {"id": key, "snippet": {"title": title, "publishedAt": "2026-11-28T00:00:00Z",
                                     "channelTitle": "Example", "categoryId": "24"},
             "contentDetails": {"duration": "PT21S"}, "statistics": {"viewCount": "400"}}
            for key, title in [("a", "A quick sandwich recipe"), ("b", "An unrelated clip")]
        ]
        topics = [topic for topic in TOPICS if topic.name == "Kitchen"]
        records = youtube.discover(topics, "mock-key", datetime(2026, 12, 1, tzinfo=timezone.utc))
        queries = [call.args[1] for call in get.call_args_list[:2]]
        self.assertEqual({query["order"] for query in queries}, {"date", "viewCount"})
        for query in queries:
            self.assertNotIn("q", query)
            self.assertNotIn("videoCategoryId", query)
        self.assertEqual(len(records[youtube.OPEN_DISCOVERY]), 2)
        self.assertEqual([row["id"] for row in records["Kitchen"]], ["a"])

    def test_quota_and_oauth_error_hints_do_not_copy_provider_descriptions(self):
        for body, code in (
            (b'{"error":"invalid_grant","error_description":"private detail"}', "OAUTH_EXPIRED_OR_REVOKED"),
            (b'{"error":{"errors":[{"reason":"quotaExceeded","message":"private detail"}]}}',
             "API_QUOTA_EXHAUSTED"),
        ):
            error = HTTPError("https://example.test", 403, "Forbidden", {}, BytesIO(body))
            hint = youtube.failure_hint(error)
            self.assertIn(code, hint)
            self.assertNotIn("private detail", hint)
