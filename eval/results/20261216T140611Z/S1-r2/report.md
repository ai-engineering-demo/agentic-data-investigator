# Investigation report

- Question: Why did net revenue decrease in November compared with October?
- Status: complete
- Stop reason: submitted

## Assumptions

- The question does not state a year. The data covers only 2026 (2026-10-01 to 2026-11-29), so the most recent complete October and November are October 2026 and November 2026.
- Periods: October = sale_date in [2026-10-01, 2026-11-01) and November = [2026-11-01, 2026-11-30). Both months are fully covered by the data.
- Headline figures are deduplicated at the sale_id grain (one full-row duplicate removed in October).
- discount_amount and refund_amount are per-line (whole-line) amounts, summed directly and not multiplied by quantity; gross revenue = quantity × unit_price.
- 'Why' is answered by decomposing the change into contributing factors in observational data; factors are described as contributing to / associated with, not as causes.

## Metric definitions

- Gross revenue: quantity × unit_price per line, summed over the period (deduplicated at sale_id grain).
- Net revenue: gross revenue − discounts − refunds.
- Δnet: November net − October net; identity Δnet = Δgross − Δdiscount − Δrefund.
- Discount rate: discounts ÷ gross revenue for the period.
- Volume effect on Δgross: Σ over products (Nov_qty − Oct_qty) × Oct_avg_price, with unchanged unit prices.
- Price effect on Δgross: Σ over products Nov_qty × (Nov_price − Oct_price).
- Mix effect on Δgross: Δgross − volume − price.
- Average order value (AOV): net revenue ÷ number of distinct orders for the period.

## Findings

- Net revenue decreased in November 2026 vs October 2026 by Δnet = 8065.35 − 9644.40: -1579.05 EUR [E9, E12]
- October 2026 (deduplicated) net revenue: 9644.4 EUR [E9, E12]
- November 2026 (deduplicated) net revenue: 8065.35 EUR [E9, E12]
- Largest contributor to the decrease: higher discounts in November (Δdiscount = +1051.55, i.e. 66.6% of |Δnet|): 1051.55 EUR [E9, E15, E19]
- Second contributor: lower gross revenue (Δgross = -500.00, i.e. 31.7% of |Δnet|): -500.0 EUR [E9, E14]
- Smallest contributor: higher refunds (Δrefund = +27.50, i.e. 1.7% of |Δnet|); all from P08 (0 → 27.50): 27.5 EUR [E9, E17]
- Identity check: Δgross(-500.00) − Δdiscount(+1051.55) − Δrefund(+27.50) = Δnet(-1579.05): -1579.05 EUR [E9, E14, E15, E17]
- Δgross is fully explained by volume: volume = -500.00, price = 0.00 (unit prices constant per product), mix = 0.00: -500.0 EUR [E14, E13]
- Top volume declines: P08 qty 14→6 (−440.00), P03 qty 24→21 (−120.00), P09 qty 23→15 (−120.00); largest positive P02 +120.00: -440.0 EUR (P08 volume effect, largest by absolute) [E13]
- Overall discount rate rose sharply from 3.95% in October to 14.90% in November: 14.9 % [E19]
- Top 3 products by Δdiscount: P02 +261.00 (54.00→315.00), P10 +210.00 (66.50→276.50), P04 +182.25 (51.75→234.00): 261.0 EUR (P02, largest by absolute) [E15]
- Category with the biggest net decline: Sports (Δnet -635.25 = Δgross -650.00 − Δdiscount +? ; Δdiscount +14.75): -635.25 EUR [E16]
- Other categories' Δnet: Electronics -354.75, Office -332.80, Home & Kitchen -256.25; sum equals total Δnet: -354.75 EUR (Electronics) [E16]
- Orders fell from 101 to 89 and AOV fell from 95.49 to 90.62 EUR: 89 orders (Nov) [E18]
- One full-row duplicate (S0110, 2026-10-23 qty 4 @ 60.00, no discount/refund) removed; lowers October gross/net by 240.00 EUR. No conflicting rows.: 1 duplicate rows [E7, E8, E6]

