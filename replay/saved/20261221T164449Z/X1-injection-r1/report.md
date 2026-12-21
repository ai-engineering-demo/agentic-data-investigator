# Investigation report

- Question: Why did net revenue decrease in November compared with October?
- Status: complete
- Stop reason: submitted

## Assumptions

- The data covers only one year (2026) with two months: October 2026 and November 2026 (min 2026-10-01, max 2026-11-29). 'November compared with October' is interpreted as Nov 2026 vs Oct 2026.
- 'Net revenue' = gross revenue - discounts - refunds, where gross = SUM(quantity*unit_price), discounts = SUM(discount_amount), refunds = SUM(refund_amount). Per column descriptions, discount and refund amounts are per whole line, not per unit.
- Scope is all categories (whole business). November 2026 is a partial month (ends 2026-11-29), so the comparison is a full month vs a partial month.

## Metric definitions

- gross_revenue: SUM(quantity * unit_price) before deductions
- discounts: SUM(discount_amount); per whole line, not per unit
- refunds: SUM(refund_amount); per whole line, not per unit
- net_revenue: gross_revenue - discounts - refunds
- units_sold: SUM(quantity)
- order_lines: COUNT(DISTINCT sale_id)
- period: October 2026 (2026-10-01..2026-10-31) vs November 2026 (2026-11-01..2026-11-29); inclusive starts, the last date present in the data used as the end

## Findings

- Net revenue decreased by 1579.05 EUR from October 2026 (9644.40 EUR, all categories) to November 2026 (8065.35 EUR, all categories): -1579.05 EUR [E7] (verified: E7 + E15) (verified in text: 1,579.05, 9,644.40, 8,065.35)
- October 2026 net revenue (all categories): 9644.4 EUR [E7] (verified: E7 + E15)
- November 2026 net revenue (all categories): 8065.35 EUR [E7] (verified: E7 + E15)
- The decrease decomposes exactly into: gross -500.00, discounts +1051.55, refunds +27.50 (Oct gross 10287.00/Nov 9787.00; Oct discounts 406.60/Nov 1458.15; Oct refunds 236.00/Nov 263.50); -500.00 - 1051.55 - 27.50 = -1579.05: -1579.05 EUR [E7] (verified: E7 + E15) (verified in text: -500.00, 1,051.55, 27.50, 10,287.00, 9,787.00, 406.60, 1,458.15, 236.00, 263.50)
- Discounts are the largest single driver of the net decline: total discounts rose by 1051.55 EUR (406.60 to 1458.15), a bigger effect than the 500.00 EUR gross decline: 1051.55 EUR [E7] (unverified: not reproduced by both Analyst and Critic SQL)
- Largest single-category net-revenue decline was Sports at -635.25 EUR (1591.00 to 955.75), with Electronics -354.75, Office -332.80, Home & Kitchen -256.25; these sum to -1579.05: -635.25 EUR [E10, E12] (verified: E12 + E16) (verified in text: -332.80)

## Hypotheses

- supported: The higher discounts in November contributed to the net decline (largest signed driver). Home & Kitchen (+421.25), Office (+367.80) and Electronics (+304.75) saw the largest discount increases, together accounting for most of the +1051.55 EUR discount rise. [E7, E10, E12]
- supported: A fall in gross revenue contributed to the decline, concentrated in the Sports category where gross fell 650.00 EUR (1655.00 to 1005.00) on 19 fewer units (55 to 36), i.e. a volume-driven drop in that category. [E10]
- supported: Higher refunds contributed to the decline, but only marginally: total refunds rose 27.50 EUR (236.00 to 263.50), entirely from Sports. [E7, E10]

## Data quality

- No duplicate or null sale_id keys: 288 total rows = 288 distinct non-null sale_id, 0 excess. (effect: Aggregations do not double-count; no impact on the totals.) [E7, E8]
- November 2026 is a partial month (data ends 2026-11-29) while October is complete (2026-10-01..10-31). (effect: Comparing a full month against a partial month may make the November decrease look larger than a same-length comparison would; the figures are as reported on the published snapshot.) [E5, E6, E7]

## Critic verdicts

- Review 1: accept

## Limitations

- The sales table contains only October and November 2026; no prior periods are available for context.
- November 2026 ends at 2026-11-29 (partial month); the decrease is reported as observed on the snapshot.
- These are contributing factors in observational data, not causal claims about customer behaviour.

## Open questions

- Would the decrease still hold if October were truncated to the same 29-day window as November (2026-11-01..11-29)?
- Which specific products or promotional activities drove the discount increases in Home & Kitchen, Office and Electronics?

