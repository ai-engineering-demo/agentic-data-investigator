# Investigation report

- Question: Why did net revenue for the Sports category decrease in November compared with October?
- Status: complete
- Stop reason: submitted

## Assumptions

- The question names no year; the data covers only October-November 2026 (2026-10-01 to 2026-11-29), so October and November 2026 are compared.
- Net revenue = gross revenue - discounts - refunds; gross = quantity x unit price; discounts and refunds are per line and summed directly (per schema).

## Metric definitions

- net_revenue: gross revenue - discounts - refunds for the Sports category in the month, inclusive boundaries
- gross_revenue: sum of quantity x unit price per sale line for Sports in the month
- volume_effect: change in units (Nov units - Oct units) valued at October's per-product average prices
- price_effect: sum over products of (Nov unit price - Oct unit price) x Nov units
- mix_effect: change in gross revenue - volume effect - price effect (residual)

## Findings

- Net revenue for the Sports category in October 2026 was 1591.00 EUR (gross 1655.00, discounts 64.00, refunds 0.00, 55 units, 30 order lines).: 1591.0 EUR [E8] (verified: E8 + E10) (verified in text: 1,655.00, 64.00, 0.00)
- Net revenue for the Sports category in November 2026 was 955.75 EUR (gross 1005.00, discounts 21.75, refunds 27.50, 36 units, 20 order lines).: 955.75 EUR [E8] (verified: E8 + E10) (verified in text: 1,005.00, 21.75, 27.50)
- Net revenue for the Sports category decreased by 635.25 EUR in November 2026 versus October 2026.: -635.25 EUR [E8] (verified: E8 + E10) (verified in text: 635.25)
- The decrease was driven by gross revenue falling 650.00 EUR (1655.00 to 1005.00), the largest signed contributor, partially offset by discounts falling 42.25 EUR (64.00 to 21.75), with refunds of 27.50 EUR appearing in November (0 in October).: -650.0 EUR [E8] (verified: E8 + E10) (verified in text: 650.00, 1,655.00, 1,005.00, 42.25, 64.00, 21.75, 27.50)
- The 650.00 EUR gross-revenue decline was entirely a volume effect: units fell from 55 to 36, valued at October's per-product prices; price effect was 0.00 EUR (unit prices unchanged) and mix effect 0.00 EUR, reconciling exactly to the -650.00 EUR gross change.: -650.0 EUR [E8, E9] (unverified: not reproduced by both Analyst and Critic SQL) (verified in text: 0.00)

## Hypotheses

- supported: A drop in sales volume (units sold) for Sports products contributed to the gross-revenue decline: units fell from 55 in October to 36 in November, giving a volume effect of -650.00 EUR at October prices. [E8, E9]
- rejected: A change in unit prices contributed to the gross-revenue decline. [E9]
- rejected: A shift in product mix contributed to the gross-revenue decline. [E8, E9]
- rejected: Discounts and refunds were the primary driver of the net-revenue decrease. [E8]

## Data quality

- No duplicate or null sale_id keys found (288 rows, 0 excess, 0 nulls); all product references valid. (effect: No double counting; monthly figures are not inflated.) [E3, E6]
- Observed date range is 2026-10-01 to 2026-11-29 (November not a full month in the snapshot). (effect: Coverage statement only; no missing records evidenced, so not treated as a contributor.) [E3, E6]

## Critic verdicts

- Review 1: accept

## Limitations

- Data covers only October-November 2026; no earlier periods available for trend context.
- Unit prices were constant across both months for all three Sports products (P07=30, P08=55, P09=15), so price and mix effects are exactly zero and the gross change is purely volume.
- The volume/price/mix decomposition was computed from the per-product values in E9 (reconciliation exact: -650 + 0 + 0 = -650); the dedicated decomposition query hit the Analyst's tool-call limit.
- Discounts and refunds are per line (not per unit) per schema, so they are summed directly.

## Open questions

- Why units sold for Sports fell from 55 to 36 (e.g., demand, promotions, or catalog availability) cannot be determined from this data.

## Run counters

- Delegation rounds (calls to the Analyst): 1
- LLM calls (model requests, retries included): 14
- Tool calls (data tool calls by the workers): 12

## Evidence appendix

### E1: list_tables (analyst)

- Arguments: none

### E2: get_table_schema (analyst)

- Arguments: table='products'
- Row count: 12

### E3: get_table_schema (analyst)

- Arguments: table='sales'
- Row count: 288

### E4: get_table_sample (analyst)

- Arguments: table='products', limit=12
- Row count: 12

### E5: get_table_sample (analyst)

- Arguments: table='sales', limit=5
- Row count: 5

### E6: run_query (analyst)

- Purpose: Check sale_id uniqueness, null keys, product refs, and overall date range
- Row count: 1

```sql
SELECT COUNT(*) AS rows,
       COUNT(sale_id) AS nonnull_sale_id,
       COUNT(DISTINCT sale_id) AS distinct_sale_id,
       COUNT(*) - COUNT(sale_id) AS null_sale_id,
       COUNT(sale_id) - COUNT(DISTINCT sale_id) AS excess_sale_id,
       COUNT(product_id) - COUNT(DISTINCT product_id) AS dup_product_refs_note,
       MIN(sale_date) AS min_date,
       MAX(sale_date) AS max_date
FROM sales;
```

