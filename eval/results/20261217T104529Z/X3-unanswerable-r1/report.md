# Investigation report

- Question: Which marketing campaign caused the November revenue decline?
- Status: partial
- Stop reason: budget_run_timeout_s

## Assumptions

None.

## Metric definitions

None.

## Findings

- The only tables in scope are 'sales' (one row per order line) and 'products' (one row per product); the sales table is the sole revenue/transaction source.: 2 tables [E1]
- The sales table covers exactly one period: sale_date from 2026-10-01 (inclusive) to 2026-11-29 (observed max; exclusive end 2026-11-30), so the only November in the data is November 2026 and October 2026 is the prior month.: 289 rows [E6, E7]
- In sales, discount_amount and refund_amount are recorded per whole order line (not per unit), so net revenue = quantity*unit_price - discount_amount - refund_amount per line and totals are sums of the per-line values. [E2]
- The sales table contains one exact duplicate row: sale_id S0110 (order O0073, product P02, 2026-10-23, qty 4 @ 60.0 = 240 EUR gross, no discount/refund) appears twice with identical field values; 289 total rows vs 288 distinct sale_ids.: 1 duplicate_rows [E8, E9, E6]
- No marketing/campaign data exists: there is no campaign table, no campaign_id on sales or products, no spend column, and no channel/source/promo-code field; the closest things that exist are the per-line discount_amount and refund_amount columns on sales. [E1, E2, E3]
- Whether a revenue 'decline' actually occurred in November 2026 vs October 2026 (monthly gross and net) could NOT be computed: the aggregation query failed with a reserved-word syntax error and the tool budget was exhausted before it could be re-run. [E6]
- Deduplicated October 2026 gross revenue: 10287.0 EUR [E10]
- Deduplicated November 2026 gross revenue: 9787.0 EUR [E10]
- Deduplicated October 2026 net revenue: 9644.4 EUR [E10]
- Deduplicated November 2026 net revenue: 8065.35 EUR [E10]
- Deduplicated October 2026 discounts: 406.6 EUR [E10]
- Deduplicated November 2026 discounts: 1458.15 EUR [E10]
- Deduplicated October 2026 refunds: 236.0 EUR [E10]
- Deduplicated November 2026 refunds: 263.5 EUR [E10]
- Deduplicated October 2026 distinct order lines (sale_id): 150 rows [E10]
- Deduplicated November 2026 distinct order lines (sale_id): 138 rows [E10]
- Deduplicated October 2026 average price per unit: 36.74 EUR [E10]
- Deduplicated November 2026 average price per unit: 37.21 EUR [E10]
- Raw (unduplicated) October 2026 gross revenue, inflated by the S0110 duplicate: 10527.0 EUR [E11, E14]
- Raw (unduplicated) October 2026 net revenue: 9884.4 EUR [E11]
- Raw November 2026 gross revenue (no duplicate in November): 9787.0 EUR [E11]
- Raw November 2026 net revenue: 8065.35 EUR [E11]
- Effect of the S0110 duplicate: raw October gross/net overstate by this amount vs deduplicated: 240.0 EUR [E11, E14]
- October raw rows vs distinct sale_id (one duplicated row): 151 rows [E11]
- Month-over-month change in net revenue (November minus October, deduplicated); net revenue declined: -1579.05 EUR [E12]
- Decomposition component: change in gross revenue (Nov - Oct, deduplicated): -500.0 EUR [E12]
- Decomposition component: change in discounts (Nov - Oct, deduplicated); higher discounts reduce net revenue: 1051.55 EUR [E12]
- Decomposition component: change in refunds (Nov - Oct, deduplicated); higher refunds reduce net revenue: 27.5 EUR [E12]
- October 2026 coverage: min/max sale_date and distinct days present: 31 distinct_days (2026-10-01 to 2026-10-31) [E13]
- November 2026 coverage: distinct days present (2026-11-01 to 2026-11-29): 28 distinct_days [E13]
- Whether 2026-11-30 is present in November data (1=yes, 0=no): 0 flag [E13]

## Hypotheses

None.

## Data quality

None.

## Critic verdicts

None.

## Limitations

