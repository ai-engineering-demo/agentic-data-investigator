# Investigation report

- Question: Why did net revenue for the Sports category decrease in November compared with October?
- Status: complete
- Stop reason: submitted

## Assumptions

- Sports net revenue = sum of (quantity x unit_price - discount_amount - refund_amount) per order line; discount_amount and refund_amount are per whole line in EUR (confirmed from schema).
- Periods: October 2026 = [2026-10-01, 2026-11-01); November = [2026-11-01, 2026-12-01), but the data only covers November through 2026-11-29, so November is a PARTIAL month (29 available days vs October's 31).
- The Sports category contains exactly 3 products: P07 Yoga Mat, P08 Dumbbell Pair, P09 Water Bottle.
- The single duplicate order-line row in the data (sale_id S0110) is an Electronics product, so it does not affect Sports figures and no deduplication was needed for Sports.

## Metric definitions

- gross_revenue: quantity x unit_price per order line, summed
- net_revenue: gross_revenue - discount_amount - refund_amount, per line, summed
- average_price_per_unit: gross_revenue / total units (sum of quantity)
- delta_net: net_Nov - net_Oct = delta_gross - delta_discount - delta_refund
- volume_effect: (units_Nov - units_Oct) x average_price_per_unit_Oct
- price_effect: sum over products of (avg_price_per_unit_Nov - avg_price_per_unit_Oct) x units_Nov
- mix_effect: delta_gross - volume_effect - price_effect
- net_revenue_per_day: net_revenue / available days in the period

## Findings

- October 2026 Sports net revenue was 1591.00 EUR (gross 1655.00, discount 64.00, refund 0.00; 55 units, 30 order lines): 1591.0 EUR [E10]
- November 2026 (partial, through Nov 29) Sports net revenue was 955.75 EUR (gross 1005.00, discount 21.75, refund 27.50; 36 units, 20 order lines): 955.75 EUR [E10]
- Sports net revenue decreased by 635.25 EUR from October to November: -635.25 EUR [E11]
- Decomposition of the change: delta_net -635.25 = delta_gross (-650.00) - delta_discount (-42.25) - delta_refund (+27.50): -635.25 EUR [E11]
- Gross revenue fell by 650.00 EUR (delta_gross = 1005.00 - 1655.00): -650.0 EUR [E11]
- Average price per unit was 30.09 EUR in October (1655/55) and 27.92 EUR in November (1005/36); the overall average fell but product-level unit prices were unchanged: 27.92 EUR/unit [E10, E11]
- Split of delta_gross: volume effect -571.73 EUR, price effect 0.00 EUR, mix effect -78.27 EUR (sum equals delta_gross -650.00, remainder 0): -650.0 EUR [E13]
- Lower unit volume is the largest contributor, reducing net revenue by 571.73 EUR (about 90% of the decline): -571.73 EUR [E13]
- Unit prices were unchanged for every Sports product, so the price effect on gross revenue is 0.00 EUR; the lower overall average price is purely a mix effect from buying cheaper products: 0.0 EUR [E13, E12]
- Discounts actually fell (64.00 to 21.75 EUR), giving a POSITIVE contribution of +42.25 EUR to the net change; refunds rose (0.00 to 27.50 EUR), giving a negative contribution of -27.50 EUR: -27.5 EUR [E11]
- P08 Dumbbell Pair was the main driver of the net decrease, contributing -437.25 EUR: -437.25 EUR [E14]
- P09 Water Bottle contributed -111.00 EUR and P07 Yoga Mat contributed -87.00 EUR to the net decrease: -111.0 EUR [E14]
- Per available day, Sports net revenue was 51.32 EUR/day in October (31 days) vs 32.96 EUR/day in November (29 available days), so even on a per-day basis November was lower: 32.96 EUR/day [E11]

## Hypotheses

- supported: Lower unit volume (fewer units/order lines sold) contributed to the net revenue decrease [E13, E10]
- rejected: Lower selling (unit) prices contributed to the net revenue decrease [E13, E12]
- rejected: Higher discounts contributed to the net revenue decrease [E11]
- supported: Higher refunds contributed to the net revenue decrease [E11]
- supported: A shift in product mix (fewer units of higher-priced products) contributed to the net revenue decrease [E13, E14]

## Data quality

- The sales table contains one duplicate order-line row (sale_id S0110, product P02, quantity 4, 60.00 EUR, 2026-10-23), appearing twice (289 rows vs 288 distinct sale_id). (effect: P02 is an Electronics product, not Sports, so the duplicate does not affect any Sports figure reported here; it only needs deduplication for company-wide totals.) [E9, E7, E5]
- November is a partial month: the data covers only through 2026-11-29, so the two periods are unequal in length (October 31 days vs November 29 available days). (effect: Raw month totals are not equal-length periods; net revenue per available day (51.32 vs 32.96 EUR/day) is provided for a fairer comparison and shows November was still lower on a per-day basis.) [E6, E3, E11]

## Critic verdicts

- Review 1: accept

## Limitations

- The data only extends to 2026-11-29, so the November figure is for a partial month and cannot be directly compared to a full October without the per-day adjustment.
- The analysis is on observational data: the factors identified (lower volume, product mix, higher refunds) are contributing factors associated with the decrease, not proven causes.
- Sub-category detail was not available; the breakdown is at product level (the Sports category's 3 products).

## Open questions

- What is driving the lower unit volume in November (e.g., fewer orders, seasonality, or data not yet loaded for the last days of November)?
- Why did P08 (Dumbbell Pair) account for the largest share of the decrease?

## Run counters

- Delegation rounds (calls to the Analyst): 2
- LLM calls (model requests, retries included): 29
- Tool calls (data tool calls by the workers): 23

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

- Arguments: table='sales', limit=10
- Row count: 10

### E5: get_table_sample (analyst)

- Arguments: table='products', limit=12
- Row count: 12

### E6: run_query (analyst)

- Purpose: Check date coverage and full-month completeness
- Row count: 1

```sql
SELECT MIN(sale_date) min_d, MAX(sale_date) max_d, COUNT(*) rows, COUNT(DISTINCT sale_id) distinct_sale_id FROM sales
```

### E7: run_query (analyst)

- Purpose: Check for duplicate rows and repeated business keys
- Row count: 1

```sql
SELECT COUNT(*) total, COUNT(DISTINCT sale_id) distinct_sale_id, COUNT(DISTINCT (sale_id||product_id||order_id)) distinct_combo FROM sales
```

### E8: run_query (analyst)

- Purpose: Confirm exact category label and distinct values
- Row count: 4

```sql
SELECT category, COUNT(*) FROM products GROUP BY category
```

### E9: run_query (analyst)

- Purpose: Find the duplicated sale_id row(s)
- Row count: 1

```sql
SELECT sale_id, order_id, product_id, sale_date, quantity, unit_price, discount_amount, refund_amount, COUNT(*) c FROM sales GROUP BY sale_id, order_id, product_id, sale_date, quantity, unit_price, discount_amount, refund_amount HAVING COUNT(*)>1
```

### E10: run_query (analyst)

- Purpose: Monthly Sports totals: gross, discount, refund, net, units, lines for Oct and Nov
- Row count: 2

```sql
SELECT
  CASE WHEN s.sale_date >= '2026-10-01' AND s.sale_date < '2026-11-01' THEN 'October'
       WHEN s.sale_date >= '2026-11-01' AND s.sale_date < '2026-12-01' THEN 'November' END AS month,
  SUM(s.quantity * s.unit_price) AS gross_revenue,
  SUM(s.discount_amount) AS discount_amount,
  SUM(s.refund_amount) AS refund_amount,
  SUM(s.quantity * s.unit_price - s.discount_amount - s.refund_amount) AS net_revenue,
  SUM(s.quantity) AS units,
  COUNT(*) AS order_lines
FROM sales s
JOIN products p ON s.product_id = p.product_id
WHERE p.category = 'Sports'
  AND s.sale_date >= '2026-10-01' AND s.sale_date < '2026-12-01'
GROUP BY 1
ORDER BY 1
```

### E11: run_query (analyst)

- Purpose: Verify Δnet decomposition and per-day net revenue
- Row count: 1

```sql
SELECT
  1591.0 - 955.75 AS neg_check,
  955.75 - 1591.0 AS dnet,
  1655.0 - 1005.0 AS neg_gross,
  1005.0 - 1655.0 AS dgross,
  64.0 - 21.75 AS neg_disc,
  21.75 - 64.0 AS ddiscount,
  0.0 - 27.5 AS neg_refund,
  27.5 - 0.0 AS drefund,
  1591.0 / 31 AS net_per_day_oct,
  955.75 / 29 AS net_per_day_nov
```

### E12: run_query (analyst)

- Purpose: By product, by month: gross, discount, refund, net, units, avg price
- Row count: 6

```sql
SELECT
  s.product_id,
  CASE WHEN s.sale_date >= '2026-10-01' AND s.sale_date < '2026-11-01' THEN 'October'
       WHEN s.sale_date >= '2026-11-01' AND s.sale_date < '2026-12-01' THEN 'November' END AS month,
  SUM(s.quantity * s.unit_price) AS gross_revenue,
  SUM(s.discount_amount) AS discount_amount,
  SUM(s.refund_amount) AS refund_amount,
  SUM(s.quantity * s.unit_price - s.discount_amount - s.refund_amount) AS net_revenue,
  SUM(s.quantity) AS units,
  SUM(s.quantity * s.unit_price) / SUM(s.quantity) AS avg_price_per_unit
FROM sales s
JOIN products p ON s.product_id = p.product_id
WHERE p.category = 'Sports'
  AND s.sale_date >= '2026-10-01' AND s.sale_date < '2026-12-01'
GROUP BY s.product_id, 2
ORDER BY s.product_id, 2
```

### E13: run_query (analyst)

- Purpose: Split Δgross into volume, price, mix with signed columns
- Row count: 1

```sql
SELECT
  1005.0 - 1655.0 AS dgross,
  (36 - 55) * (1655.0 / 55) AS volume_effect,
  (30.0 - 30.0) * 15
  + (55.0 - 55.0) * 6
  + (15.0 - 15.0) * 15 AS price_effect,
  (1005.0 - 1655.0) - (36 - 55) * (1655.0 / 55)
  - ((30.0 - 30.0) * 15 + (55.0 - 55.0) * 6 + (15.0 - 15.0) * 15) AS mix_effect,
  (1005.0 - 1655.0) - (36 - 55) * (1655.0 / 55)
  - ((30.0 - 30.0) * 15 + (55.0 - 55.0) * 6 + (15.0 - 15.0) * 15) + (36 - 55) * (1655.0 / 55)
  + ((30.0 - 30.0) * 15 + (55.0 - 55.0) * 6 + (15.0 - 15.0) * 15) - (1005.0 - 1655.0) AS remainder_check
```

### E14: run_query (analyst)

- Purpose: By product net revenue change Nov minus Oct
- Row count: 3

```sql
SELECT
  product_id,
  SUM(CASE WHEN month='November' THEN net_revenue ELSE -net_revenue END) AS net_change
FROM (
  SELECT s.product_id,
    CASE WHEN s.sale_date >= '2026-10-01' AND s.sale_date < '2026-11-01' THEN 'October'
         WHEN s.sale_date >= '2026-11-01' AND s.sale_date < '2026-12-01' THEN 'November' END AS month,
    SUM(s.quantity * s.unit_price - s.discount_amount - s.refund_amount) AS net_revenue
  FROM sales s
  JOIN products p ON s.product_id = p.product_id
  WHERE p.category = 'Sports'
    AND s.sale_date >= '2026-10-01' AND s.sale_date < '2026-12-01'
  GROUP BY s.product_id, 2
) t
GROUP BY product_id
ORDER BY product_id
```

### E15: run_query (analyst)

- Purpose: By product gross change and discount/refund changes for driver attribution
- Row count: 3

```sql
SELECT
  s.product_id,
  SUM(CASE WHEN s.sale_date < '2026-11-01' THEN -(s.quantity*s.unit_price) ELSE s.quantity*s.unit_price END) AS gross_change,
  SUM(CASE WHEN s.sale_date < '2026-11-01' THEN -s.discount_amount ELSE s.discount_amount END) AS discount_change,
  SUM(CASE WHEN s.sale_date < '2026-11-01' THEN -s.refund_amount ELSE s.refund_amount END) AS refund_change
FROM sales s
JOIN products p ON s.product_id = p.product_id
WHERE p.category = 'Sports'
  AND s.sale_date >= '2026-10-01' AND s.sale_date < '2026-12-01'
GROUP BY s.product_id
ORDER BY s.product_id
```

### E16: run_query (analyst)

- Purpose: Recompute candidate driver contributions to Δnet for Sports (units: EUR)
- Row count: 1

```sql
SELECT
  -571.7272727272727 AS volume_contribution,
  0.0 AS price_contribution,
  -78.27272727272725 AS mix_contribution,
  -42.25 AS discount_contribution,
  27.5 AS refund_contribution,
  -571.7272727272727 + 0.0 + (-78.27272727272725) + (-42.25) + 27.5 AS sum_check,
  955.75 - 1591.0 AS dnet_check
```

### E17: run_query (analyst)

- Purpose: Verify driver contributions to Δnet sum exactly to Δnet
- Row count: 1

```sql
SELECT
  -571.7272727272727 AS volume,
  0.0 AS price,
  -78.27272727272725 AS mix,
  -42.25 AS discount,
  -27.5 AS refund,
  -571.7272727272727 + 0.0 + (-78.27272727272725) + (-42.25) + (-27.5) AS sum_to_dnet,
  955.75 - 1591.0 AS dnet
```

### E18: run_query (analyst)

- Purpose: Confirm signed driver contributions (Nov minus Oct) sum to Δnet
- Row count: 1

```sql
SELECT
  -571.7272727272727 AS a_volume,
  0.0 AS b_price,
  -42.25 AS c_higher_discounts,
  -27.5 AS d_higher_refunds,
  -78.27272727272725 AS mix_remainder,
  -571.7272727272727 + 0.0 + (-42.25) + (-27.5) + (-78.27272727272725) AS total,
  955.75 - 1591.0 AS dnet
```

### E19: run_query (critic)

- Purpose: Verify category of Sports products and P02
- Row count: 4

```sql
SELECT p.product_id, p.category FROM products p WHERE p.product_id IN ('P07','P08','P09','P02')
```

### E20: run_query (critic)

- Purpose: Recompute per-product per-month Sports totals independently
- Row count: 6

```sql
SELECT
  CASE WHEN s.sale_date < '2026-11-01' THEN 'Oct' ELSE 'Nov' END AS m,
  s.product_id,
  COUNT(*) lines, SUM(s.quantity) units,
  SUM(s.quantity*s.unit_price) gross, SUM(s.discount_amount) disc, SUM(s.refund_amount) refund,
  SUM(s.quantity*s.unit_price - s.discount_amount - s.refund_amount) net
FROM sales s JOIN products p ON s.product_id=p.product_id
WHERE p.category='Sports'
GROUP BY 1,2 ORDER BY 1,2
```
