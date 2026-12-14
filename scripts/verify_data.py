"""Check the v1 snapshot independently, in memory or through a read-only connection."""
from collections import Counter, defaultdict
from decimal import Decimal

from scripts.generate_data import COUNTS, CUTOFF, START, Dataset


class IntegrityError(ValueError):
    """A dataset invariant failed."""


def require(condition: bool, message: str) -> None:
    if not condition:
        raise IntegrityError(message)


def money(value: Decimal) -> None:
    require(value.is_finite() and 0 < value < 10**10 and value.as_tuple().exponent >= -2,
            "Invalid monetary amount or scale")


def validate(data: Dataset) -> None:
    require({k: len(v) for k, v in data.items()} == COUNTS, "Unexpected counts")
    customers, products = data["customers"], data["products"]
    for customer in customers:
        require(customer[-1] < CUTOFF, "Registration outside snapshot")
    for category, _, _, price, _, created in products:
        require(1 <= category <= len(data["categories"]) and created < CUTOFF, "Invalid catalog")
        money(price)

    lines = defaultdict(dict)
    attempts = defaultdict(list)
    for oid, pid, qty, price in data["order_items"]:
        require(1 <= oid <= len(data["orders"]) and 1 <= pid <= len(products), "Orphan line")
        require(pid not in lines[oid] and type(qty) is int and qty > 0, "Invalid order line")
        money(price)
        lines[oid][pid] = (qty, price)
    for oid, _, _, state, amount, when in data["payments"]:
        require(1 <= oid <= len(data["orders"]), "Orphan payment")
        money(amount)
        attempts[oid].append((when, state, amount))

    buyers = Counter()
    sold = set()
    months = set()
    retries = False
    customers_used = set()
    states = Counter()
    for oid, (cid, placed, status, total, completed, cancelled) in enumerate(data["orders"], 1):
        money(total)
        require(1 <= cid <= len(customers) and customers[cid-1][-1] <= placed, "Invalid customer")
        require(START <= placed < CUTOFF, "Placement outside snapshot")
        require((completed is not None) == (status == "completed") and
                (cancelled is not None) == (status == "cancelled"), "Terminal status mismatch")
        end = completed or cancelled
        require(end is None or placed <= end < CUTOFF, "Invalid terminal date")
        require(bool(lines[oid]), "Missing order lines")
        require(all(products[p-1][-1] <= placed for p in lines[oid]), "Product not yet available")
        require(sum(q * p for q, p in lines[oid].values()) == total, "Line total mismatch")

        # Stable sort retains payment ID order for simultaneous attempts.
        outcomes = []
        for when, outcome, amount in sorted(attempts[oid], key=lambda row: row[0]):
            require(placed <= when < CUTOFF and (end is None or when <= end), "Invalid payment date")
            require(amount == total, "Payment amount mismatch")
            outcomes.append(outcome)
        paid = status in ("completed", "processing")
        allowed = {"successful"} if paid else {"failed", "pending"} if status == "pending" else {"failed"}
        require(all(x == "failed" for x in outcomes[:-1]) and
                (outcomes[-1] in allowed if outcomes else not paid), "Invalid payment sequence")
        customers_used.add(cid)
        states[status] += 1
        if status == "completed":
            buyers[cid] += 1
            sold.update(lines[oid])
            months.add(completed.astimezone(START.tzinfo).strftime("%Y-%m"))
            retries |= len(lines[oid]) == 2 and len(outcomes) > 1

    require(states == dict(completed=4250, cancelled=500, processing=150, pending=100),
            "Unexpected status distribution")
    require(len(customers_used) == 450 and len(buyers) == 440 and max(buyers.values()) > 1
            and len(sold) == 180 and retries and len(months) == 24, "Missing evaluation cases")


if __name__ == "__main__":
    from scripts.seed_db import main
    raise SystemExit(main(verify_only=True))
