"""Synthetic quality incidents test detection without modifying the source."""
import tempfile
import unittest
from pathlib import Path

from ingest import sha256
from quality_checks import is_missing, profile_archive, profile_rows
from test_ingest import make_archive


class QualityChecks(unittest.TestCase):
    def test_exact_repeats_not_invoice_repeats(self):
        a = ("100001", "A", "Item A", 2, "2011-01-01", 3, None, "UK")
        b = ("100001", "B", "Item B", 1, "2011-01-01", 4, 10001, "UK")
        c = ("C100002", "A", "Item A", -1, "2011-01-01", 3, 10001, "UK")
        report = profile_rows(iter([a, b, c, a, b, a]))
        self.assertEqual(report["data_rows"], 6)
        self.assertEqual(report["distinct_parsed_rows"], 3)
        self.assertEqual(report["exact_repeat_groups"], 2)
        self.assertEqual(report["exact_repeat_rows_beyond_first"], 3)
        self.assertEqual(report["rows_in_exact_repeat_groups"], 5)
        self.assertEqual(report["missing_cells_by_field"]["CustomerID"], 3)
        self.assertEqual(report["rows_retained"], 6)

    def test_missing_fields_count_rows_once(self):
        row = ("100001", "A", "   ", 0, "2011-01-01", 0, None, "UK")
        report = profile_rows([row])
        self.assertEqual(report["rows_with_any_missing_field"], 1)
        self.assertEqual(report["missing_cells_by_field"]["Description"], 1)
        self.assertEqual(report["missing_cells_by_field"]["CustomerID"], 1)
        self.assertEqual(report["missing_cells_by_field"]["Quantity"], 0)
        self.assertEqual(report["missing_cells_by_field"]["UnitPrice"], 0)

    def test_zero_and_false_not_missing(self):
        for val in (0, 0.0, False, "0", "NA"):
            self.assertFalse(is_missing(val))
        for val in (None, "", " \t "):
            self.assertTrue(is_missing(val))

    def test_no_normalization_or_bool_numeric_merge(self):
        base = ("I", "A", "Item", 0, "date", 1, 1, "UK")
        changed = ("I", "A", "item", 0, "date", 1, 1, "UK")
        boolean = ("I", "A", "Item", False, "date", 1, 1, "UK")
        self.assertEqual(profile_rows([base, changed, boolean])
                         ["exact_repeat_rows_beyond_first"], 0)

    def test_invalid_width_and_empty_input(self):
        with self.assertRaisesRegex(ValueError, "row width"):
            profile_rows([("too short",)])
        self.assertEqual(profile_rows([])["rows_retained"], 0)

    def test_workbook_immutable_and_validated(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "fixture.zip"
            make_archive(path)
            before = sha256(path)
            report = profile_archive(path, expected_sha=before, expected_rows=2)
            self.assertEqual(report["rows_retained"], 2)
            self.assertEqual(report["exact_repeat_rows_beyond_first"], 0)
            self.assertEqual(report["missing_cells_by_field"]["CustomerID"], 1)
            self.assertEqual(sha256(path), before)
            with self.assertRaisesRegex(ValueError, "Expected 3 data rows"):
                profile_archive(path, expected_rows=3)
            with self.assertRaisesRegex(ValueError, "SHA-256"):
                profile_archive(path, expected_sha="0" * 64)


if __name__ == "__main__":
    unittest.main()
