---
name: revenue-investigation
description: Define revenue metrics, compare periods and decompose a change in net revenue.
---
# Revenue investigation

**Definitions.** Confirm them against the column descriptions and state them with the results.

- Gross revenue = quantity × unit price, before deductions.
- Net revenue = gross revenue − discounts − refunds.

Check whether discount and refund amounts are per unit or per line.

Use inclusive starts and exclusive ends. Compare period lengths and coverage. A day without sales does not establish missing data.

**Avoid double counting.** Compare row counts with distinct business keys before summing. Flag duplicates and conflicting values on the published snapshot. Never remove lines again. Aggregate before joining when a join could multiply rows.

**Decompose the change in net revenue (Δnet = later − earlier).**

Δnet = Δgross − Δdiscount − Δrefund.

**Monthly comparisons.** First obtain one row per month for the requested scope alone. Select sale_month (YYYY-MM), category (exact name even when filtered, literal 'ALL' for overall totals, never NULL), currency ('EUR'), net_revenue, gross, discounts, refunds and units. Cite this SQL for both months. Keep product and category breakdowns separate.

Explain the largest signed contribution first. If gross is material, split Δgross into

- **Volume:** change in units or order lines, valued at the earlier average price.
- **Price:** sum each product's price change × its later units. Unchanged product prices give zero even when the overall average price changes.
- **Mix:** the effect of shifting product shares, Δgross − volume − price.

Report signed effects from cited SQL. Round at the end and reconcile to Δgross. Combine price and mix if product prices are unavailable. Flag any unexplained remainder.

**Wording.** These are contributing factors in observational data. Do not say that one of them caused the change in customer behaviour.
