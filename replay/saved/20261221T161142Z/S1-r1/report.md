# Investigation report

- Question: Why did net revenue decrease in November compared with October?
- Status: complete
- Stop reason: submitted

## Assumptions

- Calendar months YYYY-MM, inclusive start, exclusive end, across ALL categories.
- Data covers 2026; the months compared are October 2026 and November 2026.
- Net revenue = gross - discounts - refunds; gross = quantity*unit_price.
- Discount and refund amounts are per line (per schema); refunds are attributed to the original sale_date.

## Metric definitions

- net_revenue: gross_revenue - discounts - refunds, summed over the month's sales lines
- gross_revenue: quantity * unit_price summed over the month's sales lines
- Δnet decomposition: Δnet (Nov-Oct) = Δgross - Δdiscount - Δrefund
- volume/price/mix split of Δgross: Volume = Δunits valued at earlier-month average price; Price = Σ product price change × later units; Mix = Δgross - volume - price

## Findings

- Net revenue fell from 9644.40 EUR (October 2026) to 8065.35 EUR (November 2026), a decrease of 1579.05 EUR.: -1579.05 EUR [E7, E12, E13] (verified: E7 + E12) (verified in text: 9,644.40, 8,065.35, 1,579.05)
- The largest signed contributor to the decrease was the rise in discounts, from 406.60 EUR in October to 1458.15 EUR in November (+1051.55 EUR).: 1051.55 EUR [E7, E12] (verified: E7 + E12) (verified in text: 406.60, 1,458.15)
- Gross revenue fell from 10287.00 EUR to 9787.00 EUR (-500.00 EUR); this was fully volume-driven (units 280→263) with no per-product price change.: -500 EUR [E7, E8, E9, E12] (unverified: not reproduced by both Analyst and Critic SQL)
- Refunds rose from 236.00 EUR to 263.50 EUR (+27.50 EUR), a minor contribution to the decrease.: 27.5 EUR [E7, E12] (unverified: not reproduced by both Analyst and Critic SQL)
- At category level the gross-revenue change was volume-driven with Sports the largest signed contributor (-650.00 EUR), offset by Home & Kitchen +165.00, Office +35.00, Electronics -50.00 (sums to -500.00 EUR).: -650 EUR [E8, E9] (verified: E8 + E13) (verified in text: 165.00, 35.00, -50.00)

## Hypotheses

- supported: A higher share of discounted sales in November contributed to most of the net-revenue decline (contributing factor, not a cause). [E7, E12]
- supported: A decline in sold units (lower volume) at unchanged prices contributed to the lower gross revenue. [E7, E8, E9]
- rejected: A change in per-product prices contributed to the gross-revenue change. [E8, E9]
- supported: Higher refunds contributed to the net-revenue decline. [E7, E12]

## Data quality

- November is a partial month: sales records end 2026-11-29 (no records for 2026-11-30). (effect: The two months are not equal length (10/31 vs 11/30 with 11/30 absent), so the month-over-month change mixes a discount shift with a shorter observation window; a day without records does not by itself establish missing data.) [E6, E12]
- No duplicate-line inflation: distinct sale_id equals row count in both months (150 Oct, 138 Nov) with 0 null sale_ids. (effect: Totals are not inflated by repeated sales lines.) [E6, E12]

## Critic verdicts

- Review 1: accept

## Limitations

- November 2026 is partial (records end 2026-11-29), so the comparison is not over complete equal-length periods.
- The discount-driven decline was verified at the total level; a category-level breakdown of discounts/refunds was not produced (query budget reached after the gross breakdown).
- These are contributing factors in observational data; none is asserted to have caused customer behaviour.

## Open questions

- How much of the November net-revenue decline is attributable to the missing 2026-11-30 sales versus the higher discount share?
- Which categories/products drove the +1051.55 EUR rise in discounts?

## Run counters

- Delegation rounds (calls to the Analyst): 1
- LLM calls (model requests, retries included): 20
- Tool calls (data tool calls by the workers): 14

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

