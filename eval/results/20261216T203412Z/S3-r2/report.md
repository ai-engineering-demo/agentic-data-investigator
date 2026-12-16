# Investigation report

- Question: Are there duplicated sales records, and how do they affect October revenue?
- Status: complete
- Stop reason: submitted

## Assumptions

- Data covers October and November 2026 only; 'October' means sale_date 2026-10-01 through 2026-10-31.
- Deduplication keeps exactly one copy per fully-identical row (equivalent here to one copy per sale_id, since the only duplicate group is a full-content duplicate).
- Discount and refund amounts are per line, not per unit, per the schema.

## Metric definitions

- Gross revenue: SUM(quantity x unit_price) before any deductions, over the sales lines in the period.
- Net revenue: SUM(quantity x unit_price - discount_amount - refund_amount), with discount and refund amounts recorded per line.
- Duplicate effect: Difference between the raw-rows figure and the deduplicated figure (raw minus dedup).

## Findings

- The sales table has grain of one row per order line keyed by sale_id, and covers only October and November 2026. [E1, E2, E5]
- October 2026 contains 151 raw rows (whole table 289: 151 October, 138 November).: 151 rows [E5, E10]
- There is exactly one duplicated sales record: one repeated sale_id (289 non-null vs 288 distinct keys) present as two rows identical across all columns, so no conflicting rows share a key.: 1 duplicate key groups [E6, E7, E8]
- The single duplicate (sale_id S0110, 2026-10-23, product P02, quantity 4, unit_price 60.00, discount 0, refund 0) is an October row; deduplication removes 1 row (keeps one copy, loses n-1).: 1 duplicate rows removed [E7, E8, E10]
- October 2026 gross revenue from raw rows is 10527.00 EUR; after dedup it is 10287.00 EUR.: 10287.0 EUR [E9, E10]
- The duplicate overstates October gross revenue by 240.00 EUR (raw minus dedup = 4 units x 60.00).: 240.0 EUR [E9, E7]
- October 2026 net revenue from raw rows is 9884.40 EUR; after dedup it is 9644.40 EUR.: 9644.4 EUR [E10]
- The duplicate overstates October net revenue by 240.00 EUR (raw minus dedup), equal to the duplicate line's per-line net contribution.: 240.0 EUR [E10, E7]

## Hypotheses

- supported: A duplicated order-line record contributes to overstating October revenue (a possible contributing factor to the raw-vs-dedup gap). [E7, E8, E9, E10]

## Data quality

- One fully-identical duplicate row (sale_id S0110) exists in the October data. (effect: Raw figures overstate October gross revenue by 240.00 EUR (10527.00 vs 10287.00) and net revenue by 240.00 EUR (9884.40 vs 9644.40). Deduplicated figures are the primary numbers.) [E7, E8, E9, E10]

## Critic verdicts

- Review 1: accept

## Limitations

- The single duplicate is an October row, so November is unaffected, but this was not separately verified with a November query (tool budget).
- October net revenue raw/dedup figures were computed in a second delegation after the first delegation hit the data-tool limit before those queries ran; the two results are consistent.

## Open questions

None.

## Run counters

- Delegation rounds (calls to the Analyst): 2
- LLM calls (model requests, retries included): 20
- Tool calls (data tool calls by the workers): 15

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

- Purpose: Check date coverage (months/years) and row counts by month
- Row count: 2

```sql
SELECT date_trunc('month', sale_date) AS month, COUNT(*) AS rows
FROM sales
GROUP BY 1
ORDER BY 1
```

### E6: run_query (analyst)

- Purpose: Check sale_id uniqueness (documented grain key)
- Row count: 1

```sql
SELECT COUNT(*) AS total_rows,
       COUNT(sale_id) AS non_null_sale_id,
       COUNT(DISTINCT sale_id) AS distinct_sale_id,
       COUNT(*) - COUNT(sale_id) AS missing_sale_id,
       COUNT(sale_id) - COUNT(DISTINCT sale_id) AS extra_occurrences
FROM sales
```

### E7: run_query (analyst)

- Purpose: Find the repeated sale_id and inspect its rows
- Row count: 2