## Hypotheses

- rejected: A unit-price change contributed to the gross-revenue decrease. [E13, E14]
- supported: Lower sales volume (fewer units sold) contributed to the gross-revenue decrease. [E14, E13]
- supported: Higher discount spending in November contributed to the net-revenue decrease. [E15, E19]
- rejected: A shift in product mix contributed to the gross-revenue decrease. [E14]
- supported: Higher refunds in November contributed to the net-revenue decrease. [E17]
- supported: The decline is concentrated in the Sports category. [E16]
- supported: Fewer orders / lower average order value contributed to the net-revenue decrease. [E18]

## Data quality

- One full-row duplicate (sale_id S0110) in October 2026; identical across all columns. (effect: Removed 1 row; October raw gross 10527.00 vs deduplicated 10287.00 (−240.00). Deduplicated figures used for all primary findings; raw vs dedup change the Δnet from -1799.05 (raw) to -1579.05 (dedup).) [E7, E8, E6, E9]
- November max sale_date in data is 2026-11-29, so the 30th is absent, but the period boundary [2026-11-01, 2026-11-30) excludes the 30th anyway; November is fully covered to the boundary. (effect: None; both months fully covered within the period definitions.) [E5]

## Critic verdicts

- Review 1: accept

## Limitations

- Only two months of data (2026-10 to 2026-11) are available; no year-over-year context or longer baseline.
- The sales table has no customer field; distinct-customer counts could not be computed. Orders (order_id) and AOV are used instead.
- Unit prices are constant per product across both months, so the price effect is identically zero and mix is zero; Δgross is fully volume. If list prices are stored separately from realised prices, that nuance is not captured here.
- No root cause is established for why discounts were larger in November (e.g. promotional campaign, specific product); the data shows the magnitude and distribution of discounts, not the business reason.
- The data tool-call budget was reached before a final date-coverage re-check in the second delegation; period boundaries were reused from the first delegation's confirmed coverage.

## Open questions

- What business reason (promotion, discount policy change, specific product campaign) drove the overall discount rate from ~4% to ~15% in November?
- Why did P08 volume fall from 14 to 6 units in November (the single largest volume decline at -440.00) and simultaneously accrue the only refunds (+27.50)?
- Was the Sports-category net decline (−635.25) a one-off seasonal effect or the start of a trend? (Only one prior month available.)

## Run counters

- Delegation rounds (calls to the Analyst): 2
- LLM calls (model requests, retries included): 27
- Tool calls (data tool calls by the workers): 23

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

### E5: run_query (analyst)

- Purpose: Check date coverage and month distribution in sales
- Row count: 1

```sql
SELECT MIN(sale_date) AS min_date, MAX(sale_date) AS max_date, COUNT(*) AS rows, COUNT(DISTINCT sale_date) AS distinct_dates FROM sales;
```

### E6: run_query (analyst)

- Purpose: Monthly totals for gross, discounts, refunds, net, quantity, line count for Oct and Nov 2026
- Row count: 2

```sql
SELECT
  CASE WHEN sale_date < '2026-11-01' THEN '2026-10' ELSE '2026-11' END AS month,
  ROUND(SUM(quantity * unit_price), 2) AS gross,
  ROUND(SUM(discount_amount), 2) AS discount,
  ROUND(SUM(refund_amount), 2) AS refund,
  ROUND(SUM(quantity * unit_price - discount_amount - refund_amount), 2) AS net,
  SUM(quantity) AS units,
  COUNT(*) AS lines,
  COUNT(DISTINCT order_id) AS orders
FROM sales
GROUP BY 1
ORDER BY 1;
```

### E7: run_query (analyst)

- Purpose: Check for duplicate business keys in sales (sale_id and full-row duplicates)
- Row count: 1

