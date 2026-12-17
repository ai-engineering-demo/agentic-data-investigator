---
name: revenue-investigation
description: Define revenue metrics, compare periods and decompose a change in net revenue.
---
# Revenue investigation

**Definitions.** Confirm them against the column descriptions and state them with the results.

- Gross revenue = quantity × unit price, before deductions.
- Net revenue = gross revenue − discounts − refunds.

Check whether discount and refund amounts are per unit or per line.

**Compare equal periods.** Use explicit start (inclusive) and end (exclusive) dates. Check that both periods are fully covered by the data. If their lengths differ, say so and also give per-day values.

**Avoid double counting.** Check repeated business keys before summing. When identical rows represent one record at the documented grain, keep exactly one copy for primary figures and derived comparisons. Verify that each group of n copies loses only n − 1 rows. Report how many rows you removed and the effect on totals. Investigate conflicting rows separately. Aggregate before joining when a join could multiply rows.

**Decompose the change in net revenue (Δnet = later − earlier).**

Δnet = Δgross − Δdiscount − Δrefund.

Then split Δgross into:

- **Volume:** change in units or order lines, valued at the earlier average price.
- **Price:** sum each product's price change × its later units. Unchanged product prices give zero even when the overall average price changes.
- **Mix:** the effect of shifting product shares, Δgross − volume − price.

Analyst: return signed effects and their sum as SQL columns. Round only at the end. If product prices cannot be compared, combine price and mix as Δgross − volume.

Report only effects returned by a successful query. Cite its ID and preserve the signs. If only totals are available, report totals and flag the missing split. State the method and any remainder.

For each part give the amount and, when Δnet is nonzero, its share of Δnet. Test several candidate drivers, including ones that turn out small or move the opposite way. Break the change down by a dimension such as category when the total may hide different behaviour.

**Wording.** These are contributing factors in observational data. Do not say that one of them caused the change in customer behaviour.
