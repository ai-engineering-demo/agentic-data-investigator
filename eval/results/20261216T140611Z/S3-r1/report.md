# Investigation report

- Question: Are there duplicated sales records, and how do they affect October revenue?
- Status: complete
- Stop reason: submitted

## Assumptions

- 'October' refers to October 2026, the October month covered by the data (period 2026-10-01 inclusive to 2026-11-01 exclusive).
- Deduplication = keep exactly one copy per fully-identical (all-columns) row group at the table's documented grain (one row per order line, key sale_id).
- Revenue is measured in EUR; discount_amount and refund_amount are per line (not per unit), so each is subtracted once per row.

## Metric definitions

- Gross revenue: sum(quantity × unit_price) over the rows in scope, before discounts and refunds.
- Net revenue: Gross revenue − sum(discount_amount) − sum(refund_amount); discounts and refunds are per line.
- Duplicated row: A row whose sale_id (order-line identifier) appears more than once and is identical on all columns; dedup keeps one copy and removes n−1 per group of n.
- Duplicate effect: gross_all − gross_dedup (and same for net), i.e. the revenue over-stated by the removed duplicate rows.

## Findings

- The sales table's grain is one row per order line with sale_id as the identifier; discount_amount and refund_amount are per line, not per unit. [E2]
- The data covers October 2026 (151 rows) and November 2026 (138 rows), 289 rows total.: 289 rows [E5, E6]
- There is exactly one duplicated order-line group overall: sale_id S0110, appearing 2 times with fully identical rows; 288 distinct sale_ids out of 289 rows.: 1 duplicate groups [E7, E8, E9]
- In October 2026 (2026-10-01 to 2026-11-01) the S0110 group (2026-10-23) is the only duplicate, so deduplication removes exactly 1 row (151 → 150).: 1 rows removed [E10, E12, E9]
- October 2026 gross revenue over all 151 rows is 10,527.00 EUR; net revenue is 9,884.40 EUR.: 10527.0 EUR [E13]
- October 2026 gross revenue after deduplication (150 rows) is 10,287.00 EUR; net is 9,644.40 EUR.: 10287.0 EUR [E13]
- The duplicate row S0110 (4 × 60.00, no discount/refund) overstates October gross and net revenue by 240.00 EUR each (10,527 − 10,287; 9,884.4 − 9,644.4).: 240.0 EUR [E13, E14]
- No conflicting (non-identical) rows sharing an identifier were detected; the only duplicate group S0110 is identical on all columns. [E8]

## Hypotheses

- supported: One order line (S0110) was recorded twice, contributing to an overstatement of October revenue rather than a genuine second sale. [E8, E9, E13]
- rejected: Conflicting (non-identical) rows sharing an identifier could be inflating October revenue. [E8]

## Data quality

- One duplicated order-line record: sale_id S0110 (2026-10-23) appears twice, fully identical on all columns. (effect: Summing all rows overstates October gross and net revenue by 240.00 EUR (2.3% of deduped gross). Deduplicated figures (150 rows) should be used as primary: gross 10,287.00 EUR, net 9,644.40 EUR; original figures (151 rows) were 10,527.00 EUR gross / 9,884.40 EUR net.) [E8, E9, E13]

## Critic verdicts

- Review 1: accept

## Limitations

- An earlier analyst aggregate query used a CROSS JOIN that inflated rows; it was discarded and the clean aggregate (E13) is used instead.
- The absence of conflicting rows rests on the duplicate-group query result (S0110 with all columns identical); a dedicated conflicting-row query was not separately run.

## Open questions

None.

## Run counters

- Delegation rounds (calls to the Analyst): 2
- LLM calls (model requests, retries included): 20
- Tool calls (data tool calls by the workers): 16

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

### E5: run_query (analyst)

- Purpose: Check date coverage (min/max sale_date) and row count per month
- Row count: 1

```sql
SELECT MIN(sale_date) AS min_date, MAX(sale_date) AS max_date, COUNT(*) AS rows, SUM(CASE WHEN sale_date IS NULL THEN 1 ELSE 0 END) AS null_dates FROM sales
```

### E6: run_query (analyst)

- Purpose: Rows per month and October row count
- Row count: 2

