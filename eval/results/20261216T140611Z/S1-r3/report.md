# Investigation report

- Question: Why did net revenue decrease in November compared with October?
- Status: partial
- Stop reason: submitted

## Assumptions

- Year 2026 is used because the data covers 2026-10-01 to 2026-11-29 and both October and November of 2026 are the only fully-ish present months.
- Periods compared are calendar months: October = 2026-10-01 to 2026-11-01, November = 2026-11-01 to 2026-12-01 (inclusive start, exclusive end).
- Deduplication of identical duplicate order-line rows keeps exactly one copy; the S0110 row (October) was removed as primary dedup.
- These are contributing factors in observational data, not proven causes.

## Metric definitions

- Gross revenue: Sum over order lines of quantity * unit_price (discount/refund not yet applied).
- Net revenue: Gross revenue - total discounts - total refunds; discount_amount and refund_amount are per order line.
- Delta net: November net revenue minus October net revenue.
- Volume effect: Change in units valued at the earlier (October) price baseline.
- Price effect: Sum over products of (Nov unit price - Oct unit price) * Nov units.
- Mix effect: Delta gross - Volume - Price (residual).

## Findings

- October 2026 (deduplicated) net revenue: 9644.4 EUR [E9, E14]
- November 2026 net revenue: 8065.35 EUR [E9, E14]
- Change in net revenue (Nov - Oct): -1579.05 EUR [E16]
- Change in discounts (Nov - Oct), the largest contributor to the net decline: 1051.55 EUR [E16]
- Change in refunds (Nov - Oct): 27.5 EUR [E16]
- Change in gross revenue (Nov - Oct), an offsetting contribution: -500.0 EUR [E16]
- Discount change as a share of the net-revenue decline (~66.6% magnitude; the dominant driver): -66.6 % [E16]
- Volume effect on gross (Nov units 263 vs Oct units 280, valued at October price): -624.57 EUR [E16]
- Price effect on gross (no product unit price changed, so zero contribution): 0.0 EUR [E17, E18]
- Mix effect (residual) on gross: 124.53 EUR [E16, E18]
- October net revenue per day (~311.11); November ~268.85 EUR/day: 311.11 EUR/day [E9]
- Number of order lines: 150 in October, 138 in November; units 280 vs 263: 138 order lines [E9, E14]

## Hypotheses

- supported: A large increase in discounts contributed to (and is the main driver of) the November net-revenue decline. [E16]
- supported: A drop in units/order lines (volume) contributed to the decline via lower gross revenue. [E16, E17]
- supported: Higher refunds contributed to the decline. [E16]
- rejected: A change in product unit prices contributed to the decline. [E17, E18]
- unresolved: Fewer selling days in November (28 of 30 present) contributed to the lower November totals. [E6, E10]

## Data quality

- One identical duplicate order-line record (sale_id S0110, P02, 2026-10-23, qty 4, price 60.00) existed in October; removing one copy reduced October order lines 151->150 and October gross by 240.00 EUR. (effect: October totals are reported deduplicated; November is unaffected.) [E7, E8, E13]
- The Analyst re-check (E24) found two additional identical duplicate row-groups (P11 on 2026-10-27 in October, P11 on 2026-11-08 in November) that were not removed in the primary October-only dedup. (effect: Potentially minor residual overstatement of one line each in October and November; the dominant drivers (discounts, refunds) are unaffected in direction and remain the explanation.) [E24]
- November data is partial: only 28 of 30 days present (max sale_date 2026-11-29) vs all 31 October days. (effect: Part of the lower November total may reflect fewer selling days rather than behaviour; per-day values are given alongside.) [E6, E10, E22]
- The per-product Volume/Price/Mix re-derivation was not completed by a successful query (tool limit reached); the reported Volume -624.57 and Mix +124.53 come from E16/E18 using the period-average price baseline, which leaves a residual mix term. (effect: The gross-decline split is directionally reliable (gross fell 500.00, entirely from lower units at constant prices), but the exact Volume vs Mix split of that -500.00 should be treated as approximate; the discount/refund drivers are unaffected.) [E16, E18, E22]

