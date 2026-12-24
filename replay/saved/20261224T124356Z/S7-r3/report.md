# Investigation report

- Question: Why did net revenue for the Sports category decrease in November compared with October?
- Status: complete
- Stop reason: submitted

## Assumptions

- Data covers only 2026 (2026-10-01 to 2026-11-29), so the question's October/November refer to 2026-10 and 2026-11.
- Net revenue = gross revenue (sum of quantity x unit price) minus discount amounts minus refund amounts; discounts and refunds are per sales line in the data.
- Sports category = products P07 (Yoga Mat), P08 (Dumbbell Pair), P09 (Water Bottle); category is a column in the products table joined on product_id.

## Metric definitions

- net_revenue: sum(quantity*unit_price) - sum(discount_amounts) - sum(refund_amounts) per month, Sports category scope only
- gross_revenue: sum(quantity*unit_price) per month, Sports category scope only
- volume_effect: change in units valued at the earlier-month average price per product; price effect = sum of each product's price change x later units; mix = delta_gross - volume - price

## Findings

- Sports category net revenue in October 2026 was 1591.00 EUR (gross 1655.00, discounts 64.00, refunds 0.00; 55 units, 30 sales lines, 25 distinct orders).: 1591.0 EUR [E6] (verified: E6 + E13) (verified in text: 1,655.00, 64.00, 0.00)
- Sports category net revenue in November 2026 was 955.75 EUR (gross 1005.00, discounts 21.75, refunds 27.50; 36 units, 20 sales lines, 18 distinct orders).: 955.75 EUR [E6] (verified: E6 + E13) (verified in text: 1,005.00, 21.75, 27.50)
- Net revenue decreased by 635.25 EUR from October to November 2026. Reconciliation with correct signs: delta gross -650.00 + discount reduction +42.25 (64.00 to 21.75) - new refunds 27.50 (0.00 to 27.50) = -635.25.: -635.25 EUR [E6, E12] (verified: E6 + E13) (verified in text: 635.25, -650.00, 42.25, 64.00, 21.75, 27.50, 0.00)

## Hypotheses

- supported: Contributing factor: lower unit volume drove the decline. Units fell from 55 to 36 (-19 units, -35%); the -650.00 EUR gross decline is entirely a volume effect (price 0.00, mix 0.00) because all three Sports products kept identical unit prices in both months. Dumbbell Pair (P08) fell the most, from 14 to 6 units. [E6, E7, E8]
- supported: Contributing factor: November refunds of 27.50 EUR (new versus zero in October, all on Dumbbell Pair P08) reduced the net decline cushion, i.e. refunds added -27.50 to the net change. [E6, E7]
- supported: Contributing factor: lower discount spending (64.00 to 21.75 EUR) cushioned the net decline by +42.25 EUR, so the net drop (-635.25) was smaller than the gross drop (-650.00). [E6, E7]
- rejected: Price or mix changes in the Sports product range contributed to the gross decline. [E7, E8]

## Data quality

- No duplicate sale_id, null product_id or negative-quantity lines found in the Sports scope for either month (row count = distinct sale_id in both months). (effect: No adjustment to the reported numbers was needed.) [E6, E7]

## Critic verdicts

- Review 1: revise
  - C3: Net revenue change = -635.25 reconciles as delta gross (-650.00) - delta discount (-42.25) - delta refund (-27.50): Sign error in the refund delta. Refunds went from 0.00 (Oct) to 27.50 (Nov), so delta refund = +27.50, not -27.50. The stated terms (-650.00 - (-42.25) - (-27.50) = -580.25) do not sum to -635.25. With the correct +27.50 refund delta the formula gives -650.00 + 42.25 - 27.50 = -635.25, matching the net change. The headline -635.25 is correct, but the reconciliation as written is arithmetically wrong and must use +27.50 for delta refund. [E6, E12]
- Review 2: accept

## Limitations

