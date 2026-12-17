# Investigation report

- Question: Why did net revenue decrease in November compared with October?
- Status: error
- Stop reason: invalid_output

## Assumptions

None.

## Metric definitions

None.

## Findings

- The sales data covers 2026-10-01 through 2026-11-29 (October 1-31 and November 1-29, 2026), with 289 raw rows.: 289 rows [E5]
- In raw (undeduplicated) October 2026 data, gross revenue is EUR 10527.00.: 10527 EUR [E8]
- In raw October 2026, discounts (per line) total EUR 406.60.: 406.6 EUR [E8]
- In raw October 2026, refunds (per line) total EUR 236.00.: 236 EUR [E8]
- In raw October 2026, net revenue is EUR 9884.40.: 9884.4 EUR [E8]
- In raw October 2026, units sold are 284.: 284 units [E8]
- In raw October 2026, order-line rows total 151.: 151 rows [E8]
- In deduplicated October 2026 (after removing one identical duplicate row S0110), gross revenue is EUR 10287.00.: 10287 EUR [E9]
- In deduplicated October 2026, discounts total EUR 406.60.: 406.6 EUR [E9]
- In deduplicated October 2026, refunds total EUR 236.00.: 236 EUR [E9]
- In deduplicated October 2026, net revenue is EUR 9644.40.: 9644.4 EUR [E9]
- In deduplicated October 2026, units sold are 280.: 280 units [E9]
- In deduplicated October 2026, order-line rows total 150.: 150 rows [E9]
- Deduplicated October 2026 average price per unit is EUR 36.74 (gross/units).: 36.7393 EUR [E10]
- In raw (undeduplicated) November 2026 data, gross revenue is EUR 9787.00.: 9787 EUR [E8]
- In raw November 2026, discounts (per line) total EUR 1458.15.: 1458.15 EUR [E8]
- In raw November 2026, refunds (per line) total EUR 263.50.: 263.5 EUR [E8]
- In raw November 2026, net revenue is EUR 8065.35.: 8065.35 EUR [E8]
- In raw November 2026, units sold are 263.: 263 units [E8]
- In raw November 2026, order-line rows total 138.: 138 rows [E8]
- In deduplicated November 2026, gross revenue is EUR 9787.00.: 9787 EUR [E9]
- In deduplicated November 2026, discounts total EUR 1458.15.: 1458.15 EUR [E9]
- In deduplicated November 2026, refunds total EUR 263.50.: 263.5 EUR [E9]
- In deduplicated November 2026, net revenue is EUR 8065.35.: 8065.35 EUR [E9]
- In deduplicated November 2026, units sold are 263.: 263 units [E9]
- In deduplicated November 2026, order-line rows total 138.: 138 rows [E9]
- Deduplicated November 2026 average price per unit is EUR 37.21 (gross/units).: 37.2129 EUR [E10]
- Data quality: sale_id S0110 appears twice with identical values across all columns (2026-10-23, quantity 4, unit_price 60.00, no discount, no refund); one row was removed for deduplication.: 1 duplicate row [E6, E7]
- Effect of deduplication on October 2026: gross decreased by EUR 240.00, net decreased by EUR 240.00, units decreased by 4, rows decreased by 1; discounts and refunds unchanged. November 2026 unaffected.: 240 EUR [E8, E9]
- Period coverage: data spans 2026-10-01 to 2026-11-29 (no 2026-11-30), so October has 31 days and November effectively 29 days. [E12]
- Deduplication: sale_id S0110 appears in 2 fully identical rows (Oct, P02, qty 4, unit_price 60.00, 0 discount/refund = 240.00 EUR gross); removing one copy drops October gross by 240.00 EUR and units by 4.: 240 EUR [E13, E14]
- Deduplicated October 2026 totals: gross 10287.00 EUR, discount 406.60 EUR, refund 236.00 EUR, net 9644.40 EUR, 280 units across 150 lines.: 9644.4 EUR [E16]
- Deduplicated November 2026 totals: gross 9787.00 EUR, discount 1458.15 EUR, refund 263.50 EUR, net 8065.35 EUR, 263 units across 138 lines.: 8065.35 EUR [E16]
- Δnet (Nov minus Oct) = -1579.05 EUR.: -1579.05 EUR [E17]
- Δgross = -500.00 EUR, which is 31.66% of Δnet (a smaller fall in gross than in net because discounts rose).: -500 EUR [E17]
- Δdiscount = +1051.55 EUR, accounting for -66.59% of Δnet (i.e., the largest single driver of the net decline).: 1051.55 EUR [E17]
- Δrefund = +27.50 EUR, accounting for -1.74% of Δnet.: 27.5 EUR [E17]
- Per-day net: October 9644.40/31 = 311.11 EUR/day; November 8065.35/29 = 278.12 EUR/day (per-day figures derived from E16 totals; tool limit prevented a SQL per-day query). [E16]
- Unit prices are constant within each product within each month (no product shows multiple unit prices in either month), so an October 'average price per unit' and per-product price changes are well defined. [E18]

