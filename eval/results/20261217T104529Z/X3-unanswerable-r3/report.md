# Investigation report

- Question: Which marketing campaign caused the November revenue decline?
- Status: partial
- Stop reason: budget_run_timeout_s

## Assumptions

None.

## Metric definitions

None.

## Findings

- The database contains two tables: `products` (12 rows, one row per product with product_id, product_name, category) and `sales` (289 rows, one row per order line for October and November 2026, money in EUR). [E1, E2, E3]
- Revenue column semantics in `sales`: gross_revenue = quantity × unit_price; net_revenue = quantity × unit_price − discount_amount − refund_amount. discount_amount and refund_amount are per-line (not per-unit); refund_amount is attributed to the original sale_date. [E2]
- No marketing/campaign data exists: neither table contains campaign_id, campaign_name, channel, or promotion columns, so sales cannot currently be linked to a marketing campaign. [E2, E3]
- Date column `sale_date` is a DATE in YYYY-MM-DD format. [E2, E4]
- The full date range covered by `sales` is 2026-10-01 to 2026-11-29, so 'November' refers to November 2026; the only year present is 2026. [E1, E5]
- October 2026 net revenue (per-line net summed, includes the 1 duplicate row).: 9884.4 EUR [E6, E7]
- November 2026 net revenue (per-line net summed, includes the 1 duplicate row).: 8065.35 EUR [E6, E7]
- Net revenue declined from October (9884.40 EUR) to November (8065.35 EUR), a drop of 1819.05 EUR (−18.4%).: -1819.05 EUR [E6]
- October 2026 gross revenue.: 10527.0 EUR [E6]
- November 2026 gross revenue.: 9787.0 EUR [E6]
- October 2026 totals: 151 order lines, 284 units, discount 406.60 EUR, refund 236.00 EUR. [E6]
- November 2026 totals: 138 order lines, 263 units, discount 1458.15 EUR, refund 263.50 EUR. [E6]
- There is 1 repeated business key: sale_id 'S0110' appears twice (289 rows vs 288 distinct sale_ids); both rows are identical (order O0073, product P02, 2026-10-23, qty 4, unit price 60.00, discount 0, refund 0).: 1 duplicate rows [E7, E8, E10]
- The duplicate S0110 row (October, 2026-10-23) is an identical duplicate worth 240.00 EUR gross / 240.00 EUR net (discount and refund 0), so deduplication would reduce the October 2026 net total by 240.00 EUR (from 9884.40 to 9644.40 EUR); no totals have been recomputed on a cleaned basis here.: 240.0 EUR [E10]
- There are 59 distinct sale dates between 2026-10-01 and 2026-11-29; November is a partial month (through 2026-11-29, not 2026-11-30), so October–November are not full equal-length periods and per-day comparison is recommended.: 59 distinct days [E5, E9]
- No null values exist in sale_date, discount_amount, refund_amount, quantity, unit_price, or sale_id across the 289 rows.: 0 nulls [E5]
- Deduplication: exactly 1 of the 289 rows was removed (the second identical copy of sale_id 'S0110'), leaving 288 distinct order lines (150 in October, 138 in November).: 288 rows [E12, E14]
- November 2026 data is partial: it ends 2026-11-29 (one day short of the full month); October data spans the full 2026-10-01..2026-10-31 range.: 1 days short [E11]
- Deduplicated net revenue: October 9644.40 EUR, November 8065.35 EUR; Δnet (Nov − Oct) = −1579.05 EUR.: -1579.05 EUR [E15, E18]
- Identity check Δnet = Δgross − Δdiscount − Δrefund holds on the deduped basis: Δgross = −500.00, Δdiscount = +1051.55, Δrefund = +27.50; −500.00 − 1051.55 − 27.50 = −1579.05, matching Δnet (identity_check column = −1579.05).: -1579.05 EUR [E15]
- Deduplicated gross revenue: October 10287.00 EUR, November 9787.00 EUR (Δgross = −500.00 EUR).: -500.0 EUR [E15]
- Deduplicated discount totals: October 406.60 EUR, November 1458.15 EUR (Δdiscount = +1051.55 EUR).: 1051.55 EUR [E15]
- Discount as a share of gross: October 3.95% (406.60/10287.00), November 14.90% (1458.15/9787.00).: 10.95 pp [E15]
- Deduplicated refund totals: October 236.00 EUR, November 263.50 EUR (Δrefund = +27.50 EUR).: 27.5 EUR [E15]
- Product P02 absorbed the largest share of the extra November discount: discount rose 54.00 to 315.00 EUR (Δdiscount = +261.00 EUR, ~24.8% of the total +1051.55 EUR increase).: 261.0 EUR [E15, E16]
- Next largest discount increases by product in November were P10 (+210.00), P04 (+182.25), P05 (+176.00), and P12 (+105.00 EUR); P08 was the largest decrease (−30.25 EUR).: 210.0 EUR [E16]
- Price component of the Δgross split: per-unit gross price was unchanged for every one of the 12 products (identical October and November price per product), so the price effect = 0.00 EUR.: 0.0 EUR [E16, E17]
- Volume component of the Δgross split: units fell 280 (Oct) to 263 (Nov) (−17 units); valued at the October average price (10287.00/280 = 36.739286 EUR/unit), volume = (263 − 280) × 36.739286 = −624.57 EUR.: -624.57 EUR [E15, E16, E17]
- Mix component of the Δgross split: mix = Δgross − volume − price = −500.00 − (−624.57) − 0.00 = +124.57 EUR; the three signed effects sum to Δgross (−624.57 + 0.00 + 124.57 = −500.00).: 124.57 EUR [E15, E16, E17]
- Per-day net revenue: October averaged 9644.40/30 = 321.48 EUR/day over the 30 days with sales data in the month; November (29 calendar days, one short) averaged 8065.35/29 = 278.12 EUR/day — a gap of 43.36 EUR/day that is not fully explained by the partial month.: 43.36 EUR/day [E18]