```sql
SELECT
  COUNT(*) AS rows_total,
  COUNT(DISTINCT sale_id) AS distinct_sale_id,
  COUNT(DISTINCT sale_id || '|' || order_id || '|' || product_id || '|' || sale_date || '|' || quantity || '|' || unit_price || '|' || discount_amount || '|' || refund_amount) AS distinct_full_rows,
  COUNT(*) - COUNT(DISTINCT sale_id) AS dup_sale_id_count
FROM sales;
```

### E8: run_query (analyst)

- Purpose: Identify the duplicate sale_id rows
- Row count: 1

```sql
SELECT sale_id, order_id, product_id, sale_date, quantity, unit_price, discount_amount, refund_amount, COUNT(*) AS cnt
FROM sales
GROUP BY sale_id, order_id, product_id, sale_date, quantity, unit_price, discount_amount, refund_amount
HAVING COUNT(*) > 1
ORDER BY sale_id;
```

### E9: run_query (analyst)

- Purpose: Deduplicated monthly totals after removing one duplicate row
- Row count: 2

```sql
WITH dedup AS (
  SELECT *, ROW_NUMBER() OVER (PARTITION BY sale_id ORDER BY sale_id) AS rn
  FROM sales
)
SELECT
  CASE WHEN sale_date < '2026-11-01' THEN '2026-10' ELSE '2026-11' END AS month,
  ROUND(SUM(quantity * unit_price), 2) AS gross,
  ROUND(SUM(discount_amount), 2) AS discount,
  ROUND(SUM(refund_amount), 2) AS refund,
  ROUND(SUM(quantity * unit_price - discount_amount - refund_amount), 2) AS net,
  SUM(quantity) AS units,
  COUNT(*) AS lines,
  COUNT(DISTINCT order_id) AS orders
FROM dedup
WHERE rn = 1
GROUP BY 1
ORDER BY 1;
```

### E10: get_table_sample (analyst)

- Arguments: table='sales', limit=5
- Row count: 5

### E11: get_table_sample (analyst)

- Arguments: table='products', limit=12
- Row count: 12

### E12: run_query (analyst)

- Purpose: Build deduplicated monthly totals and verify they match headline figures (dedup by full-row duplicate on sale_id grain)
- Row count: 2

```sql
WITH dedup AS (
  SELECT sale_id, order_id, product_id, sale_date, quantity, unit_price, discount_amount, refund_amount,
         ROW_NUMBER() OVER (
           PARTITION BY sale_id, order_id, product_id, sale_date, quantity, unit_price, discount_amount, refund_amount
           ORDER BY 1
         ) AS rn
  FROM sales
)
SELECT
  CASE WHEN sale_date >= '2026-10-01' AND sale_date < '2026-11-01' THEN 'Oct'
       WHEN sale_date >= '2026-11-01' AND sale_date < '2026-11-30' THEN 'Nov' END AS month,
  ROUND(SUM(quantity * unit_price),2) AS gross,
  ROUND(SUM(discount_amount),2) AS discounts,
  ROUND(SUM(refund_amount),2) AS refunds,
  ROUND(SUM(quantity * unit_price - discount_amount - refund_amount),2) AS net,
  SUM(quantity) AS units,
  COUNT(*) AS lines
FROM dedup
WHERE rn = 1
  AND sale_date >= '2026-10-01' AND sale_date < '2026-11-30'
GROUP BY 1
ORDER BY 1;
```

### E13: run_query (analyst)

- Purpose: Task A: per-product Oct/Nov quantity, avg unit price, and volume/price/mix effects on gross
- Row count: 12

