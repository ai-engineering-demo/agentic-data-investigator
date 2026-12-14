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
