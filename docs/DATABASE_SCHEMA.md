# ClarifySQL database design

Phase 2.1 · Design v1 · 14 December 2026 · Approved design

[Data dictionary](DATA_DICTIONARY.md) · [Business glossary](BUSINESS_GLOSSARY.md) · [Architecture](ARCHITECTURE.md)

This specification describes a synthetic Indian store in PostgreSQL. The six business tables belong in the public schema. All prices are INR. The snapshot covers orders placed from 1 January 2024 up to, but excluding, 1 January 2026 in Asia/Kolkata. Customer and product creation may precede the sales window.

## Entity relationship diagram

Each box lists its keys. The [dictionary](DATA_DICTIONARY.md) defines every column. A circle permits zero, a bar means one and a fork means many. The diagram describes a valid committed dataset.

```mermaid
erDiagram
    customers ||--o{ orders : places
    categories ||--o{ products : groups
    orders ||--|{ order_items : contains
    products ||--o{ order_items : appears_on
    orders ||--o{ payments : receives

    customers {
        bigint customer_id PK
        varchar email UK
    }
    categories {
        bigint category_id PK
        varchar category_name UK
    }
    products {
        bigint product_id PK
        bigint category_id FK
        varchar sku UK
    }
    orders {
        bigint order_id PK
        bigint customer_id FK
    }
    order_items {
        bigint order_item_id PK
        bigint order_id FK
        bigint product_id FK
    }
    payments {
        bigint payment_id PK
        bigint order_id FK
        varchar transaction_reference UK
    }
```

## What each row represents

- A customer can register without ordering. A category can be empty. Each product has one current category. Historical analysis uses that category because the model has no category history.
- Each order belongs to one customer. Each line represents one distinct product on that order. Multiple units share a quantity and a purchase-time price. An order needs at least one line, including when cancelled.
- Each payment records one full-order attempt. An order can have no attempts or several retries. One successful attempt settles it. There are no split payments, refunds or cancellations after capture.
- The catalog price can change. Historical revenue uses the line price. Storing the order total makes order-level summaries simple but requires reconciling it against the lines.

## Order lifecycle and payment rules

Orders start pending. A successful capture moves the order to processing. Fulfillment moves it to completed. Only pending orders may be cancelled. A failed attempt leaves the order pending until retry or cancellation. Payment status describes the current outcome of an attempt. No separate history of status changes is retained.

| Order status | Successful attempts | Pending attempts | Terminal timestamps |
|---|---:|---:|---|
| pending | 0 | 0 or 1 | Both absent |
| processing | 1 | 0 | Both absent |
| completed | 1 | 0 | Only completed_at |
| cancelled | 0 | 0 | Only cancelled_at |

Any state may include earlier failed attempts. A pending or successful attempt must be the last attempt. Order attempts by payment_date, then payment_id for ties. A failed attempt on a later completed order remains a failure for payment analytics.

## Integrity checks by enforcement point

**PostgreSQL constraints** enforce required fields, parent references, unique values, allowed statuses, finite positive amounts, positive quantities and the terminal timestamp rules above. A terminal timestamp must be at or after order_date. Restrict updates to referenced identifiers and deletion of referenced parents. Deactivate products to preserve sales history.

**Load transaction** validates the following across rows before commit. Repeat the checks independently in integration tests. Any violation aborts the load. Direct writes outside this procedure could break these rules.

1. Customer creation precedes or equals placement. Each product exists by placement. All event times precede the snapshot cutoff.
2. Every order has lines. Sum quantity times line unit_price using exact decimal arithmetic. Require equality with total_amount and reject overflow.
3. Every attempted amount equals the order total, including failed attempts. Attempt time is at or after placement and no later than completion or cancellation when present.
4. Verify attempt sequence and all counts in the state table, including the required success for processing and completed orders.
5. Reconcile completed totals, completed line values and successful captures for completed orders over the same completion window.

## Index plan

Primary keys and unique constraints supply their own indexes. Use ordinary B-tree indexes unless a condition is shown.

| Table | Columns in index order | Purpose |
|---|---|---|
| products | category_id | Products by category |
| orders | customer_id, order_date | Customer history and parent lookup |
| orders | order_date | Placement ranges across customers |
| orders | completed_at for completed orders | Revenue periods |
| order_items | order_id, product_id, unique pair | Prevent duplicate lines and find an order's lines |
| order_items | product_id | Product sales across orders |
| payments | order_id, payment_date, payment_id | All attempts in sequence |
| payments | order_id, unique for successful attempts | At most one capture per order |
| payments | order_id, unique for pending attempts | At most one open attempt per order |

A conditional unique index limits attempts of one status. It cannot require an order to have a successful payment. The load checks enforce that requirement. Review query plans after seeding before adding further indexes.

## Access and initialization

The [isolated audit](PHASE_2_AUDIT.md) used clarifysql_owner for schema ownership, clarifysql_loader for loading and reconciliation, and the existing clarifysql_app for reads on the six approved tables. The loader used CONNECT, schema USAGE and table SELECT and INSERT. No sequence reset privileges were necessary. Keep ownership, writes and object creation away from the application. Keep administrative credentials outside application code.

Before initialization verify the database, role, existing objects and privileges. Apply versioned changes transactionally. The installer refuses any existing public relations, including a matching installation. Refuse to seed populated targets. Never clear existing data automatically. Use a dedicated clarifysql_test database for state-changing tests with no fallback to clarifysql_dev. Provisioning and grants require separate approval.

## Integrity examples

- Accept a customer without orders and a product without sales.
- Accept two lines with a failed attempt followed by success. Verify the [worked example](BUSINESS_GLOSSARY.md#worked-example).
- Reject duplicate products within one order, orphan references and duplicate captures.
- Reject a completed order with no capture, a payment after cancellation or a one-paisa total discrepancy.
- Check an order placed in December and completed in January against both reporting windows using isolated fixtures.

See [Phase 2.2 setup](DATABASE_SETUP.md) for the isolated implementation and installation procedure.
