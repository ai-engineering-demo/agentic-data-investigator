# Investigation report

- Question: Why did net revenue decrease in November compared with October?
- Status: complete
- Stop reason: submitted

## Assumptions

- The comparison is for calendar 2026 (the only year in the data): October = 2026-10-01..2026-10-31, November = 2026-11-01..2026-11-30, using explicit start-inclusive/end-exclusive ranges.
- Discounts and refunds are per-line (whole-line) amounts, per the column descriptions.
- The net revenue change is decomposed as delta_net = delta_gross - delta_discount - delta_refund, and delta_gross into Volume (unit change valued at October average price), Price (product price change x November units), Mix (residual).

## Metric definitions

- gross revenue: sum of quantity x unit price per order line, before deductions (deduplicated by sale_id)
- net revenue: gross revenue - discounts - refunds (deduplicated by sale_id)
- volume effect: change in units (order lines) between November and October, valued at the October average price
- price effect: sum over products of (November unit price - October unit price) x November units; only price changes contribute
- mix effect: residual = delta_gross - volume - price

## Findings

- October 2026 net revenue: 9644.4 EUR [E8, E12]
- November 2026 net revenue (data runs to 2026-11-29; Nov 30 missing): 8065.35 EUR [E8, E12]
- Change in net revenue (Nov - Oct): -1579.05 EUR [E9]
- Change in gross revenue (Nov - Oct): -500.0 EUR [E9]
- Change in discounts (Nov - Oct): discounts rose, reducing net revenue: 1051.55 EUR [E9, E12]
- Change in refunds (Nov - Oct): refunds rose, reducing net revenue: 27.5 EUR [E9]
- Volume effect on gross revenue (unit change valued at October average price): -624.57 EUR [E9]
- Price effect on gross revenue (product prices unchanged): 0.0 EUR [E9]
- Mix effect on gross revenue (residual): 124.57 EUR [E9]
- November discounts (1458.15 EUR) vs October discounts (406.60 EUR): 1051.55 EUR (discount increase, Nov minus Oct) [E8, E9, E12]
- The discount increase is distributed across many lines (~15-25% line-level discounts in November; top November line 75.00 EUR is 3x the largest October line discount of 24.00 EUR), not a single outlier: 75.0 EUR (largest November discount line) [E11, E12]
- Category-level localization of the +1051.55 EUR discount increase: Home & Kitchen +421.25, Office +367.80, Electronics +304.75, Sports -42.25: 421.25 EUR (Home & Kitchen discount increase, largest) [E10, E12]
- Sports gross revenue fell 1655.00 -> 1005.00 EUR (largest category gross drop), driven by volume decline (e.g., Dumbbell Pair 14 -> 6 units = -440.00 EUR): -650.0 EUR (Sports gross change) [E10, E12, E13]
- Per-category net revenue change (Nov - Oct): Electronics -354.75, Home & Kitchen -256.25, Office -332.80, Sports -635.25 (Sports largest, includes a new 27.50 EUR refund): -635.25 EUR (Sports net change, largest category) [E10]

## Hypotheses

- supported: A large increase in discounts (a shift to ~15-25% line-level discounting in November) contributed the largest share of the net revenue decrease. [E9, E10, E11, E12]
- supported: A lower sales volume (fewer order lines/units, concentrated in Sports) contributed to the gross-revenue decline. [E9, E10, E13]
- rejected: A change in product prices contributed to the gross-revenue decline. [E9]
- rejected: A product-mix shift toward cheaper items contributed to the gross-revenue decline. [E9]
- supported: Higher refunds contributed to the net-revenue decline. [E9, E10]
- rejected: A single anomalous November discount row drove the discount increase. [E11, E12]

## Data quality

- One fully identical duplicate row (sale_id S0110, 240.00 EUR gross in October) was found. (effect: Removed for primary figures (keep one copy); dedup uses 150 October lines and 138 November lines. Raw (unduplicated) October gross would be 10527.00 EUR instead of 10287.00 EUR, so October totals are ~240.00 EUR lower after dedup.) [E6, E7, E12, E14]
- November is missing its final day (data max_date is 2026-11-29; Nov 30 absent), while October is a complete 31-day month. (effect: The two periods are not on fully equal calendar coverage; November totals and per-day rates are understated relative to a full month, so part of the apparent decrease may reflect the shorter November period rather than behaviour alone. Per-day values were not computed.) [E2, E6, E12]

## Critic verdicts

- Review 1: accept

## Limitations

