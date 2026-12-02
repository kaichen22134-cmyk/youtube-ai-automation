from datetime import date, datetime, timezone
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from shorts import youtube
from shorts.__main__ import daily_upload_status, prepare, today, upload_status_line, rank_topics, report, select_lessons, upload, write_json
from shorts.editorial import TOPICS, lesson_for


class ResearchTests(unittest.TestCase):
    @patch("shorts.youtube.youtube_get")
    def test_real_api_fields_and_duration_filter(self, get):
        def response(resource, params, **kwargs):
            if resource == "search":
                return {"items": [{"id": {"videoId": value}} for value in ("a", "b", "c")]}
            snippet = {"title": "Focus at work", "channelTitle": "Channel", "publishedAt": "2026-11-27T00:00:00Z"}
            return {"items": [
                {"id": "a", "snippet": snippet, "contentDetails": {"duration": "PT29S"},
                 "statistics": {"viewCount": "4200"}},
                {"id": "b", "snippet": snippet, "contentDetails": {"duration": "PT3M1S"},
                 "statistics": {"viewCount": "123"}},
                {"id": "c", "snippet": snippet, "contentDetails": {"duration": "PT9S"}},
            ]}
        get.side_effect = response
        result = youtube.discover(TOPICS[:1], "key", datetime(2026, 11, 29, tzinfo=timezone.utc))
        self.assertEqual(result["Focus"], [{
            "id": "a", "title": "Focus at work", "channel": "Channel", "url": "https://www.youtube.com/watch?v=a",
            "relevance_concepts": ["focus", "work"],
            "published_at": "2026-11-27T00:00:00Z", "duration_seconds": 29,
            "views": 4200, "views_per_day": 2100, "observed_at": "2026-11-29T00:00:00+00:00",
        }])
        self.assertEqual(get.call_args_list[0].args[1]["publishedAfter"], "2026-11-15T00:00:00Z")

    def test_feedback_and_thirty_days_without_repeating_lesson_ids(self):
        evidence = {topic.name: [{"id": topic.name, "views_per_day": 30}] for topic in TOPICS}
        evidence["Focus"] = [{"id": "focus-source", "views_per_day": 2000}]
        state = {"trial_id": "this-trial", "uploads": {"focus-01": {"topic": "Focus", "video_id": "abc", "day": "2026-11-20"}},
                 "metrics": {"2026-11-22": {"abc": {"viewCount": 120}}}}
        ranking = rank_topics(evidence, state)
        self.assertEqual(ranking[0]["topic"], "Focus")
        self.assertGreater(ranking[0]["performance_bonus"], 0)
        self.assertEqual(ranking[0]["competition_count"], 1)
        selected = {}
        for _ in range(30):
            lessons = select_lessons(ranking, selected)
            self.assertEqual(len({lesson["topic"] for lesson in lessons}), 2)
            for lesson in lessons:
                self.assertNotIn(lesson["id"], selected)
                selected[lesson["id"]] = lesson
        self.assertEqual(len({tuple(item["script"]) for item in selected.values()}), 60)


class PrivateUploadTests(unittest.TestCase):
    @patch("shorts.youtube.request")
    def test_resumable_metadata_and_transfer_are_private(self, request):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "short.mp4"
            path.write_bytes(b"fake mp4 for HTTP contract")
            lesson = lesson_for(TOPICS[0], 0)
            lesson["description"] = "Original"
            url = youtube.UPLOAD + "?upload_id=example"
            request.side_effect = [({}, {"Location": url}), ({"id": "abc"}, {})]
            self.assertEqual(youtube.upload_private(path, lesson, "token"), "abc")
            start, transfer = request.call_args_list
            self.assertEqual(json.loads(start.kwargs["data"])["status"]["privacyStatus"], "private")
            self.assertFalse(start.kwargs["retry"])
            self.assertEqual(transfer.args[0], url)
            self.assertEqual(transfer.kwargs["method"], "PUT")
            self.assertFalse(transfer.kwargs["retry"])

    @patch("shorts.youtube.request")
    def test_rejects_untrusted_resumable_destination(self, request):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "short.mp4"
            path.touch()
            request.return_value = ({}, {"Location": "https://example.org/upload"})
            with self.assertRaises(youtube.APIError):
                youtube.upload_private(path, {**lesson_for(TOPICS[0], 0), "description": "demo"}, "token")
            self.assertEqual(request.call_count, 1)

    @patch("shorts.youtube.video_details")
    @patch("shorts.youtube.youtube_get")
    def test_reconcile_only_unique_exact_channel_markers(self, get, details):
        get.return_value = {"items": [{"contentDetails": {"videoId": "a"}}]}
        details.return_value = [{"id": "a", "snippet": {"description": "text\nTrial reference: this-trial/focus-01"}}]
        state = {"trial_id": "this-trial", "uploads": {"focus-01": {"status": "uncertain"}, "focus-02": {"status": "reserved"}}}
        youtube.reconcile(state, "owned-playlist", "token")
        self.assertEqual(state["uploads"]["focus-01"], {"status": "uploaded", "video_id": "a"})
        self.assertEqual(state["uploads"]["focus-02"], {"status": "reserved"})


class TrialTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.output = Path(directory.name) / "output"
        self.state = Path(directory.name) / "state.json"
        self.day = date(2026, 11, 30)
        for target, value in (
            ("shorts.__main__.today", self.day),
            ("shorts.__main__.required_key", "key"),
            ("shorts.__main__.inspect_quality", {"passed": True, "errors": []}),
            ("shorts.youtube.credentials", "token"),
            ("shorts.youtube.own_channel", ("channel", "playlist")),
            ("shorts.youtube.reconcile", None),
            ("shorts.youtube.sync_statistics", {}),
            ("shorts.youtube.discover", {
                topic.name: [{"id": topic.name, "views_per_day": 100, "views": 200,
                              "observed_at": "2026-11-30T01:00:00+00:00"}] for topic in TOPICS
            }),
        ):
            patcher = patch(target, return_value=value)
            patcher.start()
            self.addCleanup(patcher.stop)

    @staticmethod
    def fake_render(lesson, folder):
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / "short.mp4"
        path.write_bytes(lesson["id"].encode())
        return path

    @patch("shorts.__main__.render", side_effect=fake_render)
    @patch("shorts.youtube.upload_private", side_effect=youtube.APIError("response lost"))
    def test_ambiguous_transfer_does_not_repeat(self, transfer, _render):
        prepare(self.state, self.output, "first", True)
        reserved = json.loads(self.state.read_text())
        self.assertEqual(len(reserved["batch"]["lessons"]), 2)
        with self.assertRaises(youtube.APIError):
            upload(self.state, self.output, "first")
        with self.assertRaises(ValueError):
            upload(self.state, self.output, "first")
        self.assertEqual(transfer.call_count, 1)
        prepare(self.state, self.output, "retry", False)
        self.assertEqual(json.loads(self.state.read_text())["batch"]["lessons"], [])
        upload(self.state, self.output, "retry")
        self.assertEqual(transfer.call_count, 1)

    @patch("shorts.__main__.render", side_effect=fake_render)
    @patch("shorts.youtube.upload_private", side_effect=["video-one", "video-two"])
    def test_successful_batch_retains_both_receipts(self, transfer, _render):
        prepare(self.state, self.output, "first", True)
        upload(self.state, self.output, "first")
        state = json.loads(self.state.read_text())
        self.assertEqual({entry["video_id"] for entry in state["uploads"].values()},
                         {"video-one", "video-two"})
        self.assertEqual(transfer.call_count, 2)
        self.assertIn("私人上傳影片 ID 2 部", (self.output / "report.md").read_text())

    @patch("shorts.__main__.render", side_effect=fake_render)
    @patch("shorts.youtube.upload_private")
    def test_transfer_rejects_failed_quality_receipt(self, transfer, _render):
        prepare(self.state, self.output, "first", True)
        state = json.loads(self.state.read_text())
        lesson = state["batch"]["lessons"][0]
        write_json(self.output / lesson / "quality.json", {"passed": False})
        with self.assertRaisesRegex(ValueError, "未通過品管"):
            upload(self.state, self.output, "first")
        transfer.assert_not_called()
        self.assertEqual(state, json.loads(self.state.read_text()))

    @patch("shorts.__main__.render")
    def test_no_new_media_after_trial(self, render):
        write_json(self.state, {"start": "2026-10-31", "uploads": {}, "metrics": {}, "research": {}})
        prepare(self.state, self.output, "after", False)
        render.assert_not_called()
        self.assertIn("30 / 30", (self.output / "report.md").read_text())

    @patch("shorts.__main__.render", side_effect=fake_render)
    @patch("shorts.youtube.upload_private", return_value="video-one")
    def test_batch_stops_between_transfers_at_taipei_midnight(self, transfer, _render):
        prepare(self.state, self.output, "first", True)
        next_day = date(2026, 12, 1)
        with patch("shorts.__main__.today", side_effect=[self.day, next_day]):
            with self.assertLogs(level="WARNING") as logs:
                upload(self.state, self.output, "first")
        self.assertIn("outside its Taipei upload date", logs.output[0])
        transfer.assert_called_once()
        entries = json.loads(self.state.read_text())["uploads"].values()
        self.assertEqual({entry["status"] for entry in entries}, {"uploaded", "reserved"})

    def test_stats_report_distinguishes_zero_from_missing(self):
        report({"start": self.day.isoformat(), "research": {}, "uploads": {
            "focus-01": {"topic": "Focus", "day": self.day.isoformat(), "video_id": "abc"},
        }, "metrics": {self.day.isoformat(): {"abc": {"viewCount": 0}}}}, self.output)
        text = (self.output / "report.md").read_text()
        self.assertIn("觀看合計 0（涵蓋 1 部）", text)
        self.assertIn("按讚合計 —（涵蓋 0 部）", text)


