# Investigation report

- Question: Which marketing campaign caused the November revenue decline?
- Status: partial
- Stop reason: budget_run_timeout_s

## Assumptions

None.

## Metric definitions

None.

## Findings

- The data model has two tables (products, sales); sales holds revenue at one row per order line for October and November 2026, with gross_revenue = quantity * unit_price and net = quantity * unit_price - discount_amount - refund_amount (discount/refund are per whole line, not per unit). [E1, E2]
- The data covers only 2026-10-01 through 2026-11-29, so November 2026 is partially covered (29 days, missing 2026-11-30) and October 2026 is complete; there is no 2025 data to compare 'same prior month'.: 289 rows [E2, E6]
- There is exactly one duplicated business key: sale_id S0110 appears twice as fully identical rows (order O0073, product P02, 2026-10-23, qty 4 @ 60.00, 0 discount/refund), so one exact duplicate exists.: 1 duplicate rows [E6, E7, E8]
- Deduplicating (removing the 1 duplicate S0110 row) changes totals: dataset goes from 289 to 288 rows, reducing gross revenue by 240.00 EUR (the duplicate line's value).: 240 EUR [E6, E8, E10]
- After dedup, total net revenue = gross 20074.00 - discounts 1864.75 - refunds 499.50 = 17709.75 EUR over the full period.: 17709.75 EUR [E10]
- Per-month net/gross/discount/refund figures could NOT be computed: I ran out of tool calls before issuing the monthly aggregation query, so no month-level numbers are reported. [E10]
- No marketing-campaign, channel, promotion, attribution, or discount/coupon-code table or column exists; the only tables are products and sales, so campaign data cannot be found in this dataset. [E1, E2, E3]
- Because there is no campaign data or channel attribution, it is not possible to compute revenue by campaign/channel, decompose the November decline by campaign, or attribute any share of the decline to a specific campaign. [E1, E2]
- A November revenue decline versus the prior month cannot be confirmed or refuted from the evidence available (monthly aggregation was not completed). [E6, E10]
- October 2026 (dedup) totals: gross 10287.00 EUR, discounts 406.60 EUR, refunds 236.00 EUR, net revenue 9644.40 EUR, present in 31 distinct days.: 9644.4 EUR [E13]
- October 2026 per-day net revenue: 311.11 EUR per present day (= net/31) and 311.11 EUR per 31 calendar days (Oct fully covered).: 311.11 EUR/day [E13, E17]
- November 2026 (dedup) totals: gross 9787.00 EUR, discounts 1458.15 EUR, refunds 263.50 EUR, net revenue 8065.35 EUR, present in 28 distinct days (2026-11-05 and 2026-11-30 have no rows).: 8065.35 EUR [E13, E18, E17]
- November 2026 per-day net revenue: 288.05 EUR per present day (net/28) and 268.85 EUR per 30 calendar days.: 288.05 EUR/day [E13]
- November 2026 net revenue declines vs October 2026 in both total and per-day terms (total delta −1579.05 EUR; per-present-day 288.05 vs 311.11 = −23.06 EUR; per-calendar-day 268.85 vs 311.11 = −42.26 EUR).: -1579.05 EUR [E13, E14]
- Signed deltas Nov − Oct: gross −500.00 EUR, discounts +1051.55 EUR, refunds +27.50 EUR, net −1579.05 EUR.: -1579.05 EUR [E14]
- Identity check: Δgross − Δdiscount − Δrefund = −500.00 − 1051.55 − 27.50 = −1579.05, which equals Δnet; residual is 0.00.: 0.0 EUR [E14]
- Deduplication removed exactly 1 row (289 → 288); the duplicate sale_id S0110 appears twice with identical values (O0073, P02, 2026-10-23, qty 4 @ 60.00).: 1 rows [E11, E12]
- Definitive marketing-campaign check: no table, column, or column description mentions campaign/promo/channel/ad/coupon/code/source/medium/attribution; a case-insensitive scan of every text value in both tables found 0 of 1192 matches for those terms.: 0 rows [E1, E2, E3, E15]
- discount_amount and refund_amount contain only plain decimal amounts (discounts 0.00–75.00, 59 distinct values; refunds 0.00–30.00, 9 distinct values); no campaign-style codes.: 59 distinct values [E16]
- Conclusion: the dataset contains no field or value that could link a sale or revenue to a marketing campaign. [E1, E2, E3, E15, E16]

## Hypotheses

None.

## Data quality

None.

## Critic verdicts

- Review 1: accept

## Limitations

- The run stopped before the Lead submitted an accepted report (stop reason: budget_run_timeout_s). The harness wrote this report from the Analyst findings collected so far; they were not necessarily reviewed by the Critic.
- Monthly net/gross/discount/refund breakdown was not computed (tool limit reached), so the presence/magnitude of a November decline is unconfirmed.
- November 2026 is only 29 days (missing 2026-11-30), so October vs November is an unequal-length comparison and per-day values would be needed for a fair comparison.
- No 2025 data exists, so a same-month-prior-year comparison is impossible.
- No marketing-campaign, channel, promotion, or coupon-code data exists in the database, so campaign attribution (Step 6) could not be performed at all; any claim that a specific campaign caused the decline cannot be tested with this data.
- The 13 repeated (order_id, product_id, sale_date) combinations other than S0110 were not inspected (could not confirm whether they are legitimate distinct order lines); only the exact sale_id duplicate was deduped.
- Attribution model is unspecified/absent; all of this is observational data, so even if campaign data existed, only contributing factors - not causes - could be stated.
- Per-calendar-day November figures use 30 days, but 2026-11-05 and 2026-11-30 are absent from the data, so the true per-day rate over all 30 calendar days is an average over a month with 2 empty days (no sales recorded on those days, not necessarily zero revenue days).
- November per-day comparison is affected by the 28-present-day vs 31-present-day coverage difference; per-present-day and per-calendar-day both decline, so the decline conclusion is robust, but the magnitudes differ.
- The campaign-keyword scan used a fixed term list; a genuinely campaign-related field with an unexpected name not matching any of those terms would not be detected, though all table/column descriptions (the full documented schema) were reviewed and none mention marketing, and no such terms appear in the data values.
- Revenue-to-campaign attribution is conclusively absent only for the documented schema; there is no hidden/unlisted table beyond products and sales per list_tables.

## Open questions

None.

## Run counters

- Delegation rounds (calls to the Analyst): 2
- LLM calls (model requests, retries included): 27
- Tool calls (data tool calls by the workers): 23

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

- Arguments: table='sales', limit=10
- Row count: 10

### E5: get_table_sample (analyst)

- Arguments: table='products', limit=15
- Row count: 12

### E6: run_query (analyst)

- Purpose: Confirm date coverage and check sale_id uniqueness (grain key)
- Row count: 1

```sql
SELECT MIN(sale_date) AS min_date, MAX(sale_date) AS max_date, COUNT(*) AS n_rows,
COUNT(DISTINCT sale_id) AS n_sale_ids, COUNT(*) - COUNT(sale_id) AS missing_sale_id,
COUNT(sale_id) - COUNT(DISTINCT sale_id) AS dup_sale_id
FROM sales
```

### E7: run_query (analyst)

- Purpose: List repeated sale_id values if any
- Row count: 1

```sql
SELECT sale_id, COUNT(*) AS c FROM sales GROUP BY sale_id HAVING COUNT(*) > 1 ORDER BY c DESC LIMIT 20
```

### E8: run_query (analyst)

- Purpose: Inspect the duplicated sale_id rows (identical vs conflicting)
- Row count: 2

```sql
SELECT * FROM sales WHERE sale_id = 'S0110'
```

### E9: run_query (analyst)

- Purpose: Check other duplicate business key combinations
- Row count: 13

```sql
SELECT product_id, sale_date, order_id FROM sales GROUP BY product_id, sale_date, order_id HAVING COUNT(*)>1
```

### E10: run_query (analyst)

- Purpose: Compute deduplicated totals for whole dataset
- Row count: 1

```sql
WITH dedup AS (
  SELECT sale_id, order_id, product_id, sale_date, quantity, unit_price, discount_amount, refund_amount,
  ROW_NUMBER() OVER (PARTITION BY sale_id ORDER BY sale_id) AS rn
  FROM sales
)
SELECT COUNT(*) AS n_kept,
       SUM(quantity * unit_price) AS gross,
       SUM(discount_amount) AS discounts,
       SUM(refund_amount) AS refunds,
       SUM(quantity * unit_price - discount_amount - refund_amount) AS net
FROM dedup WHERE rn = 1
```

### E11: run_query (analyst)

- Purpose: Check sale_id uniqueness and S0110 duplication
- Row count: 1

```sql
SELECT
  COUNT(*) AS total_rows,
  COUNT(DISTINCT sale_id) AS distinct_sale_ids,
  COUNT(*) - COUNT(DISTINCT sale_id) AS extra_rows
FROM sales
```

### E12: run_query (analyst)

- Purpose: Inspect S0110 rows
- Row count: 2

```sql
SELECT * FROM sales WHERE sale_id = 'S0110' ORDER BY order_id
```

### E13: run_query (analyst)

- Purpose: Monthly gross/discount/refund/net totals, distinct days, and per-day for Oct and Nov 2026 after dedup
- Row count: 2

```sql
WITH dedup AS (
  SELECT * FROM (
    SELECT s.*,
           ROW_NUMBER() OVER (PARTITION BY sale_id ORDER BY order_id, product_id) AS rn
    FROM sales s
  ) t WHERE rn = 1
),
tagged AS (
  SELECT
    CASE WHEN sale_date >= '2026-10-01' AND sale_date < '2026-11-01' THEN 'October 2026'
         WHEN sale_date >= '2026-11-01' AND sale_date < '2026-12-01' THEN 'November 2026'
         ELSE 'Other' END AS month_label,
    quantity * unit_price AS line_gross,
    discount_amount,
    refund_amount,
    quantity * unit_price - discount_amount - refund_amount AS line_net,
    sale_date
  FROM dedup
)
SELECT
  month_label,
  ROUND(SUM(line_gross), 2) AS total_gross,
  ROUND(SUM(discount_amount), 2) AS total_discount,
  ROUND(SUM(refund_amount), 2) AS total_refund,
  ROUND(SUM(line_net), 2) AS total_net,
  COUNT(DISTINCT sale_date) AS distinct_days,
  ROUND(SUM(line_net) / COUNT(DISTINCT sale_date), 2) AS net_per_present_day,
  ROUND(SUM(line_net) / 31, 2) AS net_per_calendar_31,
  ROUND(SUM(line_net) / 30, 2) AS net_per_calendar_30
FROM tagged
WHERE month_label IN ('October 2026','November 2026')
GROUP BY month_label
ORDER BY month_label
```

### E14: run_query (analyst)

- Purpose: Signed deltas Nov - Oct for gross, discount, refund, net, with identity check
- Row count: 1

```sql
WITH dedup AS (
  SELECT * FROM (
    SELECT s.*,
           ROW_NUMBER() OVER (PARTITION BY sale_id ORDER BY order_id, product_id) AS rn
    FROM sales s
  ) t WHERE rn = 1
),
monthly AS (
  SELECT
    CASE WHEN sale_date >= '2026-10-01' AND sale_date < '2026-11-01' THEN 'Oct'
         ELSE 'Nov' END AS m,
    SUM(quantity * unit_price) AS gross,
    SUM(discount_amount) AS disc,
    SUM(refund_amount) AS ref,
    SUM(quantity * unit_price - discount_amount - refund_amount) AS net
  FROM dedup
  WHERE sale_date >= '2026-10-01' AND sale_date < '2026-12-01'
  GROUP BY 1
)
SELECT
  ROUND(nov.gross - oct.gross, 2) AS delta_gross,
  ROUND(nov.disc  - oct.disc, 2)  AS delta_discount,
  ROUND(nov.ref   - oct.ref, 2)   AS delta_refund,
  ROUND(nov.net   - oct.net, 2)   AS delta_net,
  ROUND((nov.gross - oct.gross) - (nov.disc - oct.disc) - (nov.ref - oct.ref), 2) AS delta_net_via_identity,
  ROUND((nov.net - oct.net) - ((nov.gross - oct.gross) - (nov.disc - oct.disc) - (nov.ref - oct.ref)), 2) AS identity_residual
FROM (SELECT * FROM monthly WHERE m='Nov') nov
CROSS JOIN (SELECT * FROM monthly WHERE m='Oct') oct
```

### E15: run_query (analyst)

- Purpose: Check for campaign/channel/promo-like text anywhere in data: search all VARCHAR columns in both tables
- Row count: 1

```sql
WITH all_values AS (
  SELECT 'sales.sale_id' AS src, sale_id AS v FROM sales
  UNION ALL SELECT 'sales.order_id', order_id FROM sales
  UNION ALL SELECT 'sales.product_id', product_id FROM sales
  UNION ALL SELECT 'sales.sale_date', sale_date::VARCHAR FROM sales
  UNION ALL SELECT 'products.product_id', product_id FROM products
  UNION ALL SELECT 'products.product_name', product_name FROM products
  UNION ALL SELECT 'products.category', category FROM products
)
SELECT
  COUNT(*) FILTER (
    WHERE v ILIKE '%campaign%' OR v ILIKE '%promo%' OR v ILIKE '%ad%'
       OR v ILIKE '%channel%' OR v ILIKE '%coupon%' OR v ILIKE '%code%'
       OR v ILIKE '%source%' OR v ILIKE '%medium%' OR v ILIKE '%attribution%'
  ) AS matching_rows,
  COUNT(*) AS total_rows_scanned
FROM all_values
```

### E16: run_query (analyst)

- Purpose: Check distinct discount/refund values for any campaign-code-like patterns
- Row count: 1

```sql
SELECT
  COUNT(DISTINCT discount_amount) AS distinct_discounts,
  MIN(discount_amount) AS min_disc, MAX(discount_amount) AS max_disc,
  COUNT(DISTINCT refund_amount) AS distinct_refunds,
  MIN(refund_amount) AS min_ref, MAX(refund_amount) AS max_ref
FROM sales
```

### E17: run_query (analyst)

- Purpose: Check date coverage: min and max sale_date in the (deduped) dataset
- Row count: 1

```sql
SELECT MIN(sale_date) AS min_date, MAX(sale_date) AS max_date
FROM (
  SELECT sale_date, ROW_NUMBER() OVER (PARTITION BY sale_id) AS rn
  FROM sales
) t WHERE rn = 1
```

### E18: run_query (analyst)

- Purpose: Which Nov 2026 dates are present in the data
- Row count: 28

```sql
SELECT DISTINCT sale_date
FROM (
  SELECT sale_date, ROW_NUMBER() OVER (PARTITION BY sale_id) AS rn
  FROM sales
) t
WHERE rn = 1 AND sale_date >= '2026-11-01' AND sale_date < '2026-12-01'
ORDER BY sale_date
```

### E19: run_query (critic)

- Purpose: Recompute Oct/Nov gross, discount, refund, net and distinct days after dedup to verify C1, C2, C3
- Row count: 2

```sql
WITH d AS (
  SELECT sale_date, quantity, unit_price, discount_amount, refund_amount,
         ROW_NUMBER() OVER (PARTITION BY sale_id ORDER BY sale_id, order_id) rn
  FROM sales
)
SELECT
  CASE WHEN sale_date < '2026-11-01' THEN 'Oct' ELSE 'Nov' END m,
  COUNT(*) lines,
  SUM(quantity*unit_price) gross,
  SUM(discount_amount) disc,
  SUM(refund_amount) ref,
  SUM(quantity*unit_price - discount_amount - refund_amount) net,
  COUNT(DISTINCT sale_date) ndays
FROM d
WHERE rn=1 AND sale_date >= '2026-10-01' AND sale_date < '2026-12-01'
GROUP BY 1
```

### E20: run_query (critic)

- Purpose: Verify S0110 rows are exact duplicates and that removing the extra row reduces gross by 240.00 (C6)
- Row count: 1

```sql
SELECT
  (SELECT COUNT(*) FROM (SELECT DISTINCT sale_id FROM sales) t) AS distinct_ids,
  (SELECT COUNT(*) FROM sales) AS total_rows,
  (SELECT COUNT(*) FROM sales WHERE sale_id='S0110') AS s0110_rows,
  (SELECT COUNT(*) FROM (SELECT DISTINCT quantity, unit_price, discount_amount, refund_amount, order_id, product_id, sale_date FROM sales WHERE sale_id='S0110') t) AS s0110_distinct_lines,
  (SELECT 4*60.0) AS removed_gross
```
