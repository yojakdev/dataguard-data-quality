"""Day 2: read the immutable UCI workbook, validate its header, and count rows."""
from __future__ import annotations

import argparse
import hashlib
import io
import json
from contextlib import contextmanager
from pathlib import Path
from zipfile import ZipFile

from openpyxl import load_workbook

SOURCE_URL = "https://archive.ics.uci.edu/static/public/352/online%2Bretail.zip"
EXPECTED_SHA256 = "f5385cbb54bbebf7196389109c6b0621faab0c304e3702548165e71c84aede8b"
WORKBOOK = "Online Retail.xlsx"
HEADERS = (
    "InvoiceNo", "StockCode", "Description", "Quantity",
    "InvoiceDate", "UnitPrice", "CustomerID", "Country",
)
EXPECTED_ROWS = 541_909


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


@contextmanager
def open_validated_rows(path: Path, *, expected_sha: str | None = None):
    """Expose the checked source metadata and read-only row iterator.

    Consume the iterator within this context; the workbook closes on exit.
    Callers verify the final row count before returning any report.
    """
    digest = sha256(path)
    if expected_sha is not None and digest != expected_sha:
        raise ValueError("Archive SHA-256 differs from the pinned source")
    with ZipFile(path) as archive:
        # Read only the expected member; never extract arbitrary ZIP paths.
        if archive.namelist() != [WORKBOOK]:
            raise ValueError(f"Expected exactly one archive member: {WORKBOOK}")
        with archive.open(WORKBOOK) as member:
            payload = member.read()
    # Keep the XLSX bytes unchanged. openpyxl streams rows from this buffer.
    workbook = load_workbook(io.BytesIO(payload), read_only=True, data_only=True)
    try:
        if len(workbook.sheetnames) != 1:
            raise ValueError("Expected exactly one worksheet")
        sheet = workbook[workbook.sheetnames[0]]
        rows = sheet.iter_rows(values_only=True)
        header = next(rows, ())
        if header != HEADERS:
            raise ValueError(f"Header mismatch: expected {HEADERS!r}; got {header!r}")
        metadata = {
            "archive_sha256": digest,
            "workbook_sha256": hashlib.sha256(payload).hexdigest(),
            "worksheet": sheet.title,
            "columns": list(header),
        }
        yield metadata, rows
    finally:
        workbook.close()


def validate_row_count(row_count: int, expected_rows: int | None) -> None:
    if expected_rows is not None and row_count != expected_rows:
        raise ValueError(f"Expected {expected_rows} data rows; got {row_count}")


def inspect_archive(path: Path, *, expected_sha: str | None = None,
                    expected_rows: int | None = None) -> dict:
    """Return structural metadata without modifying or dropping rows."""
    with open_validated_rows(path, expected_sha=expected_sha) as (metadata, rows):
        row_count = sum(1 for _ in rows)
        validate_row_count(row_count, expected_rows)
        return {**metadata, "data_rows": row_count}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    args = parser.parse_args()
    manifest = inspect_archive(args.archive, expected_sha=EXPECTED_SHA256,
                               expected_rows=EXPECTED_ROWS)
    manifest = {"source_url": SOURCE_URL, "dataset_doi": "10.24432/C5BW33",
                "license": "CC BY 4.0", **manifest}
    print(json.dumps(manifest, indent=2))


if __name__ == "__main__":
    main()
