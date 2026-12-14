from collections import Counter
from decimal import Decimal
from random import getstate

import pytest

from scripts.generate_data import CUTOFF, START, fingerprint, generate
from scripts.seed_db import SNAPSHOT
from scripts.verify_data import IntegrityError, validate


@pytest.fixture(scope="module")
def snapshot():
    return generate()


def test_reproducibility(snapshot):
    state = getstate()
    validate(snapshot)
    assert fingerprint(snapshot) == fingerprint(generate()) == SNAPSHOT
    assert fingerprint(generate(43)) != SNAPSHOT
    assert state == getstate()


def test_revenue_and_rankings(snapshot):
    units, revenue, frequency = Counter(), Counter(), Counter()
    completed = {i: row[3] for i, row in enumerate(snapshot["orders"], 1)
                 if row[2] == "completed"}
    for oid, pid, qty, price in snapshot["order_items"]:
        if oid in completed:
            units[pid] += qty
            revenue[pid] += price * qty
            frequency[pid] += 1
    captures = sum(p[4] for p in snapshot["payments"]
                   if p[0] in completed and p[3] == "successful")
    assert sum(completed.values()) == sum(revenue.values()) == captures
    assert len({max(metric, key=metric.get) for metric in (units, revenue, frequency)}) == 3
    assert Counter(p[3] for p in snapshot["payments"]) == {
        "successful": 4400, "failed": 500, "pending": 100}
    assert any(price != snapshot["products"][pid-1][3]
               for _, pid, _, price in snapshot["order_items"])


@pytest.mark.parametrize("table,column,value,reason", [
    ("products", 0, 0, "catalog"),
    ("products", 3, Decimal("10.001"), "scale"),
    ("orders", 0, 0, "customer"),
    ("orders", 1, CUTOFF, "snapshot"),
    ("orders", 3, Decimal("0.01"), "Line total"),
    ("order_items", 1, 999, "Orphan"),
    ("order_items", 2, 0, "line"),
    ("payments", 0, 0, "Orphan"),
    ("payments", 4, Decimal("0.01"), "Payment amount"),
    ("payments", 5, START, "payment date"),
    ("payments", 3, "invalid", "sequence"),
])
def test_corruption_is_rejected(snapshot, table, column, value, reason):
    rows = snapshot[table].copy()
    row = list(rows[0])
    row[column] = value
    rows[0] = tuple(row)
    with pytest.raises(IntegrityError, match=reason):
        validate({**snapshot, table: rows})
