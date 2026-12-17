# Investigation report

- Question: Are there duplicated sales records, and how do they affect October revenue?
- Status: complete
- Stop reason: submitted

## Assumptions

- October = the only October in the data, 2026-10-01 (inclusive) to 2026-11-01 (exclusive); year not assumed, taken from the data's coverage.
- Net revenue = gross revenue (quantity x unit price) minus discounts minus refunds; discounts and refunds are per line, not per unit (confirmed from column descriptions).
- Identical rows sharing the business key sale_id at the documented per-line grain are treated as duplicates; one row per identical group is kept for primary figures.

## Metric definitions

- Gross revenue: Sum of quantity x unit price over sales rows, before deductions.
- Net revenue: Gross revenue minus discounts minus refunds (discounts/refunds are per line).
- Duplicate: Two or more rows with the same business key sale_id that are identical across all columns; one copy is kept per identical group (n-1 of n copies dropped). Conflicting groups (same key, differing columns) are not auto-dropped.

## Findings

- The sales table (one row per order line, business key sale_id, EUR) has exactly 1 duplicated business key: sale_id S0110 appears twice, identical across all columns (order O0073, product P02, 2026-10-23, qty 4, price 60.00, discount 0, refund 0). No conflicting (differing) duplicate groups exist.: 1 extra rows [E5, E6, E7]
- Original October 2026 figures over all 151 rows: gross revenue 10527.00 EUR, discounts 406.60 EUR, refunds 236.00 EUR, net revenue 9884.40 EUR.: 9884.4 EUR [E9]
- Deduplicated October 2026 figures (150 rows after dropping the 1 identical extra row): gross 10287.00 EUR, discounts 406.60 EUR, refunds 236.00 EUR, net revenue 9644.40 EUR (primary figure).: 9644.4 EUR [E9]
- Effect of the duplicate on October 2026 revenue: original minus deduplicated = +240.00 EUR gross and +240.00 EUR net (qty 4 x price 60.00); discounts and refunds unaffected (0.00). The duplicate inflates original net revenue by 240.00 EUR (2.49% of the deduplicated net).: 240.0 EUR [E7, E9]

## Hypotheses

- supported: The inflated October net revenue is associated with an identical duplicated order line (S0110) counted twice rather than with pricing, volume or discounting; this is a contributing factor in the data, not a behavioural cause. [E6, E7, E9]
- rejected: Duplicate groups with conflicting (differing) column values would require judgment-based resolution and could change the net figure; this is rejected as a driver because no conflicting groups exist in October. [E6, E9]

## Data quality

- 1 duplicate row (identical copy of sale_id S0110) in October 2026; 0 conflicting groups. (effect: Original October gross and net revenue are overstated by 240.00 EUR; primary (deduplicated) net revenue is 9644.40 EUR.) [E6, E7, E9]
- A final null/uniqueness baseline query on sale_id could not be run (Analyst tool-call limit); duplicate detection relied on GROUP BY sale_id HAVING COUNT(*)>1 over all 289 rows, so a null sale_id group would not have surfaced as a duplicated key. (effect: Residual uncertainty: null sale_id rows, if any, were not examined; no evidence of them in the returned findings.) [E6]

## Critic verdicts

- Review 1: accept

## Limitations

- Only one October period exists in the data (2026-10-01 to 2026-11-01 exclusive); November 2026 rows (through 2026-11-29) are outside the analysed window.
- A null sale_id uniqueness baseline could not be verified within the delegation budget.

## Open questions

- Whether null sale_id rows exist and whether they should be treated as additional duplicate candidates.

## Run counters

- Delegation rounds (calls to the Analyst): 1
- LLM calls (model requests, retries included): 17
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

- Purpose: Confirm date coverage and October window presence
- Row count: 1

```sql
SELECT MIN(sale_date) AS min_date, MAX(sale_date) AS max_date, COUNT(*) AS rows_total,
       SUM(CASE WHEN sale_date >= DATE '2026-10-01' AND sale_date < DATE '2026-11-01' THEN 1 ELSE 0 END) AS oct_rows,
       SUM(CASE WHEN sale_date >= DATE '2026-11-01' AND sale_date < DATE '2026-12-01' THEN 1 ELSE 0 END) AS nov_rows,
       MIN(CASE WHEN sale_date >= DATE '2026-10-01' AND sale_date < DATE '2026-11-01' THEN sale_date ELSE NULL END) AS oct_min,
       MAX(CASE WHEN sale_date >= DATE '2026-10-01' AND sale_date < DATE '2026-11-01' THEN sale_date ELSE NULL END) AS oct_max,
       COUNT(DISTINCT CASE WHEN sale_date >= DATE '2026-10-01' AND sale_date < DATE '2026-11-01' THEN sale_date END) AS oct_distinct_days
FROM sales
```

### E6: run_query (analyst)

- Purpose: Count duplicate sale_id groups and split into true duplicates vs conflicting
- Row count: 1

