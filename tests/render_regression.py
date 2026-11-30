"""Offline regression suite for every catalog entry, including FFmpeg encoding."""

from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from pathlib import Path
import subprocess
import tempfile
import unittest

from PIL import Image, ImageChops

from shorts.editorial import TOPICS, lesson_for
from shorts.media import render, run
from shorts.verify import verify


def caption_times(track):
    cues = []
    for block in track.strip().split("\n\n"):
        _, timing, *text = block.splitlines()
        seconds = []
        for value in timing.split(" --> "):
            hours, minutes, remainder = value.replace(",", ".").split(":")
            seconds.append(int(hours) * 3600 + int(minutes) * 60 + float(remainder))
        cues.append((*seconds, " ".join(text)))
    return cues


def read_frame(path, stamp):
    # Fast seek to decoded pixels from the final encoded MP4.
    pixels = subprocess.check_output([
        "ffmpeg", "-v", "error", "-ss", f"{stamp:.3f}", "-i", str(path),
        "-frames:v", "1", "-vf", "scale=180:320", "-c:v", "png", "-threads", "1",
        "-f", "image2pipe", "-",
    ])
    with Image.open(BytesIO(pixels)) as image:
        return image.convert("RGB")


def render_and_verify(lesson, directory):
    video = render(lesson, directory / lesson["id"])
    verify(video)
    captions = run("ffmpeg", "-v", "error", "-i", str(video), "-map", "0:s:0", "-f", "srt", "-")
    cues = caption_times(captions)
    if [text for _, _, text in cues] != lesson["script"]:
        raise AssertionError("Selectable captions do not match the authored narration")
    if not all(0 <= start < end for start, end, _ in cues):
        raise AssertionError("Caption duration is not positive")

    hook = read_frame(video, cues[0][1] / 2)
    # The lower third of the source graphics contains only the dark background
    # and muted dots, so bright glyphs here must come from the burned-in hook.
    caption_region = hook.crop((15, 250, 165, 310))
    if not any(max(pixel) > 170 for pixel in caption_region.getdata()):
        raise AssertionError("Burned-in hook captions are missing from the picture")

    # Photography moves its comparison graphics in scene three. The other
    # templates move their diagram in scene two. Avoid counting the wipe itself.
    scene = 2 if lesson["topic"] == "Photography" else 1
    start, end, _ = cues[scene]
    early, late = (read_frame(video, start + fraction * (end - start)).crop((20, 105, 160, 190))
                   for fraction in (0.20, 0.65))
    if not ImageChops.difference(early, late).getbbox():
        raise AssertionError("The demonstration diagram does not move")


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
