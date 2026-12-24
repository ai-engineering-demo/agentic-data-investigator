# Investigation report

- Question: Why did net revenue decrease in November compared with October?
- Status: complete
- Stop reason: submitted

## Assumptions

- The question names no year; the sales data covers only 2026 (sales exist only in October and November 2026), so October and November 2026 are the months compared (E6, E7).
- "Total scope" means all categories combined; a category breakdown is provided to identify primary contributors (E9, E10).
- Discount and refund amounts are per sale line, not per unit, per the schema description (E3).

## Metric definitions

- Gross revenue: Sum over sale lines of quantity x unit_price, before any deductions (E3).
- Net revenue: Gross revenue - discounts - refunds, where discount and refund amounts are per line (E3).
- Net revenue change: November 2026 net revenue minus October 2026 net revenue, decomposed as Delta gross - Delta discount - Delta refund.
- Discount per line: Total discount in the month divided by number of sale lines in the month (E11).

## Findings

- October 2026 total net revenue was 9644.40 EUR (gross 10287.00, discounts 406.60, refunds 236.00, 280 units, 150 sale lines).: 9644.4 EUR [E9] (unverified: not reproduced by both Analyst and Critic SQL)
- November 2026 total net revenue was 8065.35 EUR (gross 9787.00, discounts 1458.15, refunds 263.50, 263 units, 138 sale lines).: 8065.35 EUR [E9] (unverified: not reproduced by both Analyst and Critic SQL)
- Net revenue decreased by 1579.05 EUR from October to November 2026, decomposed as gross -500.00, discounts +1051.55, refunds +27.50 (reconciles to -1579.05).: -1579.05 EUR [E9] (verified: E9 + E17) (verified in text: 1,579.05, -500.00, 1,051.55, 27.50)
- Discounts were the primary contributor to the decrease: total discounts rose 406.60 to 1458.15 EUR (+1051.55), average discount per line rose from 2.71 to 10.57 EUR, and sale lines carrying a discount rose from 61 to 97; the largest November discount was in Home & Kitchen (527.00 EUR).: 1051.55 EUR [E11, E12] (unverified: not reproduced by both Analyst and Critic SQL)

## Hypotheses

- supported: Larger discounts in November contributed to most of the net revenue decrease (primary factor, ~2/3 of the drop). [E9, E11, E12]
- supported: Lower sales volume contributed to the decrease: gross fell 500.00 EUR entirely because units fell from 280 to 263, valued at October average prices; product prices were unchanged so price and mix effects are zero. [E9, E15, E16, E13]
- supported: Higher refunds contributed to the decrease: refunds rose from 236.00 to 263.50 EUR (+27.50). [E9]
- rejected: A product price change contributed to the gross decrease. [E13]

## Data quality

- Published snapshot has no excess duplicates for the two-month window: 288 rows, 288 distinct sale_id, 0 null sale_id, 0 excess duplicate rows; sale_id is unique and no rows were deleted. (effect: No double counting in the monthly totals; row counts equal distinct sale_id per month (October 150, November 138).) [E14, E9]
- Snapshot date range is 2026-10-01 to 2026-11-29; 2026-11-30 is not present. (effect: A day without recorded sales does not establish missing data, so this is reported only as coverage, not as a contributor to the change.) [E7]

## Critic verdicts

- Review 1: accept

## Limitations

- The data covers only October and November 2026; there is no other year or prior-period baseline.
- November max date is 2026-11-29; the snapshot's final day is not present, reported as coverage only.
- The discount rise is not split between the increase in the number of discounted lines (61->97) and the increase in average discount per line (2.71->10.57 EUR); both moved in the same direction and jointly explain the +1051.55 EUR.

## Open questions

- How much of the November discount rise came from more lines carrying discounts versus larger discounts per line? (Data shows both rose but does not split the effect.)

## Run counters

- Delegation rounds (calls to the Analyst): 2
- LLM calls (model requests, retries included): 21
- Tool calls (data tool calls by the workers): 20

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

- Arguments: table='sales', limit=5
- Row count: 5

### E5: get_table_sample (analyst)

- Arguments: table='products', limit=5
- Row count: 5

