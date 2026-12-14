# Phase 2 verification and reproduction record

14 December 2026 · ClarifySQL v0.1.0 · Schema and dataset v1.0

**Passed in isolation.** Two independent PostgreSQL 19.0 clusters reproduced the same logical data, schema metadata and business results. All 111 distinct tests passed across stages. Phase 3 has not started. No persistent development installation was made.

## Scope and evidence

The audit used the working tree on the local main branch at the Phase 1 baseline. The Phase 2 modules, SQL, tests and guides were untracked at the time. README and requirements had uncommitted edits. A checkout of that commit alone lacks Phase 2. This audit used the existing Python 3.14.4 environment. It did not reinstall from a clean clone. All 31 version pins matched, including Faker 40.69.0, and pip check found no dependency conflicts.

| Acceptance check | Evidence |
|---|---|
| [Schema](DATABASE_SCHEMA.md) and [dictionary](DATA_DICTIONARY.md) | Six tables, 35 columns, six identity keys, five foreign keys, five unique constraints and eight explicit indexes. Tests rejected orphan records, invalid values, duplicate captures and invalid status dates. |
| Safe initialization and loading | The initializer refused occupied targets. A forced failure after loading payments rolled back the load. Retry passed. Existing and partially populated targets were preserved. |
| [Synthetic data](SYNTHETIC_DATA.md) | Both builds contained 500 customers, 15 categories, 200 products, 5,000 orders, 12,000 lines and 5,000 attempts. Independent app verification matched the pre-commit digest. |
| [Business definitions](BUSINESS_GLOSSARY.md) | 4,250 completed orders. Completed totals, historical line revenue and matching captures reconciled to INR 56,713,581.34. December 2025 contributed INR 3,483,161.51. |
| [Metadata extraction](DATABASE_SETUP.md#schema-extraction) | Restricted app output matched the approved v1 contract before and after loading. The extractor excluded an unrelated table and an external relationship. |
| [Reference SQL](REFERENCE_QUERIES.md) | 20 reports matched all expected rows on four database states. USB Cable 100 led on units, Notebook PC 107 on revenue and Earbuds 100 on distinct completed orders. |
| Privileges | On both builds the app read six tables. Effective access checks showed no table writes and no database or public schema creation rights. PostgreSQL denied attempted insert, update, delete, permanent table creation and temporary table creation. Loader had SELECT and INSERT on six tables and no update, delete, truncate, trigger, references or maintenance rights. |
| Development baseline | The read-only diagnostic connected to clarifysql_dev as clarifysql_app. Public relation count was zero. Database CREATE, TEMP and public schema CREATE were unavailable. |

## Two independent builds

Build A ran the loader rollback tests first. Build B loaded immediately after initialization. Transaction rollback can advance identity sequences, so the two databases represent the same purchases with different physical IDs.

| Measure | A, after retry tests | B, fresh identities |
|---|---:|---:|
| First customer ID | 1,001 | 1 |
| First order ID | 10,001 | 1 |
| Total records | 22,715 | 22,715 |
| Snapshot reports passed | 20/20 | 20/20 |

Both builds matched the following SHA-256 values. The [loader](../scripts/seed_db.py) maps keys to ordinal positions before hashing logical rows. For metadata, hash the UTF-8 bytes of Python's json.dumps(extract_schema(), sort_keys=True) with default separators. This differs from hashing the indented CLI text.

```text
data       6952cb5562aa48e650dea4f3d78da1d32d12717e5ff7ae164464186e12bce6fc
metadata   5063c0f2e0b36b5e2d8aac2105cf73c03301995f8c8f80464ba5f48c1d1fb226
```

For comparisons using literal IDs, use build B's procedure. For analytics, compare ordered business results with the correct ID mapping. Both clusters used random credentials, loopback-only ports, separate non-administrative logins and isolated data directories. After the snapshot checks, the second temporary snapshot database was renamed within that cluster to allow an independent empty database for the worked example. Both clusters stopped and their temporary files were removed.

## Test sequence

Use PowerShell at the repository root. Keep private settings out of source control. The default diagnostic and tests use existing development identity settings for the five live Phase 1 checks. The remaining integration stages use isolated connections. Obtain explicit approval for administration, grants and cleanup before repeating the live stages.

```powershell
.\.venv\Scripts\python.exe -B -m pip check
.\.venv\Scripts\python.exe -B -m scripts.check_db
.\.venv\Scripts\python.exe -B -m scripts.generate_data
.\.venv\Scripts\python.exe -B -m pytest -p no:cacheprovider --collect-only -q
.\.venv\Scripts\python.exe -B -m pytest -p no:cacheprovider -q --tb=short
```

The default run passed 52 and skipped 59 opt-in tests. The 52 are included in the first stage below. No single database state satisfies every fixture. Run each stage in a separate process with only the indicated settings. The linked guides give commands, role requirements and environment variables.

| Stage | Procedure | Final audit result |
|---|---|---|
| A1 | [Owner tests](DATABASE_SETUP.md#isolated-integration-tests) with empty public schema. Defer the two live loader tests, live app extraction and 20 report cases. | 88 passed in 8.51 s, 23 deferred |
| A2 | [Install and grant](DATABASE_SETUP.md#install-once-on-an-approved-empty-target), including [loader access](SYNTHETIC_DATA.md#load-an-approved-empty-target). Run [empty reports](REFERENCE_QUERIES.md#repeat-the-checks). | 20 passed in 0.23 s |
| A3 | Run [loader rollback tests](SYNTHETIC_DATA.md#reproduce-the-two-loader-test-stages) and [app metadata test](DATABASE_SETUP.md#test-stages) before committing data. | 2 passed in 2.46 s and 1 in 0.32 s |
| A4 | Load as loader. Verify as app. Repeat app metadata and run snapshot reports. | 1 passed in 0.36 s and 20 in 0.91 s |
| B1 | Repeat initialization, grants, load and app verification in a fresh cluster without intermediate seed tests. | Metadata passed in 0.32 s and 20 reports in 0.72 s |
| B2 | Load only the [worked fixture](../tests/reference_case.sql) into a separate fresh test database. Run worked reports. | 20 passed in 0.23 s |

The distinct count is 88 + 20 + 2 + 1 = 111, including the original 26. Repeated runs do not increase this count. The 80 report executions include 20 each on empty, A, B and worked data. Test durations are observations from this machine. No coverage percentage or performance benchmark was measured.

## Limits and next boundary

- No live development tables or persistent sample rows remain. Extraction and reports need an initialized target. No roles or privileges were changed on the installed development service.
- Initial installation is one-shot. The loader refuses populated tables. Cross-table checks run during loading and verification. They cannot prevent later direct writes. The advisory lock coordinates cooperating processes only.
- The synthetic distribution is designed for evaluation. There are no costs, profits, refunds, discounts, shipping charges or separate taxes. All reporting uses INR, Asia/Kolkata and a fixed 1 January 2026 cutoff.
- The metadata contract covers approved columns and keys rather than every PostgreSQL object. The 20 static reports are reviewed fixtures. No model-generated SQL executor, LLM integration or comparative accuracy results exist.
- Stop for review. [Phase 3](ROADMAP.md) requires separate approval.
