"""Compare two private P1 snapshots. Residency alone cannot prove suspension."""
from __future__ import annotations

import argparse
from dataclasses import dataclass
from pathlib import Path
import re

from verify import check_power


@dataclass(frozen=True)
class Snapshot:
    boot: str
    ws: int
    source: str
    gpu: int
    display: int
    sleep: int
    wake: int
    resumes: int
    start: int
    finish: int
    hz: int
    ticks: int
    lid_resumes: int | None


def parse(log):
    def one(key, pattern=r"([0-9]+)"):
        values = re.findall(r"^[ \t]*" + re.escape(key) + r"[ \t]+" + pattern + r"[ \t]*$", log, re.M)
        if len(values) != 1:
            raise ValueError(f"expected one {key} row")
        return values[0]

    def stamp(name):
        secs, us = one("kern." + name + "time:", r"\{ sec = (\d+), usec = (\d{1,6}) \}.*")
        return int(secs) * 1_000_000 + int(us)

    def prop(name):
        return int(one('"Anathema ' + name + '"', r"=[ \t]*([0-9]+)"))

    if (prop("LPS0 functions"), prop("LPS0 MS functions")) != (127, 385):
        raise ValueError("unexpected P1 firmware functions")
    # Pre-PM control captures have neither lid polling field.
    lid_resumes = None
    if '"Anathema polling ' in log:
        one('"Anathema polling paused"', r"=[ \t]*(No)")
        lid_resumes = prop("polling resumes")
    snap = Snapshot(one("boot", r"([0-9a-fA-F]{8}-(?:[0-9a-fA-F]{4}-){3}[0-9a-fA-F]{12})"),
                    int(one("ws")), one("source", "(AC Power|Battery Power)"),
                    int(one("gpu_timeouts")), int(one("display")), stamp("sleep"), stamp("wake"),
                    check_power(log), int(one("start")), int(one("finish")),
                    prop("LPIT Hz"), prop("LPIT ticks"), lid_resumes)
    if snap.hz != 8197 or snap.ticks >= 2**32 or snap.ws == 0 or snap.finish < snap.start:
        raise ValueError("invalid system counter or capture")
    return snap