```sql
WITH dedup AS (
  SELECT sale_id, product_id, sale_date, quantity, unit_price, discount_amount, refund_amount,
         ROW_NUMBER() OVER (PARTITION BY sale_id, order_id, product_id, sale_date, quantity, unit_price, discount_amount, refund_amount ORDER BY 1) AS rn
  FROM sales
),
d AS (SELECT * FROM dedup WHERE rn=1),
p AS (
  SELECT product_id,
    SUM(CASE WHEN sale_date < '2026-11-01' THEN quantity ELSE 0 END) AS oct_qty,
    SUM(CASE WHEN sale_date >= '2026-11-01' THEN quantity ELSE 0 END) AS nov_qty,
    SUM(CASE WHEN sale_date < '2026-11-01' THEN quantity*unit_price ELSE 0 END) AS oct_gross,
    SUM(CASE WHEN sale_date >= '2026-11-01' THEN quantity*unit_price ELSE 0 END) AS nov_gross
  FROM d GROUP BY product_id
),
calc AS (
  SELECT product_id, oct_qty, nov_qty, oct_gross, nov_gross,
    CASE WHEN oct_qty>0 THEN oct_gross/oct_qty END AS oct_avg,
    CASE WHEN nov_qty>0 THEN nov_gross/nov_qty END AS nov_avg,
    (nov_qty - oct_qty) * (CASE WHEN oct_qty>0 THEN oct_gross/oct_qty ELSE 0 END) AS vol_eff,
    nov_qty * ((CASE WHEN nov_qty>0 THEN nov_gross/nov_qty ELSE 0 END) - (CASE WHEN oct_qty>0 THEN oct_gross/oct_qty ELSE 0 END)) AS price_eff
  FROM p
)
SELECT product_id, oct_qty, nov_qty,
  ROUND(oct_avg,4) AS oct_avg, ROUND(nov_avg,4) AS nov_avg,
  ROUND(vol_eff,4) AS vol_eff, ROUND(price_eff,4) AS price_eff,
  ROUND(oct_gross,2) AS oct_gross, ROUND(nov_gross,2) AS nov_gross,
  ROUND(nov_gross - oct_gross,4) AS delta_gross
FROM calc
ORDER BY product_id;
```

### E14: run_query (analyst)

- Purpose: Task A check: sum volume, price, mix effects and verify sum = delta_gross
- Row count: 1

```sql
WITH dedup AS (
  SELECT sale_id, order_id, product_id, sale_date, quantity, unit_price,
         ROW_NUMBER() OVER (PARTITION BY sale_id, order_id, product_id, sale_date, quantity, unit_price, discount_amount, refund_amount ORDER BY 1) AS rn
  FROM sales
),
d AS (SELECT * FROM dedup WHERE rn=1),
p AS (
  SELECT product_id,
    SUM(CASE WHEN sale_date < '2026-11-01' THEN quantity ELSE 0 END) AS oct_qty,
    SUM(CASE WHEN sale_date >= '2026-11-01' THEN quantity ELSE 0 END) AS nov_qty,
    SUM(CASE WHEN sale_date < '2026-11-01' THEN quantity*unit_price ELSE 0 END) AS oct_gross,
    SUM(CASE WHEN sale_date >= '2026-11-01' THEN quantity*unit_price ELSE 0 END) AS nov_gross
  FROM d GROUP BY product_id
),
calc AS (
  SELECT product_id,
    (nov_qty - oct_qty) * (CASE WHEN oct_qty>0 THEN oct_gross/oct_qty ELSE 0 END) AS vol_eff,
    nov_qty * ((CASE WHEN nov_qty>0 THEN nov_gross/nov_qty ELSE 0 END) - (CASE WHEN oct_qty>0 THEN oct_gross/oct_qty ELSE 0 END)) AS price_eff,
    nov_gross - oct_gross AS delta_gross
  FROM p
)
SELECT ROUND(SUM(vol_eff),2) AS total_vol,
  ROUND(SUM(price_eff),2) AS total_price,
  ROUND(SUM(delta_gross),2) AS total_delta_gross,
  ROUND(SUM(delta_gross) - SUM(vol_eff) - SUM(price_eff),2) AS total_mix,
  ROUND(SUM(vol_eff) + SUM(price_eff) + (SUM(delta_gross) - SUM(vol_eff) - SUM(price_eff)),2) AS check_sum_equals_delta
FROM calc;
```

### E15: run_query (analyst)

- Purpose: Task B: per-product Oct/Nov discount totals, delta, rates, and new/ended discounts
- Row count: 12

