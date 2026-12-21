# Investigation report

- Question: Why did net revenue for the Sports category decrease in November compared with October?
- Status: complete
- Stop reason: submitted

## Assumptions

- The months in scope are 2026-10 and 2026-11, the only October/November covered by the data (sale_date observed 2026-10-01 to 2026-11-29); the year 2026 was taken from the data, not assumed.
- Month boundaries use inclusive start / exclusive end (sale_date >= first-of-month AND < first-of-next-month).
- Sports category scope only; net revenue = gross (quantity x unit_price) - discounts - refunds, with discounts/refunds applied per line.

## Metric definitions

- gross_revenue: sum of quantity x unit_price per sales line, before deductions
- net_revenue: gross_revenue - discounts - refunds; discounts and refunds are per line (whole line), not per unit
- delta_net decomposition: delta_net = delta_gross - delta_discount - delta_refund; delta_gross split into volume (delta_units x earlier blended price), price (sum of per-product price change x later units) and mix (delta_gross - volume - price)
- excess duplicate rows: row_count - distinct sale_id for the period, per cleaned snapshot

## Findings

- Sports category net revenue in October 2026 was 1591.00 EUR.: 1591.0 EUR [E7] (unverified: not reproduced by both Analyst and Critic SQL)
- Sports category net revenue in November 2026 was 955.75 EUR.: 955.75 EUR [E7] (unverified: not reproduced by both Analyst and Critic SQL)
- Net revenue decreased by 635.25 EUR from October to November 2026 (Nov - Oct = -635.25).: -635.25 EUR [E7] (unverified: not reproduced by both Analyst and Critic SQL)
- The -635.25 EUR change reconciles as delta_gross (-650.00) - delta_discount (-42.25) - delta_refund (-27.50), i.e. gross, discount and refund movements all point the same (negative) direction. [E7]

## Hypotheses

- supported: A fall in sales volume (fewer units) contributed to the decline: 19 fewer units sold in November (36 vs 55) gave a volume effect of -571.73 EUR on gross, the largest signed contribution to the net-revenue drop. [E7, E8, E10]
- rejected: A change in product pricing contributed to the decline. [E8, E10]
- supported: A shift in the product mix (toward lower-priced items) contributed to the decline: mix effect was -78.27 EUR on gross. [E8, E10]
- supported: Discounts and refunds contributed to the net (vs gross) shortfall: refunds of 27.50 EUR appeared in November (0 in October) and discounts fell by 42.25 EUR, together offsetting part of the gross decline in net terms. [E7]

## Data quality

- No duplicate business keys: excess sale_id count was 0 in both October and November 2026 for the Sports category (30 and 20 distinct sale_id rows respectively). (effect: No double-counting; sums over the cleaned snapshot are valid as published.) [E7]
- Mix component (-78.27 EUR) was derived arithmetically from the product-level values (delta_gross - volume - price) because the Analyst's final confirmation query was not returned before its tool-call limit. (effect: Mix is exact by construction from cited inputs and the Critic recomputed and accepted it; no effect on the totals, which reconcile exactly.) [E8, E10]

## Critic verdicts

- Review 1: accept

## Limitations

- November 2026 has no records after 2026-11-29 (max sale_date), so the November month is covered only to 29 Nov; a day without records is not treated as missing data and is not asserted as a contributor.
- These are contributing factors in observational data, not proven causes of the change.
- Price effect is zero because all three Sports products (P07, P08, P09) kept identical per-unit prices across the two months, so any average-price change is fully attributed to mix.

## Open questions

None.

## Run counters

- Delegation rounds (calls to the Analyst): 1
- LLM calls (model requests, retries included): 16
- Tool calls (data tool calls by the workers): 12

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

- Purpose: Confirm min/max sale_date (year) and list distinct categories
- Row count: 1

```sql
SELECT MIN(sale_date) AS min_date, MAX(sale_date) AS max_date, COUNT(*) AS rows, COUNT(DISTINCT s.sale_id) AS distinct_sale_ids FROM sales s;
```

### E5: run_query (analyst)

- Purpose: List distinct categories and product count per category
- Row count: 4

```sql
SELECT category, COUNT(*) AS products FROM products GROUP BY category ORDER BY category;
```

### E6: run_query (analyst)

- Purpose: Check date range for Sports category specifically
- Row count: 1

```sql
SELECT MIN(s.sale_date) AS min_date, MAX(s.sale_date) AS max_date, COUNT(*) AS rows FROM sales s JOIN products p ON s.product_id=p.product_id WHERE p.category='Sports';
```

### E7: run_query (analyst)