- November data runs only to 2026-11-29 (Nov 30 missing), so the month-to-month comparison is not on fully equal calendar coverage; per-day normalisation was not performed.
- The price effect of 0.00 is based on comparing each product's average unit price (gross/units) between months rather than enumerating distinct list prices.
- These are contributing factors in observational data; no factor is asserted to have caused the change in customer behaviour.

## Open questions

- Would the net-revenue comparison look different (or reverse) if November were a complete 30-day month?

## Run counters

- Delegation rounds (calls to the Analyst): 2
- LLM calls (model requests, retries included): 26
- Tool calls (data tool calls by the workers): 18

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

- Arguments: table='sales', limit=10
- Row count: 10

### E5: get_table_sample (analyst)

- Arguments: table='products', limit=10
- Row count: 10

### E6: run_query (analyst)

- Purpose: Check date coverage (min/max dates), count null sale_id, and detect duplicate/conflicting rows on sale_id
- Row count: 1

```sql
SELECT
  MIN(sale_date) AS min_date,
  MAX(sale_date) AS max_date,
  COUNT(*) AS total_rows,
  COUNT(sale_id) AS nonnull_sale_id,
  COUNT(*) - COUNT(sale_id) AS null_sale_id,
  COUNT(DISTINCT sale_id) AS distinct_sale_id,
  COUNT(*) - COUNT(DISTINCT sale_id) AS extra_occurrences
FROM sales;
```

### E7: run_query (analyst)

- Purpose: Inspect the duplicated sale_id row(s) to see if they are identical or conflicting
- Row count: 2

```sql
WITH dup_ids AS (
  SELECT sale_id, COUNT(*) AS c
  FROM sales
  GROUP BY sale_id
  HAVING COUNT(*) > 1
)
SELECT s.*
FROM sales s
JOIN dup_ids d ON s.sale_id = d.sale_id
ORDER BY s.sale_id;
```

### E8: run_query (analyst)

- Purpose: Monthly totals (Oct and Nov) with dedup by sale_id, and null checks on key columns
- Row count: 2

```sql
WITH dedup AS (
  SELECT sale_id, order_id, product_id, sale_date, quantity, unit_price, discount_amount, refund_amount,
         ROW_NUMBER() OVER (PARTITION BY sale_id ORDER BY order_id) AS rn
  FROM sales
)
SELECT
  CASE WHEN sale_date < '2026-11-01' THEN 'Oct' ELSE 'Nov' END AS month,
  COUNT(*) AS rows_kept,
  SUM(quantity) AS units,
  ROUND(SUM(quantity * unit_price), 2) AS gross,
  ROUND(SUM(discount_amount), 2) AS discounts,
  ROUND(SUM(refund_amount), 2) AS refunds,
  ROUND(SUM(quantity * unit_price - discount_amount - refund_amount), 2) AS net
FROM dedup
WHERE rn = 1
GROUP BY 1
ORDER BY 1;
```

### E9: run_query (analyst)

- Purpose: Decompose delta_net into gross/discount/refund, and split delta_gross into volume/price/mix (corrected)
- Row count: 1

```sql
WITH dedup AS (
  SELECT sale_id, product_id,
         CASE WHEN sale_date < '2026-11-01' THEN 'Oct' ELSE 'Nov' END AS month,
         quantity, unit_price, discount_amount, refund_amount,
         ROW_NUMBER() OVER (PARTITION BY sale_id ORDER BY sale_id) AS rn
  FROM sales
),
base AS (
  SELECT * FROM dedup WHERE rn = 1
),
monthly AS (
  SELECT month,
         SUM(quantity) AS units,
         SUM(quantity * unit_price) AS gross,
         SUM(discount_amount) AS discounts,
         SUM(refund_amount) AS refunds,
         SUM(quantity * unit_price - discount_amount - refund_amount) AS net
  FROM base
  GROUP BY month
),
prod AS (
  SELECT month, product_id,
         SUM(quantity) AS units,
         SUM(quantity * unit_price) AS gross,
         SUM(quantity * unit_price) / SUM(quantity) AS avg_price
  FROM base
  GROUP BY month, product_id
),
pv AS (
  SELECT p.product_id,
         COALESCE(o.avg_price, 0) AS oct_price,
         COALESCE(n.avg_price, 0) AS nov_price,
         COALESCE(o.units, 0) AS oct_units,
         COALESCE(n.units, 0) AS nov_units
  FROM (SELECT DISTINCT product_id FROM prod) p
  LEFT JOIN prod o ON p.product_id = o.product_id AND o.month = 'Oct'
  LEFT JOIN prod n ON p.product_id = n.product_id AND n.month = 'Nov'
),
pv_sum AS (
  SELECT SUM(CASE WHEN nov_price <> oct_price THEN (nov_price - oct_price) * nov_units ELSE 0 END) AS price
  FROM pv
),
mo AS (SELECT * FROM monthly WHERE month = 'Oct'),
mn AS (SELECT * FROM monthly WHERE month = 'Nov')
SELECT
  ROUND(mn.net - mo.net, 2) AS delta_net,
  ROUND(mn.gross - mo.gross, 2) AS delta_gross,
  ROUND(mn.discounts - mo.discounts, 2) AS delta_discount,
  ROUND(mn.refunds - mo.refunds, 2) AS delta_refund,
  ROUND((mn.units - mo.units) * (mo.gross / mo.units), 2) AS volume,
  ROUND(pv_sum.price, 2) AS price,
  ROUND((mn.gross - mo.gross) - (mn.units - mo.units) * (mo.gross / mo.units) - pv_sum.price, 2) AS mix
FROM mo
CROSS JOIN mn
CROSS JOIN pv_sum;
```

