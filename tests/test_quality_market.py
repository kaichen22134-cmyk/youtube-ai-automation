from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from shorts.__main__ import produce, rank_topics, read_json, select_lessons
from shorts.editorial import TOPICS, lesson_for
from shorts.verify import SAMPLE_FPS, SAMPLE_HEIGHT, SAMPLE_WIDTH, audio_issues, caption_issues, sample_issues


class MarketQualityTests(unittest.TestCase):
    def test_single_viral_channel_does_not_beat_five_independent_relevant_samples(self):
        evidence = {
            "Focus": [{"channel_id": "one-channel", "views_per_day": 100_000_000,
                       "observed_growth_per_day": 50_000_000} for _ in range(12)],
            "Learning": [{"channel_id": f"channel-{i}", "views_per_day": 450,
                          "title": "Reverse question practice", "id": f"video-{i}"}
                         for i in range(5)],
        }
        ranking = rank_topics(evidence, {"uploads": {}, "metrics": {}})
        self.assertEqual(ranking[0]["topic"], "Learning")
        focus = next(row for row in ranking if row["topic"] == "Focus")
        self.assertEqual(focus["sample_count"], 1)
        self.assertEqual(focus["sample_confidence"], 0.2)
        self.assertEqual(focus["historical_views_per_day"], 100_000_000)
        self.assertEqual(focus["observed_growth_per_day"], 50_000_000)
        first = select_lessons(ranking, {})[0]
        self.assertEqual(first["method"], "Make a reverse question")
        self.assertEqual(first["research_basis"], "matched_method")
        self.assertNotIn("Reverse question practice", " ".join(first["script"]))


class MediaQualityTests(unittest.TestCase):
    def test_flags_overflow_speed_discontinuity_and_script_mismatch(self):
        cues = [(0, 1, ["Test."]), (2, 2.2, ["unreadable" * 9]),
                (2.2, 3, ["Comparison"]), (3, 20, ["Finish."])]
        summary = " ".join(caption_issues(cues, 20, ["Different script."]))
        for text in ("字幕時間不連續", "超出安全範圍", "閱讀速度", "腳本不一致"):
            self.assertIn(text, summary)

    def test_flags_missing_sound_and_repeated_frames(self):
        cues = [(0, 1.5, ["Test."])]
        self.assertTrue(audio_issues(cues, 20, [(0, 20)]))
        blank = bytes(SAMPLE_WIDTH * SAMPLE_HEIGHT * SAMPLE_FPS * 6)
        self.assertTrue(any("重複" in issue for issue in sample_issues(blank, cues)))
        self.assertTrue(any("燒錄字幕" in issue for issue in sample_issues(blank, cues)))

    @patch("shorts.__main__.inspect_quality", return_value={"passed": False, "errors": ["測試攔截"]})
    @patch("shorts.__main__.render", return_value=Path("local-preview.mp4"))
    def test_production_does_not_return_unqualified_media(self, _render, _inspect):
        with TemporaryDirectory() as directory:
            output = Path(directory)
            lesson = lesson_for(TOPICS[0], 0)
            with self.assertRaisesRegex(ValueError, "未通過影片品管"):
                produce(lesson, output)
            self.assertFalse(read_json(output / lesson["id"] / "quality.json")["passed"])