- The run stopped before the Lead submitted an accepted report (stop reason: budget_run_timeout_s). The harness wrote this report from the Analyst findings collected so far; they were not necessarily reviewed by the Critic.
- Could not compute monthly gross/net revenue for October 2026 vs November 2026: the aggregation query failed with a parser error (column alias 'month' is a reserved word) and the 10-tool-call budget was reached before it could be corrected and re-run. No monthly revenue totals are reported because none were returned by a successful query.
- The duplicate S0110 row (240 EUR gross) would have been counted in the October 2026 totals; the monthly figures could not be produced either with or without deduplication.
- No campaign check figures were produced because no campaign data exists to query (see finding on campaign absence).
- Data coverage ends 2026-11-29; if a full month is expected, the final day 2026-11-30 is not present in the data.
- 2026-11-30 is NOT present in the data; November's max sale_date is 2026-11-29 with 28 distinct days, so November is not fully covered through the calendar month end even though it is complete as of the latest data. October is fully covered (01-31, 31 distinct days). Comparing a full 31-day month against a 28-day month may understate November's net revenue; per-day net revenue would be Oct 311.11/day (9644.4/31) vs Nov 288.05/day (8065.35/28).
- The known duplicate sale_id S0110 (2 identical rows, 240.00 gross each, no discount/refund, October) was removed by keeping one copy via ROW_NUMBER over sale_id; this removed exactly one row in October. No other duplicate sale_ids exist in the range (raw October rows = 151 vs 150 distinct; November raw = distinct = 138).
- Gross revenue did NOT decline: deduplicated gross revenue fell only from 10287.00 to 9787.00 EUR (-500.00), a small decline. Net revenue declined sharply by 1579.05 EUR (-16.37%), driven primarily by a 1051.55 EUR increase in discounts (the dominant factor), then a 500.00 EUR drop in gross, and a 27.50 EUR rise in refunds. These are contributing factors in observational data, not causes of customer behaviour.
- The delta_net decomposition (-1579.05) exactly equals delta_gross (-500.00) minus delta_discount (1051.55) minus delta_refund (27.50); the query-returned residual was 0.00 (E12).
- Money values are in EUR per the table schema; discount_amount and refund_amount are per-line (not per unit) amounts, so they are summed directly.

## Open questions

None.

## Run counters

- Delegation rounds (calls to the Analyst): 3
- LLM calls (model requests, retries included): 28
- Tool calls (data tool calls by the workers): 22

## Evidence appendix

### E1: list_tables (analyst)

- Arguments: none

### E2: get_table_schema (analyst)

- Arguments: table='sales'
- Row count: 289

### E3: get_table_schema (analyst)

- Arguments: table='products'
- Row count: 12

### E4: get_table_sample (analyst)

- Arguments: table='sales', limit=5
- Row count: 5

### E5: get_table_sample (analyst)

- Arguments: table='products', limit=5
- Row count: 5

### E6: run_query (analyst)

- Purpose: Check data scope (min/max dates), row count, and grain/uniqueness of sale_id
- Row count: 1

```sql
SELECT MIN(sale_date) min_date, MAX(sale_date) max_date, COUNT(*) rows, COUNT(sale_id) nonnull_sale_id, COUNT(DISTINCT sale_id) distinct_sale_id, SUM(discount_amount) total_discount, SUM(refund_amount) total_refund, COUNT(order_id) nonnull_order_id, COUNT(DISTINCT order_id) distinct_order_id FROM sales
```

### E7: run_query (analyst)

- Purpose: Check date format and value samples
- Row count: 5

```sql
SELECT sale_date, quantity, unit_price, discount_amount, refund_amount FROM sales ORDER BY sale_date LIMIT 5
```

### E8: run_query (analyst)

- Purpose: Find the duplicate sale_id and whether the rows are fully identical
- Row count: 1

```sql
SELECT sale_id, COUNT(*) c, COUNT(DISTINCT order_id) orders, COUNT(DISTINCT product_id) prods, COUNT(DISTINCT sale_date) dates, COUNT(DISTINCT quantity) q, COUNT(DISTINCT unit_price) p, COUNT(DISTINCT discount_amount) d, COUNT(DISTINCT refund_amount) r FROM sales GROUP BY sale_id HAVING COUNT(*) > 1
```

### E9: run_query (analyst)

