# Investigation report

- Question: Why did net revenue for the Sports category decrease in November compared with October?
- Status: complete
- Stop reason: submitted

## Assumptions

- The snapshot covers a single year (2026), so 'October' and 'November' are taken as October and November 2026 (E6).
- Net revenue = gross revenue - discounts - refunds, with discounts and refunds recorded per line (E2).
- November is treated as the month even though the snapshot ends 2026-11-29 (E6).

## Metric definitions

- Gross revenue: Sum of quantity x unit price over the sales lines in the scope and month, before deductions.
- Net revenue: Gross revenue minus discounts minus refunds (discounts and refunds are per line).

## Findings

- Sports net revenue was 1591.00 EUR in October 2026.: 1591.0 EUR [E9] (verified: E9 + E11)
- Sports net revenue was 955.75 EUR in November 2026.: 955.75 EUR [E9] (verified: E9 + E11)
- Sports net revenue decreased by 635.25 EUR from October to November 2026 (Δnet = -635.25).: -635.25 EUR [E9] (verified: E9 + E11) (verified in text: 635.25)
- The gross revenue decline of 650.00 EUR (1655.00 → 1005.00 EUR) was the dominant signed contribution to the net change.: -650.0 EUR [E9] (unverified: not reproduced by both Analyst and Critic SQL)

## Hypotheses

- supported: A drop in volume (units and order lines) contributed to the gross-revenue decline, since all Sports product unit prices were unchanged. [E9, E10]
- rejected: A price effect contributed to the gross-revenue decline. [E10]
- supported: The Dumbbell Pair (P08) was the largest product-level driver of the net decline (units 14 → 6, refunds 0 → 27.50 EUR, discounts 30.25 → 0 EUR; net 739.75 → 302.50, Δ -437.25 EUR). [E10]
- supported: Smaller product declines at Water Bottle (P09, Δ -111.00 EUR) and Yoga Mat (P07, Δ -87.00 EUR) contributed to the total. [E10]
- supported: Reduced discounts (+42.25 EUR net effect) and new refunds (+27.50 EUR) offset part of the gross decline. [E9]

## Data quality

- No duplicate business keys: 288 rows, all sale_id values unique, 0 nulls, no excess sale_ids in the snapshot. (effect: No double counting in the monthly aggregates.) [E8]
- Snapshot ends 2026-11-29, so the November month is not fully covered through Nov 30. (effect: November figures reflect 10-01..11-29 as published; reported as the published snapshot.) [E6]

## Critic verdicts

- Review 1: accept

## Limitations

- November data ends 2026-11-29 (E6), so the month is not fully covered through Nov 30.
- Refunds are attributed to the original sale_date (E2), so the November refund line relates to sales made in November.
- These are contributing factors in observational data, not causal statements about customer behaviour.

## Open questions

None.

## Run counters

- Delegation rounds (calls to the Analyst): 1
- LLM calls (model requests, retries included): 17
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

- Arguments: table='products', limit=5
- Row count: 5

### E6: run_query (analyst)

- Purpose: Discover date range, years, and categories in the snapshot
- Row count: 1

```sql
SELECT MIN(sale_date) AS min_date, MAX(sale_date) AS max_date,
       COUNT(DISTINCT strftime(sale_date, '%Y')) AS n_years
FROM sales;
```

### E7: run_query (analyst)

- Purpose: Check product categories available
- Row count: 4

```sql
SELECT category, COUNT(*) AS n_products FROM products GROUP BY 1 ORDER BY 1;
```

### E8: run_query (analyst)

- Purpose: Check null keys and duplicate sale_id / product references in sales
- Row count: 1

```sql
SELECT COUNT(*) AS rows_,
       COUNT(sale_id) AS nonnull_sale_id,
       COUNT(DISTINCT sale_id) AS distinct_sale_id,
       COUNT(*) - COUNT(sale_id) AS null_sale_id,
       COUNT(sale_id) - COUNT(DISTINCT sale_id) AS excess_sale_id,
       SUM(CASE WHEN product_id NOT IN (SELECT product_id FROM products) THEN 1 ELSE 0 END) AS bad_product_ref
FROM sales;
```