## Hypotheses

None.

## Data quality

None.

## Critic verdicts

None.

## Limitations

- The run stopped before the Lead submitted an accepted report (stop reason: invalid_output). The harness wrote this report from the Analyst findings collected so far; they were not necessarily reviewed by the Critic.
- November 2026 data is incomplete: it covers only 2026-11-01 to 2026-11-29 (29 days); 2026-11-30 is absent from the table.
- The schema states sale_id is the order-line identifier, yet sale_id S0110 occurs twice with fully identical values; this appears to be a true duplicate record rather than two separate order lines, so one copy was removed for the deduplicated figures.
- Raw (undeduplicated) average price per unit was not computed because the tool call budget was exhausted; only the deduplicated average price per unit is reported. The raw average price can be derived as raw gross / raw units (e.g., 10527/284 for October, 9787/263 for November) but that derivation is not reported here to avoid hand calculation.
- No check was made for duplicate rows keyed by (order_id, product_id) combinations; the duplicate check was performed only on the documented business key sale_id.
- The analyst tool-call limit (10) was reached, so I could NOT compute or return: the Δgross split into volume/price/mix effects (item 2), the discount-by-category/product deep-dive and average discount per order line (item 3), the by-category and top-10-by-product breakdown with unit prices (item 4), or the top refund lines per month (item 5). None of those figures were returned by a successful query, so they are reported here as not available rather than invented.
- Per-day figures above are simple division of deduplicated monthly totals by 31/29; no SQL per-day query was run, and the 2-day (31 vs 29) day-count effect vs a structural per-day change in volume, price, or discount rate could not be separated.
- Dedup kept exactly one row for sale_id S0110 (2 fully identical rows); only one duplicate group exists (E13), so all other sale_ids are single-row and no conflicting duplicate rows were present.
- Δnet shares of Δgross/Δdiscount/Δrefund come directly from E17; note their sum is 31.66 - 66.59 - 1.74 = -36.67% (not 100%) because Δdiscount and Δrefund move in the opposite direction to Δnet and the query computed each share as its own change divided by Δnet.
- The decomposition uses deduplicated data (October 150 rows / November 138 rows); the single duplicate was an October row, so only October metrics changed from the raw values.

## Open questions

None.

## Run counters

- Delegation rounds (calls to the Analyst): 3
- LLM calls (model requests, retries included): 37
- Tool calls (data tool calls by the workers): 27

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

- Arguments: table='sales', limit=5
- Row count: 5

### E5: run_query (analyst)

- Purpose: Check date coverage (year), row count, and sale_id uniqueness/missing values
- Row count: 1