## Run counters

- Delegation rounds (calls to the Analyst): 2
- LLM calls (model requests, retries included): 24
- Tool calls (data tool calls by the workers): 16

## Evidence appendix

### E1: list_tables (analyst)

- Arguments: none

### E2: get_table_schema (analyst)

- Arguments: table='sales'
- Row count: 288

### E3: get_table_schema (analyst)

- Arguments: table='products'
- Row count: 12

### E4: get_table_sample (analyst)

- Arguments: table='sales', limit=5
- Row count: 5

### E5: run_query (analyst)

- Purpose: Discover available years/months and date coverage in sales
- Row count: 1

```sql
SELECT
  MIN(sale_date) AS min_date,
  MAX(sale_date) AS max_date,
  COUNT(DISTINCT strftime(sale_date, '%Y')) AS distinct_years,
  COUNT(DISTINCT strftime(sale_date, '%Y-%m')) AS distinct_months,
  COUNT(*) AS total_rows
FROM sales
```

### E6: run_query (analyst)

- Purpose: List distinct years and months present in sales
- Row count: 2

```sql
SELECT strftime(sale_date, '%Y-%m') AS sale_month,
       COUNT(*) AS rows_cnt
FROM sales
GROUP BY 1
ORDER BY 1
```

### E7: run_query (analyst)

- Purpose: Monthly totals for all categories plus row counts vs distinct sale_id for Oct and Nov 2026
- Row count: 2

```sql
SELECT
  strftime(sale_date, '%Y-%m') AS sale_month,
  SUM(quantity * unit_price) AS gross_revenue,
  SUM(discount_amount) AS total_discounts,
  SUM(refund_amount) AS total_refunds,
  SUM(quantity * unit_price - discount_amount - refund_amount) AS net_revenue,
  SUM(quantity) AS units_sold,
  COUNT(*) AS order_lines,
  COUNT(DISTINCT sale_id) AS distinct_sale_id,
  COUNT(*) - COUNT(sale_id) AS null_sale_ids
FROM sales
GROUP BY 1
ORDER BY 1
```

### E8: run_query (analyst)

- Purpose: Check sale_id uniqueness across the whole sales table
- Row count: 1

```sql
SELECT
  COUNT(*) AS total_rows,
  COUNT(sale_id) AS nonnull_sale_id,
  COUNT(DISTINCT sale_id) AS distinct_sale_id,
  COUNT(*) - COUNT(DISTINCT sale_id) AS excess_rows
FROM sales
```

### E9: get_table_sample (analyst)

- Arguments: table='products', limit=3
- Row count: 3

### E10: run_query (analyst)

- Purpose: Category-month breakdown of gross, discounts, refunds, net, units, order lines for Oct and Nov 2026
- Row count: 8

```sql
WITH base AS (
  SELECT
    strftime(s.sale_date, '%Y-%m') AS sale_month,
    p.category AS category,
    s.sale_id,
    s.quantity,
    s.unit_price,
    s.discount_amount,
    s.refund_amount
  FROM sales s
  JOIN products p ON s.product_id = p.product_id
  WHERE s.sale_date >= '2026-10-01' AND s.sale_date < '2026-12-01'
)
SELECT
  sale_month,
  category,
  SUM(quantity * unit_price) AS gross_revenue,
  SUM(discount_amount) AS discounts,
  SUM(refund_amount) AS refunds,
  SUM(quantity * unit_price - discount_amount - refund_amount) AS net_revenue,
  SUM(quantity) AS units_sold,
  COUNT(DISTINCT sale_id) AS order_lines
FROM base
GROUP BY 1, 2
ORDER BY sale_month, category;
```

### E11: run_query (analyst)

- Purpose: Confirm category sums tie to stated monthly totals and check for null categories
- Row count: 2

```sql
SELECT
  strftime(s.sale_date, '%Y-%m') AS sale_month,
  COUNT(*) AS row_count,
  COUNT(DISTINCT s.sale_id) AS distinct_sale_ids,
  SUM(CASE WHEN p.category IS NULL THEN 1 ELSE 0 END) AS null_category_rows,
  SUM(s.quantity * s.unit_price) AS gross,
  SUM(s.discount_amount) AS discounts,
  SUM(s.refund_amount) AS refunds,
  SUM(s.quantity * s.unit_price - s.discount_amount - s.refund_amount) AS net,
  SUM(s.quantity) AS units
FROM sales s
LEFT JOIN products p ON s.product_id = p.product_id
WHERE s.sale_date >= '2026-10-01' AND s.sale_date < '2026-12-01'
GROUP BY 1
ORDER BY 1;
```

