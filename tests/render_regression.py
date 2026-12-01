"""Offline regression suite for every catalog entry, including FFmpeg encoding."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import tempfile
import unittest

from shorts.editorial import TOPICS, lesson_for
from shorts.media import render
from shorts.verify import inspect_quality


def render_and_verify(lesson, directory):
    video = render(lesson, directory / lesson["id"])
    result = inspect_quality(video, script=lesson["script"])
    if not result["passed"]:
        raise AssertionError("；".join(result["errors"]))


class RenderRegressionTests(unittest.TestCase):
    def test_render_every_catalog_entry(self):
        lessons = [lesson_for(topic, ordinal) for topic in TOPICS
                   for ordinal in range(len(topic.examples) * len(topic.methods))]
        self.assertTrue(lessons)
        verified = 0
        with tempfile.TemporaryDirectory(prefix="shorts-regression-") as folder:
            with ThreadPoolExecutor(max_workers=3) as pool:
                results = [(lesson["id"], pool.submit(render_and_verify, lesson, Path(folder)))
                           for lesson in lessons]
                for lesson_id, result in results:
                    with self.subTest(lesson=lesson_id):
                        result.result()
                        verified += 1
        print(f"Rendered and verified {verified}/{len(lessons)} catalog entries.", flush=True)