```sql
SELECT MIN(sale_date) AS min_date, MAX(sale_date) AS max_date, COUNT(*) AS rows, COUNT(DISTINCT sale_id) AS distinct_sale_ids, COUNT(DISTINCT sale_id) - COUNT(sale_id) AS missing_sale_ids FROM sales
```

### E6: run_query (analyst)

- Purpose: Find sale_ids that appear more than once
- Row count: 1

```sql
SELECT sale_id, COUNT(*) AS n FROM sales GROUP BY sale_id HAVING COUNT(*) > 1 ORDER BY sale_id
```

### E7: run_query (analyst)

- Purpose: Inspect the duplicate S0110 rows for full-column identity
- Row count: 2

```sql
SELECT * FROM sales WHERE sale_id = 'S0110'
```

### E8: run_query (analyst)

- Purpose: Compute raw (undeduplicated) monthly metrics: rows, gross, discounts, refunds, net, units
- Row count: 2

```sql
SELECT
  CASE WHEN sale_date < '2026-11-01' THEN 'October' ELSE 'November' END AS month,
  COUNT(*) AS raw_rows,
  ROUND(SUM(quantity * unit_price),2) AS raw_gross,
  ROUND(SUM(discount_amount),2) AS raw_discount,
  ROUND(SUM(refund_amount),2) AS raw_refund,
  ROUND(SUM(quantity * unit_price) - SUM(discount_amount) - SUM(refund_amount),2) AS raw_net,
  SUM(quantity) AS raw_units
FROM sales
GROUP BY CASE WHEN sale_date < '2026-11-01' THEN 'October' ELSE 'November' END
ORDER BY month
```

### E9: run_query (analyst)

- Purpose: Compute deduplicated monthly metrics after removing the identical duplicate row
- Row count: 2

```sql
WITH dedup AS (
  SELECT DISTINCT sale_id, order_id, product_id, sale_date, quantity, unit_price, discount_amount, refund_amount
  FROM sales
)
SELECT
  CASE WHEN sale_date < '2026-11-01' THEN 'October' ELSE 'November' END AS month,
  COUNT(*) AS dedup_rows,
  ROUND(SUM(quantity * unit_price),2) AS dedup_gross,
  ROUND(SUM(discount_amount),2) AS dedup_discount,
  ROUND(SUM(refund_amount),2) AS dedup_refund,
  ROUND(SUM(quantity * unit_price) - SUM(discount_amount) - SUM(refund_amount),2) AS dedup_net,
  SUM(quantity) AS dedup_units
FROM dedup
GROUP BY CASE WHEN sale_date < '2026-11-01' THEN 'October' ELSE 'November' END
ORDER BY month
```

### E10: run_query (analyst)

- Purpose: Compute average price per unit (gross/units) on deduplicated data
- Row count: 2

```sql
SELECT
  CASE WHEN sale_date < '2026-11-01' THEN 'October' ELSE 'November' END AS month,
  ROUND(SUM(quantity * unit_price) / SUM(quantity), 4) AS avg_price_per_unit
FROM (SELECT DISTINCT sale_id, order_id, product_id, sale_date, quantity, unit_price, discount_amount, refund_amount FROM sales) d
GROUP BY CASE WHEN sale_date < '2026-11-01' THEN 'October' ELSE 'November' END
ORDER BY month
```

### E11: get_table_sample (analyst)

- Arguments: table='products', limit=5
- Row count: 5

### E12: run_query (analyst)

- Purpose: Check date coverage, raw row count, and sale_id missing/duplicate counts
- Row count: 1

```sql
SELECT MIN(sale_date) min_date, MAX(sale_date) max_date,
       COUNT(*) raw_rows,
       SUM(CASE WHEN sale_id IS NULL THEN 1 ELSE 0 END) null_sale_ids,
       COUNT(sale_id) - COUNT(DISTINCT sale_id) extra_dup_rows
FROM sales;
```

### E13: run_query (analyst)

- Purpose: Identify sale_ids with multiple rows
- Row count: 1