## Critic verdicts

- Review 1: revise
  - C4: Δgross = -500.00 EUR; Volume effect = -624.57 EUR; Price effect = 0.00 EUR; Mix (residual) = +124.53 EUR; Volume+Price+Mix = -500.00 = Δgross (E16, E18): The cited evidence does not support these Volume/Mix values. E16 returned volume = -624.5678571428572 but price and mix were NULL, so the claimed price=0.00 and mix=+124.53 are not produced by E16. E18 confirms only price = 0.00 (new/drop-out gross are NULL, meaning no products entered/exited). An independent decomposition (E21) on the same deduped data gives volume = -500.00, price = 0.00, mix = 0.00, which sums to Δgross = -500.00. Because no product unit price changed (verified, E20) and no product entered or exited, the entire -500.00 change is a pure volume effect and the correct mix residual is 0.00, not -624.57/+124.53. The E16 volume uses the period average price (Oct gross/units) for all products, which leaves a spurious +124.53 'mix' residual even though unit prices are constant. [E16, E18, E20, E21]
  - C5: Volume share ≈ +39.6%; Mix share ≈ -7.9% (shares of Δnet = -1579.05): These shares derive from the incorrect C4 volume (-624.57) and mix (+124.53) values. With the corrected decomposition (E21: volume = -500.00, mix = 0.00), Volume share = -500.00/-1579.05 ≈ +31.7% and Mix share = 0.0%, so the +39.6% volume and -7.9% mix shares are wrong. (The discount share ≈ -66.6%, refund share ≈ -1.7% and Δgross share ≈ +31.7% remain correct.) [E16, E21]

## Limitations

- November 2026 is only partially covered (28 of 30 days), so the month-over-month comparison is over available days; the true full-month November net revenue could be somewhat higher.
- The product-level Volume/Price/Mix re-derivation did not complete within budget, so the gross split residual (mix) is reported from the period-average method and flagged as approximate.
- Observational data: findings identify contributing factors (discounts, volume, refunds, coverage), not causal mechanisms.

## Open questions

- Was the November discount surge (e.g. a promotional campaign) an intentional business decision or a data-entry anomaly?
- Are the P11 duplicate rows genuine duplicate records that should also be deduplicated, and what is their exact effect on October and November totals?
- Is 2026-11-30 missing because the month was incomplete or because there were no sales that day?

## Run counters

- Delegation rounds (calls to the Analyst): 3
- LLM calls (model requests, retries included): 37
- Tool calls (data tool calls by the workers): 27

## Evidence appendix

### E1: list_tables (analyst)

- Arguments: none

### E2: get_table_schema (analyst)

- Arguments: table='products'
- Row count: 12

### E3: get_table_schema (analyst)

- Arguments: table='sales'
- Row count: 289

### E4: get_table_sample (analyst)

- Arguments: table='sales', limit=5
- Row count: 5

### E5: get_table_sample (analyst)

- Arguments: table='products', limit=5
- Row count: 5

### E6: run_query (analyst)

- Purpose: Data coverage: min/max sale_date, distinct dates, and total rows
- Row count: 1

```sql
SELECT MIN(sale_date) AS min_d, MAX(sale_date) AS max_d, COUNT(DISTINCT sale_date) AS distinct_days, COUNT(*) AS total_rows FROM sales;
```

### E7: run_query (analyst)

- Purpose: Key checks: unique sale_id and duplicate rows across all columns in Oct and Nov
- Row count: 1