### E6: run_query (analyst)

- Purpose: Establish coverage: distinct years, min/max sale dates, and which months have sales
- Row count: 1

```sql
SELECT DISTINCT strftime(sale_date, '%Y') AS yr FROM sales ORDER BY 1
```

### E7: run_query (analyst)

- Purpose: Establish coverage: min and max sale dates
- Row count: 1

```sql
SELECT MIN(sale_date) AS min_date, MAX(sale_date) AS max_date FROM sales
```

### E8: run_query (analyst)

- Purpose: Establish coverage: which months actually have sales and their row counts
- Row count: 2

```sql
SELECT strftime(sale_date, '%Y-%m') AS sale_month, COUNT(*) AS rows FROM sales GROUP BY 1 ORDER BY 1
```

### E9: run_query (analyst)

- Purpose: One row per month for total scope: net, gross, discounts, refunds, units, distinct sale lines
- Row count: 2

```sql
SELECT strftime(sale_date, '%Y-%m') AS sale_month,
       SUM(quantity * unit_price) AS gross,
       SUM(discount_amount) AS discounts,
       SUM(refund_amount) AS refunds,
       SUM(quantity * unit_price - discount_amount - refund_amount) AS net_revenue,
       SUM(quantity) AS units,
       COUNT(DISTINCT sale_id) AS sale_lines,
       COUNT(*) AS rows
FROM sales
GROUP BY 1
ORDER BY 1
```

### E10: run_query (analyst)

- Purpose: One row per month and category: net, gross, discounts, refunds, units
- Row count: 8

```sql
SELECT strftime(s.sale_date, '%Y-%m') AS sale_month, p.category AS category,
       SUM(s.quantity * s.unit_price) AS gross,
       SUM(s.discount_amount) AS discounts,
       SUM(s.refund_amount) AS refunds,
       SUM(s.quantity * s.unit_price - s.discount_amount - s.refund_amount) AS net_revenue,
       SUM(s.quantity) AS units
FROM sales s
JOIN products p ON p.product_id = s.product_id
GROUP BY 1, 2
ORDER BY 1, 2
```

### E11: run_query (analyst)

- Purpose: Discount decomposition: per month, avg discount per sale line, number of sale lines with discount>0, and total discount
- Row count: 2

```sql
SELECT strftime(sale_date, '%Y-%m') AS m,
       COUNT(*) AS lines,
       ROUND(AVG(discount_amount),4) AS avg_discount_per_line,
       SUM(CASE WHEN discount_amount > 0 THEN 1 ELSE 0 END) AS lines_with_discount,
       SUM(discount_amount) AS total_discount
FROM sales
GROUP BY 1
ORDER BY 1
```

### E12: run_query (analyst)

- Purpose: Top 5 categories by total discount in November 2026
- Row count: 4

```sql
SELECT p.category, ROUND(SUM(s.discount_amount),2) AS total_discount
FROM sales s JOIN products p ON s.product_id = p.product_id
WHERE s.sale_date >= '2026-11-01' AND s.sale_date < '2026-12-01'
GROUP BY 1 ORDER BY 2 DESC LIMIT 5
```

### E13: run_query (analyst)

- Purpose: Products whose unit_price changed between October and November 2026
- Row count: 0

```sql
SELECT product_id, MAX(product_name) AS product_name,
       ROUND(MAX(CASE WHEN mon=1 THEN avg_price END),2) AS oct_price,
       ROUND(MAX(CASE WHEN mon=2 THEN avg_price END),2) AS nov_price,
       MAX(CASE WHEN mon=1 THEN minp END) AS oct_min, MAX(CASE WHEN mon=1 THEN maxp END) AS oct_max,
       MAX(CASE WHEN mon=2 THEN minp END) AS nov_min, MAX(CASE WHEN mon=2 THEN maxp END) AS nov_max
FROM (
  SELECT s.product_id, p.product_name,
         CASE WHEN s.sale_date < '2026-11-01' THEN 1 ELSE 2 END AS mon,
         ROUND(AVG(s.unit_price),2) AS avg_price,
         MIN(s.unit_price) AS minp, MAX(s.unit_price) AS maxp
  FROM sales s JOIN products p ON s.product_id = p.product_id
  GROUP BY 1,2,3
) x
GROUP BY product_id
HAVING MAX(CASE WHEN mon=1 THEN 1 ELSE 0 END)=1 AND MAX(CASE WHEN mon=2 THEN 1 ELSE 0 END)=1
   AND MAX(CASE WHEN mon=1 THEN avg_price END) <> MAX(CASE WHEN mon=2 THEN avg_price END)
```

