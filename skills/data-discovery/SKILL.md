---
name: data-discovery
description: Learn the tables, columns, grain and keys before querying.
---
# Data discovery

Work in this order and do not guess names.

1. List the tables and read their descriptions.
2. Get the schema of each table you may need. Read column descriptions: they define units, whether an amount is per unit or per line, and how values are recorded.
3. Sample a few rows to see real formats (dates, categories, empty values).

Before writing an analysis query, establish:

- **Grain:** what one row represents (for example one order line).
- **Keys:** identify the columns that should uniquely identify a row. For a single key, count missing keys with `COUNT(*) - COUNT(key)` and extra occurrences of non-null keys with `COUNT(key) - COUNT(DISTINCT key)`. Inspect repeated rows before deciding how to treat them.
- **Joins:** the join key must be unique on the lookup side. Compare row counts before and after the join.
- **Coverage:** minimum and maximum date. The last date shows where records end; a day without records does not establish missing data.
- **Missing values:** count nulls in the columns you aggregate or group by.

Query habits:

- Aggregate in SQL. Returned rows are truncated, so never total rows by reading them.
- Select only the columns you need.
- Give each query a purpose that states what it tests.
- If a query fails, read the error, check the schema and correct the query.