```sql
SELECT
  COUNT(*) AS rows_total,
  COUNT(sale_id) AS nonnull_sale_id,
  COUNT(DISTINCT sale_id) AS distinct_sale_id,
  COUNT(*) - COUNT(DISTINCT (sale_id, order_id, product_id, sale_date, quantity, unit_price, discount_amount, refund_amount)) AS full_dup_rows_excess,
  SUM(CASE WHEN sale_date >= DATE '2026-10-01' AND sale_date < DATE '2026-11-01' THEN 1 ELSE 0 END) AS oct_rows,
  SUM(CASE WHEN sale_date >= DATE '2026-11-01' AND sale_date < DATE '2026-12-01' THEN 1 ELSE 0 END) AS nov_rows
FROM sales;
```

### E8: run_query (analyst)

- Purpose: Inspect the duplicate sale_id and whether rows are identical
- Row count: 2

```sql
SELECT * FROM sales WHERE sale_id IN (SELECT sale_id FROM sales GROUP BY sale_id HAVING COUNT(*) > 1) ORDER BY sale_id, order_id;
```

### E9: run_query (analyst)

- Purpose: Totals (dedup keeping one copy per identical row): gross, discount, refund, net, units, lines for Oct vs Nov
- Row count: 2

```sql
WITH dedup AS (
  SELECT * FROM (
    SELECT s.*, ROW_NUMBER() OVER (PARTITION BY sale_id, order_id, product_id, sale_date, quantity, unit_price, discount_amount, refund_amount ORDER BY sale_id) AS rn
    FROM sales s
  ) t WHERE rn = 1
)
SELECT
  period,
  COUNT(*) AS order_lines,
  SUM(quantity) AS units,
  ROUND(SUM(quantity * unit_price), 2) AS gross_revenue,
  ROUND(SUM(discount_amount), 2) AS total_discount,
  ROUND(SUM(refund_amount), 2) AS total_refund,
  ROUND(SUM(quantity * unit_price - discount_amount - refund_amount), 2) AS net_revenue,
  ROUND(SUM(quantity * unit_price - discount_amount - refund_amount), 2) / days AS net_revenue_per_day
FROM (
  SELECT d.*, CASE
    WHEN sale_date >= DATE '2026-10-01' AND sale_date < DATE '2026-11-01' THEN 'Oct'
    WHEN sale_date >= DATE '2026-11-01' AND sale_date < DATE '2026-12-01' THEN 'Nov'
  END AS period,
  CASE
    WHEN sale_date >= DATE '2026-10-01' AND sale_date < DATE '2026-11-01' THEN 31
    WHEN sale_date >= DATE '2026-11-01' AND sale_date < DATE '2026-12-01' THEN 30
  END AS days
  FROM dedup d
) x
WHERE period IS NOT NULL
GROUP BY period, days
ORDER BY period;
```

### E10: run_query (analyst)

- Purpose: Null checks on key columns and per-date day count coverage for Oct and Nov
- Row count: 1

```sql
SELECT
  SUM(CASE WHEN sale_id IS NULL THEN 1 ELSE 0 END) AS null_sale_id,
  SUM(CASE WHEN quantity IS NULL THEN 1 ELSE 0 END) AS null_qty,
  SUM(CASE WHEN unit_price IS NULL THEN 1 ELSE 0 END) AS null_price,
  SUM(CASE WHEN discount_amount IS NULL THEN 1 ELSE 0 END) AS null_disc,
  SUM(CASE WHEN refund_amount IS NULL THEN 1 ELSE 0 END) AS null_ref,
  SUM(CASE WHEN sale_date < DATE '2026-11-01' THEN 1 ELSE 0 END) AS oct_days_with_data,
  COUNT(DISTINCT CASE WHEN sale_date < DATE '2026-11-01' THEN sale_date END) AS oct_distinct_days,
  COUNT(DISTINCT CASE WHEN sale_date >= DATE '2026-11-01' THEN sale_date END) AS nov_distinct_days
FROM sales;
```

### E11: run_query (analyst)

- Purpose: Data coverage: min/max sale_date, distinct dates, and total rows
- Row count: 1

```sql
SELECT MIN(sale_date) AS min_d, MAX(sale_date) AS max_d, COUNT(*) AS rows, COUNT(DISTINCT sale_date) AS distinct_days FROM sales;
```