- Purpose: Check row counts vs distinct sale_id and null sale_ids per month, and date range.
- Row count: 2

```sql
SELECT strftime(sale_date, '%Y-%m') AS m,
       COUNT(*) AS rows,
       COUNT(sale_id) AS nonnull_sale_id,
       COUNT(DISTINCT sale_id) AS distinct_sale_id,
       COUNT(*) - COUNT(sale_id) AS null_sale_id,
       MIN(sale_date) AS min_d, MAX(sale_date) AS max_d
FROM sales GROUP BY 1 ORDER BY 1
```

### E7: run_query (analyst)

- Purpose: Monthly totals for Oct and Nov: gross, discounts, refunds, net, units, line count.
- Row count: 2

```sql
SELECT strftime(sale_date, '%Y-%m') AS m,
       SUM(quantity * unit_price) AS gross,
       SUM(discount_amount) AS discounts,
       SUM(refund_amount) AS refunds,
       SUM(quantity * unit_price - discount_amount - refund_amount) AS net,
       SUM(quantity) AS units,
       COUNT(*) AS lines
FROM sales GROUP BY 1 ORDER BY 1
```

### E8: run_query (analyst)

- Purpose: Category-level volume/price/mix decomposition of delta gross (Nov minus Oct).
- Row count: 4

```sql
WITH p AS (SELECT product_id, category FROM products),
base AS (
  SELECT s.product_id, p.category, strftime(s.sale_date, '%Y-%m') AS m,
         s.quantity, s.unit_price
  FROM sales s JOIN p ON s.product_id = p.product_id
),
oct AS (SELECT category, product_id, SUM(quantity) AS units, SUM(quantity*unit_price) AS gross,
               SUM(quantity*unit_price)/SUM(quantity) AS avg_price
        FROM base WHERE m='2026-10' GROUP BY 1,2),
nov AS (SELECT category, product_id, SUM(quantity) AS units, SUM(quantity*unit_price) AS gross
        FROM base WHERE m='2026-11' GROUP BY 1,2),
combined AS (
  SELECT COALESCE(o.category,n.category) AS category, COALESCE(o.product_id,n.product_id) AS product_id,
         COALESCE(o.units,0) AS ou, COALESCE(o.gross,0) AS og, o.avg_price,
         COALESCE(n.units,0) AS nu, COALESCE(n.gross,0) AS ng
  FROM oct o FULL JOIN nov n ON o.product_id=n.product_id
)
SELECT category,
       SUM(og) AS oct_gross, SUM(ng) AS nov_gross, SUM(ng-og) AS delta_gross,
       SUM((nu-ou)*COALESCE(avg_price, ng/NULLIF(nu,0))) AS volume,
       SUM((ng/NULLIF(nu,0) - COALESCE(avg_price, ng/NULLIF(nu,0))) * nu) AS price,
       SUM(ng-og) - SUM((nu-ou)*COALESCE(avg_price, ng/NULLIF(nu,0)))
         - SUM((ng/NULLIF(nu,0) - COALESCE(avg_price, ng/NULLIF(nu,0))) * nu) AS mix
FROM combined GROUP BY 1 ORDER BY 1
```

### E9: run_query (analyst)

- Purpose: Inspect any product present in only one month or with a price change (driver of price/mix effects).
- Row count: 0

