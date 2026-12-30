import unittest

from verify import check_routes, check_ure


URE = """boot 12345678-1234-1234-1234-123456789abc
+-o AnathemaURE  <class AnathemaURE, id 0x100, registered, matched, active, busy 0>
  | "URE power registered" = Yes
  | "URE asleep" = No
  | "URE power errors" = 0
  | "URE power downs" = 0
  | "URE resumes" = 0
  | "URE restores" = 0
"""
AFTER = URE.replace(" = 0", " = 1").replace('errors" = 1', 'errors" = 0') + '"URE last drain" = Yes\n'
ROUTES = '''"Anathema S0 lid" = "GPE 23 S4 resource none PSW 1 DSW 0 S0W n/a PR3 0 flags 0x10 events 0 runtime 0"
"Anathema S0 XHCI" = "GPE 109 S3 resource PUBS PSW 0 DSW 1 S0W 3 PR3 0 flags 0x0 events 0 runtime 0"
"Anathema S0 TXHC" = "GPE 128 S4 resource none PSW 0 DSW 1 S0W 4 PR3 1 flags 0x0 events 0 runtime 0"
'''


class USBPowerTests(unittest.TestCase):
    def test_adapter(self):
        self.assertEqual(check_ure(AFTER, check_ure(URE))[2], 1)

    def test_ambiguous_or_failed(self):
        for bad in (URE, AFTER + AFTER, AFTER.replace("0x100", "0x101"),
                    AFTER.replace("9abc", "9abd"), AFTER.replace("Yes", "No"),
                    AFTER.replace('drain" = Yes', 'drain" = No'), AFTER.replace(" = 1", " = 2"),
                    AFTER.replace('restores" = 1', 'restores" = 0'), AFTER.replace('errors" = 0', 'errors" = 1')):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                check_ure(bad, check_ure(URE))

    def test_known_routes(self):
        self.assertTrue(check_routes(ROUTES).startswith("GPE 128 "))
        shared = ROUTES.replace("128 S4", "109 S3").replace("4 PR3 1", "3 PR3 0")
        self.assertTrue(check_routes(shared).startswith("GPE 109 "))
        for change in ("109", "PUBS", "23", "DSW 1", "runtime 0", "events 0", "S0W 3", "TXHC", "128", "PR3 1"):
            with self.subTest(change=change), self.assertRaises(ValueError):
                check_routes(ROUTES.replace(change, "unknown"))
        with self.assertRaises(ValueError):
            check_routes(ROUTES + ROUTES)
