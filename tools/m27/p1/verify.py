"""Check one P1 Gen 7 loader log and optionally one Metal probe's stdout."""
import argparse
from pathlib import Path
import re


def check_boot(log):
    lines = log.splitlines()

    def one(prefix, pattern):
        matches = [line for line in lines if line.startswith(prefix)]
        if not matches:
            raise ValueError(f"missing {prefix!r}, result unknown")
        if len(matches) != 1:
            raise ValueError(f"multiple records for {prefix!r}")
        match = re.fullmatch(pattern, matches[0][len(prefix):])
        if not match:
            raise ValueError(f"unexpected record {matches[0]!r}")
        return match

    one("xhci: 64-bit register splits: ", "14 writes, 17 reads")
    for controller in ("0d", "14"):
        one(f"xhci 00:{controller}.0: ", r"8 msi vector\(s\)")
    one("patches left out: ", "none")
    one("acpi: xlidopen: ", r"1 _LID method\(s\) set to Return\(One\) at dsdt=0x[0-9a-f]+ "
        r"len=396661 body a03d->a401")
    one("madt: ", r"22 processors listed as x2apic entries, now local apic entries.*")
    smt = one("nosmt: ", r".*keeps APIC IDs \[([0-9, ]+)\] and turns off \[([0-9, ]+)\]")
    kept, off = [list(map(int, group.split(","))) for group in smt.groups()]
    if len(kept) != 16 or len(off) != 6 or len(set(kept + off)) != 22:
        raise ValueError("unexpected active or disabled APIC IDs")


def check_metal(log):
    lines = log.splitlines()
    if not lines or not re.fullmatch(r"device=Intel Meteor Lake Xe-LPG registry=[0-9a-f]+", lines[0]):
        raise ValueError("missing or unexpected Metal device")
    frames = [f"frame={i:02d} mismatches=0 of 131072" for i in range(16)]
    if lines[1:-1] != frames or lines[-1] != (
            "PASS readback only. Compare the independently observed display with the IDs."):
        raise ValueError("expected 16 ordered, exact Metal frames and successful completion")


def check_power(log, previous=None):
    """Read only the driver's three integer properties from an ioreg capture."""
    def number(key):
        values = re.findall(r'"AnathemaHWP ' + key + r'"\s*=\s*([0-9]+)\s*$', log, re.MULTILINE)
        if len(values) != 1:
            raise ValueError(f"expected one HWP {key} record")
        return int(values[0])

    cpus, good, resumes = number("boot CPUs"), number("readbacks"), number("resumes")
    if cpus != 16 or good != cpus:
        raise ValueError(f"expected 16 boot CPUs and readbacks, got {good}/{cpus}")
    if previous is not None and resumes <= previous:
        raise ValueError("no fresh HWP resume measurement")
    return resumes


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("boot", type=Path)
    parser.add_argument("--metal", type=Path)
    parser.add_argument("--power", type=Path, help="HWP ioreg capture before sleep")
    parser.add_argument("--wake", type=Path, help="HWP ioreg capture after wake")
    args = parser.parse_args()
    if args.wake and not args.power:
        parser.error("--wake requires --power")
    try:
        check_boot(args.boot.read_text())
        print("P1 loader records match")
        if args.metal:
            check_metal(args.metal.read_text())
            print("Metal readback matches all 2,097,152 pixels")
        if args.power:
            count = check_power(args.power.read_text())
            print(f"HWP readback matched on 16 CPUs at resume count {count}")
            if args.wake:
                count = check_power(args.wake.read_text(), count)
                print(f"HWP readback matched on 16 CPUs at resume count {count}")
    except (ValueError, OSError) as error:
        parser.error(str(error))
