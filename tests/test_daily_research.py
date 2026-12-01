from datetime import datetime, timezone
import unittest
from unittest.mock import patch

from shorts import youtube
from shorts.__main__ import follow_up_ids, observe_growth
from shorts.editorial import TOPICS
from shorts.relevance import concepts, method_matches, topic_match


class DailyResearchTests(unittest.TestCase):
    def test_requires_multiple_concepts_and_uses_context(self):
        self.assertFalse(topic_match("Photography", "Camera unboxing", {"deals"}))
        self.assertTrue(topic_match("Photography", "Photo walk", concepts("Try three angles")))
        self.assertTrue(method_matches("Make a reverse question", {
            "title": "Study backwards", "relevance_concepts": ["question"],
        }))
        self.assertFalse(method_matches("Make a reverse question", {"title": "Reverse parking"}))

    def test_legacy_snapshot_grows_into_three_observations_and_tracks_dropped_candidates(self):
        history = {"at": "2026-11-30T01:00:00+00:00", "views": {"clip": 100}}
        self.assertEqual(follow_up_ids(history), ["clip"])
        for date, views in (("2026-12-01", 125), ("2026-12-02", 170)):
            row = {"id": "clip", "observed_at": date + "T01:00:00+00:00", "views": views}
            history = observe_growth({"Open discovery": [row]}, history)
        self.assertEqual(row["observation_count"], 3)
        self.assertEqual(row["observed_growth_per_day"], 35)
        self.assertEqual(len(history["snapshots"]), 3)

    @patch("shorts.youtube.video_details")
    @patch("shorts.youtube.youtube_get", return_value={"items": []})
    def test_follow_up_is_fetched_without_additional_search_calls(self, search, details):
        details.return_value = [{
            "id": "tracked", "snippet": {"title": "Camera angles", "channelTitle": "Channel",
                                         "publishedAt": "2026-11-30T01:00:00Z"},
            "contentDetails": {"duration": "PT30S"}, "statistics": {"viewCount": "123"},
        }]
        report = youtube.discover(TOPICS, "test", datetime(2026, 12, 1, tzinfo=timezone.utc),
                                  follow_up=["tracked"])
        self.assertEqual(search.call_count, 7)
        details.assert_called_once_with(["tracked"], key="test")
        self.assertTrue(report[youtube.OPEN_DISCOVERY][0]["follow_up_only"])
        self.assertEqual(report["Photography"][0]["id"], "tracked")