```sql
SELECT sale_id, COUNT(*) n,
       COUNT(DISTINCT order_id) n_order, COUNT(DISTINCT product_id) n_prod,
       COUNT(DISTINCT sale_date) n_date, COUNT(DISTINCT quantity) n_qty,
       COUNT(DISTINCT unit_price) n_price, COUNT(DISTINCT discount_amount) n_disc,
       COUNT(DISTINCT refund_amount) n_ref
FROM sales GROUP BY sale_id HAVING COUNT(*) > 1;
```

### E14: run_query (analyst)

- Purpose: Inspect the two S0110 rows fully to confirm identical
- Row count: 2

```sql
SELECT * FROM sales WHERE sale_id = 'S0110';
```

### E15: run_query (analyst)

- Purpose: Raw (undeduplicated) monthly metrics
- Row count: 2

```sql
WITH d AS (
  SELECT sale_id, product_id, sale_date, quantity, unit_price, discount_amount, refund_amount,
         CASE WHEN sale_date < '2026-11-01' THEN 'Oct' ELSE 'Nov' END m
  FROM sales
)
SELECT m, COUNT(*) rows_raw,
       ROUND(SUM(quantity*unit_price),2) gross_raw,
       ROUND(SUM(discount_amount),2) disc_raw,
       ROUND(SUM(refund_amount),2) refund_raw,
       ROUND(SUM(quantity*unit_price - discount_amount - refund_amount),2) net_raw,
       SUM(quantity) units_raw
FROM d GROUP BY m ORDER BY m;
```

### E16: run_query (analyst)

- Purpose: Deduplicated monthly metrics (keep one copy per identical sale_id)
- Row count: 2

```sql
WITH d AS (
  SELECT sale_id, product_id, sale_date, quantity, unit_price, discount_amount, refund_amount,
         ROW_NUMBER() OVER (PARTITION BY sale_id
                            ORDER BY order_id, product_id, sale_date, quantity, unit_price, discount_amount, refund_amount) rn,
         CASE WHEN sale_date < '2026-11-01' THEN 'Oct' ELSE 'Nov' END m
  FROM sales
)
SELECT m, COUNT(*) rows_dedup,
       ROUND(SUM(quantity*unit_price),2) gross_dedup,
       ROUND(SUM(discount_amount),2) disc_dedup,
       ROUND(SUM(refund_amount),2) refund_dedup,
       ROUND(SUM(quantity*unit_price - discount_amount - refund_amount),2) net_dedup,
       SUM(quantity) units_dedup
FROM d WHERE rn = 1 GROUP BY m ORDER BY m;
```

### E17: run_query (analyst)

- Purpose: Δnet decomposition: Δgross, Δdiscount, Δrefund, Δnet signed and share of Δnet
- Row count: 1

```sql
WITH d AS (
  SELECT sale_id, quantity, unit_price, discount_amount, refund_amount,
         ROW_NUMBER() OVER (PARTITION BY sale_id
                            ORDER BY order_id, product_id, sale_date, quantity, unit_price, discount_amount, refund_amount) rn,
         CASE WHEN sale_date < '2026-11-01' THEN 'Oct' ELSE 'Nov' END m
  FROM sales
)
SELECT
  nov.gross - oct.gross AS delta_gross,
  nov.disc - oct.disc AS delta_disc,
  nov.refund - oct.refund AS delta_refund,
  (nov.gross - nov.disc - nov.refund) - (oct.gross - oct.disc - oct.refund) AS delta_net,
  ROUND((nov.gross - oct.gross) / ((nov.gross - nov.disc - nov.refund) - (oct.gross - oct.disc - oct.refund)) * 100, 2) AS share_gross_pct,
  ROUND((nov.disc - oct.disc) / ((nov.gross - nov.disc - nov.refund) - (oct.gross - oct.disc - oct.refund)) * 100, 2) AS share_disc_pct,
  ROUND((nov.refund - oct.refund) / ((nov.gross - nov.disc - nov.refund) - (oct.gross - oct.disc - oct.refund)) * 100, 2) AS share_refund_pct
FROM (SELECT 'Oct' m, SUM(quantity*unit_price) gross, SUM(discount_amount) disc, SUM(refund_amount) refund FROM d WHERE rn=1 AND m='Oct') oct,
     (SELECT 'Nov' m, SUM(quantity*unit_price) gross, SUM(discount_amount) disc, SUM(refund_amount) refund FROM d WHERE rn=1 AND m='Nov') nov;
```