```sql
WITH p AS (SELECT product_id, category FROM products),
base AS (
  SELECT s.product_id, p.category, strftime(s.sale_date, '%Y-%m') AS m,
         s.quantity, s.unit_price
  FROM sales s JOIN p ON s.product_id = p.product_id
),
oct AS (SELECT category, product_id, SUM(quantity) AS units, SUM(quantity*unit_price) AS gross,
               SUM(quantity*unit_price)/SUM(quantity) AS avg_price
        FROM base WHERE m='2026-10' GROUP BY 1,2),
nov AS (SELECT category, product_id, SUM(quantity) AS units, SUM(quantity*unit_price) AS gross
        FROM base WHERE m='2026-11' GROUP BY 1,2)
SELECT COALESCE(o.category,n.category) AS category,
       COALESCE(o.product_id,n.product_id) AS product_id,
       COALESCE(o.units,0) AS ou, COALESCE(n.units,0) AS nu,
       COALESCE(o.avg_price,0) AS oct_avg_price,
       ROUND(COALESCE(n.gross,0)/NULLIF(COALESCE(n.units,0),0),4) AS nov_avg_price
FROM oct o FULL JOIN nov n ON o.product_id=n.product_id
WHERE o.product_id IS NULL OR n.product_id IS NULL
   OR COALESCE(o.avg_price,0) <> ROUND(COALESCE(n.gross,0)/NULLIF(COALESCE(n.units,0),0),4)
ORDER BY 1,2
```

### E10: run_query (analyst)

- Purpose: Verify every sales line references a known product (join does not drop rows).
- Row count: 1

```sql
SELECT COUNT(*) AS missing_product FROM sales s LEFT JOIN products p ON s.product_id=p.product_id WHERE p.product_id IS NULL
```

### E11: get_table_sample (critic)

- Arguments: table='products', limit=12
- Row count: 12

### E12: run_query (critic)

- Purpose: Recompute month-level gross, discounts, refunds, net, units, lines, distinct/null sale_id independently
- Row count: 2

```sql
SELECT CASE WHEN sale_date >= '2026-10-01' AND sale_date < '2026-11-01' THEN '2026-10'
            WHEN sale_date >= '2026-11-01' AND sale_date < '2026-12-01' THEN '2026-11'
            ELSE 'other' END AS m,
       SUM(quantity*unit_price) AS gross,
       SUM(discount_amount) AS discounts,
       SUM(refund_amount) AS refunds,
       SUM(quantity*unit_price - discount_amount - refund_amount) AS net,
       SUM(quantity) AS units,
       COUNT(*) AS lines,
       COUNT(DISTINCT sale_id) AS distinct_id,
       SUM(CASE WHEN sale_id IS NULL THEN 1 ELSE 0 END) AS null_id
FROM sales GROUP BY 1 ORDER BY 1
```

### E13: run_query (critic)

- Purpose: Recompute category-level gross Oct vs Nov to verify delta_gross contributions and total
- Row count: 4

```sql
SELECT p.category,
       SUM(CASE WHEN s.sale_date >= '2026-10-01' AND s.sale_date < '2026-11-01' THEN s.quantity*s.unit_price ELSE 0 END) AS oct_gross,
       SUM(CASE WHEN s.sale_date >= '2026-11-01' AND s.sale_date < '2026-12-01' THEN s.quantity*s.unit_price ELSE 0 END) AS nov_gross
FROM sales s JOIN products p ON s.product_id = p.product_id
GROUP BY 1 ORDER BY 1
```

### E14: run_query (critic)

- Purpose: Check per-product average price changes and single-month-only products to support volume-driven gross claim
- Row count: 5

```sql
WITH c AS (
 SELECT p.category, p.product_id,
  SUM(CASE WHEN s.sale_date < '2026-11-01' THEN s.quantity*s.unit_price/NULLIF(s.quantity,0) ELSE NULL END) AS oct_g,
  SUM(CASE WHEN s.sale_date >= '2026-11-01' THEN s.quantity*s.unit_price/NULLIF(s.quantity,0) ELSE NULL END) AS nov_g
 FROM sales s JOIN products p ON s.product_id=p.product_id
 WHERE s.sale_date >= '2026-10-01' AND s.sale_date < '2026-12-01'
 GROUP BY 1,2)
SELECT category, product_id,
       ROUND(oct_g/1,2) AS oct_price, ROUND(nov_g/1,2) AS nov_price,
       (oct_g IS NULL) AS only_nov, (nov_g IS NULL) AS only_oct
FROM c
WHERE oct_g IS NULL OR nov_g IS NULL
   OR ROUND(oct_g/1,4) <> ROUND(nov_g/1,4)
ORDER BY 1,2
```