def minimum_residency_us(a, b):
    # Attribute every possible tick outside the kernel sleep interval to
    # ordinary idle. Subtract one tick for the unknown counter phase.
    outside = (b.finish - a.start + 1) * 1_000_000 - (b.wake - b.sleep)
    return max(0, (b.ticks - a.ticks - 1) * 1_000_000 // a.hz - outside)


def compare(a, b, *, resume=False):
    if (a.boot, a.ws, a.source, a.gpu) != (b.boot, b.ws, b.source, b.gpu):
        raise ValueError("boot, WindowServer, power source or GPU timeout count changed")
    # date +%s truncates. Bracket both reads instead of assuming an exact interval.
    short = b.start - a.finish - 1
    long = b.finish - a.start + 1
    if short <= 0 or long * a.hz >= 2**32 or b.ticks < a.ticks:
        raise ValueError("counter reset, wrap or ambiguous measurement window")
    delta = b.ticks - a.ticks
    if delta > long * a.hz:
        raise ValueError("platform residency exceeds elapsed time")
    if resume:
        if not (a.resumes + 1 == b.resumes and a.wake < b.sleep < b.wake and a.sleep < b.sleep
                and (a.finish + 1) * 1_000_000 <= b.sleep and b.wake <= b.start * 1_000_000
                and a.display == b.display == 4 and delta > 0):
            raise ValueError("missing fresh sleep, wake, HWP resume, lit display or platform residency")
        if a.lid_resumes is None or b.lid_resumes != a.lid_resumes + 1:
            raise ValueError("expected one lid polling resume")
        if not minimum_residency_us(a, b):
            raise ValueError("all platform residency could fall outside kernel sleep")
    elif (a.sleep, a.wake, a.resumes, a.lid_resumes) != (b.sleep, b.wake, b.resumes, b.lid_resumes):
        raise ValueError("system transition during control interval")
    return delta / a.hz, short, long


def check_doze(directory):
    """Check the display driver alone, independent of what triggered doze."""
    def read(name):
        log = (directory / (name + ".txt")).read_text()

        def one(pattern):
            matches = re.findall(pattern, log, re.M)
            if len(matches) != 1:
                raise ValueError(f"missing or ambiguous framebuffer field in {name}")
            return matches[0]

        state = one(r"^XeGfxFB_PS ([12])$")
        paused = one(r"^XeGfxVBLpaused (Yes|No)$")
        ticks = one(r"^debug\.xeintelfb_vbl_state: on 1, switched \d+ times, (\d+) ticks,")
        return parse(log), (state, paused), int(ticks)

    samples, fb, ticks = zip(*(read(n) for n in ("awake", "early", "late", "restored")))
    for a, b in zip(samples, samples[1:]):
        compare(a, b)
    on, off = ("2", "No"), ("1", "Yes")
    if fb != (on, off, off, on) or samples[0].display != 4 or samples[3].display != 4:
        raise ValueError("framebuffer did not doze and restore")
    if not 0 <= samples[2].display <= 1 or samples[1].display > 2:
        raise ValueError("display manager did not reduce power")
    if not 0 < ticks[0] <= ticks[1] == ticks[2] < ticks[3]:
        raise ValueError("refresh counter moved during doze, reset or failed to restart")
    return ticks


def check_timeout(directory):
    """Check the AC-only 1/2 minute timer control, including restoration."""
    def settings(file, display, system):
        path = directory / file
        if not path.is_file():
            raise ValueError(f"missing live pmset -g snapshot file '{file}'")
        text = path.read_text()
        if text.splitlines().count("Currently in use:") != 1:
            raise ValueError(f"expected live pmset -g output in '{file}'")
        for key, expected in [("displaysleep", display), ("sleep", system)]:
            values = re.findall(r"^[ \t]*" + key + r"[ \t]+(\d+)\b", text, re.M)
            if values != [str(expected)]:
                raise ValueError(f"unexpected {key} setting in {file}")

    settings("before", 0, 0)
    settings("enabled", 1, 2)
    settings("late-state", 1, 2)
    original = (directory / "custom-before").read_text()
    if not original.strip() or original != (directory / "custom-after").read_text():
        raise ValueError("original settings were not verified after the test")
    awake, early, late, restored = [
        parse((directory / (name + ".txt")).read_text())
        for name in ("awake", "early", "late", "restored")
    ]
    states = (awake.display, early.display, late.display, restored.display)
    # The first sample can catch dimming. Require a lower state by the
    # second timeout and reject a rise before the deliberate wake.
    if (awake.source != "AC Power" or states[0] != 4 or states[3] != 4
            or not 0 <= late.display <= 1 or not late.display <= early.display <= 2):
        raise ValueError("missing display power reduction or restoration on AC")
    if early.start - awake.finish <= 60 or late.start - awake.finish <= 120:
        raise ValueError("observations do not span the selected idle timers")
    compare(awake, early)
    interval = compare(early, late)
    compare(late, restored)
    return states, interval


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("before", type=Path, nargs="?")
    parser.add_argument("after", type=Path, nargs="?")
    parser.add_argument("--doze", type=Path, help="directory of four framebuffer snapshots")
    parser.add_argument("--timeout", type=Path, help="directory of the AC display-only control")
    parser.add_argument("--resume", action="store_true", help="require a single fresh sleep and wake")
    args = parser.parse_args()
    try:
        if args.doze:
            if args.before or args.after or args.resume or args.timeout:
                parser.error("--doze takes only the snapshot directory")
            ticks = check_doze(args.doze)
            print("Display doze only. Refresh ticks " + " -> ".join(map(str, ticks)))
            raise SystemExit(0)
        if args.timeout:
            if args.before or args.after or args.resume:
                parser.error("--timeout takes only the control directory")
            states, (seconds, low, high) = check_timeout(args.timeout)
            sequence = " -> ".join(map(str, states))
            print(f"AC timers restored. Display {sequence}. No kernel sleep/wake or HWP resume.")
            print(f"Platform residency between timer samples {seconds:.4f} s over {low} to {high} s")
            raise SystemExit(0)
        if not args.before or not args.after:
            parser.error("provide two snapshots or --timeout")
        before, after = (parse(p.read_text()) for p in (args.before, args.after))
        seconds, low, high = compare(before, after, resume=args.resume)
        print(f"Display {before.display} -> {after.display}, HWP resumes {before.resumes} -> {after.resumes}")
        print(f"Platform residency {seconds:.4f} s over {low} to {high} s ({before.source})")
        if args.resume:
            minimum = minimum_residency_us(before, after)
            print(f"At least {minimum} us of platform residency within the kernel sleep interval")
            print("Verify the trigger, sustained residency, wake events and device recovery separately.")
    except (ValueError, OSError) as error:
        parser.error(str(error))