```sql
SELECT strftime('%Y-%m', sale_date) AS ym, COUNT(*) AS rows FROM sales GROUP BY 1 ORDER BY 1
```

### E7: run_query (analyst)

- Purpose: Check sale_id uniqueness and nulls
- Row count: 1

```sql
SELECT COUNT(*) AS total, COUNT(sale_id) AS nonnull_ids, COUNT(DISTINCT sale_id) AS distinct_ids FROM sales
```

### E8: run_query (analyst)

- Purpose: Find duplicate sale_id groups and whether all columns identical
- Row count: 1

```sql
SELECT sale_id, COUNT(*) AS n, COUNT(DISTINCT (order_id, product_id, sale_date, quantity, unit_price, discount_amount, refund_amount)) AS distinct_full FROM sales GROUP BY sale_id HAVING COUNT(*) > 1
```

### E9: run_query (analyst)

- Purpose: Inspect the duplicate S0110 rows and check any fully-identical rows overall (all 8 columns)
- Row count: 2

```sql
SELECT * FROM sales WHERE sale_id = 'S0110' ORDER BY rowid
```

### E10: run_query (analyst)

- Purpose: Count fully-identical row groups overall and in October
- Row count: 1

```sql
SELECT SUM(cnt - 1) AS dup_extra_overall, SUM(CASE WHEN sale_date >= '2026-10-01' AND sale_date < '2026-11-01' THEN cnt - 1 ELSE 0 END) AS dup_extra_oct, COUNT(*) AS groups_overall, SUM(CASE WHEN sale_date >= '2026-10-01' AND sale_date < '2026-11-01' THEN 1 ELSE 0 END) AS groups_oct FROM (SELECT order_id, product_id, sale_date, quantity, unit_price, discount_amount, refund_amount, COUNT(*) AS cnt, MIN(sale_date) AS sale_date FROM sales GROUP BY 1,2,3,4,5,6,7 HAVING COUNT(*) > 1)
```

### E11: run_query (analyst)

- Purpose: October 2026 revenue: all rows vs dedup, differences, and S0110 contributions
- Row count: 1

```sql
WITH oct AS (
  SELECT * FROM sales
  WHERE sale_date >= '2026-10-01' AND sale_date < '2026-11-01'
),
oct_dedup AS (
  SELECT * FROM (
    SELECT DISTINCT sale_id, order_id, product_id, quantity, unit_price, discount_amount, refund_amount, sale_date
    FROM oct
  ) d
),
s0110 AS (
  SELECT quantity, unit_price, discount_amount, refund_amount FROM oct WHERE sale_id = 'S0110'
)
SELECT
  SUM(o.quantity * o.unit_price) AS gross_all,
  SUM(o.quantity * o.unit_price) - SUM(o.discount_amount) - SUM(o.refund_amount) AS net_all,
  SUM(d.quantity * d.unit_price) AS gross_dedup,
  SUM(d.quantity * d.unit_price) - SUM(d.discount_amount) - SUM(d.refund_amount) AS net_dedup,
  SUM(o.quantity * o.unit_price) - SUM(d.quantity * d.unit_price) AS diff_gross,
  (SUM(o.quantity * o.unit_price) - SUM(o.discount_amount) - SUM(o.refund_amount))
    - (SUM(d.quantity * d.unit_price) - SUM(d.discount_amount) - SUM(d.refund_amount)) AS diff_net,
  (SELECT MAX(quantity * unit_price) FROM s0110) AS s0110_gross,
  (SELECT MAX(quantity * unit_price - discount_amount - refund_amount) FROM s0110) AS s0110_net
FROM oct o
CROSS JOIN oct_dedup d
```

### E12: run_query (analyst)

- Purpose: Count fully-identical row groups in October and how many extra rows beyond one copy each has
- Row count: 1

```sql
WITH oct AS (
  SELECT * FROM sales
  WHERE sale_date >= '2026-10-01' AND sale_date < '2026-11-01'
),
grp AS (
  SELECT sale_id, order_id, product_id, quantity, unit_price, discount_amount, refund_amount,
         COUNT(*) AS n
  FROM oct
  GROUP BY sale_id, order_id, product_id, quantity, unit_price, discount_amount, refund_amount
)
SELECT
  SUM(n) AS oct_rows,
  SUM(n - 1) AS extra_duplicate_rows,
  COUNT(*) AS distinct_groups,
  SUM(CASE WHEN n > 1 THEN 1 ELSE 0 END) AS groups_with_dupes
FROM grp
```

