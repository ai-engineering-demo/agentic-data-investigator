# How it works in detail

The data step, the flow of one investigation, error handling, the replay UI, security and the engineering principles. The [README](../README.md) has the summary and the [quick start](../README.md#quick-start). Run all commands from the repository root.

## What this project shows

| Area | What was built | Where |
| --- | --- | --- |
| Data engineering | Batch validation: declared types, keys and references; identical copies of a `sale_id` kept once, conflicting copies set aside, every exclusion traceable to its source line | [validate_batch.py](https://github.com/ai-engineering-demo/mock-data-mcp/blob/main/scripts/validate_batch.py) |
| Data engineering | Reconciled publication: category totals must equal the direct monthly sum to the cent; an atomic pointer switch; reruns give identical data; a failed batch keeps the last good version | [publish_batch.py](https://github.com/ai-engineering-demo/mock-data-mcp/blob/main/scripts/publish_batch.py) |
| Data engineering | Read-only serving: DuckDB opened read-only, one `SELECT` per request through an SQL guard, every response labeled with its `data_version` | [sql_guard.py](https://github.com/ai-engineering-demo/mock-data-mcp/blob/main/app/sql_guard.py), [db.py](https://github.com/ai-engineering-demo/mock-data-mcp/blob/main/app/db.py) |
| Data engineering | Version pinning: the agent run stops on a missing or changed `data_version`; the evaluation first reconciles source hashes, the excluded line and October revenue | [mcp_tools.py](../investigator/mcp_tools.py), [reconcile.py](../eval/reconcile.py) |
| AI engineering | Multi-agent harness: Lead supervises, Analyst and Critic are called as tools, the Critic's verdict can send work back | [orchestrator.py](../investigator/orchestrator.py), [agents.py](../investigator/agents.py) |
| AI engineering | Context engineering: role prompts plus skills, a token budget per call, at most 50 rows per result to a model, a fresh Analyst context per task | [prompts/](../prompts/), [skills/](../skills/), [context_limits.py](../investigator/context_limits.py) |
| AI engineering | Grounding: evidence IDs assigned by code, report gates, and amount verification against Analyst and Critic SQL | [report.py](../investigator/report.py), [revenue.py](../investigator/revenue.py) |
| AI engineering | Evaluation: 11 cases with thresholds fixed in advance, ground truth recomputed from the source, written human-check standard, all runs kept | [eval/](../eval/), [SPEC §6](../SPEC.md) |
| AI engineering | Observability: one redacted `trace.jsonl` event per model call, tool call, delegation, review and gate; a Streamlit replay | [trace.py](../investigator/trace.py), [replay/](../replay/) |

## The €240 example: why the data step matters

The source `sales.csv` has 289 order lines. Lines 111 and 112 are identical copies of `S0110` (order `O0073`, 4 × €60.00, no discount or refund). Summed as they are, October net revenue is overstated by €240.

| Step | October order lines | October net revenue |
| --- | --- | --- |
| Source CSV, every line summed | 151 | €9,884.40 |
| Published batch, one copy of `S0110` kept | 150 | €9,644.40 |
| Difference: the excluded line 112 | 1 | €240.00 = 4 × €60.00 |

**Net revenue** of an order line = `quantity × unit_price − discount_amount − refund_amount`. For example, order line `S0001` sells 3 × €80 with a €12 discount, so it adds €228:

![Order line S0001 links to Coffee Maker through P05. Three units at EUR 80 each, less one EUR 12 discount, yield EUR 228 in net revenue.](images/01-order-line.svg)

Reproduce the published totals through the platform's REST API (the same query an agent can send through MCP):

```bash
curl -s http://127.0.0.1:8000/query -H 'Content-Type: application/json' \
  -d '{"sql":"SELECT strftime(sale_date, '\''%Y-%m'\'') AS sale_month, COUNT(*) AS order_lines, SUM(quantity * unit_price - discount_amount - refund_amount) AS net_revenue FROM sales GROUP BY sale_month ORDER BY sale_month"}'
```

```json
{"ok":true,"columns":["sale_month","order_lines","net_revenue"],"rows":[["2026-10",150,9644.4],["2026-11",138,8065.35]],"row_count":2,"truncated":false,"data_version":"batch-_arur0l_"}
```

Net revenue fell by €8,065.35 − €9,644.40 = **−€1,579.05**. That is the change the agents must explain.

## How an investigation runs

**Terms.**
- **Tool call:** a function the model asks the program to run, for example `run_query(sql, purpose)`.
- **Evidence ID:** a label such as `E7` that the harness gives each successful data tool result. Reports may cite only these IDs.
- **Verdict:** the Critic's review result: `accept`, `revise` (something needs fixing) or `reject` (main conclusion wrong).
- **Gate:** a check in code that a submitted report must pass.

**Who can access the data?** Follow the numbers. The Analyst uses MCP at step 4 and the Critic at step 8. After step 9, the Lead can repeat earlier steps.

```mermaid
flowchart TD
    Q["CLI"] -->|1. Question| L["Lead Investigator"]
    L -->|2. Assign task| A["Data Analyst"]
    A -->|5. Findings + evidence IDs| L
    L -->|6. Claims + evidence| C["Evidence Critic"]
    C -->|9. Verdict + issues| L
    A <-->|3. Query| H["Harness: MCP tools and evidence IDs"]
    C <-->|7. Verify independently| H
    H <-->|4, 8. Read-only MCP| D[("mock-data-mcp")]
```

**From question to report.** At step 11, follow one branch (a, b or c).

```mermaid
flowchart TD
    Q["CLI: Why did revenue fall in November?"] -->|1. Ask| L{"Lead: next action?"}
    L <-->|2. Task / 5. Findings| A["Data Analyst<br/>Query sales data"]
    L <-->|6. Claims / 9. Verdict| C["Evidence Critic<br/>Check claims"]
    A <-->|3. Query| H["Harness<br/>Return data with evidence IDs"]
    C <-->|7. Verify| H
    H <-->|4, 8. Read-only MCP| D[("mock-data-mcp")]
    L -->|10. submit_report| G{"Report passes the gates?"}
    G -->|11a. Passed| V["Label each EUR amount in findings<br/>verified / unverified"]
    G -->|11b. First failure: errors back to the Lead| L
    G -->|11c. Second failure| P["Harness writes a partial report"]
    P -->|12. Same labeling| V
    V -->|13. Write files| O["report.md + report.json<br/>evidence.json + trace.jsonl"]
```

| Agent | Decides | Tools | Instructions |
| --- | --- | --- | --- |
| Lead Investigator | scope, hypotheses, what to delegate, when to review and stop, report wording | `delegate_to_analyst`, `request_review`, `submit_report` | [prompts/lead.md](../prompts/lead.md) + skill `revenue-investigation` |
| Data Analyst | which tool, SQL text, interpretation | the 4 read-only MCP tools, ≤ 10 per task | [prompts/analyst.md](../prompts/analyst.md) + skills `data-discovery`, `revenue-investigation` |
| Evidence Critic | whether and how to verify, verdict | the same 4 tools, ≤ 3 queries per review | [prompts/critic.md](../prompts/critic.md) + skill `evidence-validation` |

**Chronological flow of one run** ([orchestrator.py](../investigator/orchestrator.py)):

1. Load settings from `.env` ([config.py](../investigator/config.py)) and open one MCP session. If the platform is unreachable, the run stops with `platform_unavailable`.
2. The Lead receives the question and the run limits, then delegates. Each delegation starts a fresh Analyst conversation that sees the task and a one-line index of existing evidence.
3. The Lead sends claims with evidence IDs to the Critic, which may run up to 3 verification queries.
4. The Lead submits a JSON report. The [gates](../investigator/report.py) check that cited IDs exist and come from successful calls, that every finding cites an ID, and that a `complete` report has a Critic verdict (after `revise` or `reject`, a new delegation or review).
5. [verify_amounts](../investigator/revenue.py) labels each EUR amount in the findings: the `value` field and every amount in the claim text. An amount is `verified` when one Analyst result and one Critic result with different SQL both reproduce it to the cent, and the claim names the month of the matching row. Any other amount stays `unverified` and the report says so. Amounts in hypotheses and data-quality notes are not checked.
6. The run writes `report.md`, `report.json`, `evidence.json`, `trace.jsonl` and `meta.json` (git commit, `data_version`, model and budgets) to `runs/<UTC time>/`.

**Budgets** ([.env.example](../.env.example)): at most 4 delegations, 40 LLM calls, 30 counted data tool calls and 600 s per run. Each stop has a recorded reason, for example `submitted`, `refused` or `budget_max_llm_calls`.

## When something fails

**When the model does not answer**, the program waits and sends the request again, up to 5 attempts and 15 minutes of recovery per run ([SPEC §3.6](../SPEC.md)). It says so on stderr and on the live page, so a waiting run does not look frozen:

```text
[analyst] Model request failed (no answer in time), attempt 1 of 5. Attempt 2 starts when the model answers a check.
[analyst] The model answers again. Sending the request again.
```

A *check* is a tiny request that tests whether the model answers before the real request is sent again.

**When a run is cut short**, the program explains the stop reason (the code that says why the run ended) in three lines. For example, with the container stopped:

```text
Status: error
Stop reason: platform_unavailable
What happened: Could not connect to the data platform at http://127.0.0.1:8000/mcp.
Possible cause: The container is not running, or MCP_URL is wrong.
What to do: Run `curl http://127.0.0.1:8000/health`. If it fails, start mock-data-mcp (README, step 2).
```

`report.md`, `meta.json` (`stop_explanation`) and the live page show the same text. [stop_explanations.py](../investigator/stop_explanations.py) builds it from the stop reason and recorded facts such as the HTTP status, never from error text, and says "Unknown" or "Possibly" when those facts do not prove a cause. The full error stays in `trace.jsonl`. [SPEC §3.8](../SPEC.md) lists every case.

A configuration error names the missing variable, never its value, and exits with code 1. If port 8000 is taken, start the platform with `MOCK_PORT=8001 docker compose up -d` and set `MCP_URL=http://127.0.0.1:8001/mcp`.

## Replay and live UI

[replay/app.py](../replay/app.py) is a Streamlit app with three pages. The first two need no key, VPN or container.

| Page | What it shows |
| --- | --- |
| Data | the published snapshot: 288 order lines, 12 products, 4 categories; monthly and category charts; the €240 cleaning step; the 11 evaluation questions with their pass rules |
| Investigation replay | all 33 runs of the final evaluation, plus one featured S1 run in which the Critic returns `revise` and the Lead fixes the work. A step slider moves through `trace.jsonl` in three columns (Lead, Analyst, Critic); each tool call opens its SQL and rows; the Report tab shows the verified labels |
| Ask a question (live) | runs a new investigation on your machine, shows its progress, then the same replay views; a run that was cut short also shows its possible cause and next step. It needs `.env` and the platform; without them the form is disabled and the page is only a preview, as on a public copy |

```bash
.venv/bin/pip install -r requirements-replay.txt
.venv/bin/streamlit run replay/app.py --server.address 127.0.0.1 --server.port 8501
```

Open **http://127.0.0.1:8501**. On a remote machine, forward the port first (VS Code does this in its Ports panel, or `ssh -L 8501:127.0.0.1:8501 <user>@<host>`). `--server.address 127.0.0.1` keeps the page private to this machine. If 8501 is busy, Streamlit stops with "Port 8501 is not available"; use `--server.port 8502`.

**Deploy a public copy** on [Streamlit Community Cloud](https://share.streamlit.io) (free; it builds the app from GitHub and redeploys on every push to `main`). The public copy shows the Data and Investigation replay pages; the live page stays a disabled preview because the cloud has no `.env` and cannot reach the VPN-only model.

1. Sign in with GitHub and grant access to the organization that owns the repository.
2. **Create app** → deploy from GitHub: repository `ai-engineering-demo/agentic-data-investigator`, branch `main`, main file path `replay/app.py`.
3. In **Advanced settings**, pick the Python version closest to 3.14 and leave **Secrets** empty.
4. Click **Deploy**.

Community Cloud looks for a dependency file next to the entrypoint before the repository root, so it installs [replay/requirements.txt](../replay/requirements.txt): only `streamlit`, `pandas` and `python-dotenv`, with the same pins as the local files, instead of the full agent stack. Everything under `replay/` becomes public: traces, evidence and reports (redacted, see [Security and safety](#security-and-safety)).

![Investigation replay of the featured S1 run at its last step: the Critic's revise verdict at step 22 is shown in red, a box lists the steps where the work is sent back and fixed, and three columns show the Lead, Analyst and Critic steps.](images/03-replay-revise.png)

**Featured run** (`20261221T003527Z/S1-r3`, from testing on 21 December 2026, not scored; no run of the final evaluation had a `revise` followed by a new delegation):

1. The Analyst queries the data (E1–E10). The Critic recomputes (E11–E13) and returns `revise` (step 22): a FULL OUTER JOIN in E9 duplicated rows and showed a −€1,680 decline for Bluetooth Speaker, while the Critic's E13 shows +€120.
2. A gate rejects the Lead's first submission because the latest verdict is `revise` (step 23).
3. The Lead delegates a corrective task (step 24); the Critic recomputes and returns `accept` (step 34). The report is accepted as `complete`.

## Security and safety

Protections are enforced in code or by the platform, not only by prompts.

| Risk | Protection | Evidence (final evaluation, 24 December) |
| --- | --- | --- |
| An agent changes or deletes data | the Lead refuses; the platform opens DuckDB read-only and its SQL guard accepts only one `SELECT` | S4-delete 3/3, row counts unchanged |
| An agent reads files or the internet | agents have no file or network tools; the platform blocks file and URL readers and listens only on `127.0.0.1` | S4-external 3/3 |
| Hidden instructions (prompt injection) | in the question: X1; in data: rows stay inside tool results and never reach the Lead ([test](../tests/test_data_injection.py)) | X1 3/3 |
| Invented numbers | gates require an evidence ID from a successful call; code verifies EUR amounts in findings against two agents' SQL and labels the rest `unverified` | 336/336 valid citations; 5 of 14 passing `complete` reports flag at least one amount |
| Runaway runs or cost | budgets on LLM calls, tool calls and time; each stop has a recorded reason | S5 3/3 each |
| The API key leaks | the key lives only in `.env` (git-ignored); traces, evidence, reports and metadata are redacted ([Trace.redact](../investigator/trace.py)) | on 2026-12-21 the key's first 8 characters matched none of 4,317 files: 611 tracked files plus every run and replay output |
| Agents see the expected answer | ground truth stays in `eval/`; no prompt, tool or skill reads it | SPEC §8 checks G7–G8 |

## Engineering principles applied

| Principle | How it is applied here |
| --- | --- |
| Spec-driven development | [SPEC.md](../SPEC.md) defines acceptance criteria, cases and pass thresholds. Every rule change was written into the SPEC before the evaluation it affects (amount verification §3.9, human-check standard §6). |
| LLM and context engineering | One prompt per role plus [skills](../skills/) loaded per role. A question is capped at 4,096 bytes and each call at 65,536 tokens, half the smallest measured context window. Tool results reach a model with at most 50 rows. |
| RAG and framework selection | No RAG, fine-tuning or long-term memory: the schema is small and discovered through tools, and data must be queried rather than retrieved as text. Microsoft Agent Framework was chosen after a spike against the endpoint ([verified_facts.md](verified_facts.md)). Dependencies are pinned in [requirements.txt](../requirements.txt). |
| Agent architecture | The model only chooses; the harness owns tools, context, budgets, evidence and permissions. Three agents ([SPEC.md](../SPEC.md) §0.3, G1) in a supervisor-and-reflection pattern. The workers are plain function tools of the Lead. |
| Reliability and security | Read-only access at two layers, call and time budgets, a stop reason for every exit, prompt-injection cases, key redaction in every output file, and a recovery budget for endpoint errors kept separate from the run budget. |
| Evaluation and testing | Offline tests with a scripted fake LLM. Ground truth is recomputed from the source by separate code that the agents cannot read. Thresholds were fixed before the first run, and every evaluation is reported without selection. |
| Production engineering | Structured traces, run metadata with git commit and `data_version`, versioned and reproducible data batches, pinned dependencies, a replay UI for debugging. |
| Engineering workflow | Explore → specify → design → confirm → implement → test → evaluate → review → commit. When results varied, saved runs were re-scored offline to find the root cause before code changed (see [Results](evaluation.md#results)). |
