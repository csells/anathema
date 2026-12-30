import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from verify import (check_input_power, check_standby, check_boot, check_metal, check_power,
                    check_s3_platform, check_targets, power_captures)


SPLITS = "xhci: 64-bit register splits: 14 writes, 17 reads"
BOOT = f"""patches left out: none
acpi: xlidopen: 1 _LID method(s) set to Return(One) at dsdt=0x1000 len=396661 body a03d->a401
xhci 00:0d.0: 8 msi vector(s)
xhci 00:14.0: 8 msi vector(s)
{SPLITS}
madt: 22 processors listed as x2apic entries, now local apic entries
nosmt: keeps APIC IDs {list(range(16))} and turns off {list(range(16, 22))}
"""
FRAMES = ["device=Intel Meteor Lake Xe-LPG registry=abc"]
FRAMES += [f"frame={i:02d} mismatches=0 of 131072" for i in range(16)]
FRAMES += ["PASS readback only. Compare the independently observed display with the IDs."]
S3 = '''  |   "AnathemaACPI S3 firmware" = "AE_OK"
  |   "AnathemaACPI S3 prepared" = Yes
  |   "AnathemaACPI low power S0" = No
'''


class EvidenceTests(unittest.TestCase):
    def test_firmware_inventory(self):
        rows = [f'"\\_SB.PR{i:017}"="D0"' for i in range(10)]
        rows += [f'"\\_SB.PR{i}"="D0"' for i in range(10, 22)]
        for name in "GFX0 XHCI TXHC I2C0 I2C1 I2C4 GNA0 RP12 TRP0 TRP1 TDM0".split():
            rows.append(f'"\\_SB.PC00.{name}"="D3"')
        for name in ["HDAS", "HECI"] + [f"RP{i:02d}" for i in range(1, 12)]:
            rows.append(f'"\\_SB.PC00.{name}"="D0/0x81"')
        capture = """
"Anathema target rows" = 120
"Anathema targets valid" = Yes
"AnathemaLid wake GPE" = 23
"AnathemaLid deepest S-state" = 4
"AnathemaLid has PSW" = Yes
"Anathema device targets" = {""" + ",".join(rows) + "}"
        profile = capture + """
"Anathema standby profile matched" = Yes
"Anathema LPS0 functions" = 127
"Anathema LPS0 MS functions" = 385
"Anathema LPIT Hz" = 8197
"Anathema LPIT ticks" = 0
"""
        check_standby(profile)
        for bad in (capture, profile.replace("385", "505"), profile.replace("8197", "8198"),
                    profile.replace("matched", "unavailable"), profile.replace("D3", "D0", 1)):
            with self.assertRaises(ValueError):
                check_standby(bad)
        self.assertEqual(check_targets(capture), 46)
        for bad in [capture.replace("= Yes", "= No"), capture.replace("23", "24"),
                    capture.replace("D3", "D0", 1), capture.replace("XHCI", "TXHC"),
                    capture.replace(rows[0] + ",", ""), capture + '\n"Anathema rejected target index" = 0']:
            with self.assertRaises(ValueError):
                check_targets(bad)

    def test_power_checks_share_a_boot(self):
        boot = "boot 12345678-1234-1234-1234-123456789abc\n"
        with TemporaryDirectory() as tmp:
            ure, hid, pci = [Path(tmp) / name for name in ("ure", "hid", "pci")]
            for path in (ure, hid, pci):
                path.write_text(boot)
            self.assertEqual(len(power_captures(ure, None, hid, pci)), 3)
            for bad in ("", boot * 2, boot + "boot ?\n", boot.replace("9abc", "9abd")):
                hid.write_text(bad)
                with self.assertRaisesRegex(ValueError, "boot UUID"):
                    power_captures(ure, hid, pci)

    def test_restore_all_hid_controllers(self):
        boot = "boot 12345678-1234-1234-1234-123456789abc\n"
        pad = """+-o AnathemaI2CHID  <class AnathemaI2CHID, id 0x100, registered, matched, active, busy 0>
  | "AnathemaI2CHID state" = "working; TPD0 2c2f:002d at 0x2c, polled, 0 reports"
  | "I2C HID power registered" = Yes
  | "I2C HID paused" = No
  | "I2C HID power errors" = 0
  | "I2C HID power downs" = 0
  | "I2C HID restores" = 0
"""
        screen = pad.replace("TPD0 2c2f:002d", "TPL1 04f3:413b").replace("0x100", "0x101")
        prev = check_input_power(boot + pad + screen)
        with self.assertRaisesRegex(ValueError, "duplicate HID controller"):
            check_input_power(boot + pad + screen.replace("0x101", "0x100"))
        def advance(s):
            return s.replace('downs" = 0', 'downs" = 1').replace('restores" = 0', 'restores" = 1')
        after = advance(boot + pad + screen)
        check_input_power(after, prev)
        for bad in (advance(boot + pad), advance(boot + screen), after + screen,
                    after.replace("9abc", "9abd"), after.replace("0x101", "0x102"),
                    after.replace("No", "Yes"), after.replace("Yes", "No"), after.replace('errors" = 0', 'errors" = 1'),
                    after.replace('restores" = 1', 'restores" = 0'), advance(boot + pad) + screen):
            with self.assertRaises(ValueError):
                check_input_power(bad, prev)

    def test_one_boot(self):
        check_boot(BOOT)
        with self.assertRaisesRegex(ValueError, "multiple"):
            check_boot(BOOT * 2)

    def test_absent_is_unknown(self):
        with self.assertRaisesRegex(ValueError, "unknown"):
            check_boot(BOOT.replace(SPLITS, ""))
        with self.assertRaisesRegex(ValueError, "unexpected"):
            check_boot(BOOT.replace("14 writes", "0 writes"))

    def test_bad_hardware_records(self):
        for old, new in [("a401", "a400"), ("8 msi", "1 msi"), ("22 processors", "2 processors"),
                         ("16, 17", "15, 17"), ("none", "one")]:
            with self.subTest(old=old), self.assertRaises(ValueError):
                check_boot(BOOT.replace(old, new))

    def test_exact_readback(self):
        check_metal("\n".join(FRAMES))
        for lines in [FRAMES[:-1], FRAMES[1:], FRAMES[:4] + FRAMES[5:],
                      FRAMES[:1] + FRAMES[2:0:-1] + FRAMES[3:], FRAMES * 2]:
            with self.assertRaises(ValueError):
                check_metal("\n".join(lines))
        with self.assertRaises(ValueError):
            check_metal("\n".join(FRAMES).replace("mismatches=0", "mismatches=1", 1))

    def test_s3_needs_evaluated_firmware_and_loader(self):
        self.assertEqual(check_s3_platform(S3), "No")
        # Low power S0 is a separate capability, not the result of evaluating _S3.
        self.assertEqual(check_s3_platform(S3.replace("No", "Yes")), "Yes")
        missing = S3.replace("AE_OK", "AE_NOT_FOUND").replace("Yes", "No")
        for bad in [missing, S3.replace("Yes", "No"), S3.replace("AE_OK", "no FACS")]:
            with self.assertRaisesRegex(ValueError, "platform unavailable"):
                check_s3_platform(bad)

    def test_s3_rejects_ambiguous_evidence(self):
        for bad in [S3 * 2, S3.replace("Yes", "Yes?"), S3.replace("AE_OK", ""),
                    'sleep: firmware has _S3, sleep left to macOS\n"IOSleepSupported" = Yes',
                    S3 + '"AnathemaACPI S3 prepared" = No\n']:
            with self.assertRaisesRegex(ValueError, "expected one valid"):
                check_s3_platform(bad)

    def test_only_fresh_readbacks_after_wake(self):
        boot = ('"AnathemaHWP boot CPUs" = 16\n'
                '"AnathemaHWP readbacks" = 16\n'
                '"AnathemaHWP resumes" = 0\n')
        before = check_power(boot)
        self.assertEqual(before, 0)
        self.assertEqual(check_power(boot.replace("= 0", "= 1"), before), 1)
        for bad in [boot, boot * 2, boot.replace("16", "15"), "", boot.replace("resumes", "other")]:
            with self.assertRaises(ValueError):
                check_power(bad, before)
