"""DataGuard field contracts, signed-value reconciliation and daily volume checks.

Rules describe the intended analytical contract, not proof of fraud or corruption.
Rows remain immutable; blocked rows are excluded only from the proposed KPI view.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict, deque
from datetime import date, datetime, timedelta
from decimal import Decimal
import json
import math
from pathlib import Path
import re
from statistics import median
from typing import NamedTuple

from ingest import (
    EXPECTED_SHA256, EXPECTED_ROWS, HEADERS, open_validated_rows, validate_row_count,
)
from quality_checks import is_missing


class Finding(NamedTuple):
    rule: str
    severity: str


# These are analytical policy bounds (inclusive start, exclusive end).
WINDOW_START = datetime(2010, 12, 1)
WINDOW_END = datetime(2012, 1, 1)
ZERO = Decimal("0")


def integer(value):
    """Accept actual finite numeric integers; reject text, bool and fractions."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float) and math.isfinite(value) and value.is_integer():
        return int(value)
    return None


def money(value):
    """Use decimal text conversion for finite numeric cells, never binary floats."""
    if isinstance(value, bool) or not isinstance(value, (int, float, Decimal)):
        return None
    result = Decimal(str(value))
    return result if result.is_finite() else None


def code(value):
    if isinstance(value, str):
        return value.strip() if value.strip() else None
    n = integer(value)
    return str(n) if n is not None else None


def inspect_row(row):
    """Return rule findings, computable line value, parsed day and cancellation flag."""
    if len(row) != len(HEADERS):
        raise ValueError("Unexpected data row width")
    inv, stock, desc, qty, stamp, price, customer, country = row
    findings = []
    def add(rule, level="warning"):
        findings.append(Finding(rule, level))

    invoice, stock_code = code(inv), code(stock)
    quantity, unit_price = integer(qty), money(price)
    valid_date = isinstance(stamp, datetime) and stamp.tzinfo is None
    day = stamp.date() if valid_date else None
    cancellation = invoice is not None and invoice.upper().startswith("C")
    if invoice is None:
        add("invoice_missing_or_invalid", "block")
    elif not re.fullmatch(r"[Cc]?\d{6}", invoice):
        # Source includes adjustments/nonstandard invoice labels; retain for review.
        add("invoice_nonstandard_format")
    if stock_code is None:
        add("stock_code_missing_or_invalid", "block")
    if is_missing(desc):
        add("description_missing")
    elif not isinstance(desc, str):
        add("description_invalid_type")
    if quantity is None:
        add("quantity_invalid_integer", "block")
    elif quantity == 0:
        add("quantity_zero")
    elif quantity < 0 and not cancellation:
        add("negative_quantity_non_cancellation")
    elif quantity > 0 and cancellation:
        add("positive_quantity_cancellation")
    if not valid_date:
        add("invoice_date_invalid", "block")
    elif not WINDOW_START <= stamp < WINDOW_END:
        add("invoice_date_outside_source_window", "block")
    if unit_price is None:
        add("unit_price_invalid_numeric", "block")
    elif unit_price < ZERO:
        add("unit_price_negative")
    elif unit_price == ZERO:
        add("unit_price_zero")
    if is_missing(customer):
        add("customer_id_missing")
    elif integer(customer) is None or integer(customer) <= 0:
        add("customer_id_invalid")
    if not isinstance(country, str) or is_missing(country):
        add("country_missing_or_invalid", "block")
    signed = quantity * unit_price if quantity is not None and unit_price is not None else None
    return findings, signed, day, cancellation