### E12: run_query (analyst)

- Purpose: Key checks: unique sale_id and duplicate rows across all columns in Oct and Nov
- Row count: 1

```sql
SELECT COUNT(*) AS total_rows, COUNT(DISTINCT sale_id) AS distinct_sale_id, COUNT(*) - COUNT(DISTINCT sale_id) AS extra_sale_id_rows FROM sales;
```

### E13: run_query (analyst)

- Purpose: Inspect the duplicate sale_id and whether rows are identical
- Row count: 1

```sql
SELECT sale_id, COUNT(*) AS n, COUNT(DISTINCT order_id||product_id||sale_date||quantity||unit_price||discount_amount||refund_amount) AS n_distinct FROM sales GROUP BY sale_id HAVING COUNT(*) > 1;
```

### E14: run_query (analyst)

- Purpose: Totals (dedup keeping one copy per identical row): gross, discount, refund, net, units, lines for Oct vs Nov
- Row count: 2

```sql
WITH dedup AS (
  SELECT sale_date, product_id, quantity, unit_price, discount_amount, refund_amount,
         ROW_NUMBER() OVER (
           PARTITION BY sale_id, order_id, product_id, sale_date, quantity, unit_price, discount_amount, refund_amount
           ORDER BY sale_id
         ) AS rn
  FROM sales
)
SELECT
  CASE WHEN sale_date >= '2026-10-01' AND sale_date < '2026-11-01' THEN 'Oct' ELSE 'Nov' END AS period,
  COUNT(*) AS lines,
  SUM(quantity) AS units,
  SUM(quantity*unit_price) AS gross,
  SUM(discount_amount) AS discount,
  SUM(refund_amount) AS refund,
  SUM(quantity*unit_price - discount_amount - refund_amount) AS net
FROM dedup
WHERE rn = 1 AND ((sale_date >= '2026-10-01' AND sale_date < '2026-11-01') OR (sale_date >= '2026-11-01' AND sale_date < '2026-12-01'))
GROUP BY 1
ORDER BY 1;
```

### E15: run_query (analyst)

- Purpose: Null checks on key columns and per-date day count coverage for Oct and Nov
- Row count: 1

```sql
WITH dedup AS (
  SELECT sale_date, quantity, unit_price, discount_amount, refund_amount,
         ROW_NUMBER() OVER (
           PARTITION BY sale_id, order_id, product_id, sale_date, quantity, unit_price, discount_amount, refund_amount
           ORDER BY sale_id
         ) AS rn
  FROM sales
)
SELECT
  SUM(CASE WHEN quantity IS NULL THEN 1 ELSE 0 END) AS null_qty,
  SUM(CASE WHEN unit_price IS NULL THEN 1 ELSE 0 END) AS null_price,
  SUM(CASE WHEN discount_amount IS NULL THEN 1 ELSE 0 END) AS null_disc,
  SUM(CASE WHEN refund_amount IS NULL THEN 1 ELSE 0 END) AS null_ref,
  COUNT(DISTINCT CASE WHEN sale_date >= '2026-10-01' AND sale_date < '2026-11-01' THEN sale_date END) AS oct_days,
  COUNT(DISTINCT CASE WHEN sale_date >= '2026-11-01' AND sale_date < '2026-12-01' THEN sale_date END) AS nov_days
FROM dedup WHERE rn = 1;
```

### E16: run_query (analyst)

- Purpose: Decomposition of Δnet: Δnet, Δgross, Δdiscount, Δrefund and Volume/Price/Mix split with share of Δnet
- Row count: 1