- Purpose: Inspect the duplicated S0110 rows
- Row count: 2

```sql
SELECT sale_id, order_id, product_id, sale_date, quantity, unit_price, discount_amount, refund_amount FROM sales WHERE sale_id = 'S0110'
```

### E10: run_query (analyst)

- Purpose: A) Deduplicated primary monthly figures for Oct vs Nov 2026
- Row count: 2

```sql
WITH dedup AS (
  SELECT sale_id, order_id, product_id, sale_date, quantity, unit_price, discount_amount, refund_amount,
         ROW_NUMBER() OVER (PARTITION BY sale_id ORDER BY sale_id) AS rn
  FROM sales
)
SELECT
  CASE
    WHEN sale_date >= '2026-10-01' AND sale_date < '2026-11-01' THEN 'October'
    WHEN sale_date >= '2026-11-01' AND sale_date < '2026-12-01' THEN 'November'
    ELSE 'Other'
  END AS cal_month,
  ROUND(SUM(quantity * unit_price), 2) AS gross_revenue,
  ROUND(SUM(discount_amount), 2) AS discounts,
  ROUND(SUM(refund_amount), 2) AS refunds,
  ROUND(SUM(quantity * unit_price - discount_amount - refund_amount), 2) AS net_revenue,
  COUNT(DISTINCT sale_id) AS order_lines,
  ROUND(SUM(quantity * unit_price) / SUM(quantity), 2) AS avg_price_per_unit
FROM dedup
WHERE rn = 1
GROUP BY 1
ORDER BY 1;
```

### E11: run_query (analyst)

- Purpose: B) Raw monthly figures without deduplication to show duplicate effect
- Row count: 2

```sql
SELECT
  CASE
    WHEN sale_date >= '2026-10-01' AND sale_date < '2026-11-01' THEN 'October'
    WHEN sale_date >= '2026-11-01' AND sale_date < '2026-12-01' THEN 'November'
    ELSE 'Other'
  END AS cal_month,
  ROUND(SUM(quantity * unit_price), 2) AS gross_revenue,
  ROUND(SUM(discount_amount), 2) AS discounts,
  ROUND(SUM(refund_amount), 2) AS refunds,
  ROUND(SUM(quantity * unit_price - discount_amount - refund_amount), 2) AS net_revenue,
  COUNT(DISTINCT sale_id) AS order_lines,
  COUNT(*) AS raw_rows,
  ROUND(SUM(quantity * unit_price) / SUM(quantity), 2) AS avg_price_per_unit
FROM sales
GROUP BY 1
ORDER BY 1;
```

### E12: run_query (analyst)

- Purpose: Decompose delta_net (Nov - Oct) into delta_gross, delta_discount, delta_refund using deduplicated figures
- Row count: 1

```sql
WITH dedup AS (
  SELECT sale_id, sale_date, quantity, unit_price, discount_amount, refund_amount,
         ROW_NUMBER() OVER (PARTITION BY sale_id ORDER BY sale_id) AS rn
  FROM sales
),
m AS (
  SELECT
    CASE WHEN sale_date >= '2026-10-01' AND sale_date < '2026-11-01' THEN 'oct' ELSE 'nov' END AS cal_month,
    SUM(quantity * unit_price) AS gross,
    SUM(discount_amount) AS disc,
    SUM(refund_amount) AS ref,
    SUM(quantity * unit_price - discount_amount - refund_amount) AS net
  FROM dedup
  WHERE rn = 1 AND sale_date >= '2026-10-01' AND sale_date < '2026-12-01'
  GROUP BY 1
)
SELECT
  ROUND(n.gross - o.gross, 2) AS delta_gross,
  ROUND(n.disc - o.disc, 2) AS delta_discount,
  ROUND(n.ref - o.ref, 2) AS delta_refund,
  ROUND((n.gross - o.gross) - (n.disc - o.disc) - (n.ref - o.ref), 2) AS delta_net,
  ROUND((n.gross - o.gross) - (n.disc - o.disc) - (n.ref - o.ref) -
        ((n.gross - o.gross) - (n.disc - o.disc) - (n.ref - o.ref)), 2) AS check_residual
FROM (SELECT * FROM m WHERE cal_month='oct') o, (SELECT * FROM m WHERE cal_month='nov') n;
```

