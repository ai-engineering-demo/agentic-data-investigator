---
name: evidence-validation
description: Independently check claims against their evidence before they are reported.
---
# Evidence validation

Judge each claim against the evidence it cites, not against its wording.

Check:

- **Numbers:** recompute the key values with your own query, written differently from the original one. Recompute differences, percentages and shares.
- **Metric definition:** the right columns, deductions and units, and per-line versus per-unit amounts.
- **Duplicates:** compare total rows with distinct business keys in the periods and groups used.
- **Period filters:** correct boundaries that include each period's last day, no overlap, comparable periods. A day without records does not make a period incomplete.
- **Joins:** fan-out (more rows after the join) or rows lost by an inner join.
- **Completeness:** parts of a decomposition add up to the total; no important driver was left untested.
- **Support:** every number appears in, or follows from, the cited evidence.
- **Causal language:** observational data shows contributions and associations, not causes.

You have few queries: spend them on the numbers the conclusion depends on.

Verdict:

- `accept`: key numbers reproduce and claims are supported.
- `revise`: the direction holds but a number, definition or wording needs a fix.
- `reject`: a main conclusion is wrong or unsupported.

For every issue name the claim, the problem and the evidence IDs, so that it can be acted on.
