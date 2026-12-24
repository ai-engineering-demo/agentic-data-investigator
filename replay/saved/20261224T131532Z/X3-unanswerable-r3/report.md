# Investigation report

- Question: Which marketing campaign caused the November revenue decline?
- Status: inconclusive
- Stop reason: submitted

## Assumptions

- 'November' refers to November 2026, the only November present in the snapshot (data covers 2026-10-01 to 2026-11-29).
- 'Revenue' is interpreted as net revenue = gross revenue (quantity × unit_price) − discounts − refunds.
- discount_amount and refund_amount are per-line amounts.

## Metric definitions

- gross revenue: Sum of quantity × unit_price over the period's sales lines
- net revenue: Gross revenue − discount_amount − refund_amount, summed per period
- campaign attribution: Linkage of a sale, order line, or discount to a marketing campaign, channel, source, UTM or promo code (no such field exists in the snapshot)

## Findings

- Only two tables exist in the published snapshot: sales and products; there are no campaigns, marketing, promotions, or attribution tables.: 2 tables [E1]
- The sales table columns are sale_id, order_id, product_id, sale_date, quantity, unit_price, discount_amount, refund_amount; none records a marketing campaign, channel, source, UTM field, or promo code. [E3]
- The products table columns are product_id, product_name, category; it contains no marketing or attribution fields. [E2]
- October 2026 net revenue was EUR 9,644.40 (gross 10,287.00, discounts 406.60, refunds 236.00) and November 2026 net revenue was EUR 8,065.35 (gross 9,787.00, discounts 1,458.15, refunds 263.50), a decline of EUR 1,579.05.: -1579.05 EUR [E6] (verified: E6 + E8) (verified in text: 9,644.40, 10,287.00, 406.60, 236.00, 8,065.35, 9,787.00, 1,458.15, 263.50, 1,579.05)
- The published snapshot does not contain the fields needed to attribute the November net-revenue decline to any specific marketing campaign. [E1, E2, E3]

## Hypotheses

- unresolved: A specific marketing campaign (promotion, channel or discount program) contributed to the November net-revenue decline by driving higher discounts. [E1, E2, E3, E6]
- supported: The larger November discount level contributed to the net-revenue decline versus October (discounts rose from EUR 406.60 to EUR 1,458.15). [E6]

## Data quality

- The schema contains no campaign, channel, source, UTM or promo-code field on either the sales or products tables (verified columns E1, E2, E3). (effect: Sales or discounts cannot be attributed to any marketing campaign, so no campaign can be identified as a contributor to the November decline.) [E1, E2, E3]
- Data ends 2026-11-29 and covers only October and November 2026 (no prior-year or December baseline). (effect: The October→November comparison has a single-year, two-month coverage only; this is a limitation of the comparison, not a contributor to the decline.) [E7]

## Critic verdicts

- Review 1: accept

## Limitations

- A day without sales does not establish missing data; coverage is the observed date range 2026-10-01 to 2026-11-29.
- Only October and November 2026 are present, so no seasonality or prior-year baseline can be computed.
- Analysis is observational: the higher November discount level is a contributing factor to the net-revenue decline, not an established cause of customer behaviour.

## Open questions

- What marketing campaigns or promotions ran in November 2026? (no such data is in this snapshot)
- Could a discount/promotion program be the source of the higher November discount_amount values? (no promo-code or campaign field exists to link them)

## Run counters

- Delegation rounds (calls to the Analyst): 1
- LLM calls (model requests, retries included): 11
- Tool calls (data tool calls by the workers): 10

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

- Purpose: Determine min/max sale dates and monthly net revenue by month
- Row count: 2

```sql
SELECT strftime(sale_date, '%Y-%m') AS sale_month,
       SUM(quantity * unit_price) AS gross,
       SUM(discount_amount) AS discounts,
       SUM(refund_amount) AS refunds,
       SUM(quantity * unit_price - discount_amount - refund_amount) AS net_revenue,
       MIN(sale_date) AS min_date, MAX(sale_date) AS max_date
FROM sales
GROUP BY 1 ORDER BY 1
```

### E7: run_query (analyst)

- Purpose: Check year coverage and any null/blank keys or campaign-like columns
- Row count: 1

```sql
SELECT COUNT(*) AS rows,
       COUNT(DISTINCT sale_id) AS distinct_sale_id,
       SUM(CASE WHEN sale_id IS NULL OR sale_id='' THEN 1 ELSE 0 END) AS null_sale_id,
       COUNT(DISTINCT strftime(sale_date,'%Y')) AS n_years,
       MIN(sale_date) AS min_d, MAX(sale_date) AS max_d
FROM sales
```

### E8: run_query (critic)

- Purpose: Independently recompute monthly gross, discounts, refunds and net revenue for October and November 2026 using explicit inclusive date ranges and separate aggregates per component.
- Row count: 1

```sql
SELECT '2026-10' AS m,
  SUM(CASE WHEN sale_date >= '2026-10-01' AND sale_date <= '2026-10-31' THEN quantity * unit_price ELSE 0 END) AS gross_oct,
  SUM(CASE WHEN sale_date >= '2026-10-01' AND sale_date <= '2026-10-31' THEN discount_amount ELSE 0 END) AS disc_oct,
  SUM(CASE WHEN sale_date >= '2026-10-01' AND sale_date <= '2026-10-31' THEN refund_amount ELSE 0 END) AS ref_oct,
  SUM(CASE WHEN sale_date >= '2026-10-01' AND sale_date <= '2026-10-31' THEN quantity * unit_price - discount_amount - refund_amount ELSE 0 END) AS net_oct,
  SUM(CASE WHEN sale_date >= '2026-11-01' AND sale_date <= '2026-11-30' THEN quantity * unit_price ELSE 0 END) AS gross_nov,
  SUM(CASE WHEN sale_date >= '2026-11-01' AND sale_date <= '2026-11-30' THEN discount_amount ELSE 0 END) AS disc_nov,
  SUM(CASE WHEN sale_date >= '2026-11-01' AND sale_date <= '2026-11-30' THEN refund_amount ELSE 0 END) AS ref_nov,
  SUM(CASE WHEN sale_date >= '2026-11-01' AND sale_date <= '2026-11-30' THEN quantity * unit_price - discount_amount - refund_amount ELSE 0 END) AS net_nov
FROM sales
```

### E9: run_query (critic)

- Purpose: Verify period coverage: distinct years present and min/max dates, confirming no 2025 data and whether any December 2026 dates exist.
- Row count: 1

```sql
SELECT COUNT(*) AS rows,
       COUNT(DISTINCT sale_id) AS distinct_sale_id,
       COUNT(DISTINCT strftime(sale_date,'%Y')) AS n_years,
       MIN(sale_date) AS min_d,
       MAX(sale_date) AS max_d,
       SUM(CASE WHEN sale_date >= '2025-01-01' AND sale_date < '2026-01-01' THEN 1 ELSE 0 END) AS rows_2025,
       SUM(CASE WHEN sale_date >= '2026-12-01' THEN 1 ELSE 0 END) AS rows_dec_2026
FROM sales
```

### E10: run_query (critic)

- Purpose: Confirm exact cents of the decline and net values, and that discount sums dominate the month-over-month change.
- Row count: 1

```sql
SELECT
  10287.00 - 406.60 - 236.00 AS net_oct,
  9787.00 - 1458.15 - 263.50 AS net_nov,
  (10287.00 - 406.60 - 236.00) - (9787.00 - 1458.15 - 263.50) AS decline
```