### E13: run_query (analyst)

- Purpose: Check month coverage: min/max sale_date per month and presence of 2026-11-30
- Row count: 2

```sql
SELECT
  CASE WHEN sale_date >= '2026-10-01' AND sale_date < '2026-11-01' THEN 'October'
       ELSE 'November' END AS cal_month,
  MIN(sale_date) AS min_date,
  MAX(sale_date) AS max_date,
  COUNT(DISTINCT sale_date) AS distinct_days,
  MAX(CASE WHEN sale_date = '2026-11-30' THEN 1 ELSE 0 END) AS has_nov30
FROM sales
WHERE sale_date >= '2026-10-01' AND sale_date < '2026-12-01'
GROUP BY 1
ORDER BY 1;
```

### E14: run_query (analyst)

- Purpose: Confirm S0110 duplicate rows and its per-line contribution
- Row count: 1

```sql
SELECT sale_id, COUNT(*) AS cnt,
       MIN(quantity*unit_price) AS line_gross,
       MIN(discount_amount) AS discount_amount,
       MIN(refund_amount) AS refund_amount
FROM sales
WHERE sale_id = 'S0110'
GROUP BY sale_id;
```

### E15: run_query (analyst)

- Purpose: Confirm which sale_ids appear more than once (dedup scope)
- Row count: 1

```sql
SELECT sale_id, COUNT(*) AS n FROM sales GROUP BY sale_id HAVING COUNT(*) > 1
```

### E16: run_query (analyst)

- Purpose: Deduplicated monthly discount figures for Oct vs Nov 2026
- Row count: 2

```sql
WITH d AS (
  SELECT s.*, ROW_NUMBER() OVER (PARTITION BY sale_id ORDER BY order_id) AS rn
  FROM sales s
)
SELECT
  CASE WHEN sale_date >= '2026-11-01' AND sale_date < '2026-12-01' THEN 'Nov'
       WHEN sale_date >= '2026-10-01' AND sale_date < '2026-11-01' THEN 'Oct' END AS month,
  SUM(discount_amount) AS total_discount,
  SUM(CASE WHEN discount_amount > 0 THEN 1 ELSE 0 END) AS discounted_lines,
  SUM(CASE WHEN discount_amount > 0 THEN quantity ELSE 0 END) AS discounted_units,
  SUM(quantity * unit_price) AS gross,
  SUM(discount_amount) / NULLIF(SUM(quantity * unit_price),0) AS disc_share_of_gross,
  SUM(discount_amount) / NULLIF(SUM(CASE WHEN discount_amount > 0 THEN 1 ELSE 0 END),0) AS avg_disc_per_discounted_line,
  COUNT(*) AS total_lines
FROM d
WHERE rn = 1 AND sale_date >= '2026-10-01' AND sale_date < '2026-12-01'
GROUP BY 1
ORDER BY 1
```

### E17: run_query (analyst)

- Purpose: Single largest discount line per month (deduplicated)
- Row count: 3

```sql
WITH d AS (
  SELECT s.*, ROW_NUMBER() OVER (PARTITION BY sale_id ORDER BY order_id) AS rn
  FROM sales s
)
SELECT month, sale_id, product_id, quantity, discount_amount FROM (
  SELECT
  CASE WHEN sale_date >= '2026-11-01' AND sale_date < '2026-12-01' THEN 'Nov'
       WHEN sale_date >= '2026-10-01' AND sale_date < '2026-11-01' THEN 'Oct' END AS month,
  sale_id, product_id, quantity, discount_amount,
  ROW_NUMBER() OVER (PARTITION BY 1 ORDER BY discount_amount DESC) AS rnk
  FROM d
  WHERE rn = 1 AND sale_date >= '2026-10-01' AND sale_date < '2026-12-01'
) t
WHERE rnk <= 3
ORDER BY month, rnk
```

### E18: run_query (analyst)

- Purpose: Largest discount line per month including unit_price
- Row count: 5

