# Investigation report

- Question: Why did net revenue for the Sports category decrease in November compared with October?
- Status: complete
- Stop reason: submitted

## Assumptions

- The sales snapshot covers only October and November 2026 (min date 2026-10-01, max 2026-11-29); as 2026 is the only year present, October 2026 and November 2026 are the months compared.
- Discount and refund amounts are per line (not per unit), per the sales column descriptions.
- The volume/price/mix decomposition of Δgross is an approximation: volume values the unit decrease at the October average line price, price uses per-product constant list prices, and mix is the residual.

## Metric definitions

- gross_revenue: quantity × unit_price, summed per sales line.
- net_revenue: gross_revenue − discount_amount − refund_amount, summed per sales line.
- Δnet decomposition: Δnet (Nov − Oct) = Δgross − Δdiscount − Δrefund; Δgross further split into volume (unit change × earlier avg price), price (Σ per-product price change × later units) and mix (residual).

## Findings

- Sports category net revenue for October 2026 was 1591.00 EUR (gross 1655.00, discounts 64.00, refunds 0.00; 55 units over 30 order lines).: 1591.0 EUR [E9] (verified: E9 + E11) (verified in text: 1,655.00, 64.00, 0.00)
- Sports category net revenue for November 2026 was 955.75 EUR (gross 1005.00, discounts 21.75, refunds 27.50; 36 units over 20 order lines).: 955.75 EUR [E9] (verified: E9 + E11) (verified in text: 1,005.00, 21.75, 27.50)
- Sports net revenue fell by 635.25 EUR from October to November 2026, reconciling as Δnet = Δgross(−650.00) − Δdiscount(−42.25) − Δrefund(+27.50).: -635.25 EUR [E9] (verified: E9 + E11) (verified in text: 635.25, -650.00, -42.25, 27.50)
- The gross revenue decline of 650.00 EUR (1655.00→1005.00) was the largest signed driver of the net change; discounts and refunds together reduced the net decline by 14.75 EUR.: -650.0 EUR [E9] (unverified: not reproduced by both Analyst and Critic SQL)
- The −650.00 EUR gross decline decomposes into a volume effect of about −571.73 EUR (19 fewer units valued at the October average line price of 30.0909 EUR/unit), a price effect of 0 EUR (no product list price changed), and a mix effect of about −78.27 EUR; the three sum to the gross change.: -650.0 EUR [E9, E10] (unverified: not reproduced by both Analyst and Critic SQL) (verified in text: 0.00)

## Hypotheses

- supported: Lower unit volume contributed to the net revenue decrease: total units fell from 55 (Oct) to 36 (Nov), a −19 unit (−571.73 EUR at October average line price) volume effect, the largest contributing factor. [E9, E10]
- supported: A product-mix shift toward cheaper items contributed: mix effect of about −78.27 EUR as the cheaper Water Bottle share rose relative to the Dumbbell Pair; no product list price changed (price effect exactly 0). [E9, E10]
- supported: Specific products drove the volume decline: Dumbbell Pair (P08, 55.00) fell 14→6 units (gross 770.00→330.00, net 739.75→302.50); Water Bottle (P09, 15.00) fell 23→15 units (gross 345.00→225.00); Yoga Mat (P07, 30.00) fell 18→15 units (gross 540.00→450.00). [E10]
- supported: Discounts and refunds cushioned the decline: discounts fell 64.00→21.75 (−42.25) while refunds rose 0.00→27.50 (a single 27.50 refund on a Dumbbell Pair line appeared only in November); net effect +14.75 in favour of November. [E9, E10]

## Data quality

- No duplicate-key anomalies in the published snapshot: overall 288 rows = 288 distinct sale_ids; within Sports, October has 30 rows = 30 distinct sale_ids and November 20 rows = 20 distinct sale_ids (0 excess rows in each month). (effect: No double-counting in the reported totals; sums are reliable as published.) [E7, E8]
- No null values in sale_id, product_id, quantity, unit_price, discount_amount or refund_amount, and no orphan product references (0 of 288 rows). (effect: No rows excluded or unattributable; category scoping is clean.) [E7]

## Critic verdicts

- Review 1: accept

## Limitations

- The snapshot covers only October and November 2026 (min 2026-10-01, max 2026-11-29); November data ends on 2026-11-29. A day without records does not establish missing data, so this is stated as coverage only and not treated as a contributor.
- The volume/price/mix split is an approximation; because no product list price changed, the price effect is exactly 0 and the mix effect is the residual.
- These are contributing factors in observational data, not causes of customer behaviour.

## Open questions

None.

## Run counters

- Delegation rounds (calls to the Analyst): 1
- LLM calls (model requests, retries included): 16
- Tool calls (data tool calls by the workers): 13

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

### E5: get_table_sample (analyst)

- Arguments: table='products', limit=12
- Row count: 12

### E6: run_query (analyst)

- Purpose: Check date range and year coverage in sales data
- Row count: 1

```sql
SELECT MIN(sale_date) AS min_date, MAX(sale_date) AS max_date,
       COUNT(DISTINCT strftime(sale_date, '%Y-%m')) AS months,
       GROUP_CONCAT(DISTINCT strftime(sale_date, '%Y-%m'), ', ') AS month_list
FROM sales
```

### E7: run_query (analyst)

- Purpose: Check sale_id uniqueness, nulls in key columns, and orphan product references
- Row count: 1