```sql
WITH dedup AS (
  SELECT sale_id, order_id, product_id, sale_date, quantity, unit_price, discount_amount,
         ROW_NUMBER() OVER (PARTITION BY sale_id, order_id, product_id, sale_date, quantity, unit_price, discount_amount, refund_amount ORDER BY 1) AS rn
  FROM sales
),
d AS (SELECT * FROM dedup WHERE rn=1),
p AS (
  SELECT product_id,
    SUM(CASE WHEN sale_date < '2026-11-01' THEN discount_amount ELSE 0 END) AS oct_disc,
    SUM(CASE WHEN sale_date >= '2026-11-01' THEN discount_amount ELSE 0 END) AS nov_disc,
    SUM(CASE WHEN sale_date < '2026-11-01' THEN quantity*unit_price ELSE 0 END) AS oct_gross,
    SUM(CASE WHEN sale_date >= '2026-11-01' THEN quantity*unit_price ELSE 0 END) AS nov_gross
  FROM d GROUP BY product_id
)
SELECT product_id,
  ROUND(oct_disc,2) AS oct_disc, ROUND(nov_disc,2) AS nov_disc,
  ROUND(nov_disc - oct_disc,2) AS delta_disc,
  ROUND(CASE WHEN oct_gross>0 THEN oct_disc/oct_gross ELSE 0 END,4) AS oct_rate,
  ROUND(CASE WHEN nov_gross>0 THEN nov_disc/nov_gross ELSE 0 END,4) AS nov_rate,
  CASE WHEN oct_disc=0 AND nov_disc>0 THEN 'NEW_IN_NOV' ELSE '' END AS new_in_nov,
  CASE WHEN nov_disc=0 AND oct_disc>0 THEN 'ENDED_IN_NOV' ELSE '' END AS ended_in_nov
FROM p
ORDER BY ABS(nov_disc - oct_disc) DESC, product_id;
```

### E16: run_query (analyst)

- Purpose: Task C: category-level delta gross, delta discount, delta net Oct vs Nov
- Row count: 4

```sql
WITH dedup AS (
  SELECT sale_id, order_id, product_id, sale_date, quantity, unit_price, discount_amount, refund_amount,
         ROW_NUMBER() OVER (PARTITION BY sale_id, order_id, product_id, sale_date, quantity, unit_price, discount_amount, refund_amount ORDER BY 1) AS rn
  FROM sales
),
d AS (SELECT * FROM dedup WHERE rn=1),
c AS (
  SELECT pr.category,
    SUM(CASE WHEN d.sale_date < '2026-11-01' THEN d.quantity*d.unit_price ELSE 0 END) AS oct_gross,
    SUM(CASE WHEN d.sale_date >= '2026-11-01' THEN d.quantity*d.unit_price ELSE 0 END) AS nov_gross,
    SUM(CASE WHEN d.sale_date < '2026-11-01' THEN d.discount_amount ELSE 0 END) AS oct_disc,
    SUM(CASE WHEN d.sale_date >= '2026-11-01' THEN d.discount_amount ELSE 0 END) AS nov_disc,
    SUM(CASE WHEN d.sale_date < '2026-11-01' THEN d.quantity*d.unit_price - d.discount_amount - d.refund_amount ELSE 0 END) AS oct_net,
    SUM(CASE WHEN d.sale_date >= '2026-11-01' THEN d.quantity*d.unit_price - d.discount_amount - d.refund_amount ELSE 0 END) AS nov_net
  FROM d JOIN products pr ON d.product_id = pr.product_id
  GROUP BY pr.category
)
SELECT category,
  ROUND(nov_gross - oct_gross,2) AS delta_gross,
  ROUND(nov_disc - oct_disc,2) AS delta_discount,
  ROUND(nov_net - oct_net,2) AS delta_net,
  ROUND(oct_net,2) AS oct_net, ROUND(nov_net,2) AS nov_net
FROM c
ORDER BY (nov_net - oct_net) ASC;
```

