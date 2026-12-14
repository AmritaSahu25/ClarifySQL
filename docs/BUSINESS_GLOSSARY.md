# ClarifySQL business glossary

Glossary v1.0 · [Verified reference reports](REFERENCE_QUERIES.md) · [Audit](PHASE_2_AUDIT.md)

[Schema and lifecycle](DATABASE_SCHEMA.md) · [Column dictionary](DATA_DICTIONARY.md)

## Reporting calendar

Use Asia/Kolkata local time for all calendar boundaries. Include the start instant and exclude the end instant. Freeze evaluation at midnight on 1 January 2026. The sales window begins at midnight on 1 January 2024. Without a period, use all available history before the cutoff. Lifetime here means observed lifetime in this snapshot.

| Expression | Start included | End excluded |
|---|---|---|
| Last month, the previous full calendar month | 1 Dec 2025 | 1 Jan 2026 |
| Last 30 days, the preceding 30 full local days | 2 Dec 2025 | 1 Jan 2026 |
| Last quarter, the previous calendar quarter | 1 Oct 2025 | 1 Jan 2026 |
| Last year, the previous calendar year | 1 Jan 2025 | 1 Jan 2026 |

An order placed on 30 November and completed on 1 December counts toward November placements and December revenue. Unless specified otherwise, sales, customers who purchased and product rankings use completion time. The snapshot records current status and cannot reconstruct every earlier state.

## Orders and money

| Term | Definition |
|---|---|
| Orders placed | Count distinct orders by orders.order_date across all statuses, including cancellations. |
| Completed order | An order marked completed with completed_at and exactly one successful full payment. Count once by orders.completed_at. Missing payment evidence is an integrity failure. |
| Cancelled order | An order marked cancelled with cancelled_at and no successful or open attempt. Count cancellations by cancelled_at. |
| Revenue | Sum orders.total_amount once per completed order in the completion period. Exclude pending, processing and cancelled orders. |
| Collections | Sum successful payments.amount by payments.payment_date. A processing order may contribute collections before fulfillment. |
| Failed payments | Count failed attempts by payment_date, even when a later attempt succeeds. Count distinct order IDs only when asked for affected orders. |
| Average order value (AOV) | Revenue divided by the number of completed orders in the same period. A customer with three completed orders contributes three orders to the denominator. |

## Customer and product metrics

| Term | Definition |
|---|---|
| Purchasing or active customer | A distinct customer with at least one completed order in the period. |
| Repeat customer | A customer with at least two distinct completed orders in the period. One earlier purchase outside that period does not qualify. |
| Purchase frequency | Completed order count divided by distinct purchasing customers for the same period. Units are orders per purchasing customer. For a single customer, report their count of completed orders in that period. Q20 displays the population average to four decimal places. |
| Customer spend | Sum completed order totals for one customer. Rank by spend when asked for highest-spending customers. |
| Customers without orders | Registered customers with no placed orders in scope. A customer with only cancellations has placed orders but has no purchases. |
| Units sold | Sum order_items.quantity for completed orders. |
| Product revenue | Sum each completed line's quantity times order_items.unit_price. Use the purchase-time price even when the catalog price changes. |
| Category revenue | Sum product revenue by current category. Each product belongs to one category. |
| Product order count | Number of distinct completed orders containing the product, regardless of quantity. |
| Unsold product | A catalog product with zero completed units in scope, including products appearing exclusively on cancelled orders. |
| Best-selling product | Specify units, product revenue or distinct completed orders before ranking. Each measures a different outcome. |

## Calculation conventions

- Use exact decimal amounts. Round monetary averages to two places for display only, with half-paisa ties rounded up. Compare unrounded values for ranking.
- Empty totals and counts are zero. An average or ratio with a zero denominator is undefined and should be returned as null. A grouped report has no row for an absent group unless the question requests zero-activity groups.
- Group by stable identifiers. Equal metric values share a dense rank with no gap. Use ascending identifier to display tied rows consistently. For exactly N rows, use that order to break the cutoff tie. For the top N ranks, include all ties.
- Count a completed order once. Check for a successful payment without duplicating lines, or summarize each child table by order before combining them. Two different orders with equal totals both count.
- All amounts are INR. The model excludes discounts, separate tax and shipping charges, refunds and foreign exchange. Profit and margin are unsupported because no cost data exists.

## Worked example

Consider two completed orders in December for the same customer. These are illustrative figures for review.

| Order | Lines | Attempts | Revenue |
|---|---|---|---:|
| 101 | 2 keyboards at ₹1,500 and 1 mouse at ₹750 | Failed, then successful | ₹3,750 |
| 102 | 3 mice at ₹750 | Successful | ₹2,250 |

Revenue is ₹6,000 across two orders. AOV is ₹3,000. The one purchasing customer qualifies as a repeat customer, so frequency is 2 orders per purchasing customer. There is one failed attempt.

Order 101 has two lines and two attempts. Pairing every line with every attempt produces four rows and incorrectly raises its line sum to ₹7,500. Summing its two lines once gives ₹3,750.

Across both orders, mice lead by units (4 versus 2) and distinct orders (2 versus 1). Both products earn ₹3,000 and share first place by revenue.