### E14: run_query (analyst)

- Purpose: Data quality on sales 2026-10-01..2026-11-30: total rows, distinct sale_id, null sale_id, excess duplicate count
- Row count: 1

```sql
SELECT COUNT(*) AS total_rows,
       COUNT(DISTINCT sale_id) AS distinct_sale_id,
       COUNT(*) - COUNT(sale_id) AS null_sale_id,
       COUNT(*) - COUNT(DISTINCT sale_id) AS excess_rows
FROM sales
WHERE sale_date >= '2026-10-01' AND sale_date < '2026-12-01'
```

### E15: run_query (analyst)

- Purpose: Volume/price/mix split of gross change at product level, reconciled to -500
- Row count: 1

```sql
WITH base AS (
  SELECT s.product_id,
    SUM(CASE WHEN s.sale_date<'2026-11-01' THEN quantity ELSE 0 END) AS o_units,
    SUM(CASE WHEN s.sale_date<'2026-11-01' THEN quantity*unit_price ELSE 0 END) AS o_gross,
    SUM(CASE WHEN s.sale_date>='2026-11-01' THEN quantity ELSE 0 END) AS n_units,
    SUM(CASE WHEN s.sale_date>='2026-11-01' THEN quantity*unit_price ELSE 0 END) AS n_gross
  FROM sales s GROUP BY 1
)
SELECT
  ROUND(SUM((n_units - o_units) * (o_gross*1.0/NULLIF(o_units,0))),2) AS volume,
  ROUND(SUM((n_units - o_units) * (o_gross*1.0/NULLIF(o_units,0))),2) AS _v,
  (SELECT SUM(quantity*unit_price) FROM sales WHERE sale_date<'2026-11-01') AS gross_oct,
  (SELECT SUM(quantity*unit_price) FROM sales WHERE sale_date>='2026-11-01') AS gross_nov
FROM base
```

### E16: run_query (analyst)

- Purpose: Price effect per product: (Nov avg price - Oct avg price) * Nov units, and reconcile volume+price to gross change
- Row count: 1

```sql
WITH base AS (
  SELECT s.product_id,
    SUM(CASE WHEN s.sale_date<'2026-11-01' THEN quantity ELSE 0 END) AS o_units,
    SUM(CASE WHEN s.sale_date<'2026-11-01' THEN quantity*unit_price ELSE 0 END) AS o_gross,
    SUM(CASE WHEN s.sale_date>='2026-11-01' THEN quantity ELSE 0 END) AS n_units,
    SUM(CASE WHEN s.sale_date>='2026-11-01' THEN quantity*unit_price ELSE 0 END) AS n_gross
  FROM sales s GROUP BY 1
)
SELECT
  ROUND(SUM((n_units - o_units) * (o_gross*1.0/NULLIF(o_units,0))),2) AS volume,
  ROUND(SUM(n_units * (n_gross*1.0/NULLIF(n_units,0) - o_gross*1.0/NULLIF(o_units,0))),2) AS price,
  (SELECT SUM(quantity*unit_price) FROM sales WHERE sale_date<'2026-11-01') AS gross_oct,
  (SELECT SUM(quantity*unit_price) FROM sales WHERE sale_date>='2026-11-01') AS gross_nov
FROM base
```

### E17: run_query (critic)

- Purpose: Independently recompute Oct/Nov gross, discounts, refunds, net, units, lines using MIN/MAX date boundaries and separate column aggregation
- Row count: 1

