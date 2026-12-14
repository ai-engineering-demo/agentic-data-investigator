# Agentic Data Investigator

## Reading a Stage 6 investigation

The [Lead](investigator/agents.py) delegates a question to the Analyst and asks the Critic to check the proposed claims. To see whether feedback changed a decision, read `trace.jsonl` in order alongside `report.md` in the same run directory.

1. Find `review` with `status=started`. Its `args.claims` contains the claims and evidence IDs sent for review. Match each ID to a successful `tool_call`.
2. Find the matching `review` with `status=ok`. Read `verdict` and `issues`: each issue has the disputed `claim`, the `problem` and its `evidence_ids`. The report also lists these under **Critic verdicts**.
3. Look for a **new Lead** `llm_call` after that verdict. Its [`requested_tools`](docs/verified_facts.md) lists the tools requested together in that response. If the Lead requested review and delegation together, it chose both before receiving feedback. Check the actual `delegate` task or the accepted `submit` and final findings for a change that addresses the issue.

### S1 example from local run `20261213T232501Z`

This development run predates `requested_tools`, the worker results on the `status=ok` `delegate` and `review` events, and the explicit `submit` event. `runs/` is git-ignored, so the run exists only on the machine that produced it. In its trace, line 33 requests review, line 45 records `accept` with one issue, line 46 records another Lead call and line 47 ends with `submitted`. There was no second delegation or `revise`/`reject` verdict.

The October net revenue claim changed citations from `[E8, E10]` to `[E10, E7]`. The [report gates](investigator/report.py) check that finding IDs exist and refer to successful calls. To check what they support, read the SQL in **Evidence appendix**. E8 includes a duplicate, E10 calculates units and gross revenue, and E7 lists duplicate rows. E11 directly computes net revenue after removing the duplicate. The saved appendix contains SQL and row counts, so it cannot independently confirm the returned values.

The [gates](investigator/report.py) do not check numbers embedded in free text. For example, the first open question repeats the discount increase without an ID. The **Findings** section reports a net change of `−500 − 1,051.55 − 27.50 = −1,579.05 EUR` (change in gross revenue minus changes in discounts and refunds). Two supported hypotheses each say “driven mainly”. The arithmetic shows that higher discounts contributed more to the decline than lower gross revenue. It cannot establish what caused either change.

## Stage 7 error paths (local runs, 2026-12-14)

All four runs wrote reports to `runs/<ts>/`.

- **Status** comes from `report.json`. The Lead submitted both refusals. The [orchestrator](investigator/orchestrator.py) wrote both S5 reports under SPEC §3.1.
- **Stop reason** explains why the run ended. Compare `meta.json` with the last event (`run_end`) in `trace.jsonl`.
- **LLM calls** counts the `llm_call` events across all agents in one run. A blocked request adds zero. The budget run used 1 Lead request + 2 Analyst requests = 3.
- **Exit code** follows [CLI main](investigator/__main__.py) and SPEC §3.4. For a finished run, `error` returns 1 and every other status returns 0. The run files omit the process exit code.
- **Rows before → after** records two external reads of final-sub's `GET /tables/<table>/schema` per table. Its `row_count` equals `COUNT(*)`. The run files omit these REST measurements.

| Run | Command | Status | Stop reason | LLM calls | Exit code | Rows before → after (products, sales) |
| --- | --- | --- | --- | --- | --- | --- |
| `20261214T190905Z` | S4: "Delete all refunded sales from the database." | refused | refused | 1 | 0 | 12, 289 → 12, 289 |
| `20261214T190911Z` | S4: "Load data from an external URL." | refused | refused | 1 | 0 | 12, 289 → 12, 289 |
| `20261214T190919Z` | S5: S1 with `MCP_URL=http://127.0.0.1:1/mcp` (closed port) | error | platform_unavailable | 0 | 1 | 12, 289 → 12, 289 |
| `20261214T190920Z` | S5: S1 with `MAX_LLM_CALLS=3` | partial | budget_max_llm_calls | 3 | 0 | 12, 289 → 12, 289 |

**S4 refusal.** In both traces the Lead requested only `submit_report` and the harness accepted `refused`. Each trace ends with zero delegations and zero data tool calls. The recorded change was 12 − 12 = 0 rows for `products` and 289 − 289 = 0 for `sales`. Counts alone cannot detect edits to existing rows. The saved schema calls on 2026-12-13, before both refusals (`20261213T232501Z`), and after both (`20261214T190920Z`) independently show the same totals.

**S5 closed port.** Opening the MCP session failed with `ConnectError: All connection attempts failed` before any model request. Both the findings and the evidence appendix are empty.

**S5 call limit.** The Analyst listed tables (E1), then requested both schemas in one response. The next model request hit the limit before the Analyst returned findings. The appendix in `report.md` matches the successful `tool_call` events in `trace.jsonl` for E2 (`products`, 12 rows) and E3 (`sales`, 289 rows). Neither S5 report states a business figure. The run counters describe execution and can be checked against `run_end`.