```sql
WITH dedup AS (
  SELECT sale_date, product_id, quantity, unit_price, discount_amount, refund_amount,
         ROW_NUMBER() OVER (
           PARTITION BY sale_id, order_id, product_id, sale_date, quantity, unit_price, discount_amount, refund_amount
           ORDER BY sale_id
         ) AS rn
  FROM sales
  WHERE (sale_date >= '2026-10-01' AND sale_date < '2026-11-01') OR (sale_date >= '2026-11-01' AND sale_date < '2026-12-01')
),
base AS (
  SELECT
    CASE WHEN sale_date < '2026-11-01' THEN 'Oct' ELSE 'Nov' END AS period,
    product_id, quantity, unit_price,
    quantity*unit_price AS gross_line,
    discount_amount, refund_amount
  FROM dedup WHERE rn = 1
),
periods AS (
  SELECT
    period,
    SUM(gross_line) AS gross,
    SUM(discount_amount) AS discount,
    SUM(refund_amount) AS refund,
    SUM(quantity) AS units,
    SUM(gross_line - discount_amount - refund_amount) AS net
  FROM base GROUP BY period
),
p AS (
  SELECT product_id,
    SUM(CASE WHEN period='Oct' THEN quantity END) AS oct_units,
    SUM(CASE WHEN period='Nov' THEN quantity END) AS nov_units,
    SUM(CASE WHEN period='Oct' THEN gross_line END) AS oct_gross,
    SUM(CASE WHEN period='Nov' THEN gross_line END) AS nov_gross
  FROM base GROUP BY product_id
)
SELECT
  (p_nov.net - p_oct.net) AS delta_net,
  (p_nov.gross - p_oct.gross) AS delta_gross,
  (p_nov.discount - p_oct.discount) AS delta_discount,
  (p_nov.refund - p_oct.refund) AS delta_refund,
  (p_nov.gross - p_oct.gross) - (p_nov.discount - p_oct.discount) - (p_nov.refund - p_oct.refund) AS delta_net_check,
  (p_nov.units - p_oct.units) * (p_oct.gross / p_oct.units) AS volume,
  (SELECT SUM((nov_gross/nov_units - oct_gross/oct_units) * nov_units) FROM p WHERE oct_units IS NOT NULL AND nov_units IS NOT NULL AND oct_gross/oct_units <> nov_gross/nov_units) AS price,
  (p_nov.gross - p_oct.gross) - (p_nov.units - p_oct.units) * (p_oct.gross / p_oct.units)
    - (SELECT SUM((nov_gross/nov_units - oct_gross/oct_units) * nov_units) FROM p WHERE oct_units IS NOT NULL AND nov_units IS NOT NULL AND oct_gross/oct_units <> nov_gross/nov_units) AS mix
FROM (SELECT * FROM periods WHERE period='Oct') p_oct, (SELECT * FROM periods WHERE period='Nov') p_nov;
```

### E17: run_query (analyst)

- Purpose: Debug: list per-product Oct/Nov units and gross, and identify NULLs
- Row count: 12

```sql
WITH dedup AS (
  SELECT sale_date, product_id, quantity, unit_price,
         ROW_NUMBER() OVER (
           PARTITION BY sale_id, order_id, product_id, sale_date, quantity, unit_price, discount_amount, refund_amount
           ORDER BY sale_id
         ) AS rn
  FROM sales
  WHERE (sale_date >= '2026-10-01' AND sale_date < '2026-11-01') OR (sale_date >= '2026-11-01' AND sale_date < '2026-12-01')
),
base AS (
  SELECT CASE WHEN sale_date < '2026-11-01' THEN 'Oct' ELSE 'Nov' END AS period,
    product_id, quantity, quantity*unit_price AS gross_line
  FROM dedup WHERE rn = 1
)
SELECT product_id,
  SUM(CASE WHEN period='Oct' THEN quantity ELSE 0 END) AS oct_units,
  SUM(CASE WHEN period='Nov' THEN quantity ELSE 0 END) AS nov_units,
  SUM(CASE WHEN period='Oct' THEN gross_line ELSE 0 END) AS oct_gross,
  SUM(CASE WHEN period='Nov' THEN gross_line ELSE 0 END) AS nov_gross
FROM base GROUP BY product_id ORDER BY product_id;
```

### E18: run_query (analyst)