### E10: run_query (analyst)

- Purpose: Per-category monthly totals (Oct, Nov) with dedup by sale_id, plus deduplicated row counts per month
- Row count: 4

```sql
WITH dedup AS (
  SELECT * FROM (
    SELECT s.*,
           CASE WHEN s.sale_date < '2026-11-01' THEN 'Oct' ELSE 'Nov' END AS mon,
           ROW_NUMBER() OVER (PARTITION BY s.sale_id ORDER BY s.sale_id) AS rn
    FROM sales s
    WHERE s.sale_date >= '2026-10-01' AND s.sale_date < '2026-12-01'
  ) t WHERE rn = 1
),
cat AS (
  SELECT mon, p.category AS category,
         COUNT(*) AS lines,
         SUM(s.quantity * s.unit_price) AS gross,
         SUM(s.discount_amount) AS discounts,
         SUM(s.refund_amount) AS refunds,
         SUM(s.quantity * s.unit_price) - SUM(s.discount_amount) - SUM(s.refund_amount) AS net
  FROM dedup s
  JOIN products p ON s.product_id = p.product_id
  GROUP BY mon, p.category
)
SELECT a.category,
       a.lines AS oct_lines, a.gross AS oct_gross, a.discounts AS oct_disc, a.refunds AS oct_ref, a.net AS oct_net,
       b.lines AS nov_lines, b.gross AS nov_gross, b.discounts AS nov_disc, b.refunds AS nov_ref, b.net AS nov_net,
       b.gross - a.gross AS gross_chg,
       b.discounts - a.discounts AS disc_chg,
       b.refunds - a.refunds AS ref_chg,
       b.net - a.net AS net_chg
FROM (SELECT * FROM cat WHERE mon='Oct') a
FULL JOIN (SELECT * FROM cat WHERE mon='Nov') b USING (category)
ORDER BY a.category
```

### E11: run_query (analyst)

- Purpose: Top November discount rows (deduped), to identify what drove the +1051.55 EUR discount increase
- Row count: 20

```sql
WITH dedup AS (
  SELECT * FROM (
    SELECT s.*,
           CASE WHEN s.sale_date < '2026-11-01' THEN 'Oct' ELSE 'Nov' END AS mon,
           ROW_NUMBER() OVER (PARTITION BY s.sale_id ORDER BY s.sale_id) AS rn
    FROM sales s
    WHERE s.sale_date >= '2026-10-01' AND s.sale_date < '2026-12-01'
  ) t WHERE rn = 1
)
SELECT s.sale_id, s.sale_date, p.category, p.product_name, s.quantity, s.unit_price,
       s.discount_amount,
       s.quantity*s.unit_price AS gross,
       s.discount_amount / NULLIF(s.quantity*s.unit_price,0) AS disc_pct
FROM dedup s
JOIN products p ON s.product_id = p.product_id
WHERE s.mon = 'Nov'
ORDER BY s.discount_amount DESC
LIMIT 20
```

### E12: run_query (analyst)

- Purpose: Verify dedup count, month-level totals matching task-given discount values, and the largest discount row in October for comparison
- Row count: 2

```sql
WITH dedup AS (
  SELECT * FROM (
    SELECT s.*,
           CASE WHEN s.sale_date < '2026-11-01' THEN 'Oct' ELSE 'Nov' END AS mon,
           ROW_NUMBER() OVER (PARTITION BY s.sale_id ORDER BY s.sale_id) AS rn
    FROM sales s
    WHERE s.sale_date >= '2026-10-01' AND s.sale_date < '2026-12-01'
  ) t WHERE rn = 1
)
SELECT mon,
       COUNT(*) AS dedup_lines,
       SUM(quantity*unit_price) AS gross,
       SUM(discount_amount) AS discounts,
       SUM(refund_amount) AS refunds,
       SUM(quantity*unit_price) - SUM(discount_amount) - SUM(refund_amount) AS net,
       MAX(discount_amount) AS max_disc_line,
       MAX(sale_date) AS max_date
FROM dedup
GROUP BY mon
ORDER BY mon
```

