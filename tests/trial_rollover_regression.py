"""Exercise a restored trial with real rendering and a simulated YouTube transport."""

from datetime import date
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from shorts import youtube
from shorts.__main__ import prepare, read_json, upload, write_json
from shorts.editorial import TOPICS
from shorts.verify import verify


class TrialRolloverRegression(unittest.TestCase):
    def test_restored_trial_reopens_next_day_and_transfers_two_new_private_videos(self):
        original = {"start": "2026-11-30", "trial_id": "test-existing-trial", "channel": "test-channel",
                    "uploads": {
                        "focus-01": {"day": "2026-11-30", "topic": "Focus", "status": "uploaded",
                                     "video_id": "original-one"},
                        "learning-01": {"day": "2026-11-30", "topic": "Learning", "status": "uploaded",
                                        "video_id": "original-two"},
                    },
                    "metrics": {}, "research": {"2026-11-30": []}}
        with (
            TemporaryDirectory(prefix="shorts-rollover-") as folder,
            patch("shorts.__main__.today") as day,
            patch("shorts.__main__.required_key", return_value="mock-api-key"),
            patch("shorts.youtube.credentials", return_value="mock-oauth-token"),
            patch("shorts.youtube.own_channel", return_value=("test-channel", "playlist")),
            patch("shorts.youtube.reconcile"),
            patch("shorts.youtube.sync_statistics", return_value={}),
            patch("shorts.youtube.discover", return_value={
                topic.name: [{"id": topic.name, "views_per_day": 100, "views": 200,
                              "observed_at": "2026-12-01T01:00:00+00:00"}] for topic in TOPICS
            }) as search,
            patch("shorts.youtube.request") as transport,
        ):
            state = Path(folder) / "trial.json"
            out = Path(folder) / "output"
            write_json(state, original)

            day.return_value = date(2026, 11, 30)
            with self.assertLogs(level="INFO") as logs:
                prepare(state, out, "same-day", False)
                upload(state, out, "same-day")
            self.assertIn("daily_limit_reached", logs.output[0])
            self.assertIn("今日已確認上傳 2 部", logs.output[0])
            self.assertIn("剩餘可用名額 0", logs.output[0])
            self.assertIn("2026-12-01 00:00", logs.output[0])
            search.assert_not_called()
            transport.assert_not_called()
            self.assertFalse(list(out.glob("*/short.mp4")))

            day.return_value = date(2026, 12, 1)
            prepare(state, out, "next-day", False)
            planned = read_json(state)["batch"]["lessons"]
            self.assertEqual(len(planned), 2)
            self.assertTrue(set(planned).isdisjoint(original["uploads"]))
            for lesson in planned:
                verify(out / lesson / "short.mp4")

            transport.side_effect = [
                ({}, {"Location": youtube.UPLOAD + "?upload_id=session-one"}),
                ({"id": "new-one"}, {}),
                ({}, {"Location": youtube.UPLOAD + "?upload_id=session-two"}),
                ({"id": "new-two"}, {}),
            ]
            upload(state, out, "next-day")
            self.assertEqual(transport.call_count, 4)
            for start in transport.call_args_list[::2]:
                self.assertEqual(json.loads(start.kwargs["data"])["status"]["privacyStatus"], "private")
            saved = read_json(state)
            self.assertEqual(saved["start"], original["start"])
            self.assertEqual(saved["trial_id"], original["trial_id"])
            self.assertEqual(set(saved["research"]), {"2026-11-30", "2026-12-01"})
            for lesson, entry in original["uploads"].items():
                self.assertEqual(saved["uploads"][lesson], entry)
            self.assertEqual({saved["uploads"][lesson]["video_id"] for lesson in planned},
                             {"new-one", "new-two"})
            prepare(state, out, "next-day-repeat", False)
            upload(state, out, "next-day-repeat")
            self.assertEqual(transport.call_count, 4)