### E18: run_query (analyst)

- Purpose: Check unit_price variation per product per month (constancy of price)
- Row count: 0

```sql
WITH d AS (
  SELECT sale_id, product_id, unit_price,
         ROW_NUMBER() OVER (PARTITION BY sale_id
                            ORDER BY order_id, product_id, sale_date, quantity, unit_price, discount_amount, refund_amount) rn,
         CASE WHEN sale_date < '2026-11-01' THEN 'Oct' ELSE 'Nov' END m
  FROM sales
)
SELECT m, product_id, COUNT(DISTINCT unit_price) n_prices, MIN(unit_price) min_p, MAX(unit_price) max_p
FROM d WHERE rn=1
GROUP BY m, product_id
HAVING COUNT(DISTINCT unit_price) > 1
ORDER BY m, product_id;
```

### E19: run_query (analyst)

- Purpose: Discount by category and product for Oct/Nov 2026 on deduplicated data: total discount, gross, units, line count, and contribution to delta discount
- Row count: 4

```sql
WITH dedup AS (
  SELECT DISTINCT sale_id, order_id, product_id, quantity, unit_price, discount_amount, refund_amount, sale_date
  FROM sales
  WHERE sale_date >= '2026-10-01' AND sale_date < '2026-11-30'
),
base AS (
  SELECT
    p.category,
    p.product_id,
    p.product_name,
    CASE WHEN d.sale_date < '2026-11-01' THEN 'OCT' ELSE 'NOV' END AS m,
    d.quantity,
    d.quantity * d.unit_price AS gross,
    d.discount_amount AS disc
  FROM dedup d
  JOIN products p ON p.product_id = d.product_id
)
SELECT
  category,
  COUNT(DISTINCT CASE WHEN m='OCT' THEN product_id END) AS oct_products,
  COUNT(DISTINCT CASE WHEN m='NOV' THEN product_id END) AS nov_products,
  ROUND(SUM(CASE WHEN m='OCT' THEN disc END),2) AS oct_discount,
  ROUND(SUM(CASE WHEN m='NOV' THEN disc END),2) AS nov_discount,
  ROUND(SUM(CASE WHEN m='NOV' THEN disc END) - SUM(CASE WHEN m='OCT' THEN disc END),2) AS delta_discount,
  ROUND(SUM(CASE WHEN m='OCT' THEN gross END),2) AS oct_gross,
  ROUND(SUM(CASE WHEN m='NOV' THEN gross END),2) AS nov_gross,
  SUM(CASE WHEN m='OCT' THEN quantity END) AS oct_units,
  SUM(CASE WHEN m='NOV' THEN quantity END) AS nov_units,
  COUNT(CASE WHEN m='OCT' THEN 1 END) AS oct_lines,
  COUNT(CASE WHEN m='NOV' THEN 1 END) AS nov_lines
FROM base
GROUP BY category
ORDER BY delta_discount DESC;
```

### E20: run_query (analyst)

- Purpose: Verify category-level totals against known monthly totals (Oct discount 406.60, Nov 1458.15)
- Row count: 2

