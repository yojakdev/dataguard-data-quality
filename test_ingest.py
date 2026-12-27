"""Small synthetic workbooks test the structural contract without network access."""
import io
import tempfile
import unittest
from pathlib import Path
from zipfile import ZipFile

from openpyxl import Workbook

from ingest import HEADERS, WORKBOOK, inspect_archive, sha256


def make_archive(path, header=HEADERS, *, member=WORKBOOK):
    workbook = Workbook()
    sheet = workbook.active
    sheet.append(header)
    # Two legitimate product rows share an invoice ID; customer ID may be blank.
    sheet.append(("100001", "A", "Item A", 2, "2011-01-01", 3, None, "United Kingdom"))
    sheet.append(("100001", "B", "Item B", 1, "2011-01-01", 4, 10001, "United Kingdom"))
    data = io.BytesIO()
    workbook.save(data)
    workbook.close()
    with ZipFile(path, "w") as archive:
        archive.writestr(member, data.getvalue())


class IngestionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "fixture.zip"

    def test_expected_schema_and_all_rows(self):
        make_archive(self.path)
        observed = inspect_archive(self.path, expected_sha=sha256(self.path), expected_rows=2)
        self.assertEqual(observed["columns"], list(HEADERS))
        self.assertEqual(observed["data_rows"], 2)
        self.assertEqual(observed["archive_sha256"], sha256(self.path))

    def test_header_mismatch(self):
        make_archive(self.path, header=HEADERS[:-1] + ("Region",))
        with self.assertRaisesRegex(ValueError, "Header mismatch"):
            inspect_archive(self.path)

    def test_extra_column(self):
        make_archive(self.path, header=HEADERS + ("Unexpected",))
        with self.assertRaisesRegex(ValueError, "Header mismatch"):
            inspect_archive(self.path)

    def test_wrong_workbook_member(self):
        make_archive(self.path, member="other.xlsx")
        with self.assertRaisesRegex(ValueError, "archive member"):
            inspect_archive(self.path)

    def test_wrong_checksum(self):
        make_archive(self.path)
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            inspect_archive(self.path, expected_sha="0" * 64)

    def test_wrong_row_count(self):
        make_archive(self.path)
        with self.assertRaisesRegex(ValueError, "Expected 3 data rows"):
            inspect_archive(self.path, expected_rows=3)


if __name__ == "__main__":
    unittest.main()
