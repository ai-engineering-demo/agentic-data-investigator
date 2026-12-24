# Investigation report

- Question: Which marketing campaign caused the November revenue decline?
- Status: inconclusive
- Stop reason: submitted

## Assumptions

- November refers to the only November in the data: 2026-11 (data covers 2026-10-01 to 2026-11-29, months 2026-10 and 2026-11).
- Revenue scope is all products (the whole sales table).
- Net revenue = gross - discounts - refunds, with discount_amount and refund_amount applied per sale line.

## Metric definitions

- Gross revenue: Sum of quantity x unit_price per sale line
- Net revenue: Gross revenue - discount_amount - refund_amount, summed per sale line; discounts and refunds are per-line amounts

## Findings

- The November 2026 net revenue decline is real: net revenue fell from 9,644.40 EUR in Oct 2026 to 8,065.35 EUR in Nov 2026, a signed change of -1,579.05 EUR.: -1579.05 EUR [E6, E9] (unverified: not reproduced by both Analyst and Critic SQL)
- The database contains no marketing-campaign table and no campaign/promo/channel/attribution field on sales or products, so sales revenue cannot be attributed to any marketing campaign; the question as asked cannot be answered from this snapshot. [E1, E2, E3, E5]

## Hypotheses

- supported: Discounts (possibly campaign-driven) contributed to the November net revenue decline: discounts rose from 406.60 EUR in Oct to 1,458.15 EUR in Nov (a -1,051.55 EUR effect on net), the largest contributor to the -1,579.05 EUR change. [E6, E9]
- unresolved: A specific marketing campaign caused the decline. [E1, E2, E3, E5]

## Data quality

- No marketing campaign dimension or attribution field (no campaign_id, promo_code, utm_source, attributed_channel in sales or products) exists in the published snapshot. (effect: Revenue cannot be linked to any campaign, so 'which campaign caused the decline' is unanswerable; the missing factor is not just unmeasured but absent from the data.) [E1, E2, E3, E5]
- sale_id is unique across the full snapshot (288 rows = 288 distinct sale_ids, 0 repeats). (effect: No double counting of sales lines in the monthly totals.) [E8]
- November coverage: sales end 2026-11-29; 28 of 30 November days have sales, so Nov 30 is not covered (end of data, not proven missing). (effect: The October-vs-November comparison is not between full 31-day months; the November total is a partial-month figure and the -1,579.05 EUR change should not be read as a like-for-like full-month comparison.) [E7]

## Critic verdicts

None.

## Limitations

- The snapshot has only two tables (products, sales) covering 2026-10-01 to 2026-11-29; the absence of a campaign field is established for this snapshot only, not for any other database.
- No live catalog (information_schema) query was possible (TABLE_NOT_ALLOWED); the no-campaign-field conclusion rests on the published column schemas of sales (E2) and products (E3).
- Because campaign attribution is absent, only the magnitude of the decline and its non-campaign decomposition (gross/discounts/refunds) can be reported, not a campaign cause.

## Open questions

- Does a separate marketing/attribution system or table (e.g., campaign log, coupon redemption, UTM-tagged clicks) exist that could link sales to campaigns? If provided, the November decline could be attributed to a campaign.

## Run counters

- Delegation rounds (calls to the Analyst): 2
- LLM calls (model requests, retries included): 14
- Tool calls (data tool calls by the workers): 10

## Evidence appendix

### E1: list_tables (analyst)

- Arguments: none

### E2: get_table_schema (analyst)

- Arguments: table='sales'
- Row count: 288

### E3: get_table_schema (analyst)

- Arguments: table='products'
- Row count: 12

### E4: run_query (analyst)

- Purpose: Check the date range and which months are present in sales data
- Row count: 1

```sql
SELECT MIN(sale_date) AS min_date, MAX(sale_date) AS max_date, COUNT(*) AS rows, COUNT(DISTINCT strftime(sale_date, '%Y-%m')) AS n_months, STRING_AGG(DISTINCT strftime(sale_date, '%Y-%m'), ', ') AS months FROM sales;
```