```sql
WITH dedup AS (
  SELECT DISTINCT sale_id, product_id, quantity, unit_price, discount_amount, refund_amount, sale_date
  FROM sales
  WHERE sale_date >= '2026-10-01' AND sale_date < '2026-11-30'
)
SELECT
  CASE WHEN sale_date < '2026-11-01' THEN 'OCT' ELSE 'NOV' END AS m,
  COUNT(*) AS lines,
  SUM(quantity) AS units,
  ROUND(SUM(quantity*unit_price),2) AS gross,
  ROUND(SUM(discount_amount),2) AS discount,
  ROUND(SUM(refund_amount),2) AS refund,
  ROUND(SUM(quantity*unit_price - discount_amount - refund_amount),2) AS net
FROM dedup
GROUP BY CASE WHEN sale_date < '2026-11-01' THEN 'OCT' ELSE 'NOV' END
ORDER BY m;
```

### E21: run_query (analyst)

- Purpose: Product-level discount by month: discount, gross, rate, units, lines, and delta discount contribution
- Row count: 12

```sql
WITH dedup AS (
  SELECT DISTINCT sale_id, product_id, quantity, unit_price, discount_amount, refund_amount, sale_date
  FROM sales
  WHERE sale_date >= '2026-10-01' AND sale_date < '2026-11-30'
),
base AS (
  SELECT
    p.category,
    p.product_id,
    p.product_name,
    CASE WHEN d.sale_date < '2026-11-01' THEN 'OCT' ELSE 'NOV' END AS m,
    d.quantity,
    d.quantity * d.unit_price AS gross,
    d.discount_amount AS disc
  FROM dedup d
  JOIN products p ON p.product_id = d.product_id
)
SELECT
  category,
  product_id,
  product_name,
  ROUND(SUM(CASE WHEN m='OCT' THEN disc END),2) AS oct_discount,
  ROUND(SUM(CASE WHEN m='NOV' THEN disc END),2) AS nov_discount,
  ROUND(SUM(CASE WHEN m='NOV' THEN disc END) - SUM(CASE WHEN m='OCT' THEN disc END),2) AS delta_discount,
  ROUND(SUM(CASE WHEN m='OCT' THEN gross END),2) AS oct_gross,
  ROUND(SUM(CASE WHEN m='NOV' THEN gross END),2) AS nov_gross,
  SUM(CASE WHEN m='OCT' THEN quantity END) AS oct_units,
  SUM(CASE WHEN m='NOV' THEN quantity END) AS nov_units,
  COUNT(CASE WHEN m='OCT' THEN 1 END) AS oct_lines,
  COUNT(CASE WHEN m='NOV' THEN 1 END) AS nov_lines
FROM base
GROUP BY category, product_id, product_name
ORDER BY delta_discount DESC;
```

### E22: run_query (analyst)

- Purpose: Monthly discount rate, average discount per line, and average gross per line for Oct and Nov
- Row count: 2

```sql
WITH dedup AS (
  SELECT DISTINCT sale_id, product_id, quantity, unit_price, discount_amount, sale_date
  FROM sales
  WHERE sale_date >= '2026-10-01' AND sale_date < '2026-11-30'
)
SELECT
  CASE WHEN sale_date < '2026-11-01' THEN 'OCT' ELSE 'NOV' END AS m,
  COUNT(*) AS lines,
  SUM(quantity) AS units,
  ROUND(SUM(quantity*unit_price),2) AS gross,
  ROUND(SUM(discount_amount),2) AS discount,
  ROUND(SUM(discount_amount)/SUM(quantity*unit_price),4) AS discount_rate,
  ROUND(SUM(discount_amount)/COUNT(*),2) AS avg_discount_per_line,
  ROUND(SUM(discount_amount)/SUM(quantity),2) AS avg_discount_per_unit,
  ROUND(SUM(quantity*unit_price)/COUNT(*),2) AS avg_gross_per_line
FROM dedup
GROUP BY CASE WHEN sale_date < '2026-11-01' THEN 'OCT' ELSE 'NOV' END
ORDER BY m;
```

### E23: run_query (analyst)