### E9: run_query (analyst)

- Purpose: Monthly totals for Sports category: gross, discounts, refunds, net, units, rows, distinct sale_ids
- Row count: 2

```sql
WITH sports AS (
  SELECT s.sale_id, s.sale_date, s.quantity, s.unit_price, s.discount_amount, s.refund_amount
  FROM sales s JOIN products p ON s.product_id = p.product_id
  WHERE p.category = 'Sports'
)
SELECT strftime(sale_date, '%Y-%m') AS sale_month,
       SUM(quantity) AS units,
       COUNT(*) AS rows_,
       COUNT(DISTINCT sale_id) AS distinct_sale_ids,
       SUM(quantity * unit_price) AS gross,
       SUM(discount_amount) AS discounts,
       SUM(refund_amount) AS refunds,
       SUM(quantity * unit_price - discount_amount - refund_amount) AS net
FROM sports
GROUP BY 1
ORDER BY 1;
```

### E10: run_query (analyst)

- Purpose: Product-level units and average unit price per month for Sports
- Row count: 6

```sql
WITH sports AS (
  SELECT s.sale_id, s.sale_date, s.product_id, p.product_name, s.quantity, s.unit_price, s.discount_amount, s.refund_amount
  FROM sales s JOIN products p ON s.product_id = p.product_id
  WHERE p.category = 'Sports'
)
SELECT strftime(sale_date, '%Y-%m') AS sale_month,
       product_id, product_name,
       SUM(quantity) AS units,
       COUNT(*) AS lines,
       AVG(unit_price) AS avg_unit_price,
       SUM(quantity * unit_price) AS gross,
       SUM(discount_amount) AS discounts,
       SUM(refund_amount) AS refunds,
       SUM(quantity * unit_price - discount_amount - refund_amount) AS net
FROM sports
GROUP BY 1, 2, 3
ORDER BY 2, 1;
```

### E11: run_query (critic)

- Purpose: Recompute monthly Sports aggregates from sales lines grouped by month
- Row count: 2

```sql
SELECT strftime(s.sale_date,'%Y-%m') AS m,
       SUM(s.quantity) AS units,
       COUNT(*) AS lines,
       SUM(s.quantity*s.unit_price) AS gross,
       SUM(s.discount_amount) AS discounts,
       SUM(s.refund_amount) AS refunds,
       SUM(s.quantity*s.unit_price) - SUM(s.discount_amount) - SUM(s.refund_amount) AS net
FROM sales s
JOIN products p ON s.product_id = p.product_id
WHERE p.category='Sports'
GROUP BY strftime(s.sale_date,'%Y-%m')
ORDER BY m
```

### E12: run_query (critic)

- Purpose: Verify product-level Sports aggregates and per-month min/max unit prices
- Row count: 6

```sql
SELECT strftime(s.sale_date,'%Y-%m') AS m,
       s.product_id,
       p.product_name,
       SUM(s.quantity) AS units,
       MIN(s.unit_price) AS min_price,
       MAX(s.unit_price) AS max_price,
       SUM(s.quantity*s.unit_price) AS gross,
       SUM(s.discount_amount) AS discounts,
       SUM(s.refund_amount) AS refunds,
       SUM(s.quantity*s.unit_price) - SUM(s.discount_amount) - SUM(s.refund_amount) AS net
FROM sales s
JOIN products p ON s.product_id = p.product_id
WHERE p.category='Sports'
GROUP BY strftime(s.sale_date,'%Y-%m'), s.product_id, p.product_name
ORDER BY s.product_id, m
```

### E13: run_query (critic)

- Purpose: Independently verify sale_id key integrity and period coverage for Sports lines
- Row count: 2

```sql
SELECT strftime(s.sale_date,'%Y-%m') AS m,
       COUNT(*) AS rows_,
       COUNT(DISTINCT s.sale_id) AS distinct_sale_id,
       MIN(s.sale_date) AS min_d,
       MAX(s.sale_date) AS max_d
FROM sales s
JOIN products p ON s.product_id=p.product_id
WHERE p.category='Sports'
GROUP BY strftime(s.sale_date,'%Y-%m')
ORDER BY m
```