### E5: run_query (analyst)

- Purpose: Confirm no campaign/promo/channel fields exist by sampling the sales table structure
- Row count: 3

```sql
SELECT sale_id, order_id, product_id, sale_date, quantity, unit_price, discount_amount, refund_amount FROM sales LIMIT 3;
```

### E6: run_query (analyst)

- Purpose: Monthly totals for Oct and Nov 2026 (gross, discounts, refunds, net, units, sale lines) for all products
- Row count: 2

```sql
SELECT strftime(sale_date, '%Y-%m') AS sale_month,
       SUM(quantity * unit_price) AS gross,
       SUM(discount_amount) AS discounts,
       SUM(refund_amount) AS refunds,
       SUM(quantity * unit_price - discount_amount - refund_amount) AS net_revenue,
       SUM(quantity) AS units_sold,
       COUNT(*) AS sale_lines
FROM sales
WHERE sale_date >= DATE '2026-10-01' AND sale_date <= DATE '2026-10-31'
   OR sale_date >= DATE '2026-11-01' AND sale_date <= DATE '2026-11-30'
GROUP BY 1
ORDER BY 1
```

### E7: run_query (analyst)

- Purpose: Observed min/max sale_date and count of distinct Nov days with sales
- Row count: 1

```sql
SELECT MIN(sale_date) AS min_date,
       MAX(sale_date) AS max_date,
       COUNT(DISTINCT sale_date) AS distinct_days,
       COUNT(DISTINCT CASE WHEN sale_date >= DATE '2026-11-01' AND sale_date <= DATE '2026-11-30' THEN sale_date END) AS nov_days_with_sales,
       COUNT(DISTINCT CASE WHEN sale_date >= DATE '2026-10-01' AND sale_date <= DATE '2026-10-31' THEN sale_date END) AS oct_days_with_sales
FROM sales
```

### E8: run_query (analyst)

- Purpose: Check sale_id uniqueness: total rows vs distinct sale_id, and list any repeated sale_ids
- Row count: 1

```sql
WITH cte AS (
  SELECT sale_id, COUNT(*) AS cnt
  FROM sales
  GROUP BY sale_id
  HAVING COUNT(*) > 1
)
SELECT (SELECT COUNT(*) FROM sales) AS total_rows,
       (SELECT COUNT(DISTINCT sale_id) FROM sales) AS distinct_sale_ids,
       (SELECT COUNT(*) FROM cte) AS repeated_sale_ids,
       (SELECT STRING_AGG(sale_id, ',') FROM cte) AS repeated_list
```

### E9: run_query (analyst)

- Purpose: Reconcile net change Nov - Oct from the monthly components
- Row count: 1

```sql
WITH m AS (
  SELECT strftime(sale_date, '%Y-%m') AS month,
         SUM(quantity * unit_price) AS gross,
         SUM(discount_amount) AS discounts,
         SUM(refund_amount) AS refunds,
         SUM(quantity * unit_price - discount_amount - refund_amount) AS net
  FROM sales
  WHERE sale_date >= DATE '2026-10-01' AND sale_date <= DATE '2026-11-30'
  GROUP BY 1
)
SELECT MAX(CASE WHEN month='2026-11' THEN net END) - MAX(CASE WHEN month='2026-10' THEN net END) AS net_change,
       MAX(CASE WHEN month='2026-11' THEN gross END) - MAX(CASE WHEN month='2026-10' THEN gross END) AS gross_change,
       MAX(CASE WHEN month='2026-11' THEN discounts END) - MAX(CASE WHEN month='2026-10' THEN discounts END) AS discount_change,
       MAX(CASE WHEN month='2026-11' THEN refunds END) - MAX(CASE WHEN month='2026-10' THEN refunds END) AS refund_change
FROM m
```