- Data covers only 2026-10-01 to 2026-11-29; November is not a full month (ends 2026-11-29) and no later months are available, so the comparison is month-to-month within 2026.
- Observational data: the factors above are associated with / contributed to the change, not established causes of customer behaviour.

## Open questions

None.

## Run counters

- Delegation rounds (calls to the Analyst): 1
- LLM calls (model requests, retries included): 24
- Tool calls (data tool calls by the workers): 15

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

- Purpose: One row per month for Sports category: net, gross, discounts, refunds, units, order lines, distinct orders, duplicate sale_id check.
- Row count: 2

```sql
SELECT strftime(s.sale_date, '%Y-%m') AS month,
       ROUND(SUM(s.quantity * s.unit_price),2) AS gross,
       ROUND(SUM(s.discount_amount),2) AS discounts,
       ROUND(SUM(s.refund_amount),2) AS refunds,
       ROUND(SUM(s.quantity * s.unit_price - s.discount_amount - s.refund_amount),2) AS net,
       SUM(s.quantity) AS units,
       COUNT(*) AS order_lines,
       COUNT(DISTINCT s.order_id) AS distinct_orders,
       COUNT(*) - COUNT(DISTINCT s.sale_id) AS dup_sale_ids,
       SUM(CASE WHEN s.quantity < 0 THEN 1 ELSE 0 END) AS negative_qty_lines,
       SUM(CASE WHEN s.product_id IS NULL THEN 1 ELSE 0 END) AS null_product
FROM sales s
JOIN products p ON p.product_id = s.product_id
WHERE p.category = 'Sports'
GROUP BY 1 ORDER BY 1
```

### E7: run_query (analyst)

- Purpose: Per product per month for Sports: gross, units, avg unit price, discounts, refunds.
- Row count: 6

```sql
SELECT strftime(s.sale_date, '%Y-%m') AS month,
       s.product_id,
       p.product_name,
       ROUND(SUM(s.quantity * s.unit_price),2) AS gross,
       SUM(s.quantity) AS units,
       ROUND(SUM(s.quantity * s.unit_price) / SUM(s.quantity),2) AS avg_unit_price,
       ROUND(SUM(s.discount_amount),2) AS discounts,
       ROUND(SUM(s.refund_amount),2) AS refunds
FROM sales s
JOIN products p ON p.product_id = s.product_id
WHERE p.category = 'Sports'
GROUP BY 1,2,3 ORDER BY s.product_id, month
```

### E8: run_query (analyst)

- Purpose: Decompose delta gross into volume, price, mix for Sports.
- Row count: 1

```sql
WITH oct AS (
  SELECT s.product_id, SUM(s.quantity) AS units_o, SUM(s.quantity*s.unit_price) AS gross_o,
         SUM(s.quantity*s.unit_price)/SUM(s.quantity) AS price_o
  FROM sales s JOIN products p ON p.product_id=s.product_id
  WHERE p.category='Sports' AND strftime(s.sale_date,'%Y-%m')='2026-10' GROUP BY s.product_id),
nov AS (
  SELECT s.product_id, SUM(s.quantity) AS units_n, SUM(s.quantity*s.unit_price) AS gross_n,
         SUM(s.quantity*s.unit_price)/SUM(s.quantity) AS price_n
  FROM sales s JOIN products p ON p.product_id=s.product_id
  WHERE p.category='Sports' AND strftime(s.sale_date,'%Y-%m')='2026-11' GROUP BY s.product_id)
SELECT SUM((n.units_n - o.units_o) * o.price_o) AS volume,
       SUM((n.price_n - o.price_o) * n.units_n) AS price,
       SUM(n.gross_n) - SUM(o.gross_o) AS delta_gross,
       SUM(n.gross_n) - SUM(o.gross_o) - SUM((n.units_n-o.units_o)*o.price_o) - SUM((n.price_n-o.price_o)*n.units_n) AS mix
FROM oct o FULL JOIN nov n ON o.product_id=n.product_id
```

