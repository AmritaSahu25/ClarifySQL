# Reference SQL for snapshot v1.0

These 20 fixed PostgreSQL reports are evaluation fixtures. Keep answers and query files out of future generation context. They require the [v1 schema](DATABASE_SCHEMA.md), [synthetic snapshot](SYNTHETIC_DATA.md) and [glossary](BUSINESS_GLOSSARY.md). No extension, shared view or preceding query is required.

The [final audit](PHASE_2_AUDIT.md) repeated the full set on two independent snapshot builds. Report IDs can differ across builds when sequences have advanced. Compare business values and use the correct key mapping for each build.

## Reviewed results

| SQL | Question | Verified answer or check |
|---|---|---|
| [Q01](../database/reference_queries/q01_customers_by_city.sql) | Which customers live in Mumbai? | 52 registered customers, including those with no purchases |
| [Q02](../database/reference_queries/q02_expensive_products.sql) | Which ten products have the highest current prices? | Workstation 105 leads at ₹69,298.74 |
| [Q03](../database/reference_queries/q03_price_range.sql) | Which current prices are between ₹500 and ₹2,000 inclusive? | 78 products, ascending price |
| [Q04](../database/reference_queries/q04_customer_count.sql) | How many customers registered? | 500 |
| [Q05](../database/reference_queries/q05_order_statuses.sql) | How many orders are in each status? | 500 cancelled, 4,250 completed, 100 pending, 150 processing |
| [Q06](../database/reference_queries/q06_revenue.sql) | What is total revenue? | ₹56,713,581.34 |
| [Q07](../database/reference_queries/q07_average_order_value.sql) | What is average order value? | ₹13,344.37 |
| [Q08](../database/reference_queries/q08_last_month.sql) | What was last month's revenue? | ₹3,483,161.51 for December 2025 |
| [Q09](../database/reference_queries/q09_monthly_revenue.sql) | How did revenue change by calendar month? | 24 monthly totals, starting at ₹2,216,966.10 in January 2024 |
| [Q10](../database/reference_queries/q10_no_orders.sql) | Who never placed an order? | 50 customers. Cancellation-only customers are excluded. |
| [Q11](../database/reference_queries/q11_repeat_customers.sql) | Which customers made at least two purchases? | 438 repeat customers, highest count 44 |
| [Q12](../database/reference_queries/q12_customer_ranking.sql) | Who are the ten highest-spending customers? | 10 rows, highest spend ₹856,479.19 |
| [Q13](../database/reference_queries/q13_product_units.sql) | Rank products by units sold. | 180 sellers, USB Cable 100 leads with 1,906 units |
| [Q14](../database/reference_queries/q14_product_revenue.sql) | Rank products by purchase-time revenue. | 180 sellers, Notebook PC 107 leads with ₹3,648,826.14 |
| [Q15](../database/reference_queries/q15_product_orders.sql) | Rank products by distinct completed orders. | 180 sellers, Earbuds 100 leads with 624 orders |
| [Q16](../database/reference_queries/q16_unsold_products.sql) | Which products have never sold? | 20 products including inactive SKUs |
| [Q17](../database/reference_queries/q17_category_revenue.sql) | Rank categories by revenue. | 15 categories, Computers leads at ₹36,138,424.27 |
| [Q18](../database/reference_queries/q18_above_average.sql) | Which completed orders exceed the unrounded average? | 759 orders, smallest qualifying amount ₹13,361.76 |
| [Q19](../database/reference_queries/q19_successful_retries.sql) | Which orders had a failed attempt before success? | 250 orders, one row for each successful retry |
| [Q20](../database/reference_queries/q20_purchase_frequency.sql) | What is average purchase frequency? | 9.6591 completed orders per purchasing customer |

## Review decisions