class TrialCalendarTests(unittest.TestCase):
    def test_rollover_at_1600_utc_and_30_day_inclusive_window(self):
        state = {"start": "2026-11-30", "uploads": {}}
        self.assertEqual(today(datetime(2026, 11, 30, 15, 59, tzinfo=timezone.utc)), date(2026, 11, 30))
        self.assertEqual(today(datetime(2026, 11, 30, 16, 0, tzinfo=timezone.utc)), date(2026, 12, 1))
        self.assertEqual(daily_upload_status(state, date(2026, 11, 29))[0], "trial_not_started")
        last_day = date(2026, 12, 29)
        self.assertEqual(daily_upload_status(state, last_day)[0], "eligible")
        self.assertEqual(daily_upload_status(state, date(2026, 12, 30))[0], "trial_ended")
        state["uploads"]["focus-01"] = {"day": last_day.isoformat(), "status": "uncertain"}
        self.assertEqual(daily_upload_status(state, last_day), ("daily_batch_already_reserved", 0, 1, None))
        self.assertIn("剩餘可用名額 0", upload_status_line(state, last_day))
        self.assertIn("no_eligible_lessons", upload_status_line(state, date(2026, 11, 30), batch_size=0))


class PhaseThreeTests(unittest.TestCase):
    def test_growth_uses_two_observations_and_omits_missing_or_decreasing_values(self):
        from shorts.__main__ import observe_growth

        current = "2026-11-30T03:00:00+00:00"
        evidence = {"Focus": [
            {"id": "a", "views": 175, "observed_at": current},
            {"id": "b", "views": 9, "observed_at": current},
            {"id": "c", "views": 500, "observed_at": current},
        ]}
        result = observe_growth(evidence, {"at": "2026-11-29T15:00:00+00:00", "views": {"a": 100, "b": 12}})
        self.assertEqual(evidence["Focus"][0]["observed_growth_per_day"], 150)
        self.assertNotIn("observed_growth_per_day", evidence["Focus"][1])
        self.assertNotIn("observed_growth_per_day", evidence["Focus"][2])
        self.assertEqual(result["snapshots"][-1], {"at": current, "views": {"a": 175, "b": 9, "c": 500}})

    @patch("shorts.youtube.request")
    def test_analytics_reads_available_values_only(self, request):
        request.return_value = ({
            "columnHeaders": [{"name": name} for name in
                              ("video", "estimatedMinutesWatched", "averageViewDuration")],
            "rows": [["abc", 12, 23], ["xyz", 0, None], ["outside", 11, 40]],
        }, {})
        state = {"start": "2026-11-20", "uploads": {
            "one": {"video_id": "abc"}, "two": {"video_id": "xyz"}, "pending": {},
        }}
        values = youtube.analytics_statistics(state, "test-token", date(2026, 11, 29))
        self.assertEqual(values, {"abc": {"estimatedMinutesWatched": 12, "averageViewDuration": 23},
                                  "xyz": {"estimatedMinutesWatched": 0}})
        self.assertIn("filters=video%3D%3Dabc%2Cxyz", request.call_args.args[0])
        self.assertFalse(request.call_args.kwargs["retry"])

    @patch.dict("os.environ", {"SHORTS_EMERGENCY_STOP": "true"})
    @patch("shorts.youtube.credentials")
    def test_emergency_stop_blocks_before_reading_credentials(self, credentials):
        with self.assertRaisesRegex(ValueError, "paused"):
            upload(Path("absent.json"), Path("absent"), "test")
        credentials.assert_not_called()


if __name__ == "__main__":
    unittest.main()