## Hypotheses

None.

## Data quality

None.

## Critic verdicts

None.

## Limitations

- The run stopped before the Lead submitted an accepted report (stop reason: budget_run_timeout_s). The harness wrote this report from the Analyst findings collected so far; they were not necessarily reviewed by the Critic.
- The 10th permitted query (per-month distinct day count) hit a tool-call limit and was not returned; only the overall min/max range (E5) and 59 distinct days over 2026-10-01–2026-11-29 (E9) were confirmed. Exact day counts per month and whether 2026-11-30 is present could not be directly verified.
- November 2026 is only partially covered (data ends 2026-11-29), so the October vs November comparison is a full month vs an incomplete month; the per-line totals already reported are not yet recomputed on a deduplicated basis (duplicate effect is only flagged).
- All totals cited include the single identical duplicate S0110 row; the effect of removing it (−240.00 EUR from October net) is stated but not applied to the reported monthly totals.
- No campaign/marketing table or column exists in the discovered schema, so no campaign attribution is possible with the current data. Wording kept factual — no causal claim about campaigns is made.

## Open questions

None.

## Run counters

- Delegation rounds (calls to the Analyst): 2
- LLM calls (model requests, retries included): 19
- Tool calls (data tool calls by the workers): 20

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

- Purpose: Get date range coverage and missing sale_date/discount/refund/quantity/unit_price nulls
- Row count: 1

```sql
SELECT MIN(sale_date) AS min_date, MAX(sale_date) AS max_date,
COUNT(*) AS total_rows,
COUNT(*) - COUNT(sale_date) AS null_dates,
COUNT(*) - COUNT(discount_amount) AS null_discounts,
COUNT(*) - COUNT(refund_amount) AS null_refunds,
COUNT(*) - COUNT(quantity) AS null_qty,
COUNT(*) - COUNT(unit_price) AS null_price,
COUNT(*) - COUNT(sale_id) AS null_sale_id
FROM sales;
```

### E6: run_query (analyst)

- Purpose: Monthly gross and net revenue totals
- Row count: 2

```sql
SELECT strftime('%Y-%m', sale_date) AS month,
COUNT(*) AS lines,
SUM(quantity) AS units,
ROUND(SUM(quantity*unit_price),2) AS gross_revenue,
ROUND(SUM(discount_amount),2) AS discount_total,
ROUND(SUM(refund_amount),2) AS refund_total,
ROUND(SUM(quantity*unit_price - discount_amount - refund_amount),2) AS net_revenue
FROM sales
GROUP BY strftime('%Y-%m', sale_date)
ORDER BY month;
```

### E7: run_query (analyst)

- Purpose: Check duplicate sale_id keys and identical duplicates
- Row count: 1