```sql
WITH g AS (
  SELECT sale_id,
         COUNT(*) AS n,
         COUNT(DISTINCT (order_id || '|' || product_id || '|' || sale_date || '|' || CAST(quantity AS VARCHAR) || '|' || CAST(unit_price AS VARCHAR) || '|' || CAST(discount_amount AS VARCHAR) || '|' || CAST(refund_amount AS VARCHAR))) AS d
  FROM sales GROUP BY sale_id HAVING COUNT(*) > 1
)
SELECT COUNT(*) AS dup_keys,
       SUM(n) AS rows_in_dup_groups,
       SUM(n - 1) AS extra_rows,
       SUM(CASE WHEN d = 1 THEN 1 ELSE 0 END) AS true_dup_groups,
       SUM(CASE WHEN d = 1 THEN n - 1 ELSE 0 END) AS true_dup_extras,
       SUM(CASE WHEN d > 1 THEN 1 ELSE 0 END) AS conflict_groups,
       SUM(CASE WHEN d > 1 THEN n ELSE 0 END) AS conflict_rows,
       SUM(CASE WHEN d > 1 THEN n - 1 ELSE 0 END) AS conflict_extras
FROM g
```

### E7: run_query (analyst)

- Purpose: Show the duplicate group example
- Row count: 2

```sql
SELECT sale_id, order_id, product_id, sale_date, quantity, unit_price, discount_amount, refund_amount
FROM sales WHERE sale_id IN (SELECT sale_id FROM sales GROUP BY sale_id HAVING COUNT(*) > 1)
ORDER BY sale_id, rowid
```

### E8: run_query (analyst)

- Purpose: Verify each duplicate group loses only n-1 rows
- Row count: 1

```sql
WITH g AS (
  SELECT sale_id, COUNT(*) AS n,
         COUNT(DISTINCT (order_id || '|' || product_id || '|' || sale_date || '|' || CAST(quantity AS VARCHAR) || '|' || CAST(unit_price AS VARCHAR) || '|' || CAST(discount_amount AS VARCHAR) || '|' || CAST(refund_amount AS VARCHAR))) AS d
  FROM sales GROUP BY sale_id HAVING COUNT(*) > 1
)
SELECT sale_id, n, d FROM g
```

### E9: run_query (analyst)

- Purpose: Compute gross/discount/refund/net for October original vs deduplicated (keep one per identical group)
- Row count: 2

```sql
SELECT 'original' AS basis,
       COUNT(*) AS rows,
       SUM(quantity * unit_price) AS gross,
       SUM(discount_amount) AS discount,
       SUM(refund_amount) AS refund,
       SUM(quantity * unit_price - discount_amount - refund_amount) AS net
FROM sales
WHERE sale_date >= DATE '2026-10-01' AND sale_date < DATE '2026-11-01'
UNION ALL
SELECT 'deduped_keep_one' AS basis,
       COUNT(*) AS rows,
       SUM(quantity * unit_price) AS gross,
       SUM(discount_amount) AS discount,
       SUM(refund_amount) AS refund,
       SUM(quantity * unit_price - discount_amount - refund_amount) AS net
FROM (
  SELECT sale_id, order_id, product_id, sale_date, quantity, unit_price, discount_amount, refund_amount,
         ROW_NUMBER() OVER (PARTITION BY sale_id ORDER BY sale_id) AS rn
  FROM sales
  WHERE sale_date >= DATE '2026-10-01' AND sale_date < DATE '2026-11-01'
) t
WHERE rn = 1
```

### E10: run_query (critic)

- Purpose: Independently recompute row counts, business-key cardinality and October totals (original basis)
- Row count: 1

```sql
SELECT COUNT(*) AS total_rows,
       COUNT(DISTINCT sale_id) AS distinct_keys,
       SUM(CASE WHEN sale_date >= DATE '2026-10-01' AND sale_date < DATE '2026-11-01' THEN 1 ELSE 0 END) AS oct_rows,
       SUM(CASE WHEN sale_date >= DATE '2026-10-01' AND sale_date < DATE '2026-11-01' THEN quantity * unit_price ELSE 0 END) AS oct_gross,
       SUM(CASE WHEN sale_date >= DATE '2026-10-01' AND sale_date < DATE '2026-11-01' THEN discount_amount ELSE 0 END) AS oct_disc,
       SUM(CASE WHEN sale_date >= DATE '2026-10-01' AND sale_date < DATE '2026-11-01' THEN refund_amount ELSE 0 END) AS oct_refund,
       SUM(CASE WHEN sale_date >= DATE '2026-10-01' AND sale_date < DATE '2026-11-01' THEN quantity * unit_price - discount_amount - refund_amount ELSE 0 END) AS oct_net
FROM sales
```

### E11: run_query (critic)

- Purpose: Recompute deduplicated October totals via group-by collapse instead of window function
- Row count: 1

```sql
SELECT COUNT(*) AS dedup_rows,
       SUM(quantity * unit_price) AS gross,
       SUM(discount_amount) AS discount,
       SUM(refund_amount) AS refund,
       SUM(quantity * unit_price - discount_amount - refund_amount) AS net
FROM (
  SELECT sale_id, order_id, product_id, sale_date, quantity, unit_price, discount_amount, refund_amount,
         MIN(rowid) AS min_rowid
  FROM sales
  WHERE sale_date >= DATE '2026-10-01' AND sale_date < DATE '2026-11-01'
  GROUP BY sale_id, order_id, product_id, sale_date, quantity, unit_price, discount_amount, refund_amount
) t
```

### E12: run_query (critic)

- Purpose: Confirm the duplicate S0110 joins to exactly one product with no fan-out or data loss
- Row count: 2

```sql
SELECT s.sale_id, s.order_id, s.product_id, p.product_name, p.category
FROM sales s LEFT JOIN products p ON p.product_id = s.product_id
WHERE s.sale_id = 'S0110'
```