```sql
SELECT 
  COUNT(*) AS total_rows,
  COUNT(sale_id) AS non_null_sale_id,
  COUNT(DISTINCT sale_id) AS distinct_sale_id,
  COUNT(*) - COUNT(DISTINCT sale_id) AS excess_sale_ids,
  COUNT(CASE WHEN s.product_id IS NULL THEN 1 END) AS null_product_ids,
  COUNT(CASE WHEN s.product_id IS NOT NULL AND p.product_id IS NULL THEN 1 END) AS orphan_product_refs,
  COUNT(CASE WHEN s.quantity IS NULL THEN 1 END) AS null_quantity,
  COUNT(CASE WHEN s.unit_price IS NULL THEN 1 END) AS null_unit_price,
  COUNT(CASE WHEN s.discount_amount IS NULL THEN 1 END) AS null_discount,
  COUNT(CASE WHEN s.refund_amount IS NULL THEN 1 END) AS null_refund
FROM sales s
LEFT JOIN products p ON s.product_id = p.product_id
```

### E8: run_query (analyst)

- Purpose: Check sale_id uniqueness and row count within Sports category for Oct and Nov 2026
- Row count: 2

```sql
SELECT 
  strftime(sale_date, '%Y-%m') AS sale_month,
  COUNT(*) AS row_count,
  COUNT(DISTINCT s.sale_id) AS distinct_sale_id,
  COUNT(*) - COUNT(DISTINCT s.sale_id) AS excess_rows
FROM sales s
JOIN products p ON s.product_id = p.product_id
WHERE p.category = 'Sports'
  AND strftime(sale_date, '%Y-%m') IN ('2026-10', '2026-11')
GROUP BY 1
ORDER BY 1
```

### E9: run_query (analyst)

- Purpose: Monthly totals for Sports category, October and November 2026: net_revenue, gross, discounts, refunds, units, order line count
- Row count: 2

```sql
SELECT 
  strftime(s.sale_date, '%Y-%m') AS sale_month,
  'Sports' AS category,
  'EUR' AS currency,
  SUM(s.quantity * s.unit_price) AS gross_revenue,
  SUM(s.discount_amount) AS discounts,
  SUM(s.refund_amount) AS refunds,
  SUM(s.quantity * s.unit_price - s.discount_amount - s.refund_amount) AS net_revenue,
  SUM(s.quantity) AS units,
  COUNT(*) AS order_line_count
FROM sales s
JOIN products p ON s.product_id = p.product_id
WHERE p.category = 'Sports'
  AND strftime(s.sale_date, '%Y-%m') IN ('2026-10', '2026-11')
GROUP BY 1
ORDER BY 1
```

### E10: run_query (analyst)

- Purpose: Product-level breakdown for Sports category, October and November 2026: product, units, gross, discounts, refunds, net_revenue per month
- Row count: 6

```sql
SELECT 
  p.product_id,
  p.product_name,
  strftime(s.sale_date, '%Y-%m') AS sale_month,
  SUM(s.quantity) AS units,
  SUM(s.quantity * s.unit_price) AS gross,
  SUM(s.discount_amount) AS discounts,
  SUM(s.refund_amount) AS refunds,
  SUM(s.quantity * s.unit_price - s.discount_amount - s.refund_amount) AS net_revenue,
  COUNT(*) AS line_count,
  AVG(s.unit_price) AS avg_unit_price
FROM sales s
JOIN products p ON s.product_id = p.product_id
WHERE p.category = 'Sports'
  AND strftime(s.sale_date, '%Y-%m') IN ('2026-10', '2026-11')
GROUP BY p.product_id, p.product_name, strftime(s.sale_date, '%Y-%m')
ORDER BY p.product_id, 3
```

### E11: run_query (critic)

- Purpose: Recompute Sports monthly gross, discounts, refunds, net, units, lines for Oct and Nov 2026
- Row count: 2

```sql
SELECT strftime(s.sale_date, '%Y-%m') AS m,
  ROUND(SUM(s.quantity*s.unit_price),2) AS gross,
  ROUND(SUM(s.discount_amount),2) AS disc,
  ROUND(SUM(s.refund_amount),2) AS ref,
  ROUND(SUM(s.quantity*s.unit_price - s.discount_amount - s.refund_amount),2) AS net,
  SUM(s.quantity) AS units,
  COUNT(*) AS lines
FROM sales s JOIN products p ON s.product_id=p.product_id
WHERE p.category='Sports' AND s.sale_date >= '2026-10-01' AND s.sale_date < '2026-12-01'
GROUP BY 1 ORDER BY 1
```

### E12: run_query (critic)

- Purpose: Verify unit prices are constant per product within the period (no price change) and per-product unit counts
- Row count: 3

```sql
SELECT p.product_id, MIN(s.unit_price) AS minp, MAX(s.unit_price) AS maxp,
  SUM(CASE WHEN s.sale_date < '2026-11-01' THEN s.quantity END) AS units_oct,
  SUM(CASE WHEN s.sale_date >= '2026-11-01' THEN s.quantity END) AS units_nov
FROM sales s JOIN products p ON s.product_id=p.product_id
WHERE p.category='Sports' AND s.sale_date >= '2026-10-01' AND s.sale_date < '2026-12-01'
GROUP BY p.product_id ORDER BY p.product_id
```

### E13: run_query (critic)

- Purpose: Verify duplicate sale_ids within Sports for Oct and Nov 2026
- Row count: 2

```sql
SELECT strftime(s.sale_date, '%Y-%m') AS m,
  COUNT(*) AS rows_cnt,
  COUNT(DISTINCT s.sale_id) AS distinct_ids,
  COUNT(*) - COUNT(DISTINCT s.sale_id) AS excess
FROM sales s JOIN products p ON s.product_id=p.product_id
WHERE p.category='Sports' AND s.sale_date >= '2026-10-01' AND s.sale_date < '2026-12-01'
GROUP BY 1 ORDER BY 1
```