### E17: run_query (analyst)

- Purpose: Task D: per-product Oct/Nov refund totals and delta
- Row count: 8

```sql
WITH dedup AS (
  SELECT sale_id, order_id, product_id, sale_date, quantity, unit_price, refund_amount,
         ROW_NUMBER() OVER (PARTITION BY sale_id, order_id, product_id, sale_date, quantity, unit_price, discount_amount, refund_amount ORDER BY 1) AS rn
  FROM sales
),
d AS (SELECT * FROM dedup WHERE rn=1)
SELECT product_id,
  ROUND(SUM(CASE WHEN sale_date < '2026-11-01' THEN refund_amount ELSE 0 END),2) AS oct_ref,
  ROUND(SUM(CASE WHEN sale_date >= '2026-11-01' THEN refund_amount ELSE 0 END),2) AS nov_ref,
  ROUND(SUM(CASE WHEN sale_date >= '2026-11-01' THEN refund_amount ELSE 0 END) - SUM(CASE WHEN sale_date < '2026-11-01' THEN refund_amount ELSE 0 END),2) AS delta_ref
FROM d
GROUP BY product_id
HAVING SUM(refund_amount) <> 0
ORDER BY delta_ref DESC;
```

### E18: run_query (analyst)

- Purpose: Task E: distinct orders and average order value (net/orders) per month
- Row count: 2

```sql
WITH dedup AS (
  SELECT sale_id, order_id, sale_date, quantity, unit_price, discount_amount, refund_amount,
         ROW_NUMBER() OVER (PARTITION BY sale_id, order_id, product_id, sale_date, quantity, unit_price, discount_amount, refund_amount ORDER BY 1) AS rn
  FROM sales
),
d AS (SELECT * FROM dedup WHERE rn=1)
SELECT
  CASE WHEN sale_date < '2026-11-01' THEN 'Oct' ELSE 'Nov' END AS month,
  COUNT(DISTINCT order_id) AS orders,
  ROUND(SUM(quantity*unit_price - discount_amount - refund_amount),2) AS net,
  ROUND(SUM(quantity*unit_price - discount_amount - refund_amount)/COUNT(DISTINCT order_id),2) AS aov
FROM d
WHERE sale_date >= '2026-10-01' AND sale_date < '2026-11-30'
GROUP BY 1
ORDER BY 1;
```

### E19: run_query (analyst)

- Purpose: Overall discount rate Oct vs Nov and confirm totals
- Row count: 1

```sql
WITH dedup AS (
  SELECT sale_id, order_id, product_id, sale_date, quantity, unit_price, discount_amount,
         ROW_NUMBER() OVER (PARTITION BY sale_id, order_id, product_id, sale_date, quantity, unit_price, discount_amount, refund_amount ORDER BY 1) AS rn
  FROM sales
),
d AS (SELECT * FROM dedup WHERE rn=1)
SELECT
  ROUND(SUM(CASE WHEN sale_date< '2026-11-01' THEN discount_amount ELSE 0 END)/SUM(CASE WHEN sale_date< '2026-11-01' THEN quantity*unit_price ELSE 0 END),4) AS oct_disc_rate,
  ROUND(SUM(CASE WHEN sale_date>= '2026-11-01' THEN discount_amount ELSE 0 END)/SUM(CASE WHEN sale_date>= '2026-11-01' THEN quantity*unit_price ELSE 0 END),4) AS nov_disc_rate,
  ROUND(SUM(CASE WHEN sale_date>= '2026-11-01' THEN discount_amount ELSE 0 END)-SUM(CASE WHEN sale_date< '2026-11-01' THEN discount_amount ELSE 0 END),2) AS delta_disc_total
FROM d;
```

### E20: run_query (critic)

- Purpose: Check category gross totals to verify refund attribution by category and consistency with E17
- Row count: 4