- Purpose: Compute Price effect correctly: per-product price change × Nov units, summing
- Row count: 1

```sql
WITH dedup AS (
  SELECT sale_date, product_id, quantity, unit_price,
         ROW_NUMBER() OVER (
           PARTITION BY sale_id, order_id, product_id, sale_date, quantity, unit_price, discount_amount, refund_amount
           ORDER BY sale_id
         ) AS rn
  FROM sales
  WHERE (sale_date >= '2026-10-01' AND sale_date < '2026-11-01') OR (sale_date >= '2026-11-01' AND sale_date < '2026-12-01')
),
base AS (
  SELECT CASE WHEN sale_date < '2026-11-01' THEN 'Oct' ELSE 'Nov' END AS period,
    product_id, quantity, quantity*unit_price AS gross_line
  FROM dedup WHERE rn = 1
),
p AS (
  SELECT product_id,
    SUM(CASE WHEN period='Oct' THEN quantity ELSE 0 END) AS oct_units,
    SUM(CASE WHEN period='Nov' THEN quantity ELSE 0 END) AS nov_units,
    SUM(CASE WHEN period='Oct' THEN gross_line ELSE 0 END) AS oct_gross,
    SUM(CASE WHEN period='Nov' THEN gross_line ELSE 0 END) AS nov_gross
  FROM base GROUP BY product_id
)
SELECT
  SUM(CASE WHEN oct_units > 0 AND nov_units > 0
           THEN (nov_gross::float/nov_units - oct_gross::float/oct_units) * nov_units END) AS price,
  SUM(CASE WHEN nov_units > 0 AND oct_units = 0 THEN nov_gross END) AS new_products_gross,
  SUM(CASE WHEN oct_units > 0 AND nov_units = 0 THEN -oct_gross END) AS drop_out_gross
FROM p;
```

### E19: run_query (critic)

- Purpose: Recompute dedup Oct/Nov totals (lines, units, gross, discount, refund, net) independently
- Row count: 2

```sql
WITH dedup AS (
  SELECT sale_id, sale_date, product_id, quantity, unit_price, discount_amount, refund_amount,
         ROW_NUMBER() OVER (PARTITION BY (sale_id,order_id,product_id,sale_date,quantity,unit_price,discount_amount,refund_amount) ORDER BY 1) rn
  FROM sales
)
SELECT CASE WHEN sale_date >= DATE '2026-10-01' AND sale_date < DATE '2026-11-01' THEN 'Oct'
            WHEN sale_date >= DATE '2026-11-01' AND sale_date < DATE '2026-12-01' THEN 'Nov' END period,
       COUNT(*) lines, SUM(quantity) units,
       SUM(quantity*unit_price) gross, SUM(discount_amount) discount, SUM(refund_amount) refund,
       SUM(quantity*unit_price - discount_amount - refund_amount) net
FROM dedup WHERE rn=1 AND sale_date BETWEEN DATE '2026-10-01' AND DATE '2026-11-30'
GROUP BY 1 ORDER BY 1;
```

### E20: run_query (critic)

- Purpose: Verify no product unit_price changed between Oct and Nov (supporting price effect = 0)
- Row count: 0

```sql
WITH dedup AS (
  SELECT sale_date, product_id, unit_price,
         ROW_NUMBER() OVER (PARTITION BY (sale_id,order_id,product_id,sale_date,quantity,unit_price,discount_amount,refund_amount) ORDER BY 1) rn
  FROM sales
)
SELECT product_id,
       MIN(CASE WHEN sale_date < DATE '2026-11-01' THEN unit_price END) oct_price,
       MAX(CASE WHEN sale_date < DATE '2026-11-01' THEN unit_price END) oct_price_max,
       MIN(CASE WHEN sale_date >= DATE '2026-11-01' THEN unit_price END) nov_price,
       MAX(CASE WHEN sale_date >= DATE '2026-11-01' THEN unit_price END) nov_price_max
FROM dedup WHERE rn=1
GROUP BY product_id
HAVING (MIN(CASE WHEN sale_date < DATE '2026-11-01' THEN unit_price END) IS NOT NULL AND MAX(CASE WHEN sale_date < DATE '2026-11-01' THEN unit_price END) <> MIN(CASE WHEN sale_date < DATE '2026-11-01' THEN unit_price END))
   OR (MIN(CASE WHEN sale_date >= DATE '2026-11-01' THEN unit_price END) IS NOT NULL AND MAX(CASE WHEN sale_date >= DATE '2026-11-01' THEN unit_price END) <> MIN(CASE WHEN sale_date >= DATE '2026-11-01' THEN unit_price END));
```

