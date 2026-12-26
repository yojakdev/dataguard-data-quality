"""Synthetic regression fixture: valid multi-item invoice and cancellation."""
import unittest
from decimal import Decimal

from dataguard import signed_line_value


CLEAN = (
    ("100001", "A", 2, "3"),
    ("100001", "B", 1, "4"),
    ("C100002", "A", -1, "3"),
    ("100003", "A", 1, "3"),
)


class SignedLineValueTests(unittest.TestCase):
    def test_valid_items_and_cancellation_are_preserved(self):
        self.assertEqual(signed_line_value(CLEAN), Decimal("10"))

    def test_known_injected_repeat_inflates_total(self):
        corrupted = CLEAN + (CLEAN[0],)
        self.assertEqual(signed_line_value(corrupted), Decimal("16"))
        self.assertEqual(
            signed_line_value(corrupted) - signed_line_value(CLEAN), Decimal("6")
        )


if __name__ == "__main__":
    unittest.main()
