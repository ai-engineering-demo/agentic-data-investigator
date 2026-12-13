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

**Avoid double counting.** Check for repeated business keys before summing. Aggregate before joining when a join could multiply rows. If you remove records, report how many and the effect on each total.

**Decompose the change in net revenue (Δnet = later − earlier).**

Δnet = Δgross − Δdiscount − Δrefund.

Then split Δgross into:

- **Volume:** change in units or order lines, valued at the earlier average price.
- **Price:** change in price of the same products.
- **Mix:** shift between products or categories with different prices.

State which method you used. The parts should add up to Δnet; report any remainder.

For each part give the amount and, when Δnet is nonzero, its share of Δnet. Test several candidate drivers, including ones that turn out small or move the opposite way. Break the change down by a dimension such as category when the total may hide different behaviour.

**Wording.** These are contributing factors in observational data. Do not say that one of them caused the change in customer behaviour.
