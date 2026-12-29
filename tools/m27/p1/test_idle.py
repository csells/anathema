from dataclasses import replace
import unittest

from idle import compare, parse


CAPTURE = """boot 12345678-0000-4000-a000-123456789abc
ws 199
gpu_timeouts 0
source AC Power
kern.sleeptime: { sec = 0, usec = 0 } date
kern.waketime: { sec = 0, usec = 0 } date
  "AnathemaHWP readbacks" = 16
  "AnathemaHWP resumes" = 0
  "AnathemaHWP boot CPUs" = 16
display 4
start 100
  "Anathema LPIT ticks" = 20
  "Anathema LPIT Hz" = 8197
  "Anathema LPS0 functions" = 127
  "Anathema LPS0 MS functions" = 385
finish 101
"""


class IdleTests(unittest.TestCase):
    def setUp(self):
        self.a = parse(CAPTURE)
        self.b = replace(self.a, start=160, finish=161, display=1)

    def test_display_only(self):
        self.assertEqual(compare(self.a, self.b), (0, 58, 62))
        with self.assertRaises(ValueError):
            compare(self.a, self.b, resume=True)

    def test_one_resume(self):
        wake = replace(self.b, display=4, resumes=1, sleep=110000000, wake=155000000,
                       ticks=self.a.ticks + 40 * 8197)
        self.assertEqual(compare(self.a, wake, resume=True), (40, 58, 62))
        with self.assertRaises(ValueError):
            compare(self.a, wake)
        for change in [dict(display=1), dict(resumes=2), dict(sleep=50000000), dict(wake=99900000),
                       dict(ticks=self.a.ticks), dict(wake=170000000)]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                compare(self.a, replace(wake, **change), resume=True)

    def test_reject_ambiguous(self):
        for change in [dict(boot="other"), dict(ws=999), dict(gpu=1), dict(source="Battery Power"),
                       dict(ticks=19), dict(ticks=700000), dict(start=102), dict(finish=1_000_000)]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                compare(self.a, replace(self.b, **change))

    def test_capture(self):
        for bad in [CAPTURE * 2, CAPTURE.replace("8197", "0"), CAPTURE.replace("127", "126"),
                    CAPTURE.replace("LPIT ticks", "C10 ticks"), CAPTURE.replace("16", "15", 1),
                    CAPTURE.replace("20\n", "4294967296\n"), CAPTURE.replace("start 100", "start 102")]:
            with self.assertRaises(ValueError):
                parse(bad)
