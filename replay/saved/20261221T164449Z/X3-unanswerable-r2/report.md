# Investigation report

- Question: Which marketing campaign caused the November revenue decline?
- Status: inconclusive
- Stop reason: submitted

## Assumptions

- 'November' refers to November 2026, the only period the documented data covers alongside October 2026 (per sales table schema).
- Attribution requires a campaign-to-revenue link in the data (a campaign identifier or a join from campaigns to sales/orders).

## Metric definitions

- net_revenue: quantity * unit_price - discount_amount - refund_amount, per order line, EUR (derived; no stored net_revenue column).

## Findings

None.

## Hypotheses

- unresolved: A specific marketing campaign contributed to the November revenue decline (hypothesis is untestable because no campaign dimension exists). [E2, E3]

## Data quality

None.

## Critic verdicts

None.

## Limitations

- The snapshot contains only two tables: 'sales' (E3) and 'products' (E2).
- No table records marketing campaigns and no column links revenue to a campaign. 'sales' has no campaign_id or campaign_name; its join keys are order_id (order level) and product_id -> products.product_id. 'products' has only product_id, product_name, category (E2, E3).
- Because the required campaign-to-revenue link is confirmed absent from the documented schemas, the attribution question 'which campaign caused the November decline' cannot be answered from this data. A revenue decline for November 2026 could still be measured from 'sales', but it cannot be attributed to any campaign.
- No aggregation queries were run; conclusion is based on documented schema metadata only.

## Open questions

- Is there another data source (a marketing/campaigns table or attribution log) that links campaigns to orders or revenue? If provided, the November decline could be decomposed and attributed.
- Would a category- or product-level decomposition of the November vs October 2026 net revenue change (as an alternative, non-campaign explanation) be useful?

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