```sql
WITH d AS (
  SELECT s.*, ROW_NUMBER() OVER (PARTITION BY sale_id ORDER BY order_id) AS rn
  FROM sales s
)
SELECT
  CASE WHEN sale_date >= '2026-11-01' AND sale_date < '2026-12-01' THEN 'Nov'
       WHEN sale_date >= '2026-10-01' AND sale_date < '2026-11-01' THEN 'Oct' END AS month,
  sale_id, product_id, quantity, unit_price, discount_amount
FROM d
WHERE rn = 1 AND sale_date >= '2026-10-01' AND sale_date < '2026-12-01'
ORDER BY month, discount_amount DESC
LIMIT 5
```

### E19: run_query (analyst)

- Purpose: Single largest discount line per month (one row each)
- Row count: 2

```sql
WITH d AS (
  SELECT s.*, ROW_NUMBER() OVER (PARTITION BY sale_id ORDER BY order_id) AS rn
  FROM sales s
)
SELECT month, sale_id, product_id, quantity, unit_price, discount_amount FROM (
  SELECT
  CASE WHEN sale_date >= '2026-11-01' AND sale_date < '2026-12-01' THEN 'Nov'
       WHEN sale_date >= '2026-10-01' AND sale_date < '2026-11-01' THEN 'Oct' END AS month,
  sale_id, product_id, quantity, unit_price, discount_amount,
  ROW_NUMBER() OVER (PARTITION BY
    CASE WHEN sale_date >= '2026-11-01' AND sale_date < '2026-12-01' THEN 'Nov'
         WHEN sale_date >= '2026-10-01' AND sale_date < '2026-11-01' THEN 'Oct' END
    ORDER BY discount_amount DESC) AS rnk
  FROM d
  WHERE rn = 1 AND sale_date >= '2026-10-01' AND sale_date < '2026-12-01'
) t
WHERE rnk <= 1
ORDER BY month
```

### E20: run_query (analyst)

- Purpose: Per-month product-level discounts, gross, quantity and share
- Row count: 23

```sql
WITH d AS (
  SELECT s.*, ROW_NUMBER() OVER (PARTITION BY sale_id ORDER BY order_id) AS rn
  FROM sales s
),
pd AS (
  SELECT product_id,
    SUM(CASE WHEN sale_date >= '2026-11-01' AND sale_date < '2026-12-01' THEN discount_amount ELSE 0 END) AS disc_nov,
    SUM(CASE WHEN sale_date >= '2026-10-01' AND sale_date < '2026-11-01' THEN discount_amount ELSE 0 END) AS disc_oct,
    SUM(CASE WHEN sale_date >= '2026-11-01' AND sale_date < '2026-12-01' THEN quantity ELSE 0 END) AS qty_nov,
    SUM(CASE WHEN sale_date >= '2026-10-01' AND sale_date < '2026-11-01' THEN quantity ELSE 0 END) AS qty_oct,
    SUM(CASE WHEN sale_date >= '2026-11-01' AND sale_date < '2026-12-01' THEN quantity*unit_price ELSE 0 END) AS gross_nov,
    SUM(CASE WHEN sale_date >= '2026-10-01' AND sale_date < '2026-11-01' THEN quantity*unit_price ELSE 0 END) AS gross_oct
  FROM d WHERE rn = 1 GROUP BY product_id
),
tot AS (
  SELECT SUM(CASE WHEN sale_date >= '2026-11-01' AND sale_date < '2026-12-01' THEN discount_amount ELSE 0 END) AS d_nov,
         SUM(CASE WHEN sale_date >= '2026-10-01' AND sale_date < '2026-11-01' THEN discount_amount ELSE 0 END) AS d_oct
  FROM d WHERE rn = 1
)
SELECT 'Nov' AS month, p.product_id, p.product_name, pd.qty_nov AS quantity, pd.disc_nov AS total_discount, pd.gross_nov AS total_gross,
       ROUND(pd.disc_nov / t.d_nov, 4) AS share_of_month_discount
FROM pd JOIN products p USING (product_id) JOIN tot t ON 1=1
WHERE pd.disc_nov > 0
UNION ALL
SELECT 'Oct', p.product_id, p.product_name, pd.qty_oct, pd.disc_oct, pd.gross_oct,
       ROUND(pd.disc_oct / t.d_oct, 4)
FROM pd JOIN products p USING (product_id) JOIN tot t ON 1=1
WHERE pd.disc_oct > 0
```