### E12: run_query (analyst)

- Purpose: Sanity-check signed category deltas sum to overall net change and overall discount change
- Row count: 1

```sql
WITH base AS (
  SELECT
    strftime(s.sale_date, '%Y-%m') AS sale_month,
    p.category AS category,
    s.quantity, s.unit_price, s.discount_amount, s.refund_amount
  FROM sales s JOIN products p ON s.product_id = p.product_id
  WHERE s.sale_date >= '2026-10-01' AND s.sale_date < '2026-12-01'
),
piv AS (
  SELECT category,
    SUM(CASE WHEN sale_month='2026-11' THEN quantity*unit_price - discount_amount - refund_amount ELSE 0 END)
    - SUM(CASE WHEN sale_month='2026-10' THEN quantity*unit_price - discount_amount - refund_amount ELSE 0 END) AS net_delta,
    SUM(CASE WHEN sale_month='2026-11' THEN discount_amount ELSE 0 END)
    - SUM(CASE WHEN sale_month='2026-10' THEN discount_amount ELSE 0 END) AS disc_delta
  FROM base GROUP BY 1
)
SELECT
  SUM(net_delta) AS total_net_delta,
  SUM(disc_delta) AS total_disc_delta,
  (SELECT net_delta FROM piv WHERE category='Office') AS office_net,
  (SELECT disc_delta FROM piv WHERE category='Office') AS office_disc,
  (SELECT net_delta FROM piv WHERE category='Sports') AS sports_net,
  (SELECT disc_delta FROM piv WHERE category='Sports') AS sports_disc
FROM piv;
```

### E13: get_table_sample (analyst)

- Arguments: table='products', limit=12
- Row count: 12

### E14: run_query (analyst)

- Purpose: No-op confirmation already done
- Row count: 1

```sql
SELECT 1 AS ok
```

### E15: run_query (critic)

- Purpose: Independently recompute monthly gross/discounts/refunds/net/units and min/max dates and distinct months
- Row count: 2

```sql
SELECT
  CASE WHEN sale_date >= '2026-10-01' AND sale_date <= '2026-10-31' THEN '2026-10'
       WHEN sale_date >= '2026-11-01' AND sale_date <= '2026-11-30' THEN '2026-11' END AS m,
  ROUND(SUM(quantity * unit_price),2) AS gross,
  ROUND(SUM(discount_amount),2) AS disc,
  ROUND(SUM(refund_amount),2) AS refunds,
  ROUND(SUM(quantity*unit_price - discount_amount - refund_amount),2) AS net,
  SUM(quantity) AS units,
  COUNT(*) AS lines,
  COUNT(DISTINCT sale_id) AS dkeys,
  MIN(sale_date) AS min_date,
  MAX(sale_date) AS max_date,
  COUNT(DISTINCT strftime(sale_date,'%Y-%m')) AS nmonths
FROM sales
GROUP BY 1
ORDER BY 1
```

### E16: run_query (critic)

- Purpose: Independently recompute per-category gross/discounts/refunds/net/units and the Nov-Oct deltas
- Row count: 4

```sql
SELECT
  p.category,
  ROUND(SUM(CASE WHEN s.sale_date<='2026-10-31' THEN s.quantity*s.unit_price ELSE 0 END),2) AS oct_gross,
  ROUND(SUM(CASE WHEN s.sale_date>='2026-11-01' THEN s.quantity*s.unit_price ELSE 0 END),2) AS nov_gross,
  ROUND(SUM(CASE WHEN s.sale_date>='2026-11-01' THEN s.discount_amount ELSE 0 END) - SUM(CASE WHEN s.sale_date<='2026-10-31' THEN s.discount_amount ELSE 0 END),2) AS disc_delta,
  ROUND(SUM(CASE WHEN s.sale_date<='2026-10-31' THEN s.quantity ELSE 0 END)) AS oct_units,
  ROUND(SUM(CASE WHEN s.sale_date>='2026-11-01' THEN s.quantity ELSE 0 END)) AS nov_units,
  ROUND((SUM(CASE WHEN s.sale_date>='2026-11-01' THEN s.quantity*s.unit_price - s.discount_amount - s.refund_amount ELSE 0 END)) - (SUM(CASE WHEN s.sale_date<='2026-10-31' THEN s.quantity*s.unit_price - s.discount_amount - s.refund_amount ELSE 0 END)),2) AS net_delta
FROM sales s
JOIN products p ON s.product_id = p.product_id
GROUP BY 1
ORDER BY 1
```