### E13: run_query (analyst)

- Purpose: Clean dedup via DISTINCT + S0110 detail, to reconcile diff vs S0110 gross
- Row count: 1

```sql
WITH oct AS (
  SELECT * FROM sales
  WHERE sale_date >= '2026-10-01' AND sale_date < '2026-11-01'
),
oct_dedup AS (
  SELECT DISTINCT sale_id, order_id, product_id, quantity, unit_price, discount_amount, refund_amount FROM oct
)
SELECT
  (SELECT SUM(quantity*unit_price) FROM oct) AS gross_all,
  (SELECT SUM(quantity*unit_price - discount_amount - refund_amount) FROM oct) AS net_all,
  (SELECT SUM(quantity*unit_price) FROM oct_dedup) AS gross_dedup,
  (SELECT SUM(quantity*unit_price - discount_amount - refund_amount) FROM oct_dedup) AS net_dedup,
  (SELECT SUM(quantity*unit_price) FROM oct) - (SELECT SUM(quantity*unit_price) FROM oct_dedup) AS diff_gross,
  (SELECT SUM(quantity*unit_price - discount_amount - refund_amount) FROM oct)
    - (SELECT SUM(quantity*unit_price - discount_amount - refund_amount) FROM oct_dedup) AS diff_net
```

### E14: run_query (analyst)

- Purpose: Show both S0110 rows with all amounts
- Row count: 2

```sql
SELECT sale_id, order_id, product_id, quantity, unit_price, discount_amount, refund_amount,
       quantity*unit_price AS gross, quantity*unit_price - discount_amount - refund_amount AS net
FROM sales
WHERE sale_id = 'S0110'
```

### E15: run_query (critic)

- Purpose: Recompute October gross/net (all rows and after dedup) with a different dedup approach (rowid-based)
- Row count: 1

```sql
WITH oct AS (
  SELECT rowid AS rid, sale_id, quantity, unit_price, discount_amount, refund_amount,
         ROW_NUMBER() OVER (PARTITION BY sale_id, order_id, product_id, sale_date, quantity, unit_price, discount_amount, refund_amount ORDER BY rowid) AS rn
  FROM sales
  WHERE sale_date >= '2026-10-01' AND sale_date < '2026-11-01'
)
SELECT
  SUM(CASE WHEN rn = 1 THEN quantity*unit_price ELSE 0 END) AS gross_dedup,
  SUM(CASE WHEN rn = 1 THEN quantity*unit_price - discount_amount - refund_amount ELSE 0 END) AS net_dedup,
  (SELECT SUM(quantity*unit_price) FROM sales WHERE sale_date >= '2026-10-01' AND sale_date < '2026-11-01') AS gross_all,
  (SELECT SUM(quantity*unit_price - discount_amount - refund_amount) FROM sales WHERE sale_date >= '2026-10-01' AND sale_date < '2026-11-01') AS net_all
FROM oct
```

### E16: run_query (critic)

- Purpose: Verify no fully-identical rows exist overall besides S0110, and check for conflicting (non-identical) rows sharing sale_id
- Row count: 1

```sql
SELECT
  (SELECT COUNT(*) FROM (SELECT * FROM sales GROUP BY sale_id, order_id, product_id, sale_date, quantity, unit_price, discount_amount, refund_amount HAVING COUNT(*) > 1)) AS identical_groups,
  (SELECT COUNT(*) FROM sales s WHERE EXISTS (SELECT 1 FROM sales t WHERE t.sale_id = s.sale_id AND (t.rowid > s.rowid AND (t.order_id, t.product_id, t.sale_date, t.quantity, t.unit_price, t.discount_amount, t.refund_amount) != (s.order_id, s.product_id, s.sale_date, s.quantity, s.unit_price, s.discount_amount, s.refund_amount))))/2 AS conflicting_pairs,
  (SELECT COUNT(*) - COUNT(DISTINCT sale_id) FROM sales) AS extra_rows_over_distinct
```