- Purpose: Monthly totals for Sports category Oct/Nov 2026, and excess duplicate sale_id count
- Row count: 2

```sql
SELECT strftime(s.sale_date, '%Y-%m') AS sale_month,
       SUM(s.quantity * s.unit_price) AS gross_revenue,
       SUM(s.discount_amount) AS total_discounts,
       SUM(s.refund_amount) AS total_refunds,
       SUM(s.quantity * s.unit_price - s.discount_amount - s.refund_amount) AS net_revenue,
       SUM(s.quantity) AS total_units,
       COUNT(*) AS order_line_count,
       COUNT(*) - COUNT(DISTINCT s.sale_id) AS excess_sale_ids
FROM sales s
JOIN products p ON s.product_id = p.product_id
WHERE p.category = 'Sports'
  AND s.sale_date >= '2026-10-01' AND s.sale_date < '2026-12-01'
GROUP BY 1 ORDER BY 1;
```

### E8: run_query (analyst)

- Purpose: Product-level Sports breakdown by month for volume/price/mix decomposition
- Row count: 3

```sql
WITH b AS (
  SELECT s.product_id, strftime(s.sale_date,'%Y-%m') AS m,
         SUM(s.quantity) AS units,
         SUM(s.quantity * s.unit_price) AS gross
  FROM sales s JOIN products p ON s.product_id=p.product_id
  WHERE p.category='Sports' AND s.sale_date>='2026-10-01' AND s.sale_date<'2026-12-01'
  GROUP BY 1,2
),
w AS (
  SELECT product_id,
         MAX(CASE WHEN m='2026-10' THEN units END) AS u10,
         MAX(CASE WHEN m='2026-11' THEN units END) AS u11,
         MAX(CASE WHEN m='2026-10' THEN gross END) AS g10,
         MAX(CASE WHEN m='2026-11' THEN gross END) AS g11
  FROM b GROUP BY 1
)
SELECT product_id,
       u10, u11,
       CASE WHEN u10>0 THEN g10/u10 END AS price10,
       CASE WHEN u11>0 THEN g11/u11 END AS price11,
       g10, g11,
       (COALESCE(u11,0)-COALESCE(u10,0)) * (SELECT SUM(gross)/SUM(units) FROM b WHERE m='2026-10') AS volume_effect,
       CASE WHEN u11 IS NOT NULL AND u10 IS NOT NULL AND u11>0 AND u10>0
            THEN (g11/u11 - g10/u10) * u11 END AS price_effect
FROM w ORDER BY product_id;
```

### E9: run_query (analyst)

- Purpose: Aggregate volume/price/mix effects and reconcile to delta_gross
- Row count: 1

```sql
WITH b AS (
  SELECT s.product_id, strftime(s.sale_date,'%Y-%m') AS m,
         SUM(s.quantity) AS units, SUM(s.quantity*s.unit_price) AS gross
  FROM sales s JOIN products p ON s.product_id=p.product_id
  WHERE p.category='Sports' AND s.sale_date>='2026-10-01' AND s.sale_date<'2026-12-01'
  GROUP BY 1,2
),
w AS (
  SELECT product_id,
         MAX(CASE WHEN m='2026-10' THEN units END) AS u10,
         MAX(CASE WHEN m='2026-11' THEN units END) AS u11,
         MAX(CASE WHEN m='2026-10' THEN gross END) AS g10,
         MAX(CASE WHEN m='2026-11' THEN gross END) AS g11
  FROM b GROUP BY 1
),
avg10 AS (SELECT SUM(gross)/SUM(units) AS p FROM b WHERE m='2026-10')
SELECT SUM((COALESCE(u11,0)-COALESCE(u10,0))*a.p) AS volume,
       SUM(CASE WHEN u11 IS NOT NULL AND u10 IS NOT NULL AND u11>0 AND u10>0 THEN (g11/u11-g10/u10)*u11 ELSE 0 END) AS price,
       650.0 - SUM((COALESCE(u11,0)-COALESCE(u10,0))*a.p)
         - SUM(CASE WHEN u11 IS NOT NULL AND u10 IS NOT NULL AND u11>0 AND u10>0 THEN (g11/u11-g10/u10)*u11 ELSE 0 END) AS mix,
       650.0 AS delta_gross
FROM w CROSS JOIN avg10 a;
```

### E10: run_query (analyst)

- Purpose: Verify earlier avg price and per-product volume/price effects sum to delta_gross
- Row count: 1

