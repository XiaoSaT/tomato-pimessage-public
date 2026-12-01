from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from audit_release import ICON, ROOT, valid_windows_icon


class ReleaseIconTests(unittest.TestCase):
    def setUp(self):
        self.icon = (ROOT / ICON).read_bytes()

    def test_branded_multisize_ico_is_a_valid_release_asset(self):
        self.assertTrue(valid_windows_icon(self.icon))

    def test_trailing_bytes_and_corrupted_png_are_rejected(self):
        self.assertFalse(valid_windows_icon(self.icon + b'extra bytes'))
        corrupted = bytearray(self.icon)
        corrupted[-5] ^= 1
        self.assertFalse(valid_windows_icon(corrupted))
