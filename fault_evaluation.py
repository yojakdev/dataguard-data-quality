"""Deterministic, labeled synthetic fault scenarios (not real retailer incidents)."""
from datetime import datetime
from decimal import Decimal
import json

from workflow import audit_workflow


def fixture():
    return [
        ("100001", "A", "Item A", 2, datetime(2011, 1, 3), 3, 101, "UK"),
        ("100001", "B", "Item B", 1, datetime(2011, 1, 3), 4, 101, "UK"),
        ("C100002", "A", "Item A", -1, datetime(2011, 1, 3), 3, 101, "UK"),
        ("100003", "A", "Item A", 1, datetime(2011, 1, 3), 3, 101, "UK"),
    ]


def replace(row, index, value):
    copy = list(row)
    copy[index] = value
    return tuple(copy)


def evaluate():
    clean = fixture()
    scenarios = [
        ("clean_control", clean, set(), 0, Decimal("10")),
        ("known_repeat", clean + [clean[0]], {"exact_repeat_candidate"}, 0, Decimal("16")),
        ("missing_customer", [replace(clean[0], 6, None)] + clean[1:],
         {"customer_id_missing"}, 0, Decimal("10")),
        ("quantity_text", [replace(clean[0], 3, "2")] + clean[1:],
         {"quantity_invalid_integer"}, 1, Decimal("4")),
        ("invalid_date", [replace(clean[0], 4, "bad date")] + clean[1:],
         {"invoice_date_invalid"}, 1, Decimal("4")),
        ("wrong_cancellation_sign", clean[:2] + [replace(clean[2], 3, 1)] + clean[3:],
         {"positive_quantity_cancellation"}, 0, Decimal("16")),
        ("missing_price", [replace(clean[0], 5, None)] + clean[1:],
         {"unit_price_invalid_numeric"}, 1, Decimal("4")),
    ]
    results = []
    for name, rows, expected, blocked, expected_eligible in scenarios:
        report, quarantine = audit_workflow(rows)
        actual = {f["rule"] for f in report["workflow"]["incidents"]}
        eligible = Decimal(report["contract"]["reconciliation"]["eligible_signed_value"])
        results.append({"scenario": name, "expected_rules": sorted(expected),
                        "observed_rules": sorted(actual), "expected_blocked_rows": blocked,
                        "observed_blocked_rows": len(quarantine),
                        "expected_eligible_signed_value": str(expected_eligible),
                        "observed_eligible_signed_value": str(eligible),
                        "passed": actual == expected and len(quarantine) == blocked
                        and eligible == expected_eligible})
    return {"scope": "Seven hand-built synthetic cases; not an estimate of real-world detection accuracy.",
            "cases": results, "passed": sum(r["passed"] for r in results),
            "total": len(results)}


if __name__ == "__main__":
    result = evaluate()
    print(json.dumps(result, indent=2))
    raise SystemExit(0 if result["passed"] == result["total"] else 1)
