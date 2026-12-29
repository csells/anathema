import unittest

from verify import check_boot, check_metal, check_power, check_s3_platform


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
