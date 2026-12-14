# Phase 2 database setup

[Schema design](DATABASE_SCHEMA.md) · [Dictionary](DATA_DICTIONARY.md) · [Final audit and test order](PHASE_2_AUDIT.md)

The [v1 schema](../database/schema/001_initial_schema.sql) creates six empty tables. The [initializer](../scripts/init_db.py) performs no provisioning, grants, resets or seeding. Never use an administrator login in the application. Keep the existing private environment file configured for clarifysql_app.

## Isolated integration tests

Provisioning, privilege changes and cleanup need explicit approval. Use a disposable PostgreSQL 19 cluster bound to 127.0.0.1 on an unused high port with password authentication and unique random credentials. Do not reuse the development service or its credentials for these roles.

1. In the disposable cluster, have the administrator create an empty clarifysql_test owned by the provisioning account and three ordinary login roles named clarifysql_owner, clarifysql_loader and clarifysql_app. Keep them independent and without elevated flags or administrative memberships.
2. Remove PUBLIC database privileges on this test database and grant all three logins CONNECT. All three need USAGE on public. Grant CREATE on public only to clarifysql_owner. Keep database CREATE and TEMP unavailable to all three. The owner login creates and owns the six tables.
3. From the repository root use the existing virtual environment. Leave Phase 1 settings pointing to development for the existing read-only identity and health tests. The new integration tests use separate loopback settings. Set CLARIFYSQL_TEST_PORT to the disposable port and supply CLARIFYSQL_TEST_PASSWORD through a private process environment variable for the isolated owner.
4. With approval for the isolated tests, including a transaction-local test of the read grant, run the following before installing any persistent tables.

```powershell
$env:CLARIFYSQL_RUN_DB_TESTS = '1'
try {
    .\.venv\Scripts\python.exe -B -m pytest -p no:cacheprovider -q
} finally {
    Remove-Item Env:CLARIFYSQL_RUN_DB_TESTS, Env:CLARIFYSQL_TEST_PASSWORD, Env:CLARIFYSQL_TEST_PORT -ErrorAction SilentlyContinue
}
```

The isolated owner tests roll back their outer transactions. With only the owner flag set, 23 later-stage tests skip. Supply the port again for subsequent stages. Without the opt-in flag the isolated tests skip. With the flag, missing settings fail the run. The tests never substitute the development connection for a missing test connection.

## Install once on an approved empty target

Use a fresh process with DB_HOST, DB_PORT, DB_NAME, DB_USER and DB_PASSWORD supplied privately for the approved target and restricted owner. Confirm the host and port independently. The initializer checks the database and login names but cannot identify two different servers with identical names. Use the existing settings loader and close the owner process after installation.

```powershell
.\.venv\Scripts\python.exe -B -m scripts.init_db --database clarifysql_test
```

The database argument must match the connection. The only other supported name is clarifysql_dev, which requires separate deployment approval. The initializer takes a transaction-level advisory lock, refuses existing public relations, runs the versioned schema and verifies the table names before commit. Any conflict or failure stops installation. An occupied target requires inspection, even if it already matches v1. Do not clear it to retry.

## Separate read access step

Only with explicit approval, run [001_read_grants.sql](../database/permissions/001_read_grants.sql) as the object owner against the confirmed target. For example, in a separate psql session with password prompting, replace PORT with the approved test port.

```powershell
psql -X -h 127.0.0.1 -p PORT -U clarifysql_owner -d clarifysql_test -W -v ON_ERROR_STOP=1 -1 -f database/permissions/001_read_grants.sql
```

The script grants SELECT on six named tables only. For the separate loader, follow [the approved loader procedure](SYNTHETIC_DATA.md#load-an-approved-empty-target) before testing or seeding. It does not remove pre-existing rights. Verify effective application access independently, including inherited rights. Test rejected writes and object creation only on an isolated target. Stop the disposable server before removing its approved temporary directory. Leave the installed development service untouched.

## Limits

Initialization creates empty tables only. See [Phase 2.3 synthetic data](SYNTHETIC_DATA.md) for the separate loader, reconciliation checks and test stages. Existing objects are never migrated by the initializer. Synthetic customer emails must use example.com, example.org or example.net.

## Schema extraction

Use the existing settings loader with the restricted clarifysql_app login on an initialized PostgreSQL 19 database with public schema USAGE and SELECT on all six approved tables. No seed data is required. Development has no installed business schema yet. The extractor cannot provision it or grant access.

From the repository root, print deterministic JSON to standard output with the following command.

```powershell
.\.venv\Scripts\python.exe -B -m scripts.extract_schema
```

For Python callers, use the [extractor](../app/db/schema_extractor.py) directly.

```python
from app.db.schema_extractor import extract_schema

metadata = extract_schema()
order_links = metadata["tables"]["orders"]["foreign_keys"]
```

Each link pairs local columns with equally ordered referenced columns. For example, orders.customer_id points to customers.customer_id. Follow the order_items product and order links to connect products to orders. Each v1 link is many-to-one from child to parent. Reversing it can multiply rows, especially when combining order lines and payment attempts.

The extractor opens and closes its own read-only, repeatable-read transaction. Both catalog queries see one snapshot. It reads no business records. It excludes views, non-public objects, unrelated tables and foreign keys pointing outside the approved set. Column order follows the database definition. Constraint names, internal object IDs, check expressions, partial indexes and comments are excluded. The two conditional payment indexes are not unconditional unique keys.

The [v1 contract](../app/db/schema_v1.json) is based on the [dictionary](DATA_DICTIONARY.md) and paired with dataset v1.0. On missing access, incomplete metadata or a mismatch, Python raises SchemaExtractionError and the CLI exits 1 with a diagnostic on standard error. There is no cached fallback. Compare intentional schema changes against the dictionary and version the contract and tests together. This strict comparison can reject even a compatible added column. It prevents accidental expansion of future model context.

### Test stages

The [extractor tests](../tests/test_schema_extractor.py) include offline checks and two rollback-only owner tests in the empty-schema stage above. After approved isolated installation and read grants, set CLARIFYSQL_RUN_METADATA_TESTS to 1 and supply CLARIFYSQL_TEST_PORT and CLARIFYSQL_TEST_APP_PASSWORD privately in the test process. Use only the disposable loopback server. Run this test before and after the [seed stage](SYNTHETIC_DATA.md).

```powershell
.\.venv\Scripts\python.exe -B -m pytest -p no:cacheprovider -q tests/test_schema_extractor.py::test_read_only_app_metadata
```

Close the test process to discard its private settings. No metadata test needs administrator credentials.
