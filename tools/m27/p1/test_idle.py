from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from idle import check_doze, check_timeout, compare, minimum_residency_us, parse


CAPTURE = """boot 12345678-0000-4000-a000-123456789abc
ws 199
gpu_timeouts 0
source AC Power
kern.sleeptime: { sec = 0, usec = 0 } date
kern.waketime: { sec = 0, usec = 0 } date
  "AnathemaHWP readbacks" = 16
  "AnathemaHWP resumes" = 0
  "AnathemaHWP boot CPUs" = 16
  "Anathema polling paused" = No
  "Anathema polling resumes" = 0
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
        wake = replace(self.b, display=4, resumes=1, lid_resumes=1, sleep=110000000, wake=155000000,
                       ticks=self.a.ticks + 40 * 8197)
        self.assertEqual(compare(self.a, wake, resume=True), (40, 58, 62))
        with self.assertRaises(ValueError):
            compare(self.a, wake)
        for change in [dict(display=1), dict(resumes=2), dict(sleep=50000000), dict(wake=99900000),
                       dict(ticks=self.a.ticks), dict(wake=160000001), dict(wake=170000000)]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                compare(self.a, replace(wake, **change), resume=True)

    def test_resume_excludes_ordinary_idle(self):
        wake = replace(self.b, display=4, resumes=1, lid_resumes=1,
                       sleep=110000000, wake=155000000, ticks=self.a.ticks + 17 * 8197 + 1)
        self.assertEqual(minimum_residency_us(self.a, wake), 0)
        with self.assertRaisesRegex(ValueError, "outside kernel sleep"):
            compare(self.a, wake, resume=True)
        wake = replace(wake, ticks=wake.ticks + 8197)
        self.assertEqual(minimum_residency_us(self.a, wake), 1000000)
        for count in (None, 0, 2):
            with self.assertRaisesRegex(ValueError, "lid polling"):
                compare(self.a, replace(wake, lid_resumes=count), resume=True)

    def test_reject_ambiguous(self):
        for change in [dict(boot="other"), dict(ws=999), dict(gpu=1), dict(source="Battery Power"),
                       dict(ticks=19), dict(ticks=700000), dict(start=102), dict(finish=1_000_000)]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                compare(self.a, replace(self.b, **change))

    def test_capture(self):
        for bad in [CAPTURE * 2, CAPTURE.replace("No", "Yes"), CAPTURE.replace("polling paused", "other"), CAPTURE.replace("8197", "0"), CAPTURE.replace("127", "126"),
                    CAPTURE.replace("LPIT ticks", "C10 ticks"), CAPTURE.replace("16", "15", 1),
                    CAPTURE.replace("20\n", "4294967296\n"), CAPTURE.replace("start 100", "start 102")]:
            with self.assertRaises(ValueError):
                parse(bad)

    def test_live_snapshot_required(self):
        with TemporaryDirectory() as tmp:
            d = Path(tmp)
            before = d / "before"
            before.write_text("AC Power:\n displaysleep 0\n sleep 0\n")
            with self.assertRaisesRegex(ValueError, "expected live pmset"):
                check_timeout(d)
            before.rename(d / "custom-before")
            before.mkdir()
            with self.assertRaisesRegex(ValueError, "missing live pmset"):
                check_timeout(d)

    def test_timeout_control(self):
        with TemporaryDirectory() as tmp:
            d = Path(tmp)
            for name in ("custom-before", "custom-after"):
                (d / name).write_text("AC Power:\n displaysleep 0\n sleep 0\n")
            (d / "before").write_text("Currently in use:\n displaysleep 0\n sleep 0\n")
            for name in ("enabled", "late-state"):
                (d / name).write_text("Currently in use:\n displaysleep 1\n sleep 2 (sleep prevented by .Display_boot)\n")
            for name, t, display in [("awake", 100, 4), ("early", 176, 1), ("late", 246, 1),
                                     ("restored", 260, 4)]:
                text = CAPTURE.replace("start 100", f"start {t}").replace("finish 101", f"finish {t+1}")
                (d / (name + ".txt")).write_text(text.replace("display 4", f"display {display}"))
            self.assertEqual(check_timeout(d), ((4, 1, 1, 4), (0, 68, 72)))
            early = (d / "early.txt").read_text()
            late = (d / "late.txt").read_text()
            for first, second in [(2, 0), (2, 1), (1, 0), (0, 0), (3, 0), (2, 2), (0, 1)]:
                (d / "early.txt").write_text(early.replace("display 1", f"display {first}"))
                (d / "late.txt").write_text(late.replace("display 1", f"display {second}"))
                if (first, second) in [(3, 0), (2, 2), (0, 1)]:
                    with self.assertRaises(ValueError):
                        check_timeout(d)
                else:
                    self.assertEqual(check_timeout(d), ((4, first, second, 4), (0, 68, 72)))
            (d / "early.txt").write_text(early)
            (d / "late.txt").write_text(late)
            for file in ("early.txt", "restored.txt", "enabled", "custom-after"):
                old = (d / file).read_text()
                (d / file).write_text(CAPTURE)
                with self.assertRaises(ValueError):
                    check_timeout(d)
                (d / file).write_text(old)

    def test_framebuffer_doze(self):
        with TemporaryDirectory() as tmp:
            d = Path(tmp)
            for i, name in enumerate(("awake", "early", "late", "restored")):
                text = CAPTURE.replace("start 100", f"start {100+20*i}").replace("finish 101", f"finish {101+20*i}")
                if i in (1, 2):
                    text = text.replace("display 4", "display 1")
                    text += "XeGfxFB_PS 1\nXeGfxVBLpaused Yes\n"
                else:
                    text += "XeGfxFB_PS 2\nXeGfxVBLpaused No\n"
                ticks = (100, 200, 200, 300)[i]
                text += f"debug.xeintelfb_vbl_state: on 1, switched 1 times, {ticks} ticks, ...\n"
                (d / (name + ".txt")).write_text(text)
            self.assertEqual(check_doze(d), (100, 200, 200, 300))
            for name, old, new in [("late", "200 ticks", "201 ticks"), ("early", "Yes", "No"),
                                   ("late", "on 1,", "on 0,"), ("restored", "300 ticks", "200 ticks"),
                                   ("early", "gpu_timeouts 0", "gpu_timeouts 1")]:
                path = d / (name + ".txt")
                text = path.read_text()
                path.write_text(text.replace(old, new))
                with self.assertRaises(ValueError):
                    check_doze(d)
                path.write_text(text)
