import unittest
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from tempfile import TemporaryDirectory
from pathlib import Path
from io import BytesIO
from zipfile import ZipFile
from openpyxl import Workbook
from ingest import HEADERS, WORKBOOK, sha256
from contracts import audit_archive
from contracts import audit_rows, inspect_row, integer, money, volume_anomalies

def row(invoice="100001", stock="A", desc="Item", quantity=2,
        stamp=datetime(2011, 1, 3), price=3.25, customer=10001, country="UK"):
    return invoice, stock, desc, quantity, stamp, price, customer, country


class ContractTests(unittest.TestCase):
    def test_types_do_not_coerce_text_or_bool(self):
        for value in (None, True, "2", 1.5, float("inf"), float("nan")):
            self.assertIsNone(integer(value))
        for value in (True, "2.5", None, float("inf"), float("nan"), Decimal("NaN")):
            self.assertIsNone(money(value))
        self.assertEqual(integer(3.0), 3)
        self.assertEqual(money(.1), Decimal("0.1"))

    def test_cancellation_and_line_grain(self):
        r = audit_rows([row(), row(stock="B"), row(invoice="c100002", quantity=-1)])
        self.assertEqual(r["cancellation_prefix_rows"], 1)
        self.assertEqual(r["rows_by_highest_severity"], {"pass": 3, "warning": 0, "block": 0})
        self.assertEqual(Decimal(r["reconciliation"]["eligible_signed_value"]), Decimal("9.75"))

    def test_sign_and_zero_warnings_preserve_values(self):
        r = audit_rows([row(invoice="C100002", quantity=1),
                        row(quantity=-2), row(price=-2), row(quantity=0),
                        row(price=0)])
        self.assertEqual(r["rows_blocked_from_kpi"], 0)
        self.assertEqual(r["rows_by_highest_severity"]["warning"], 5)
        self.assertEqual(set(f["rule"] for f in r["findings"]),
                         {"positive_quantity_cancellation", "negative_quantity_non_cancellation",
                          "unit_price_negative", "unit_price_zero", "quantity_zero"})

    def test_missing_optional_customer_and_description(self):
        out = audit_rows([row(desc=" ", customer=None)])
        self.assertEqual(out["rows_eligible_for_kpi"], 1)
        self.assertEqual(out["rows_with_warning_including_blocked"], 1)
        self.assertEqual(len(out["findings"]), 2)

    def test_blocked_and_uncomputable_are_separate(self):
        report = audit_rows([row(), row(stock=None, quantity=1, price=7),
                             row(quantity=True), row(price="3")])
        r = report["reconciliation"]
        self.assertEqual(report["rows_retained_in_source"], 4)
        self.assertEqual(report["rows_blocked_from_kpi"], 3)
        self.assertEqual(r["uncomputable_rows"], 2)
        self.assertEqual(Decimal(r["input_computable_signed_value"]), Decimal("13.50"))
        self.assertEqual(Decimal(r["eligible_signed_value"]), Decimal("6.50"))
        self.assertEqual(Decimal(r["blocked_computable_signed_value"]), Decimal("7"))
        self.assertEqual(Decimal(r["difference"]), 0)

    def test_date_bounds_and_timezone(self):
        for value in ("2011-01-01", datetime(2012, 1, 1),
                      datetime(2011, 1, 1, tzinfo=timezone.utc)):
            findings, _, _, _ = inspect_row(row(stamp=value))
            self.assertTrue(any(f.severity == "block" for f in findings))

    def test_warn_and_block_count_once_each(self):
        out = audit_rows([row(stock=None, customer=None, desc=None)])
        self.assertEqual(out["rows_blocked_from_kpi"], 1)
        self.assertEqual(out["rows_by_highest_severity"]["block"], 1)
        self.assertEqual(out["rows_with_warning_including_blocked"], 1)
        self.assertEqual(len(out["findings"]), 3)

    def test_volume_uses_prior_observed_same_weekdays(self):
        start = date(2011, 1, 3)
        counts = {start - timedelta(days=1): 1,
                  **{start+timedelta(weeks=i): 100 for i in range(4)},
                  start+timedelta(weeks=4): 30,
                  start+timedelta(weeks=5): 500,
                  start+timedelta(weeks=6): 1}
        alerts = volume_anomalies(counts)
        self.assertEqual([a["rule"] for a in alerts], ["low_volume", "high_volume"])
        self.assertEqual([a["baseline_rows"] for a in alerts], [100, 100])
        self.assertEqual([a["date"] for a in alerts], [(start+timedelta(weeks=i)).isoformat() for i in (4,5)])

    def test_archive_entry_point_preserves_source(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "test.zip"
            workbook = Workbook()
            sheet = workbook.active
            sheet.append(HEADERS)
            sheet.append(row())
            sheet.append(row(invoice="C100002", quantity=-1))
            sheet.append(row(quantity="bad"))
            payload = BytesIO()
            workbook.save(payload)
            workbook.close()
            with ZipFile(path, "w") as archive:
                archive.writestr(WORKBOOK, payload.getvalue())
            fingerprint = sha256(path)
            report = audit_archive(path, expected_sha=fingerprint, expected_rows=3)
            self.assertEqual(report["rows_blocked_from_kpi"], 1)
            self.assertEqual(report["reconciliation"]["uncomputable_rows"], 1)
            self.assertEqual(Decimal(report["reconciliation"]["eligible_signed_value"]), Decimal("3.25"))
            self.assertEqual(sha256(path), fingerprint)
            with self.assertRaisesRegex(ValueError, "Expected 4 data rows"):
                audit_archive(path, expected_rows=4)

    def test_insufficient_history_and_zero_rows(self):
        self.assertEqual(volume_anomalies({date(2011, 1, 3): 1}), [])
        self.assertEqual(audit_rows([])["rows_eligible_for_kpi"], 0)
        with self.assertRaisesRegex(ValueError, "row width"):
            audit_rows([("short",)])

if __name__ == "__main__":
    unittest.main()
