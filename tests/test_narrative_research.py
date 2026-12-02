import unittest
from unittest.mock import patch

from shorts import youtube
from shorts.__main__ import rank_topics, select_lessons
from shorts.editorial import TOPICS, lesson_for
from shorts.relevance import concepts, topic_match
from shorts.storyboard import build_storyboard


class NarrativeResearchTests(unittest.TestCase):
    def test_related_topic_is_valid_provenance_without_exact_method_match(self):
        row = {"id": "test-video", "url": "https://www.youtube.com/watch?v=test-video",
               "title": "Night flight of a bat", "views_per_day": 120, "observed_growth_per_day": 70,
               "subscriber_count": 500, "published_at": "2026-12-01T01:00:00Z",
               "observed_at": "2026-12-02T01:00:00+00:00"}
        state = {"uploads": {}, "metrics": {}}
        ranking = rank_topics({"Animals": [row]}, state)
        winner = ranking[0]
        self.assertEqual(winner["median_publication_age_days"], 1)
        self.assertEqual(winner["known_channel_sizes"], 1)
        self.assertEqual(winner["observed_growth_per_day"], 70)
        self.assertEqual(winner["historical_views_per_day"], 120)
        lesson, = select_lessons(ranking, {})
        self.assertEqual(lesson["matched_source_ids"], ["test-video"])
        self.assertEqual(lesson["research_sources"][0]["scope"], "topic_match")
        self.assertNotIn(row["title"], " ".join(lesson["script"]))
        self.assertEqual(select_lessons(rank_topics({}, state), {}), [])
        self.assertTrue(topic_match("Animals", row["title"], concepts("")))

    @patch("shorts.youtube.youtube_get")
    def test_hidden_channel_size_stays_missing(self, get):
        get.return_value = {"items": [
            {"id": "hidden", "statistics": {"hiddenSubscriberCount": True, "subscriberCount": "10"}},
            {"id": "visible", "statistics": {"subscriberCount": "42"}},
            {"id": "missing", "statistics": {}},
        ]}
        self.assertEqual(youtube.channel_sizes([{"channel_id": key}
                                              for key in ("hidden", "visible", "missing")], "mock"),
                         {"visible": 42})

    def test_storyboard_preserves_shot_timing_and_script(self):
        topic = next(topic for topic in TOPICS if topic.name == "SciFi")
        lesson = lesson_for(topic, 0)
        ends = [2, 7, 14, 20]
        starts = [0, *ends[:-1]]
        captions = [(start, end, words) for start, end, words in zip(starts, ends, lesson["script"])]
        storyboard = build_storyboard(lesson, ends, captions, 22, 1)
        shots = storyboard["shots"]
        self.assertEqual([shot["duration_seconds"] for shot in shots], [2, 5, 7, 8])
        self.assertEqual([shot["narration"] for shot in shots], lesson["script"])
        self.assertEqual([shot["subtitles"][0]["text"] for shot in shots], lesson["script"])
        self.assertTrue(all(shot["negative_prompt"] and shot["camera_motion"] for shot in shots))