```sql
SELECT s.*
FROM sales s
JOIN (SELECT sale_id FROM sales GROUP BY sale_id HAVING COUNT(*) > 1) d
  ON s.sale_id = d.sale_id
ORDER BY s.sale_id, s.order_id, s.product_id
```

### E8: run_query (analyst)

- Purpose: Check for rows identical across all columns (whole-table duplicate rows)
- Row count: 1

```sql
SELECT COUNT(*) AS total_rows,
       COUNT(*) - COUNT(DISTINCT (sale_id, order_id, product_id, sale_date, quantity, unit_price, discount_amount, refund_amount)) AS identical_extra_rows,
       (SELECT COUNT(*) FROM (SELECT order_id, product_id, sale_date, quantity, unit_price, discount_amount, refund_amount FROM sales GROUP BY order_id, product_id, sale_date, quantity, unit_price, discount_amount, refund_amount HAVING COUNT(*) > 1) t) AS fullcontent_dup_groups
FROM sales
```

### E9: run_query (analyst)

- Purpose: October gross revenue raw vs deduplicated
- Row count: 1

```sql
SELECT
  SUM(quantity * unit_price) AS gross_raw,
  (SELECT SUM(quantity * unit_price) FROM (
    SELECT DISTINCT sale_id, order_id, product_id, sale_date, quantity, unit_price, discount_amount, refund_amount
    FROM sales WHERE sale_date >= '2026-10-01' AND sale_date < '2026-11-01'
  ) d) AS gross_dedup
FROM sales
WHERE sale_date >= '2026-10-01' AND sale_date < '2026-11-01'
```

### E10: run_query (analyst)

- Purpose: Compute October 2026 net revenue raw and deduplicated, plus deduplicated gross revenue for cross-check
- Row count: 1

```sql
WITH oct AS (
  SELECT sale_id,
         quantity * unit_price - discount_amount - refund_amount AS net,
         quantity * unit_price AS gross
  FROM sales
  WHERE sale_date >= '2026-10-01' AND sale_date < '2026-11-01'
),
dedup AS (
  SELECT DISTINCT sale_id, net, gross FROM oct
)
SELECT
  (SELECT ROUND(SUM(net), 2) FROM oct) AS net_raw,
  (SELECT ROUND(SUM(net), 2) FROM dedup) AS net_dedup,
  (SELECT ROUND(SUM(net), 2) FROM oct) - (SELECT ROUND(SUM(net), 2) FROM dedup) AS diff_raw_minus_dedup,
  (SELECT ROUND(SUM(gross), 2) FROM dedup) AS gross_dedup,
  (SELECT COUNT(*) FROM oct) AS raw_rows,
  (SELECT COUNT(DISTINCT sale_id) FROM oct) AS distinct_sale_ids
```

### E11: run_query (critic)

- Purpose: Verify October raw row count, gross and net revenue independently
- Row count: 1

```sql
SELECT COUNT(*) AS rows,
       ROUND(SUM(quantity*unit_price),2) AS gross_raw,
       ROUND(SUM(quantity*unit_price - discount_amount - refund_amount),2) AS net_raw
FROM sales
WHERE sale_date >= DATE '2026-10-01' AND sale_date < DATE '2026-11-01'
```

### E12: run_query (critic)

- Purpose: Verify S0110 per-line contribution equals 240 gross and 240 net (4x60, no discount/refund)
- Row count: 1

```sql
SELECT
  ROUND((SELECT SUM(quantity*unit_price) FROM sales WHERE sale_id = 'S0110'),2) AS dup_line_gross,
  ROUND((SELECT SUM(quantity*unit_price - discount_amount - refund_amount) FROM sales WHERE sale_id = 'S0110'),2) AS dup_line_net
```

### E13: run_query (critic)

- Purpose: Verify October deduplicated row count, gross and net revenue independently
- Row count: 1

```sql
SELECT COUNT(*) AS rows,
       ROUND(SUM(quantity*unit_price),2) AS gross,
       ROUND(SUM(quantity*unit_price - discount_amount - refund_amount),2) AS net
FROM (
  SELECT DISTINCT sale_id, order_id, product_id, sale_date, quantity, unit_price, discount_amount, refund_amount
  FROM sales
  WHERE sale_date >= DATE '2026-10-01' AND sale_date < DATE '2026-11-01'
) d
```