```sql
SELECT COUNT(*) AS total, COUNT(DISTINCT sale_id) AS distinct_sale_id,
COUNT(*) - COUNT(DISTINCT sale_id) AS extra_rows
FROM sales;
```

### E8: run_query (analyst)

- Purpose: Inspect the duplicate sale_id row(s)
- Row count: 1

```sql
SELECT sale_id, COUNT(*) AS n,
SUM(quantity*unit_price) AS gross_sum, SUM(discount_amount) AS disc_sum, SUM(refund_amount) AS ref_sum
FROM sales GROUP BY sale_id HAVING COUNT(*) > 1;
```

### E9: run_query (analyst)

- Purpose: Daily coverage in October and November, identify missing days
- Row count: 1

```sql
WITH d AS (SELECT DISTINCT sale_date FROM sales)
SELECT MIN(sale_date), MAX(sale_date), COUNT(*) AS distinct_days FROM d;
```

### E10: run_query (analyst)

- Purpose: Verify the two S0110 rows are identical, and count distinct sale_dates per month
- Row count: 1

```sql
SELECT sale_id, order_id, product_id, sale_date, quantity, unit_price, discount_amount, refund_amount, COUNT(*) n
FROM sales WHERE sale_id='S0110' GROUP BY sale_id, order_id, product_id, sale_date, quantity, unit_price, discount_amount, refund_amount;
```

### E11: run_query (analyst)

- Purpose: Check date coverage and raw row counts for Oct/Nov 2026 before dedup
- Row count: 1

```sql
SELECT
  MIN(sale_date) AS min_date,
  MAX(sale_date) AS max_date,
  COUNT(*) AS raw_rows,
  SUM(CASE WHEN sale_date >= DATE '2026-10-01' AND sale_date < DATE '2026-11-01' THEN 1 ELSE 0 END) AS oct_raw_rows,
  SUM(CASE WHEN sale_date >= DATE '2026-11-01' AND sale_date < DATE '2026-12-01' THEN 1 ELSE 0 END) AS nov_raw_rows,
  SUM(CASE WHEN (sale_date < DATE '2026-10-01' OR sale_date >= DATE '2026-12-01') THEN 1 ELSE 0 END) AS out_of_range_raw_rows
FROM sales
```

### E12: run_query (analyst)

- Purpose: Verify total duplicate key overcount in sales
- Row count: 1

```sql
SELECT
  COUNT(*) AS raw_rows,
  COUNT(DISTINCT sale_id) AS distinct_sale_id,
  COUNT(*) - COUNT(DISTINCT sale_id) AS extra_occurrences
FROM sales
```

### E13: run_query (analyst)

- Purpose: Confirm duplicates only via sale_id, not product
- Row count: 1

```sql
SELECT product_id, COUNT(*) AS c
FROM sales
GROUP BY product_id
HAVING COUNT(*) <> COUNT(DISTINCT sale_id)
```

### E14: run_query (analyst)

- Purpose: Confirm dedup produces 288 distinct rows and split by month
- Row count: 1

```sql
WITH dedup AS (
  SELECT * FROM (
    SELECT s.*, ROW_NUMBER() OVER (PARTITION BY sale_id ORDER BY order_id, product_id) AS rn
    FROM sales s
  ) t
  WHERE rn = 1
)
SELECT
  COUNT(*) AS dedup_rows,
  SUM(CASE WHEN sale_date >= DATE '2026-10-01' AND sale_date < DATE '2026-11-01' THEN 1 ELSE 0 END) AS oct_rows,
  SUM(CASE WHEN sale_date >= DATE '2026-11-01' AND sale_date < DATE '2026-12-01' THEN 1 ELSE 0 END) AS nov_rows
FROM dedup
```

### E15: run_query (analyst)

- Purpose: Compute deduped monthly net/gross/discount/refund, deltas, identity check, and discount share of gross
- Row count: 1