- Q01–Q05 read the full customer or catalog population and all order states. Q02 includes inactive catalog entries. Q03 includes both endpoints. Stable IDs break display ties.
- Q06–Q09 and the purchase reports require completion and a successful payment matching the total. The schema enforces at most one capture. An existence check keeps retries from multiplying amounts. Run integrity checks first because missing payment evidence would exclude a sale.
- The reference clock is midnight on 1 January 2026 in Asia/Kolkata. Q08 uses a half-open local December interval. Q09 groups by local month even in a UTC session. Other lifetime reports cover the entire supplied snapshot. All 24 revenue rows sum to Q06. Q08 equals the last Q09 row.
- Q10 counts any placement. Q11 uses HAVING after counting completed orders by customer. Q12 gives tied amounts the same dense rank, then uses customer ID to return exactly ten rows when available.
- Q13–Q17 use distinct product IDs. Quantities, line amounts and distinct order counts answer different questions. The catalog price may change, so Q14 and Q17 use the price on each order line. Q16 includes products seen only on unfulfilled orders.
- Q18 uses a scalar subquery to compare with the exact average before display rounding. Q19 checks attempt time and payment ID in that order and includes retries regardless of fulfillment. Q20 averages buyer-level counts, equivalent to 4,250 divided by 440. Frequency is displayed to four decimals.

## Hand calculation

The [small fixture](../tests/reference_case.sql) extends the glossary example. Two orders for A total 2 × ₹1,500 + ₹750 + 3 × ₹750 = ₹6,000. Order 1 has two failures and one capture at the same timestamp. Q19 must return it once. B buys four keyboards at ₹1,500 for another ₹6,000. Both buyers share first rank. A processing payment and a cancelled order add no revenue.

The two orders for A complete at December's first instant and final second. B completes exactly at the next midnight. December revenue is ₹6,000 and lifetime fixture revenue is ₹12,000. Only this boundary fixture extends into January 2026. AOV is ₹4,000, only order 3 exceeds it and frequency is 3 / 2 = 1.5. The stand appears only on unfulfilled orders. C cancelled and D never ordered, so only D qualifies for Q10.

## Repeat the checks

[Pytest](../tests/test_reference_queries.py) executes only the 20 named reports on the isolated clarifysql_test database through clarifysql_app in a read-only repeatable-read transaction with a five-second statement limit. It compares complete ordered tuples, preserving duplicates and nulls. The snapshot check verifies the fingerprint, maps physical IDs in insertion order and calculates answers from the frozen generator in Python. The hand-calculated fixture provides an independent check of the generator-based expectations.

Use [approved isolated setup](DATABASE_SETUP.md) and supply CLARIFYSQL_TEST_PORT and CLARIFYSQL_TEST_APP_PASSWORD privately to the test process. Select one case per invocation. With no selected case the live tests skip. Provisioning and grants require explicit approval.

1. Use **empty** immediately after initialization and approved grants. Empty sums and counts are zero. Undefined averages are null and grouped reports have no rows.
2. Use **snapshot** after a [verified load](SYNTHETIC_DATA.md) on that target.
3. Use **worked** on a separate freshly initialized disposable target with untouched identities. Load tests/reference_case.sql once as clarifysql_loader in a single transaction using psql with -X -1 -v ON_ERROR_STOP=1. Do not load this example into a seeded or development database.

```powershell
$env:CLARIFYSQL_REFERENCE_CASE = 'snapshot'
try {
    .\.venv\Scripts\python.exe -B -m pytest -p no:cacheprovider -q tests/test_reference_queries.py
} finally {
    Remove-Item Env:CLARIFYSQL_REFERENCE_CASE
}
```

Each run includes one catalogue check, 20 full comparisons, 20 restricted executor comparisons, 80 evaluator comparisons and a result budget check. Phase 5.8 passed 122 checks each on empty and seeded PostgreSQL 19. Each metadata variant ran at both limits. Q13 through Q15 returned all 180 rows at the benchmark limit and truncated at 100 by default. Q11 has 438 rows and correctly signalled truncation at both limits. Phase 5.5 passed all 82 checks on each of the empty and seeded states. The evaluator tests wrap each reviewed query in both baseline and assisted metadata. The restricted checks compare up to 100 ordered rows and the truncation flag. The budget test lowers the cap to two bytes for Q04. Phase 5.3 passed 42 checks on each of the empty and seeded PostgreSQL 19 states. The original executor audit exercised live lock and statement timeouts. The later server-side cursor tests simulated timeout failures.

Close the private test process after use. The reports are static reviewed SQL. These tests do not provide a runtime executor for generated SQL.
