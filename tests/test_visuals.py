import unittest

from shorts.editorial import TOPICS, lesson_for
from shorts.visuals import frame


class VisualBoundsTests(unittest.TestCase):
    def test_drawing_bounds_at_start_end_and_rounded_fill_threshold(self):
        lesson = lesson_for(TOPICS[1], 0)
        for scene in range(4):
            with self.subTest(scene=scene):
                first = frame(lesson, scene, 0, 0)
                last = frame(lesson, scene, 1, 1)
                self.assertEqual(frame(lesson, scene, -0.01, -0.01), first)
                self.assertEqual(frame(lesson, scene, 1.01, 1.01), last)
                for width in (0.49, 0.51, 1, 6, 7, 8, 9):
                    frame(lesson, scene, 0.08 - 1e-7, width / 272)
                self.assertEqual(frame(lesson, scene, 0.08 - 1e-7, 0.5),
                                 frame(lesson, scene, 0.08, 0.5))