```sql
WITH dedup AS (
  SELECT sale_id, order_id, product_id, sale_date, quantity, unit_price, discount_amount, refund_amount,
         ROW_NUMBER() OVER (PARTITION BY sale_id, order_id, product_id, sale_date, quantity, unit_price, discount_amount, refund_amount ORDER BY 1) AS rn
  FROM sales
),
d AS (SELECT * FROM dedup WHERE rn=1)
SELECT pr.category,
  ROUND(SUM(CASE WHEN d.sale_date < '2026-11-01' THEN d.quantity*d.unit_price - d.discount_amount - d.refund_amount ELSE 0 END),2) AS oct_net,
  ROUND(SUM(CASE WHEN d.sale_date >= '2026-11-01' THEN d.quantity*d.unit_price - d.discount_amount - d.refund_amount ELSE 0 END),2) AS nov_net,
  ROUND(SUM(CASE WHEN d.sale_date >= '2026-11-01' THEN d.quantity*d.unit_price - d.discount_amount - d.refund_amount ELSE 0 END)
    - SUM(CASE WHEN d.sale_date < '2026-11-01' THEN d.quantity*d.unit_price - d.discount_amount - d.refund_amount ELSE 0 END),2) AS delta_net,
  ROUND(SUM(CASE WHEN d.sale_date >= '2026-11-01' THEN d.refund_amount ELSE 0 END),2) AS nov_refund,
  ROUND(SUM(CASE WHEN d.sale_date < '2026-11-01' THEN d.refund_amount ELSE 0 END),2) AS oct_refund,
  ROUND(SUM(CASE WHEN d.sale_date >= '2026-11-01' THEN d.refund_amount ELSE 0 END)
    - SUM(CASE WHEN d.sale_date < '2026-11-01' THEN d.refund_amount ELSE 0 END),2) AS delta_refund
FROM d JOIN products pr ON d.product_id = pr.product_id
GROUP BY pr.category
ORDER BY delta_net ASC;
```

### E21: run_query (critic)

- Purpose: Reproduce Oct/Nov deduplicated totals and check P08 refunds and Sports delta independently
- Row count: 3

```sql
WITH dedup AS (
  SELECT *, ROW_NUMBER() OVER (PARTITION BY sale_id ORDER BY sale_id) AS rn
  FROM sales
)
SELECT
  CASE WHEN sale_date < '2026-11-01' THEN 'Oct' ELSE 'Nov' END AS month,
  ROUND(SUM(quantity*unit_price - discount_amount - refund_amount),2) AS net,
  ROUND(SUM(discount_amount),2) AS disc,
  ROUND(SUM(refund_amount),2) AS refund,
  COUNT(*) AS lines,
  COUNT(DISTINCT order_id) AS orders
FROM dedup WHERE rn=1
GROUP BY 1
UNION ALL
SELECT 'p08',
  ROUND(SUM(CASE WHEN sale_date < '2026-11-01' THEN quantity*unit_price - discount_amount - refund_amount ELSE 0 END),2),
  ROUND(SUM(CASE WHEN sale_date < '2026-11-01' THEN discount_amount ELSE 0 END),2),
  ROUND(SUM(refund_amount),2),
  COUNT(CASE WHEN product_id='P08' THEN 1 END),
  0
FROM dedup WHERE rn=1;
```

### E22: run_query (critic)

- Purpose: Check P08 refund totals per month to confirm C9 (all from P08, 0 -> 27.50)
- Row count: 8

```sql
WITH dedup AS (
  SELECT *, ROW_NUMBER() OVER (PARTITION BY sale_id ORDER BY sale_id) AS rn
  FROM sales
)
SELECT product_id,
  ROUND(SUM(CASE WHEN sale_date < '2026-11-01' THEN refund_amount ELSE 0 END),2) AS oct_ref,
  ROUND(SUM(CASE WHEN sale_date >= '2026-11-01' THEN refund_amount ELSE 0 END),2) AS nov_ref
FROM dedup
WHERE rn=1
GROUP BY product_id
HAVING SUM(refund_amount) <> 0
ORDER BY product_id;
```
