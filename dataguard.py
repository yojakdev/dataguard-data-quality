"""Day 1 monetary baseline for DataGuard. Inputs are validated fixture rows."""
from decimal import Decimal
from typing import Iterable

# (invoice ID, item code, quantity, price as a decimal string)
LineItem = tuple[str, str, int, str]


def signed_line_value(rows: Iterable[LineItem]) -> Decimal:
    """Sum signed line values in GBP; do not remove or infer duplicates."""
    return sum(
        (quantity * Decimal(unit_price) for _, _, quantity, unit_price in rows),
        start=Decimal("0"),
    )
