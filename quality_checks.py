"""Day 3: read-only exact-repeat and missing-field warning profile."""
from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path

from ingest import (
    EXPECTED_ROWS, EXPECTED_SHA256, HEADERS, open_validated_rows,
    validate_row_count,
)


def is_missing(value: object) -> bool:
    """Flag blank worksheet cells and empty/whitespace-only text, not zero."""
    return value is None or (isinstance(value, str) and not value.strip())


def profile_rows(rows) -> dict:
    """Count warnings; return aggregates only, never row values or identifiers.

    Equality uses all eight parsed cell values with no string normalization or
    rounding. Numeric equality follows Python (e.g. 1 equals 1.0). We retain
    type distinctness for booleans, preventing False from matching numeric 0.
    Identical values are repeat candidates, not proof of duplicated business
    events. Data rows are not removed or changed.
    """
    counts = Counter()
    missing = dict.fromkeys(HEADERS, 0)
    rows_with_missing = 0
    total = 0
    for row in rows:
        if len(row) != len(HEADERS):
            raise ValueError("Unexpected data row width")
        total += 1
        key = tuple((bool, value) if isinstance(value, bool) else value
                    for value in row)
        counts[key] += 1
        absent = False
        for name, value in zip(HEADERS, row):
            if is_missing(value):
                missing[name] += 1
                absent = True
        rows_with_missing += absent

    repeated_groups = sum(count > 1 for count in counts.values())
    extra_repeats = total - len(counts)
    return {
        "data_rows": total,
        "distinct_parsed_rows": len(counts),
        "exact_repeat_groups": repeated_groups,
        "exact_repeat_rows_beyond_first": extra_repeats,
        "rows_in_exact_repeat_groups": extra_repeats + repeated_groups,
        "missing_cells_by_field": missing,
        "rows_with_any_missing_field": rows_with_missing,
        "rows_retained": total,
    }


def profile_archive(path: Path, *, expected_sha: str | None = None,
                    expected_rows: int | None = None) -> dict:
    """Run both checks on the structurally checked immutable source."""
    with open_validated_rows(path, expected_sha=expected_sha) as (metadata, rows):
        result = profile_rows(rows)
        validate_row_count(result["data_rows"], expected_rows)
        return {**metadata, **result}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    args = parser.parse_args()
    report = profile_archive(args.archive, expected_sha=EXPECTED_SHA256,
                             expected_rows=EXPECTED_ROWS)
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