### E13: run_query (analyst)

- Purpose: Sports category detail: gross and discount rows for October vs November to explain the -650 gross drop, and November top Sports discount rows
- Row count: 6

```sql
WITH dedup AS (
  SELECT * FROM (
    SELECT s.*,
           CASE WHEN s.sale_date < '2026-11-01' THEN 'Oct' ELSE 'Nov' END AS mon,
           ROW_NUMBER() OVER (PARTITION BY s.sale_id ORDER BY s.sale_id) AS rn
    FROM sales s
    WHERE s.sale_date >= '2026-10-01' AND s.sale_date < '2026-12-01'
  ) t WHERE rn = 1
),
sports AS (
  SELECT d.mon, d.sale_id, p.product_name, d.quantity, d.unit_price,
         d.discount_amount, d.quantity*d.unit_price AS gross
  FROM dedup d JOIN products p ON d.product_id = p.product_id
  WHERE p.category = 'Sports'
)
SELECT mon, product_name,
       COUNT(*) AS lines,
       SUM(quantity) AS units,
       SUM(gross) AS gross,
       SUM(discount_amount) AS discounts
FROM sports
GROUP BY mon, product_name
ORDER BY mon, gross DESC
```

### E14: run_query (analyst)

- Purpose: Confirm the S0110 duplicate row details and its effect on raw vs deduplicated October totals
- Row count: 2

```sql
SELECT sale_id, sale_date, quantity, unit_price, discount_amount, refund_amount,
       quantity*unit_price AS gross, COUNT(*) OVER (PARTITION BY sale_id) AS copies
FROM sales
WHERE sale_id = 'S0110'
```

### E15: run_query (critic)

- Purpose: Independently recompute month-level gross/discounts/refunds/net (dedup by sale_id), plus raw (unduplicated) October gross, to verify C1, C2, C3, C10
- Row count: 2

```sql
SELECT
  CASE WHEN sale_date < '2026-11-01' THEN 'Oct' ELSE 'Nov' END AS mon,
  COUNT(*) AS raw_rows,
  COUNT(DISTINCT sale_id) AS dist_rows,
  ROUND(SUM(quantity*unit_price),2) AS raw_gross,
  ROUND(SUM(discount_amount),2) AS raw_disc,
  ROUND(SUM(refund_amount),2) AS raw_ref
FROM sales
WHERE sale_date BETWEEN '2026-10-01' AND '2026-11-30'
GROUP BY 1
ORDER BY 1;
```

### E16: run_query (critic)

- Purpose: Recompute volume/price/mix decomposition of delta_gross independently
- Row count: 1

```sql
WITH dedup AS (
  SELECT DISTINCT ON (sale_id) sale_id,
         CASE WHEN sale_date < '2026-11-01' THEN 'Oct' ELSE 'Nov' END AS mon,
         product_id, quantity, unit_price
  FROM sales
  ORDER BY sale_id
),
prod AS (
  SELECT mon, product_id, SUM(quantity) AS units, SUM(quantity*unit_price) AS gross
  FROM dedup GROUP BY mon, product_id
),
pv AS (
  SELECT product_id,
         MAX(CASE WHEN mon='Oct' THEN units END) AS o_u,
         MAX(CASE WHEN mon='Oct' THEN gross END) AS o_g,
         MAX(CASE WHEN mon='Nov' THEN units END) AS n_u,
         MAX(CASE WHEN mon='Nov' THEN gross END) AS n_g
  FROM prod GROUP BY product_id
),
agg AS (
  SELECT SUM(o_g) AS o_tot, SUM(n_g) AS n_tot,
         SUM(COALESCE(o_u,0)) AS o_u_tot, SUM(COALESCE(n_u,0)) AS n_u_tot
  FROM pv
)
SELECT
  ROUND(( (SELECT n_u_tot-o_u_tot FROM agg) * (SELECT o_tot/o_u_tot FROM agg) ),2) AS volume,
  ROUND(SUM( (COALESCE(n_g,0)/NULLIF(n_u,0) - COALESCE(o_g,0)/NULLIF(o_u,0)) * COALESCE(n_u,0) ),2) AS price
FROM pv;
```