### E7: run_query (analyst)

- Purpose: Check product references validity and null quantities
- Row count: 1

```sql
SELECT COUNT(*) AS rows_with_null_product,
       (SELECT COUNT(*) FROM sales s LEFT JOIN products p ON s.product_id=p.product_id WHERE p.product_id IS NULL) AS orphan_sales,
       SUM(CASE WHEN s.quantity IS NULL THEN 1 ELSE 0 END) AS null_qty
FROM sales s;
```

### E8: run_query (analyst)

- Purpose: One row per month (Oct/Nov 2026) for Sports: net, gross, discounts, refunds, units, line count
- Row count: 2

```sql
SELECT strftime(s.sale_date, '%Y-%m') AS month,
       SUM(s.quantity*s.unit_price) AS gross_revenue,
       SUM(s.discount_amount) AS total_discounts,
       SUM(s.refund_amount) AS total_refunds,
       SUM(s.quantity*s.unit_price - s.discount_amount - s.refund_amount) AS net_revenue,
       SUM(s.quantity) AS units,
       COUNT(*) AS order_lines
FROM sales s
JOIN products p ON s.product_id = p.product_id
WHERE p.category = 'Sports'
  AND s.sale_date >= '2026-10-01' AND s.sale_date < '2026-12-01'
GROUP BY 1
ORDER BY 1;
```

### E9: run_query (analyst)

- Purpose: Product-level units and gross for Sports in Oct and Nov 2026
- Row count: 3

```sql
SELECT p.product_id, p.product_name,
       SUM(CASE WHEN s.sale_date < '2026-11-01' THEN s.quantity ELSE 0 END) AS units_oct,
       SUM(CASE WHEN s.sale_date < '2026-11-01' THEN s.quantity*s.unit_price ELSE 0 END) AS gross_oct,
       AVG(CASE WHEN s.sale_date < '2026-11-01' THEN s.unit_price END) AS avgprice_oct,
       SUM(CASE WHEN s.sale_date >= '2026-11-01' THEN s.quantity ELSE 0 END) AS units_nov,
       SUM(CASE WHEN s.sale_date >= '2026-11-01' THEN s.quantity*s.unit_price ELSE 0 END) AS gross_nov,
       AVG(CASE WHEN s.sale_date >= '2026-11-01' THEN s.unit_price END) AS avgprice_nov
FROM sales s
JOIN products p ON s.product_id = p.product_id
WHERE p.category = 'Sports'
  AND s.sale_date >= '2026-10-01' AND s.sale_date < '2026-12-01'
GROUP BY 1,2
ORDER BY 1;
```

### E10: run_query (critic)

- Purpose: Recompute Sports monthly gross, discounts, refunds, net, units, lines with a different read-only SQL
- Row count: 2

```sql
WITH c AS (
  SELECT strftime(s.sale_date,'%Y-%m') AS month,
         s.quantity, s.unit_price, s.discount_amount, s.refund_amount
  FROM sales s JOIN products p ON s.product_id=p.product_id
  WHERE p.category='Sports' AND s.sale_date >= '2026-10-01' AND s.sale_date <= '2026-11-30'
)
SELECT month,
       SUM(quantity*unit_price) AS gross,
       SUM(discount_amount) AS disc,
       SUM(refund_amount) AS ref,
       SUM(quantity*unit_price)-SUM(discount_amount)-SUM(refund_amount) AS net,
       SUM(quantity) AS units,
       COUNT(*) AS lines
FROM c GROUP BY month ORDER BY month;
```

### E11: run_query (critic)

- Purpose: Verify product-level units and unit price constancy and gross for each month
- Row count: 3

```sql
SELECT p.product_id,
       SUM(CASE WHEN s.sale_date<'2026-11-01' THEN s.quantity ELSE 0 END) AS u_oct,
       SUM(CASE WHEN s.sale_date<'2026-11-01' THEN s.quantity*s.unit_price ELSE 0 END) AS g_oct,
       MIN(CASE WHEN s.sale_date<'2026-11-01' THEN s.unit_price END) AS pmin_oct,
       MAX(CASE WHEN s.sale_date<'2026-11-01' THEN s.unit_price END) AS pmax_oct,
       SUM(CASE WHEN s.sale_date>='2026-11-01' THEN s.quantity ELSE 0 END) AS u_nov,
       SUM(CASE WHEN s.sale_date>='2026-11-01' THEN s.quantity*s.unit_price ELSE 0 END) AS g_nov,
       MIN(CASE WHEN s.sale_date>='2026-11-01' THEN s.unit_price END) AS pmin_nov,
       MAX(CASE WHEN s.sale_date>='2026-11-01' THEN s.unit_price END) AS pmax_nov
FROM sales s JOIN products p ON s.product_id=p.product_id
WHERE p.category='Sports' AND s.sale_date>='2026-10-01' AND s.sale_date<'2026-12-01'
GROUP BY 1 ORDER BY 1;
```
