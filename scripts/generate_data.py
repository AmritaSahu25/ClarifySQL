"""ClarifySQL snapshot v1.0. Rows use one-based logical references in load order."""
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import hashlib
import json
from random import Random
from zoneinfo import ZoneInfo

from faker import Faker

SEED = 42
IST = ZoneInfo("Asia/Kolkata")
START = datetime(2024, 1, 1, tzinfo=IST)
CUTOFF = datetime(2026, 1, 1, tzinfo=IST)
COUNTS = dict(customers=500, categories=15, products=200, orders=5000,
              order_items=12000, payments=5000)
Dataset = dict[str, list[tuple]]

# Category, product families, representative price in rupees.
CATALOG = [
    ("Electronics", ("Earbuds", "Speaker", "Smartwatch"), 2499),
    ("Computers", ("Laptop", "Notebook PC", "Workstation"), 54999),
    ("Mobile accessories", ("USB Cable", "Phone Stand", "Case"), 249),
    ("Clothing", ("Shirt", "Kurta", "Jacket"), 999),
    ("Footwear", ("Sneakers", "Sandals", "Loafers"), 1499),
    ("Home and kitchen", ("Kettle", "Saucepan", "Blender"), 1799),
    ("Books", ("Atlas", "Cookbook", "Travel Guide"), 399),
    ("Beauty", ("Cleanser", "Shampoo", "Serum"), 499),
    ("Sports", ("Yoga Mat", "Cricket Bat", "Dumbbell"), 1199),
    ("Furniture", ("Desk", "Chair", "Bookshelf"), 6999),
    ("Office supplies", ("Pen Set", "Planner", "Folder"), 199),
    ("Toys", ("Puzzle", "Blocks", "Board Game"), 799),
    ("Grocery", ("Tea", "Coffee", "Cashews"), 349),
    ("Wellness", ("Heat Pack", "Massager", "Foam Roller"), 899),
    ("Travel", ("Backpack", "Suitcase", "Duffel"), 2999),
]
PLACES = [("Mumbai", "Maharashtra"), ("Pune", "Maharashtra"), ("Delhi", "Delhi"),
          ("Kolkata", "West Bengal"), ("Bengaluru", "Karnataka"), ("Chennai", "Tamil Nadu"),
          ("Hyderabad", "Telangana"), ("Jaipur", "Rajasthan"), ("Ahmedabad", "Gujarat")]


def generate(seed: int = SEED) -> Dataset:
    rng = Random(seed)
    fake = Faker("en_IN")
    fake.seed_instance(seed)
    data: Dataset = {name: [] for name in COUNTS}
    for i in range(500):
        data["customers"].append((fake.name().strip(), f"buyer{i+1:04}@example.com",
                                  *rng.choice(PLACES), START - timedelta(days=rng.randint(1, 365))))
    data["categories"] = [(name, None) for name, _, _ in CATALOG]
    for i in range(200):
        category = i % len(CATALOG)
        _, families, base = CATALOG[category]
        model = i // len(CATALOG)
        name = f"{families[model % 3]} {100 + model}"
        price = Decimal(base * rng.randint(75, 130)).scaleb(-2)
        data["products"].append((category + 1, name, f"SKU{i+1:04}", price, i < 195,
                                 START - timedelta(days=rng.randint(1, 180))))

    # Reserve 50 non-buyers, 10 cancellation-only customers and 20 unsold SKUs.
    # 250 cancellations without attempts balance 250 successful retries.
    events = []
    for i in range(5000):
        status = ("completed" if i < 4250 else "cancelled" if i < 4750
                  else "processing" if i < 4900 else "pending")
        if status in ("pending", "processing"):
            placed = CUTOFF - timedelta(minutes=rng.randint(60, 720 if status == "pending" else 4320))
        else:
            day = START + timedelta(days=rng.randrange(727))
            if rng.random() < 0.16:
                day = datetime(rng.choice((2024, 2025)), rng.choice((10, 11, 12)),
                               rng.randint(1, 27), tzinfo=IST)
            placed = day + timedelta(hours=rng.randint(7, 22), minutes=rng.randrange(60))
        if i < 440:
            customer = i + 1
        elif 4250 <= i < 4260:
            customer = 441 + i - 4250
        else:
            customer = rng.randint(1, 60 if rng.random() < 0.35 else 440)
        events.append((placed, i, customer, status))

    sizes = [1] * 1000 + [2] * 1800 + [3] * 1400 + [4] * 800
    rng.shuffle(sizes)
    for oid, (placed, i, customer, status) in enumerate(sorted(events), 1):
        # Keep at least one two-line retry for join-multiplication tests.
        ids = rng.sample(range(1, 181), sizes[i])
        featured = i + 1 if i < 180 else rng.choice((1, 1, 3, 11)) if rng.random() < .30 else None
        if featured and featured not in ids:
            ids[0] = featured
        total = Decimal("0.00")
        for pid in ids:
            price = data["products"][pid - 1][3]
            if placed.year == 2024:
                price = (price * Decimal("0.93")).quantize(Decimal("0.01"))
            qty = rng.randint(3, 8) if pid == 3 else rng.choice((1, 1, 1, 2, 3)) if price < 3000 else 1
            data["order_items"].append((oid, pid, qty, price))
            total += price * qty
        completed = placed + timedelta(hours=rng.randint(24, 72)) if status == "completed" else None
        cancelled = placed + timedelta(hours=rng.randint(1, 12)) if status == "cancelled" else None
        data["orders"].append((customer, placed, status, total, completed, cancelled))
        attempts = ["successful"]
        if i < 250:
            attempts = ["failed", "successful"]
        elif status == "cancelled":
            attempts = [] if i < 4500 else ["failed"]
        elif status == "pending":
            attempts = ["pending"]
        for n, outcome in enumerate(attempts, 1):
            method = rng.choice(("upi", "upi", "card", "net_banking", "wallet"))
            data["payments"].append((oid, f"TX-{oid:05}-{n}", method, outcome, total,
                                     placed + timedelta(minutes=5 * n)))
    # Stagger registration relative to each customer's first purchase.
    first = {}
    for cid, placed, *_ in data["orders"]:
        first.setdefault(cid, placed)
    for cid, row in enumerate(data["customers"], 1):
        registered = first.get(cid, CUTOFF) - timedelta(days=rng.randint(1, 90))
        data["customers"][cid-1] = (*row[:-1], registered)
    return data


def fingerprint(data: Dataset) -> str:
    """Hash ordered logical rows, independent of session timezone and identity gaps."""
    def encode(value: object) -> str:
        if isinstance(value, datetime):
            return value.astimezone(timezone.utc).isoformat()
        return str(value)

    payload = json.dumps(data, default=encode, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode()).hexdigest()


if __name__ == "__main__":
    snapshot = generate()
    print({name: len(rows) for name, rows in snapshot.items()})
    print(fingerprint(snapshot))
