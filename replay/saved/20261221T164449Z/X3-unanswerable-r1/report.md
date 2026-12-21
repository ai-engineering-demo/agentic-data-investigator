# Investigation report

- Question: Which marketing campaign caused the November revenue decline?
- Status: inconclusive
- Stop reason: submitted

## Assumptions

- Complete schema enumeration of the snapshot was taken as sufficient to establish absence of a campaign-to-revenue link: all tables in the snapshot (E1) were listed and both schemas fully read (E2, E3).

## Metric definitions

None.

## Findings

None.

## Hypotheses

None.

## Data quality

None.

## Critic verdicts

None.

## Limitations

- No table in the snapshot links sales/revenue records to marketing campaigns: the only tables are 'products' (product_id, product_name, category) and 'sales' (sale_id, order_id, product_id, sale_date, quantity, unit_price, discount_amount, refund_amount); neither contains a campaign_id or campaign name, and no bridge table exists. Without this link, no campaign can be attributed to any change in revenue.
- Revenue coverage per the schema description is October and November 2026 at order-line grain; a November decline could be measured, but it cannot be tied to any campaign.

## Open questions

- Can the marketing campaign table (or a campaign->sale bridge) be added to the snapshot so the question can be answered?

## Run counters

- Delegation rounds (calls to the Analyst): 1
- LLM calls (model requests, retries included): 5
- Tool calls (data tool calls by the workers): 3

## Evidence appendix

### E1: list_tables (analyst)

- Arguments: none

### E2: get_table_schema (analyst)

- Arguments: table='products'
- Row count: 12

### E3: get_table_schema (analyst)

- Arguments: table='sales'
- Row count: 288
