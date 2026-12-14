# Reproducing ClarifySQL snapshot v1.0

[Database setup](DATABASE_SETUP.md) · [Dictionary](DATA_DICTIONARY.md) · [Metric definitions](BUSINESS_GLOSSARY.md)

## Generate without a database

Use Python 3.14.4 and the pinned requirements in the existing virtual environment. From the repository root run the following commands. The generator prints counts and a SHA-256 digest without writing records to disk or opening a database connection.

```powershell
.\.venv\Scripts\python.exe -B -m pip check
.\.venv\Scripts\python.exe -B -m scripts.generate_data
.\.venv\Scripts\python.exe -B -m pytest -p no:cacheprovider tests/test_data_integrity.py
```

[The generator](../scripts/generate_data.py) uses separate local random and Faker 40.69.0 instances seeded with 42, locale en_IN, example.com emails and synthetic catalog models. The sales window spans 2024 and 2025 in Asia/Kolkata, ending before midnight on 1 January 2026. The generator uses a fixed calendar and exact decimal prices. The 2024 price is 93% of the current price, rounded to paise.

Expected logical SHA-256

```text
6952cb5562aa48e650dea4f3d78da1d32d12717e5ff7ae164464186e12bce6fc
```

The digest covers all six tables in canonical JSON with sorted table keys, UTC timestamps and decimal strings. The loader orders rows by generated key and translates foreign keys to one-based row positions. Gaps in database sequences after rollback do not affect the digest. For evaluation involving literal ID values use a freshly initialized database with untouched identities. Treat a changed digest as a reason to investigate dependency or data drift before intentionally versioning a new snapshot.

## Observed dataset

| Table | Rows | Cases |
|---|---:|---|
| customers | 500 | 50 without orders, 10 with cancellations only, 440 purchasing customers |
| categories | 15 | One category per product |
| products | 200 | 20 without completed sales, including 5 inactive products |
| orders | 5,000 | 4,250 completed, 500 cancelled, 150 processing, 100 pending |
| order_items | 12,000 | One to four distinct products per order |
| payments | 5,000 | 4,400 successful, 500 failed, 100 pending |

250 orders have a failed attempt followed by success. Another 250 cancellations have no attempt. This explains why payment and order counts match even though the relationship permits multiple attempts.

Sales span all 24 months. The model weights the last quarter, frequent buyers and selected popular products. Pending and processing orders are near the cutoff. The mix is designed to test analytics and does not estimate real purchasing behavior. It excludes refunds, profit, taxes and shipping. Registration dates are relative to the first order or the cutoff for non-buyers.

Completed revenue reconciles to INR 56,713,581.34. USB Cable 100 leads by units (1,906), Notebook PC 107 by revenue (INR 3,648,826.14), and Earbuds 100 by distinct completed orders (624). These are calculations on synthetic records.

## Load an approved empty target

1. Follow [database setup](DATABASE_SETUP.md) through schema initialization and the separate app read grant. Provisioning, grants and cleanup require explicit approval. Use a dedicated local PostgreSQL 19 test cluster. Do not repurpose the application login.
2. With approval, have the administrator provision clarifysql_loader as an ordinary isolated login with CONNECT and public schema USAGE, without CREATE, TEMP, administrative flags or elevated memberships. Have the object owner apply [the separate loader grants](../database/permissions/002_loader_grants.sql) on the approved target. Only SELECT and INSERT on the six tables are needed. Do not give the loader ownership, update, delete or sequence reset rights.
3. Confirm host, port, database and login independently. In a dedicated process set DB_HOST, DB_PORT, DB_NAME, DB_USER and DB_PASSWORD privately for the isolated loader using the existing settings loader. Keep the application environment file unchanged. Run the following once.

```powershell
.\.venv\Scripts\python.exe -B -m scripts.seed_db --database clarifysql_test
```

4. Close the loader process. In a new process targeting the same server and database with the restricted clarifysql_app settings run the read-only check.

```powershell
.\.venv\Scripts\python.exe -B -m scripts.verify_data --database clarifysql_test
```

Both commands must report the expected digest. No development deployment is approved. The database argument must match the connected database. The scripts recognize only clarifysql_test and clarifysql_dev. They cannot distinguish different servers with identical database names.

## Failure behavior and verification

[Seeding](../scripts/seed_db.py) takes the same advisory lock as initialization. It checks all six tables before writing, then validates the in-memory snapshot, loads through COPY in dependency order and checks the stored rows before committing. A populated table causes refusal. An error rolls back all inserted rows. Identity sequences may still advance. There is no overwrite option. Use a dedicated target without unrelated concurrent writers because advisory locks coordinate only cooperating scripts.

[Validation](../scripts/verify_data.py) checks cardinality, parent references, order lines, amount scale, exact totals, date boundaries, terminal statuses, attempt order, captures and evaluation cases. These checks run during loading and verification. Later direct changes can invalidate the snapshot.

## Reproduce the two loader test stages

See the [final test sequence](PHASE_2_AUDIT.md) for owner, metadata and reference checks. For the loader tests, CLARIFYSQL_SEED_PORT is the same isolated port supplied as CLARIFYSQL_TEST_PORT in other stages.

The first stage needs an empty schema. Use the Phase 2.2 owner test setup with CLARIFYSQL_RUN_DB_TESTS enabled and the separate loader flag unset. Keep the existing Phase 1 development identity settings for this run. The second stage needs the six installed but empty tables and approved loader grants. Run it before the committed seed command above. Supply CLARIFYSQL_SEED_PORT and CLARIFYSQL_TEST_LOADER_PASSWORD privately for that loopback test target.

```powershell
$env:CLARIFYSQL_RUN_SEED_TESTS = '1'
try {
    .\.venv\Scripts\python.exe -B -m pytest -p no:cacheprovider tests/test_seed_db.py
} finally {
    Remove-Item Env:CLARIFYSQL_RUN_SEED_TESTS, Env:CLARIFYSQL_SEED_PORT, Env:CLARIFYSQL_TEST_LOADER_PASSWORD -ErrorAction SilentlyContinue
}
```

The two live loader tests use outer rollback transactions. They exercise late failure, retry with sequence gaps, repeated loading and preservation of partial existing data. Without opt-in those tests skip. Use a separate fresh target for benchmarks requiring original numeric IDs.