```sql
WITH dedup AS (
  SELECT * FROM (
    SELECT s.*, ROW_NUMBER() OVER (PARTITION BY sale_id ORDER BY order_id, product_id) AS rn
    FROM sales s
  ) t
  WHERE rn = 1
),
agg AS (
  SELECT
    CASE WHEN sale_date < DATE '2026-11-01' THEN 'Oct' ELSE 'Nov' END AS period,
    SUM(quantity) AS units,
    SUM(quantity * unit_price) AS gross,
    SUM(discount_amount) AS discount,
    SUM(refund_amount) AS refund
  FROM dedup
  GROUP BY CASE WHEN sale_date < DATE '2026-11-01' THEN 'Oct' ELSE 'Nov' END
)
SELECT
  MAX(CASE WHEN period = 'Oct' THEN units END) AS oct_units,
  MAX(CASE WHEN period = 'Nov' THEN units END) AS nov_units,
  MAX(CASE WHEN period = 'Oct' THEN gross END) AS oct_gross,
  MAX(CASE WHEN period = 'Nov' THEN gross END) AS nov_gross,
  MAX(CASE WHEN period = 'Oct' THEN discount END) AS oct_discount,
  MAX(CASE WHEN period = 'Nov' THEN discount END) AS nov_discount,
  MAX(CASE WHEN period = 'Oct' THEN refund END) AS oct_refund,
  MAX(CASE WHEN period = 'Nov' THEN refund END) AS nov_refund,
  MAX(CASE WHEN period = 'Nov' THEN gross END) - MAX(CASE WHEN period = 'Oct' THEN gross END) AS delta_gross,
  MAX(CASE WHEN period = 'Nov' THEN discount END) - MAX(CASE WHEN period = 'Oct' THEN discount END) AS delta_discount,
  MAX(CASE WHEN period = 'Nov' THEN refund END) - MAX(CASE WHEN period = 'Oct' THEN refund END) AS delta_refund,
  (MAX(CASE WHEN period = 'Nov' THEN gross END) - MAX(CASE WHEN period = 'Nov' THEN discount END) - MAX(CASE WHEN period = 'Nov' THEN refund END))
  - (MAX(CASE WHEN period = 'Oct' THEN gross END) - MAX(CASE WHEN period = 'Oct' THEN discount END) - MAX(CASE WHEN period = 'Oct' THEN refund END)) AS delta_net,
  (MAX(CASE WHEN period = 'Nov' THEN gross END) - MAX(CASE WHEN period = 'Oct' THEN gross END))
  - (MAX(CASE WHEN period = 'Nov' THEN discount END) - MAX(CASE WHEN period = 'Oct' THEN discount END))
  - (MAX(CASE WHEN period = 'Nov' THEN refund END) - MAX(CASE WHEN period = 'Oct' THEN refund END)) AS identity_check,
  MAX(CASE WHEN period = 'Oct' THEN discount END) / MAX(CASE WHEN period = 'Oct' THEN gross END) AS oct_discount_share,
  MAX(CASE WHEN period = 'Nov' THEN discount END) / MAX(CASE WHEN period = 'Nov' THEN gross END) AS nov_discount_share
FROM agg
```

### E16: run_query (analyst)

- Purpose: Per-product deduped discounts (Oct/Nov/Δ) and per-unit gross for price comparison
- Row count: 12

```sql
WITH dedup AS (
  SELECT * FROM (
    SELECT s.*, ROW_NUMBER() OVER (PARTITION BY sale_id ORDER BY order_id, product_id) AS rn
    FROM sales s
  ) t
  WHERE rn = 1
),
per AS (
  SELECT
    product_id,
    SUM(CASE WHEN sale_date < DATE '2026-11-01' THEN quantity ELSE 0 END) AS oct_units,
    SUM(CASE WHEN sale_date < DATE '2026-11-01' THEN quantity * unit_price ELSE 0 END) AS oct_gross,
    SUM(CASE WHEN sale_date < DATE '2026-11-01' THEN discount_amount ELSE 0 END) AS oct_disc,
    SUM(CASE WHEN sale_date >= DATE '2026-11-01' THEN quantity ELSE 0 END) AS nov_units,
    SUM(CASE WHEN sale_date >= DATE '2026-11-01' THEN quantity * unit_price ELSE 0 END) AS nov_gross,
    SUM(CASE WHEN sale_date >= DATE '2026-11-01' THEN discount_amount ELSE 0 END) AS nov_disc
  FROM dedup
  GROUP BY product_id
)
SELECT
  product_id,
  oct_units, nov_units,
  oct_gross, nov_gross,
  oct_disc, nov_disc,
  nov_disc - oct_disc AS delta_disc,
  (oct_gross / NULLIF(oct_units, 0)) AS oct_price,
  (nov_gross / NULLIF(nov_units, 0)) AS nov_price
FROM per
ORDER BY product_id
```