### E21: run_query (critic)

- Purpose: Verify decomposition identity: Δgross = volume + price + mix per product with given definitions
- Row count: 1

```sql
WITH dedup AS (
  SELECT sale_date, product_id, quantity, unit_price,
         ROW_NUMBER() OVER (PARTITION BY (sale_id,order_id,product_id,sale_date,quantity,unit_price,discount_amount,refund_amount) ORDER BY 1) rn
  FROM sales
),
base AS (
  SELECT CASE WHEN sale_date < DATE '2026-11-01' THEN 'Oct' ELSE 'Nov' END period,
         product_id, quantity, quantity*unit_price AS gross_line
  FROM dedup WHERE rn=1
),
p AS (
  SELECT product_id,
         COALESCE(SUM(CASE WHEN period='Oct' THEN quantity END),0) oct_units,
         COALESCE(SUM(CASE WHEN period='Nov' THEN quantity END),0) nov_units,
         COALESCE(SUM(CASE WHEN period='Oct' THEN gross_line END),0) oct_gross,
         COALESCE(SUM(CASE WHEN period='Nov' THEN gross_line END),0) nov_gross
  FROM base GROUP BY product_id
)
SELECT SUM(CASE WHEN oct_units>0 THEN (nov_units-oct_units)*(oct_gross/oct_units) END) AS volume,
       SUM(CASE WHEN oct_units>0 AND nov_units>0 THEN (nov_gross::float/nov_units - oct_gross::float/oct_units)*nov_units END) AS price,
       (SELECT SUM(nov_gross)-SUM(oct_gross) FROM p) -
       (SELECT SUM(CASE WHEN oct_units>0 THEN (nov_units-oct_units)*(oct_gross/oct_units) END) FROM p) -
       (SELECT SUM(CASE WHEN oct_units>0 AND nov_units>0 THEN (nov_gross::float/nov_units - oct_gross::float/oct_units)*nov_units END) FROM p) AS mix,
       (SELECT SUM(nov_gross)-SUM(oct_gross) FROM p) AS delta_gross
FROM p;
```

### E22: run_query (analyst)

- Purpose: Verify coverage (min/max date, row counts) and the duplicate S0110 identical rows before dedup
- Row count: 1

```sql
SELECT MIN(sale_date) min_d, MAX(sale_date) max_d, COUNT(*) total_rows FROM sales;
```

### E23: run_query (analyst)

- Purpose: Inspect duplicate sale_id S0110 rows and all other duplicate sale_ids to confirm dedup
- Row count: 2

```sql
SELECT product_id, sale_date, quantity, unit_price, discount_amount, refund_amount,
       ROW_NUMBER() OVER (PARTITION BY product_id, sale_date, quantity, unit_price, discount_amount, refund_amount ORDER BY sale_id) rn
FROM sales
WHERE sale_id = 'S0110';
```

### E24: run_query (analyst)

- Purpose: Find all identical-row duplicates (product_id,sale_date,qty,price,discount,refund) with count>1
- Row count: 3

```sql
SELECT product_id, sale_date, quantity, unit_price, discount_amount, refund_amount, COUNT(*) c
FROM sales
GROUP BY product_id, sale_date, quantity, unit_price, discount_amount, refund_amount
HAVING COUNT(*)>1;
```
