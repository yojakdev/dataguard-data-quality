"""Run a read-only DataGuard audit with an incident queue and quarantine references.

Only aggregate reports are public. A quarantine reference is a worksheet row
number plus its blocking rule(s), not a copy of the raw transaction.
"""
from __future__ import annotations

import argparse
from collections import Counter
import json
from pathlib import Path
import tempfile

from contracts import audit_rows
from ingest import EXPECTED_ROWS, EXPECTED_SHA256, HEADERS, open_validated_rows, sha256, validate_row_count
from quality_checks import is_missing


def audit_workflow(rows):
    """Combine field findings and repeat checks in one streaming traversal."""
    seen = Counter()
    missing = dict.fromkeys(HEADERS, 0)
    highest = Counter()
    quarantine = []
    rows_with_missing = 0

    def observe(position, row, findings):
        nonlocal rows_with_missing
        key = tuple((bool, value) if isinstance(value, bool) else value for value in row)
        repeat = seen[key] > 0
        seen[key] += 1
        absent = False
        for field, value in zip(HEADERS, row):
            if is_missing(value):
                missing[field] += 1
                absent = True
        rows_with_missing += absent
        blockers = sorted(f.rule for f in findings if f.severity == "block")
        warnings = any(f.severity == "warning" for f in findings) or repeat
        highest["block" if blockers else "warning" if warnings else "pass"] += 1
        if blockers:
            quarantine.append({"worksheet_row": position + 1, "blocking_rules": blockers})

    report = audit_rows(rows, observe=observe)
    total = report["data_rows"]
    extra = total - len(seen)
    repeat_groups = sum(count > 1 for count in seen.values())
    incidents = [
        {"rule": f["rule"], "severity": f["severity"], "count": f["rows"],
         "unit": "rows", "action": "quarantine from KPI view" if f["severity"] == "block"
         else "retain and review"}
        for f in report["findings"]
    ]
    if extra:
        incidents.append({"rule": "exact_repeat_candidate", "severity": "warning",
                          "count": extra, "unit": "rows beyond first",
                          "action": "retain and review; no unique line identifier"})
    volumes = Counter(f["rule"] for f in report["daily_volume_warnings"])
    for rule, count in sorted(volumes.items()):
        incidents.append({"rule": rule, "severity": "warning", "count": count,
                          "unit": "observed dates", "action": "investigate prior-only volume signal"})
    incidents.sort(key=lambda f: (f["severity"] != "block", f["rule"]))
    assert len(quarantine) == report["rows_blocked_from_kpi"]
    assert sum(highest.values()) == total
    return {
        "contract": report,
        "quality": {"data_rows": total, "distinct_parsed_rows": len(seen),
                    "exact_repeat_groups": repeat_groups,
                    "exact_repeat_rows_beyond_first": extra,
                    "rows_in_exact_repeat_groups": extra + repeat_groups,
                    "missing_cells_by_field": missing,
                    "rows_with_any_missing_field": rows_with_missing,
                    "rows_retained": total},
        "workflow": {"rows_by_highest_severity": {k: highest[k] for k in ("pass", "warning", "block")},
                     "repeat_policy": "only occurrences after first add a warning; all rows are retained",
                     "incident_status": "review_required" if incidents else "clear",
                     "quarantine_reference_count": len(quarantine),
                     "incidents": incidents},
    }, quarantine


def analyze_archive(path, *, expected_sha=EXPECTED_SHA256, expected_rows=EXPECTED_ROWS):
    with open_validated_rows(path, expected_sha=expected_sha) as (metadata, rows):
        report, quarantine = audit_workflow(rows)
        validate_row_count(report["contract"]["data_rows"], expected_rows)
    if sha256(path) != metadata["archive_sha256"]:
        raise ValueError("Archive changed during audit; no output published")
    return {"source": metadata, **report}, quarantine


def write_json(path, obj):
    """Write atomically; never leave a truncated report after an error."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                                     prefix=".dataguard-", delete=False) as stream:
        temp = Path(stream.name)
        try:
            json.dump(obj, stream, indent=2, allow_nan=False)
            stream.write("\n")
            stream.close()
            temp.replace(path)
        finally:
            stream.close()
            temp.unlink(missing_ok=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--quarantine", type=Path,
                        help="Optional local worksheet row references (no raw cell values)")
    args = parser.parse_args(argv)
    paths = [args.archive.resolve(), args.report.resolve()]
    if args.quarantine is not None:
        paths.append(args.quarantine.resolve())
    if len(set(paths)) != len(paths):
        parser.error("Archive, report and quarantine paths must be distinct")
    report, quarantine = analyze_archive(args.archive)
    if args.quarantine is not None:
        write_json(args.quarantine, {"source": report["source"], "references": quarantine})
    write_json(args.report, report)
    print(f"Audited {report['contract']['data_rows']:,} rows; "
          f"{len(quarantine):,} blocked from proposed KPI; "
          f"{len(report['workflow']['incidents'])} rule-level incidents.")


if __name__ == "__main__":
    main()
