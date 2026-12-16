# Investigation report

- Question: Are there duplicated sales records, and how do they affect October revenue?
- Status: complete
- Stop reason: submitted

## Assumptions

- The sales table 'sales' is one row per order line, keyed by 'sale_id' (the documented grain).
- October = calendar month October 2026 (2026-10-01 inclusive to 2026-11-01 exclusive), which the data fully covers.
- Discount and refund amounts are per order line (not per unit), per the table documentation.
- Primary (deduplicated) figures keep exactly one copy per identical sale_id group and remove n-1; conflicting same-key rows, if any, would be handled separately (none were found).

## Metric definitions

- Gross revenue: SUM(quantity * unit_price) over order lines, before any deductions.
- Net revenue: Gross revenue - SUM(discounts) - SUM(refunds); discount and refund amounts are per order line.
- Duplicate (identical) row: A row sharing the same sale_id at the table grain and identical across all columns; keep one copy, remove n-1. Conflicting rows = same sale_id with differing values.

## Findings

- Duplicated sales records exist: exactly one group, sale_id S0110, on 2 rows identical across all columns; 1 row (n-1) to remove. No conflicting same-key rows were found.: 1 rows removed [E5, E6, E7]
- October has 151 order lines before deduplication and 150 after removing the identical duplicate.: 150 rows [E8]
- October gross revenue before removing the duplicate was 10527.00 EUR.: 10527.0 EUR [E8, E2]
- October gross revenue after removing the duplicate is 10287.00 EUR (deduplicated figure).: 10287.0 EUR [E8]
- October net revenue before removing the duplicate was 9884.40 EUR.: 9884.4 EUR [E8, E2]
- October net revenue after removing the duplicate is 9644.40 EUR (deduplicated figure).: 9644.4 EUR [E8]
- The duplicate inflated October gross revenue by 240.00 EUR (before minus after).: 240.0 EUR [E8]
- The duplicate inflated October net revenue by 240.00 EUR (the duplicated line had no discount or refund).: 240.0 EUR [E8, E7]
- The duplicate's effect equals 2.49% of the deduplicated October net revenue (derived ratio 240 / 9644.4).: 2.49 % [E8]
- The duplication is October-specific: the sole duplicate group is dated 2026-10-23, and the all-periods rows to remove total 1 (no duplicates in November).: 1 rows [E9, E10, E5]

## Hypotheses

- supported: Duplicated (identical) sales records contributed to an overstatement of October revenue; after removing them, October gross and net each fall by 240.00 EUR (~2.49% of deduplicated net). [E8, E7]
- rejected: Conflicting same-key rows (same sale_id with differing values) are a source of duplicate distortion. [E6]
- supported: The duplication is concentrated in / specific to October rather than spread across periods. [E9, E10, E5]

## Data quality

- One true-duplicate order line (sale_id S0110, identical across all columns, dated 2026-10-23) existed in the sales table. (effect: Before deduplication it overstated October gross revenue by 240.00 EUR and October net revenue by 240.00 EUR (~2.49% of deduplicated net). Deduplicated figures (gross 10287.00 EUR, net 9644.40 EUR, 150 lines) are the correct primary figures.) [E8, E7, E9]
- No null sale_id values and no conflicting same-key rows were found. (effect: No additional deduplication or conflict handling was needed; the single identical duplicate accounts for the full duplicate count.) [E5, E6]

## Critic verdicts

- Review 1: accept

## Limitations

- Figures rely on sale_id being the documented grain/identifier of the sales table.
- The 2.49% figure is a derived ratio (240 / 9644.4) computed from query-returned totals, not a value returned directly by a query.
- All-periods (October + November) gross/net revenue totals before and after deduplication were not queried due to the tool-call budget; the all-periods duplicate count (1) is confirmed via the key-uniqueness count and the single-group check.

## Open questions

- Why was sale_id S0110 inserted twice (e.g., a retry or double import on 2026-10-23)?

## Run counters

- Delegation rounds (calls to the Analyst): 1
- LLM calls (model requests, retries included): 21
- Tool calls (data tool calls by the workers): 13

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

- Purpose: Check date coverage and nulls in sale_id for the sales table
- Row count: 1

```sql
SELECT MIN(sale_date) AS min_date, MAX(sale_date) AS max_date, COUNT(*) AS total_rows, COUNT(*) - COUNT(sale_id) AS null_sale_id, COUNT(sale_id) - COUNT(DISTINCT sale_id) AS extra_sale_id FROM sales;
```

### E6: run_query (analyst)

- Purpose: Identify duplicate sale_id groups, their row counts, and how many distinct full-row variants each has
- Row count: 1