### E9: run_query (analyst)

- Purpose: Confirm data date coverage (min/max date) and category list.
- Row count: 1

```sql
SELECT MIN(sale_date) AS min_d, MAX(sale_date) AS max_d, COUNT(DISTINCT strftime(sale_date,'%Y-%m')) AS months FROM sales
```

### E10: run_query (analyst)

- Purpose: No further data needed; confirming nothing else.
- Row count: 1

```sql
SELECT 1 AS done
```

### E11: run_query (critic)

- Purpose: Verify Sports category products: check that P07 Yoga Mat, P08 Dumbbell Pair, P09 Water Bottle are the only Sports products, and confirm no Sports rows outside these IDs in sales.
- Row count: 3

```sql
SELECT product_id, product_name, category FROM products WHERE category = 'Sports'
```

### E12: run_query (critic)

- Purpose: Recompute Sports monthly totals via per-product component aggregation (different from E6), plus coverage dates.
- Row count: 6

```sql
SELECT strftime(s.sale_date, '%Y-%m') AS month,
       s.product_id,
       ROUND(SUM(s.quantity * s.unit_price),2) AS gross,
       ROUND(SUM(s.discount_amount),2) AS discounts,
       ROUND(SUM(s.refund_amount),2) AS refunds,
       ROUND(SUM(s.quantity * s.unit_price - s.discount_amount - s.refund_amount),2) AS net,
       SUM(s.quantity) AS units,
       MIN(sale_date) AS min_date,
       MAX(sale_date) AS max_date,
       COUNT(DISTINCT unit_price) AS distinct_prices
FROM sales s
JOIN products p ON p.product_id = s.product_id
WHERE p.category = 'Sports'
GROUP BY 1,2
ORDER BY 1,2
```

### E13: run_query (critic)

- Purpose: Independently recompute Sports monthly gross, discounts, refunds and net as separate component sums to verify headline -635.25 and month totals.
- Row count: 2

```sql
WITH base AS (
  SELECT strftime(s.sale_date,'%Y-%m') AS month,
         s.quantity*s.unit_price AS line_gross,
         COALESCE(s.discount_amount,0) AS d,
         COALESCE(s.refund_amount,0) AS r
  FROM sales s JOIN products p ON p.product_id=s.product_id
  WHERE p.category='Sports'
    AND strftime(s.sale_date,'%Y-%m') IN ('2026-10','2026-11')
)
SELECT month,
       ROUND(SUM(line_gross),2) AS gross,
       ROUND(SUM(d),2) AS discounts,
       ROUND(SUM(r),2) AS refunds,
       ROUND(SUM(line_gross)-SUM(d)-SUM(r),2) AS net
FROM base GROUP BY month ORDER BY month
```

### E14: run_query (critic)

- Purpose: Verify C4 price/mix: distinct unit prices per product across both months, and confirm refunds only on P08 in Nov (C6).
- Row count: 3

```sql
SELECT s.product_id,
       MIN(s.unit_price) AS min_price, MAX(s.unit_price) AS max_price,
       COUNT(DISTINCT s.unit_price) AS distinct_prices,
       ROUND(SUM(CASE WHEN s.refund_amount>0 THEN s.refund_amount ELSE 0 END),2) AS refunds_all,
       ROUND(SUM(CASE WHEN strftime(s.sale_date,'%Y-%m')='2026-10' THEN COALESCE(s.refund_amount,0) ELSE 0 END),2) AS refunds_oct,
       ROUND(SUM(CASE WHEN strftime(s.sale_date,'%Y-%m')='2026-11' THEN COALESCE(s.refund_amount,0) ELSE 0 END),2) AS refunds_nov
FROM sales s JOIN products p ON p.product_id=s.product_id
WHERE p.category='Sports'
  AND strftime(s.sale_date,'%Y-%m') IN ('2026-10','2026-11')
GROUP BY s.product_id ORDER BY s.product_id
```