def volume_anomalies(daily_counts):
    """Flag interior observed days vs the last four interior same weekdays.

    Exclude first/last observed days (possibly partial); interior days are assumed
    comparable, not verified complete. No observation is not
    evidence of an outage, so missing calendar days are not filled or flagged.
    Only prior observed dates are used. Thresholds are illustrative, not learned.
    """
    dates = sorted(daily_counts)
    previous = defaultdict(lambda: deque(maxlen=4))
    results = []
    for day in dates[1:-1]:
        count = daily_counts[day]
        history = previous[day.weekday()]
        if len(history) == 4:
            base = median(history)
            if base >= 20:
                ratio = count / base
                if ratio < .5 or ratio > 2:
                    results.append({"date": day.isoformat(), "observed_rows": count,
                                    "baseline_rows": base, "ratio": round(ratio, 4),
                                    "rule": "low_volume" if ratio < .5 else "high_volume"})
        history.append(count)
    return results


def audit_rows(rows, *, observe=None):
    """Aggregate contract findings and reconcile the computable signed values.

    The optional observer receives the 1-based data-row position, raw row and
    findings for a caller-owned in-memory audit; this return value contains
    no raw identifiers. Missing monetary values are counted explicitly,
    not silently treated as zero. Warnings do not exclude rows from KPI view.
    """
    counts = Counter()
    severities = Counter()
    daily_counts = Counter()
    daily_values = defaultdict(lambda: ZERO)
    input_value = accepted_value = excluded_value = ZERO
    total = blocked = warned = computable = uncomputable = cancellations = 0
    rule_severity = {}
    for row in rows:
        total += 1
        findings, signed, day, cancellation = inspect_row(row)
        if observe is not None:
            observe(total, row, findings)
        cancellations += bool(cancellation)
        is_block = any(f.severity == "block" for f in findings)
        is_warn = any(f.severity == "warning" for f in findings)
        blocked += is_block
        warned += is_warn
        severities["block" if is_block else "warning" if is_warn else "pass"] += 1
        for finding in findings:
            counts[finding.rule] += 1
            rule_severity[finding.rule] = finding.severity
        if day is not None and WINDOW_START.date() <= day < WINDOW_END.date():
            daily_counts[day] += 1
        if signed is None:
            uncomputable += 1
        else:
            computable += 1
            input_value += signed
            if is_block:
                excluded_value += signed
            else:
                accepted_value += signed
                daily_values[day] += signed

    # This invariant separates analytical eligibility from source completeness.
    assert input_value == accepted_value + excluded_value
    assert computable + uncomputable == total
    assert sum(severities.values()) == total
    assert sum(daily_values.values(), ZERO) == accepted_value
    return {
        "data_rows": total,
        "rows_retained_in_source": total,
        "rows_blocked_from_kpi": blocked,
        "rows_eligible_for_kpi": total - blocked,
        "rows_with_warning_including_blocked": warned,
        "rows_by_highest_severity": {k: severities[k] for k in ("pass", "warning", "block")},
        "cancellation_prefix_rows": cancellations,
        "findings": [{"rule": k, "severity": rule_severity[k], "rows": counts[k]}
                     for k in sorted(counts)],
        "reconciliation": {
            "currency": "GBP", "computable_rows": computable, "uncomputable_rows": uncomputable,
            "input_computable_signed_value": str(input_value),
            "eligible_signed_value": str(accepted_value),
            "blocked_computable_signed_value": str(excluded_value),
            "difference": str(input_value - accepted_value - excluded_value),
        },
        "daily": [{"date": d.isoformat(), "observed_rows": daily_counts[d],
                   "eligible_signed_value_gbp": str(daily_values[d])}
                  for d in sorted(daily_counts)],
        "daily_volume_warnings": volume_anomalies(daily_counts),
    }


def audit_archive(path, *, expected_sha=None, expected_rows=None):
    with open_validated_rows(path, expected_sha=expected_sha) as (metadata, rows):
        report = audit_rows(rows)
        validate_row_count(report["data_rows"], expected_rows)
    return {**metadata, **report}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    args = parser.parse_args()
    print(json.dumps(audit_archive(args.archive, expected_sha=EXPECTED_SHA256,
                                  expected_rows=EXPECTED_ROWS), indent=2))


if __name__ == "__main__":
    main()