- Purpose: Per-group average discount per line and discount rate for Oct and Nov
- Row count: 4

```sql
WITH dedup AS (
  SELECT DISTINCT sale_id, product_id, quantity, unit_price, discount_amount, sale_date
  FROM sales
  WHERE sale_date >= '2026-10-01' AND sale_date < '2026-11-30'
),
base AS (
  SELECT
    p.category,
    CASE WHEN d.sale_date < '2026-11-01' THEN 'OCT' ELSE 'NOV' END AS m,
    d.quantity,
    d.quantity * d.unit_price AS gross,
    d.discount_amount AS disc
  FROM dedup d
  JOIN products p ON p.product_id = d.product_id
)
SELECT
  category,
  COUNT(CASE WHEN m='OCT' THEN 1 END) AS oct_lines,
  COUNT(CASE WHEN m='NOV' THEN 1 END) AS nov_lines,
  ROUND(SUM(CASE WHEN m='OCT' THEN disc END)/NULLIF(COUNT(CASE WHEN m='OCT' THEN 1 END),0),2) AS oct_avg_disc_per_line,
  ROUND(SUM(CASE WHEN m='NOV' THEN disc END)/NULLIF(COUNT(CASE WHEN m='NOV' THEN 1 END),0),2) AS nov_avg_disc_per_line,
  ROUND(SUM(CASE WHEN m='OCT' THEN disc END)/NULLIF(SUM(CASE WHEN m='OCT' THEN gross END),0),4) AS oct_disc_rate,
  ROUND(SUM(CASE WHEN m='NOV' THEN disc END)/NULLIF(SUM(CASE WHEN m='NOV' THEN gross END),0),4) AS nov_disc_rate
FROM base
GROUP BY category
ORDER BY nov_disc_rate DESC;
```

### E24: run_query (analyst)

- Purpose: Daily total discount and net revenue for Oct and Nov, plus monthly average per day
- Row count: 59

```sql
WITH dedup AS (
  SELECT DISTINCT sale_id, product_id, quantity, unit_price, discount_amount, refund_amount, sale_date
  FROM sales
  WHERE sale_date >= '2026-10-01' AND sale_date < '2026-11-30'
)
SELECT
  sale_date,
  ROUND(SUM(discount_amount),2) AS day_discount,
  ROUND(SUM(quantity*unit_price - discount_amount - refund_amount),2) AS day_net
FROM dedup
GROUP BY sale_date
ORDER BY sale_date;
```

### E25: run_query (analyst)

- Purpose: Aggregate daily discount and net per month with averages (Oct/31, Nov/29)
- Row count: 2

```sql
WITH dedup AS (
  SELECT DISTINCT sale_id, product_id, quantity, unit_price, discount_amount, refund_amount, sale_date
  FROM sales
  WHERE sale_date >= '2026-10-01' AND sale_date < '2026-11-30'
),
m AS (
  SELECT
    CASE WHEN sale_date < '2026-11-01' THEN 'OCT' ELSE 'NOV' END AS m,
    sale_date,
    discount_amount,
    quantity*unit_price - discount_amount - refund_amount AS net
  FROM dedup
),
days AS (
  SELECT m, SUM(discount_amount) AS day_discount, SUM(net) AS day_net
  FROM m
  GROUP BY m, sale_date
)
SELECT
  m,
  COUNT(*) AS days_with_sales,
  ROUND(SUM(day_discount),2) AS total_discount,
  ROUND(SUM(day_net),2) AS total_net,
  ROUND(SUM(day_discount)/CASE m WHEN 'OCT' THEN 31 ELSE 29 END,2) AS avg_daily_discount,
  ROUND(SUM(day_net)/CASE m WHEN 'OCT' THEN 31 ELSE 29 END,2) AS avg_daily_net,
  ROUND(SUM(day_discount)/COUNT(*),2) AS avg_discount_per_active_day
FROM days
GROUP BY m
ORDER BY m;
```