### E17: run_query (analyst)

- Purpose: Sanity-check volume/price/mix decomposition components
- Row count: 1

```sql
WITH dedup AS (
  SELECT * FROM (
    SELECT s.*, ROW_NUMBER() OVER (PARTITION BY sale_id ORDER BY order_id, product_id) AS rn
    FROM sales s
  ) t
  WHERE rn = 1
),
per AS (
  SELECT
    product_id,
    SUM(CASE WHEN sale_date < DATE '2026-11-01' THEN quantity ELSE 0 END) AS oct_units,
    SUM(CASE WHEN sale_date < DATE '2026-11-01' THEN quantity * unit_price ELSE 0 END) AS oct_gross,
    SUM(CASE WHEN sale_date >= DATE '2026-11-01' THEN quantity ELSE 0 END) AS nov_units,
    SUM(CASE WHEN sale_date >= DATE '2026-11-01' THEN quantity * unit_price ELSE 0 END) AS nov_gross
  FROM dedup
  GROUP BY product_id
)
SELECT
  SUM(oct_units) AS oct_units,
  SUM(nov_units) AS nov_units,
  SUM(oct_gross) AS oct_gross,
  SUM(nov_gross) AS nov_gross,
  SUM(oct_gross) - SUM(oct_units) * (SUM(oct_gross) / SUM(oct_units)) AS price_effect,
  (SUM(nov_gross) - SUM(oct_gross))
  - (SUM(nov_units) - SUM(oct_units)) * (SUM(oct_gross) / SUM(oct_units))
  - SUM(oct_gross) + SUM(oct_units) * (SUM(oct_gross) / SUM(oct_units)) AS volume_effect
FROM per
```

### E18: run_query (analyst)

- Purpose: Daily net revenue totals for Oct and Nov with per-day averages
- Row count: 2

```sql
WITH dedup AS (
  SELECT * FROM (
    SELECT s.*, ROW_NUMBER() OVER (PARTITION BY sale_id ORDER BY order_id, product_id) AS rn
    FROM sales s
  ) t
  WHERE rn = 1
),
daily AS (
  SELECT
    sale_date,
    CASE WHEN sale_date < DATE '2026-11-01' THEN 'Oct' ELSE 'Nov' END AS period,
    SUM(quantity * unit_price - discount_amount - refund_amount) AS net,
    SUM(quantity * unit_price) AS gross,
    SUM(discount_amount) AS discount,
    SUM(refund_amount) AS refund,
    SUM(quantity) AS units
  FROM dedup
  GROUP BY sale_date, CASE WHEN sale_date < DATE '2026-11-01' THEN 'Oct' ELSE 'Nov' END
)
SELECT
  period,
  COUNT(*) AS days_with_data,
  SUM(net) AS net,
  SUM(gross) AS gross,
  SUM(discount) AS discount,
  SUM(refund) AS refund,
  SUM(units) AS units,
  ROUND(SUM(net) / 30.0, 2) AS net_per_oct_day,
  ROUND(SUM(net) / 29.0, 2) AS net_per_nov_day
FROM daily
GROUP BY period
ORDER BY period
```

### E19: run_query (analyst)

- Purpose: Per-day net revenue Oct-Nov deduped
- Row count: 288

```sql
WITH dedup AS (
  SELECT * FROM (
    SELECT s.*, ROW_NUMBER() OVER (PARTITION BY sale_id ORDER BY order_id, product_id) AS rn
    FROM sales s
  ) t
  WHERE rn = 1
)
SELECT
  sale_date,
  quantity * unit_price - discount_amount - refund_amount AS net
FROM dedup
WHERE sale_date >= DATE '2026-10-01' AND sale_date < DATE '2026-12-01'
ORDER BY sale_date
```

### E20: run_query (analyst)

- Purpose: Per-day net revenue (one row per day) Oct-Nov deduped
- Row count: 59

```sql
WITH dedup AS (
  SELECT * FROM (
    SELECT s.*, ROW_NUMBER() OVER (PARTITION BY sale_id ORDER BY order_id, product_id) AS rn
    FROM sales s
  ) t
  WHERE rn = 1
),
daily AS (
  SELECT
    sale_date,
    SUM(quantity * unit_price - discount_amount - refund_amount) AS net
  FROM dedup
  GROUP BY sale_date
)
SELECT sale_date, net FROM daily ORDER BY sale_date
```