```sql
SELECT sale_id, COUNT(*) AS n_rows, COUNT(DISTINCT order_id) d_order, COUNT(DISTINCT product_id) d_prod, COUNT(DISTINCT sale_date) d_date, COUNT(DISTINCT quantity) d_qty, COUNT(DISTINCT unit_price) d_price, COUNT(DISTINCT discount_amount) d_disc, COUNT(DISTINCT refund_amount) d_ref, COUNT(DISTINCT (order_id, product_id, sale_date, quantity, unit_price, discount_amount, refund_amount)) AS d_full FROM sales GROUP BY sale_id HAVING COUNT(*) > 1;
```

### E7: run_query (analyst)

- Purpose: Show the duplicated S0110 rows in full
- Row count: 2

```sql
SELECT * FROM sales WHERE sale_id = 'S0110';
```

### E8: run_query (analyst)

- Purpose: Compute October gross and net revenue before and after removing the identical S0110 duplicate
- Row count: 1

```sql
WITH dedup AS (SELECT sale_id, order_id, product_id, sale_date, quantity, unit_price, discount_amount, refund_amount, ROW_NUMBER() OVER (PARTITION BY sale_id ORDER BY sale_id) AS rn FROM sales) SELECT SUM(CASE WHEN sale_date BETWEEN DATE '2026-10-01' AND DATE '2026-10-31' THEN 1 ELSE 0 END) AS oct_rows_before, SUM(CASE WHEN sale_date BETWEEN DATE '2026-10-01' AND DATE '2026-10-31' AND rn = 1 THEN 1 ELSE 0 END) AS oct_rows_after, SUM(CASE WHEN sale_date BETWEEN DATE '2026-10-01' AND DATE '2026-10-31' THEN quantity*unit_price ELSE 0 END) AS oct_gross_before, SUM(CASE WHEN sale_date BETWEEN DATE '2026-10-01' AND DATE '2026-10-31' AND rn = 1 THEN quantity*unit_price ELSE 0 END) AS oct_gross_after, SUM(CASE WHEN sale_date BETWEEN DATE '2026-10-01' AND DATE '2026-10-31' THEN quantity*unit_price - discount_amount - refund_amount ELSE 0 END) AS oct_net_before, SUM(CASE WHEN sale_date BETWEEN DATE '2026-10-01' AND DATE '2026-10-31' AND rn = 1 THEN quantity*unit_price - discount_amount - refund_amount ELSE 0 END) AS oct_net_after FROM dedup;
```

### E9: run_query (analyst)

- Purpose: Confirm the only duplicate row's period so we can state duplication is October-only
- Row count: 1

```sql
WITH c AS (SELECT sale_id, COUNT(*) n FROM sales GROUP BY sale_id HAVING COUNT(*)>1), d AS (SELECT sale_date FROM sales s JOIN c ON c.sale_id = s.sale_id) SELECT sale_date, COUNT(*) AS rows_in_dup_group FROM d GROUP BY sale_date;
```

### E10: run_query (analyst)

- Purpose: Verify that the S0110 sale_id is globally unique (no duplicate elsewhere in November)
- Row count: 1

```sql
SELECT sale_date, COUNT(*) AS n FROM sales WHERE sale_id='S0110' GROUP BY sale_date;
```

### E11: run_query (critic)

- Purpose: Independently recompute October rows and gross/net revenue before and after dedup using a different query formulation
- Row count: 1

```sql
SELECT
  COUNT(*) AS oct_rows_before,
  SUM(quantity*unit_price) AS oct_gross_before,
  SUM(quantity*unit_price - discount_amount - refund_amount) AS oct_net_before,
  COUNT(DISTINCT sale_id) AS oct_rows_after,
  SUM(CASE WHEN rn = 1 THEN quantity*unit_price ELSE 0 END) AS oct_gross_after,
  SUM(CASE WHEN rn = 1 THEN quantity*unit_price - discount_amount - refund_amount ELSE 0 END) AS oct_net_after
FROM (
  SELECT sale_id, quantity, unit_price, discount_amount, refund_amount,
         ROW_NUMBER() OVER (PARTITION BY sale_id ORDER BY sale_id) AS rn
  FROM sales
  WHERE sale_date >= DATE '2026-10-01' AND sale_date < DATE '2026-11-01'
) t;
```

### E12: run_query (critic)

- Purpose: Verify total rows, date coverage, null and duplicate sale_id counts
- Row count: 1

```sql
SELECT COUNT(*) AS total_rows, MIN(sale_date) AS min_d, MAX(sale_date) AS max_d,
       SUM(CASE WHEN sale_id IS NULL THEN 1 ELSE 0 END) AS null_ids,
       COUNT(DISTINCT sale_id) AS distinct_ids,
       COUNT(*) - COUNT(DISTINCT sale_id) AS extra_occurrences
FROM sales;
```