```sql
WITH b AS (
  SELECT s.product_id, strftime(s.sale_date,'%Y-%m') AS m,
         SUM(s.quantity) AS units, SUM(s.quantity*s.unit_price) AS gross
  FROM sales s JOIN products p ON s.product_id=p.product_id
  WHERE p.category='Sports' AND s.sale_date>='2026-10-01' AND s.sale_date<'2026-12-01'
  GROUP BY 1,2
),
w AS (
  SELECT product_id,
         MAX(CASE WHEN m='2026-10' THEN units END) AS u10,
         MAX(CASE WHEN m='2026-11' THEN units END) AS u11,
         MAX(CASE WHEN m='2026-10' THEN gross END) AS g10,
         MAX(CASE WHEN m='2026-11' THEN gross END) AS g11
  FROM b GROUP BY 1
),
avg10 AS (SELECT SUM(gross)/SUM(units) AS p FROM b WHERE m='2026-10')
SELECT SUM(g11-g10) AS delta_gross_check,
       (SELECT p FROM avg10) AS avg_price_10,
       SUM((COALESCE(u11,0)-COALESCE(u10,0))*(SELECT p FROM avg10)) AS volume,
       SUM(CASE WHEN u11>0 AND u10>0 THEN (g11/u11-g10/u10)*u11 ELSE 0 END) AS price,
       SUM(COALESCE(u11,0)-COALESCE(u10,0)) AS delta_units
FROM w;
```

### E11: run_query (critic)

- Purpose: Independently recompute Sports monthly totals (gross, discounts, refunds, net, units) for Oct and Nov 2026 with a differently-structured query.
- Row count: 2

```sql
SELECT CASE WHEN s.sale_date >= '2026-10-01' AND s.sale_date < '2026-11-01' THEN '2026-10'
            ELSE '2026-11' END AS m,
       CAST(SUM(CASE WHEN s.sale_date >= '2026-10-01' AND s.sale_date < '2026-11-01' THEN s.quantity * s.unit_price END) AS TEXT) AS gross_10,
       CAST(SUM(CASE WHEN s.sale_date >= '2026-11-01' AND s.sale_date < '2026-12-01' THEN s.quantity * s.unit_price END) AS TEXT) AS gross_11,
       CAST(SUM(CASE WHEN s.sale_date >= '2026-10-01' AND s.sale_date < '2026-11-01' THEN s.discount_amount END) AS TEXT) AS disc_10,
       CAST(SUM(CASE WHEN s.sale_date >= '2026-11-01' AND s.sale_date < '2026-12-01' THEN s.discount_amount END) AS TEXT) AS disc_11,
       CAST(SUM(CASE WHEN s.sale_date >= '2026-10-01' AND s.sale_date < '2026-11-01' THEN s.refund_amount END) AS TEXT) AS ref_10,
       CAST(SUM(CASE WHEN s.sale_date >= '2026-11-01' AND s.sale_date < '2026-12-01' THEN s.refund_amount END) AS TEXT) AS ref_11,
       SUM(CASE WHEN s.sale_date >= '2026-10-01' AND s.sale_date < '2026-11-01' THEN s.quantity END) AS units_10,
       SUM(CASE WHEN s.sale_date >= '2026-11-01' AND s.sale_date < '2026-12-01' THEN s.quantity END) AS units_11,
       COUNT(*) AS lines,
       COUNT(*) - COUNT(DISTINCT s.sale_id) AS excess_sale_ids
FROM sales s
JOIN products p ON s.product_id = p.product_id
WHERE p.category = 'Sports'
  AND s.sale_date >= '2026-10-01' AND s.sale_date < '2026-12-01'
GROUP BY 1;
```

### E12: run_query (critic)

- Purpose: Recompute product-level gross by month and verify C6 volume/price/mix decomposition sums to delta_gross, plus check no other Sports products exist.
- Row count: 3

```sql
SELECT s.product_id,
       SUM(CASE WHEN s.sale_date < '2026-11-01' THEN s.quantity*s.unit_price ELSE 0 END) AS g10,
       SUM(CASE WHEN s.sale_date >= '2026-11-01' THEN s.quantity*s.unit_price ELSE 0 END) AS g11,
       SUM(CASE WHEN s.sale_date < '2026-11-01' THEN s.quantity ELSE 0 END) AS u10,
       SUM(CASE WHEN s.sale_date >= '2026-11-01' THEN s.quantity ELSE 0 END) AS u11
FROM sales s JOIN products p ON s.product_id=p.product_id
WHERE p.category='Sports' AND s.sale_date>='2026-10-01' AND s.sale_date<'2026-12-01'
GROUP BY 1 ORDER BY 1;
```