```sql
SELECT
  MIN(sale_date) AS dmin, MAX(sale_date) AS dmax, COUNT(*) AS rows_total,
  -- October
  ROUND(SUM(CASE WHEN sale_date >= '2026-10-01' AND sale_date <= '2026-10-31' THEN quantity*unit_price END),2) AS oct_gross,
  ROUND(SUM(CASE WHEN sale_date >= '2026-10-01' AND sale_date <= '2026-10-31' THEN discount_amount END),2) AS oct_disc,
  ROUND(SUM(CASE WHEN sale_date >= '2026-10-01' AND sale_date <= '2026-10-31' THEN refund_amount END),2) AS oct_ref,
  ROUND(SUM(CASE WHEN sale_date >= '2026-10-01' AND sale_date <= '2026-10-31' THEN quantity*unit_price - discount_amount - refund_amount END),2) AS oct_net,
  SUM(CASE WHEN sale_date >= '2026-10-01' AND sale_date <= '2026-10-31' THEN quantity END) AS oct_units,
  COUNT(CASE WHEN sale_date >= '2026-10-01' AND sale_date <= '2026-10-31' THEN 1 END) AS oct_lines,
  COUNT(DISTINCT CASE WHEN sale_date >= '2026-10-01' AND sale_date <= '2026-10-31' THEN sale_id END) AS oct_lines_distinct,
  -- November
  ROUND(SUM(CASE WHEN sale_date >= '2026-11-01' AND sale_date <= '2026-11-30' THEN quantity*unit_price END),2) AS nov_gross,
  ROUND(SUM(CASE WHEN sale_date >= '2026-11-01' AND sale_date <= '2026-11-30' THEN discount_amount END),2) AS nov_disc,
  ROUND(SUM(CASE WHEN sale_date >= '2026-11-01' AND sale_date <= '2026-11-30' THEN refund_amount END),2) AS nov_ref,
  ROUND(SUM(CASE WHEN sale_date >= '2026-11-01' AND sale_date <= '2026-11-30' THEN quantity*unit_price - discount_amount - refund_amount END),2) AS nov_net,
  SUM(CASE WHEN sale_date >= '2026-11-01' AND sale_date <= '2026-11-30' THEN quantity END) AS nov_units,
  COUNT(CASE WHEN sale_date >= '2026-11-01' AND sale_date <= '2026-11-30' THEN 1 END) AS nov_lines,
  COUNT(DISTINCT CASE WHEN sale_date >= '2026-11-01' AND sale_date <= '2026-11-30' THEN sale_id END) AS nov_lines_distinct
FROM sales
```

### E18: run_query (critic)

- Purpose: Check whether any product's unit_price changed between Oct and Nov (distinct prices per month per product)
- Row count: 0

```sql
SELECT product_id,
  MIN(CASE WHEN sale_date<'2026-11-01' THEN unit_price END) AS oct_min,
  MAX(CASE WHEN sale_date<'2026-11-01' THEN unit_price END) AS oct_max,
  MIN(CASE WHEN sale_date>='2026-11-01' THEN unit_price END) AS nov_min,
  MAX(CASE WHEN sale_date>='2026-11-01' THEN unit_price END) AS nov_max
FROM sales GROUP BY product_id
HAVING oct_min IS NOT NULL AND nov_min IS NOT NULL AND (oct_min <> nov_min OR oct_max <> nov_max)
```

### E19: run_query (critic)

- Purpose: Verify volume effect: units delta per product at October average price, summed, and cross-check sum of (delta_units * oct_price) equals gross change -500
- Row count: 1

```sql
WITH b AS (
  SELECT product_id,
    SUM(CASE WHEN sale_date<'2026-11-01' THEN quantity END) AS ou,
    SUM(CASE WHEN sale_date<'2026-11-01' THEN quantity*unit_price END) AS og,
    SUM(CASE WHEN sale_date>='2026-11-01' THEN quantity END) AS nu,
    SUM(CASE WHEN sale_date>='2026-11-01' THEN quantity*unit_price END) AS ng
  FROM sales GROUP BY 1
)
SELECT
  ROUND(SUM((nu-ou)*(og*1.0/NULLIF(ou,0))),2) AS volume_at_oct_avgprice,
  ROUND(SUM((ng-og)),2) AS actual_gross_change,
  SUM(nu-ou) AS total_unit_delta
FROM b
```
