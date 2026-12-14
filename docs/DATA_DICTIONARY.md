# ClarifySQL data dictionary

Schema v1.0 · [Verified metadata contract](../app/db/schema_v1.json) · [Audit](PHASE_2_AUDIT.md)

[Relationships and integrity rules](DATABASE_SCHEMA.md) · [Business glossary](BUSINESS_GLOSSARY.md)

All six tables use the public schema. PK means primary key, FK means foreign key and UK means unique key. Every PK is a database-generated, always-identity bigint. Each FK references the named parent's primary key. Referenced parents cannot be deleted or rekeyed while in use.

Fields marked Yes are mandatory. No permits null. Conditional permits null only as specified by the order status. All populated text must contain a non-whitespace character and be trimmed. Normalize emails to lowercase and SKUs to uppercase before storage and enforce that form. Other unique text uses exact stored spelling. Use synthetic contact details only, with example.com, example.org or example.net. The schema check accepts these three domains.

All timestamps are finite instants supplied explicitly for reproducibility. Interpret reporting boundaries in Asia/Kolkata. All monetary fields are finite, strictly positive INR values with up to ten integer digits and two fractional digits. Reject excess fractional precision before loading. No implicit defaults except identity keys and the product activity flag.

## customers

One row per registered customer. People with matching names remain distinct.

| Column | PostgreSQL type | Required | Meaning and rules |
|---|---|---|---|
| customer_id | bigint | Yes | PK, stable customer identifier |
| full_name | varchar(150) | Yes | Synthetic display name |
| email | varchar(254) | Yes | UK, normalized synthetic email |
| city | varchar(100) | Yes | Current home city |
| state | varchar(100) | Yes | Current Indian state or union territory |
| created_at | timestamptz | Yes | Registration instant |

## categories

One row per catalog category. Categories form a flat list.

| Column | PostgreSQL type | Required | Meaning and rules |
|---|---|---|---|
| category_id | bigint | Yes | PK, category identifier |
| category_name | varchar(100) | Yes | UK, canonical category label |
| description | text | No | Optional explanation of category scope |

## products

One row per catalog SKU. An inactive product remains available for historical joins.

| Column | PostgreSQL type | Required | Meaning and rules |
|---|---|---|---|
| product_id | bigint | Yes | PK, product identifier |
| category_id | bigint | Yes | FK to categories.category_id |
| product_name | varchar(200) | Yes | Display name, may repeat |
| sku | varchar(64) | Yes | UK, uppercase stock keeping unit |
| unit_price | numeric(12,2) | Yes | Current catalog price per unit |
| is_active | boolean | Yes | Currently offered for sale, defaults to true |
| created_at | timestamptz | Yes | Catalog entry instant |

## orders

One row per placed order. The amount remains available even for cancelled orders.

| Column | PostgreSQL type | Required | Meaning and rules |
|---|---|---|---|
| order_id | bigint | Yes | PK, order identifier |
| customer_id | bigint | Yes | FK to customers.customer_id |
| order_date | timestamptz | Yes | Placement instant |
| status | varchar(16) | Yes | One of pending, processing, completed, cancelled |
| total_amount | numeric(12,2) | Yes | Sum of quantity times purchase-time price across lines |
| completed_at | timestamptz | Conditional | Present only and always for completed orders, at or after placement |
| cancelled_at | timestamptz | Conditional | Present only and always for cancelled orders, at or after placement |

## order_items

One row per distinct product within an order. The pair (order_id, product_id) must be unique.

| Column | PostgreSQL type | Required | Meaning and rules |
|---|---|---|---|
| order_item_id | bigint | Yes | PK, line identifier |
| order_id | bigint | Yes | FK to orders.order_id |
| product_id | bigint | Yes | FK to products.product_id |
| quantity | integer | Yes | Positive whole number of units |
| unit_price | numeric(12,2) | Yes | Price per unit fixed at placement |

## payments

One row per payment attempt. Retry attempts receive fresh references. At most one successful and at most one pending attempt per order, subject to the stricter [state rules](DATABASE_SCHEMA.md#order-lifecycle-and-payment-rules).

| Column | PostgreSQL type | Required | Meaning and rules |
|---|---|---|---|
| payment_id | bigint | Yes | PK, attempt identifier and tie-breaker |
| order_id | bigint | Yes | FK to orders.order_id |
| transaction_reference | varchar(100) | Yes | UK, synthetic reference assigned at initiation |
| payment_method | varchar(20) | Yes | One of upi, card, net_banking, wallet |
| status | varchar(16) | Yes | One of pending, successful, failed |
| amount | numeric(12,2) | Yes | Full amount attempted, equal to the order total |
| payment_date | timestamptz | Yes | Attempt instant, treated as capture time for successful attempts |

Payment processing latency is outside this model. A failed amount contributes zero captured funds. A successful capture on a processing order contributes to collections before it contributes to revenue.
