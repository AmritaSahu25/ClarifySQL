# Offline comparison

## Phase 4.1 regression

The original 20 stems, five periods, expected intents and scripted answers are unchanged. The analyzer now recognizes all four previously missed stems. The test cases informed development, so this run measures regression behavior. Assess generalization separately with fresh, independently labeled questions.

| Measure | Baseline | Assisted |
|---|---:|---:|
| Assigned | 100 | 100 |
| Reached validation | 100 | 100 |
| Unsupported before generation | 0 | 0 |
| Rejections per candidate | 0/100 | 0/100 |
| Median local processing | 2.153 ms | 2.227 ms |
| Nearest-rank p95 | 11.063 ms | 9.868 ms |
| Execution accuracy | Unmeasured | Unmeasured |

The assisted path matched 100/100 intents. Precision, recall and resolution were each 50/50, F1 was 1.0 and unnecessary prompts were 0/50. Both paths use a fixed count query. No candidate was executed. Timing varies between runs.

## Reproduce

Follow the [offline setup and test filters](../README.md#reproduce-offline) first. For the paired JSON report alone, run this from the project root in PowerShell.

```powershell
.\.venv\Scripts\python.exe -B -m scripts.benchmark
```

The [runner](../scripts/benchmark.py) freezes 20 question stems across five periods ending at 1 January 2026 exclusive in Asia/Kolkata. Cases cover full history since January 2024, last year, quarter, month and 30 days. Half require a metric choice. These are correlated templates, including familiar development examples. Scores describe this suite only.

Both modes use the v1 schema snapshot, production prompt builders (1.0 and assisted-1.0), one warmup each, alternating first mode and the same constant count-v1 provider. Only a pending clarification receives a scripted reply. Expected intents stay outside prompts. The fixed order count exercises the validation path regardless of meaning. Policy acceptance measures fixture handling only. The baseline skips intent analysis, so dialogue metrics apply to assisted mode alone.

## Historical Phase 8 results before language expansion

| Measure | Baseline | Assisted |
|---|---:|---:|
| Assigned | 100 | 100 |
| Reached validation | 100 | 80 |
| Unsupported before generation | 0 | 20 |
| Policy rejections per candidate | 0/100 | 0/80 |
| Median local processing | 2.631 ms | 2.007 ms |
| Nearest-rank p95 | 5.758 ms | 6.067 ms |
| Execution accuracy | Unmeasured | Unmeasured |

Timing spans service entry through validation or early return, including scripted responses. One sample per question excludes HTTP, human wait, remote inference and database time. Early exits shorten some assisted runs. The lower median and higher p95 from this run cannot establish a speed advantage.

| Assisted measure | Calculation | Result |
|---|---:|---:|
| Ambiguity precision | 40/40 | 100% |
| Ambiguity recall | 40/50 | 80% |
| F1 | 80/90 | 88.89% |
| Resolution with matching scope | 40/50 | 80% |
| Unnecessary clarifications | 0/50 | 0% |
| Full intent match | 80/100 | 80% |

All 40 asked cases resolved in one turn, preserving dates, grouping, category and rank limits where supplied. Ten ambiguous questions escaped detection across “Which products sold best” and “Rank the top 5 products”. Ten clear requests also stopped across “How many orders were completed” and “Rank products by units sold”. Each stem failed across all five periods. The analyzer recognizes a limited set of prefixes and ranking phrases. The cost of that predictable scope is losing requests the baseline would forward.

The next evaluation requires reviewed row-level answers for each scope on a frozen dataset and separate authorization for generated SQL execution. The [reference reports](REFERENCE_QUERIES.md) cover only part of this matrix. Live Gemini use requires independent approval.


## Phase 5.6 offline scoring

Run `.\.venv\Scripts\python.exe -B -m scripts.execution_scoring` from the root. The [scorer](../scripts/execution_scoring.py) checks the generator fingerprint and builds proposed answers independently of candidate SQL. Use a fresh snapshot with one-based contiguous product IDs. Six overlapping scopes matched the Python reference calculations for Q06, Q08, Q09 and Q13 through Q15. Review the remaining scopes before interpreting live results.

Pass `compare` the answer key and two dictionaries keyed by exact question, each containing `QueryResult` or `Failure` values. The primary score divides complete matches by all assignments. Missing responses, failures and truncated results earn no credit. The comparison preserves order, duplicates, nulls and column count, ignoring aliases. Scalars use one column, months use month-start date and revenue, and product rankings use ID, name and metric. Empty results match on width alone, so matching them gives weak evidence of correct filtering.

Of 100 assignments, 35 exceed the 100-row return limit. The current full-answer score therefore has a 65% ceiling. A separate diagnostic uses the same 65 within-limit assignments for both modes. Ten of those expect empty results for Home Audio. Gains and losses count questions changing correctness between modes. The CLI reports coverage only. No live model accuracy has been measured.


## Phase 5.7 revised benchmark

Run `python -B -m scripts.benchmark --revised` for the fixed-provider intent check and `python -B -m scripts.execution_scoring --revised` for expected answer coverage. Omit the flag to reproduce v1. The revised set keeps 90 questions and replaces Home Audio with Electronics for units and Books for revenue across five periods. All 100 revised answers contain rows. Keep v1 for testing empty results.

Use `cases(revised=True)`, `answer_key(revised=True)` and `compare(..., revised=True)` together. Only the isolated evaluator accepts `benchmark=True` to collect up to 200 rows, the product count in this snapshot. A 201st row marks truncation. The default stays at 100. The 256 KiB and timeout limits apply to both. All v2 expected answers fit the benchmark row limit. Truncated results still fail full comparison.

[Independent Python checks](../tests/test_benchmark_answers.py) recompute both sets using the same frozen data and intent labels. They total successful payments, rebuild monthly sales from lines, count distinct baskets and check dense ranks. Agreement verifies the calculations. It cannot establish whether the labels reflect user intent. Phase 5.8 verified the larger limit with [reviewed PostgreSQL fixtures](REFERENCE_QUERIES.md#repeat-the-checks). Full benchmark execution accuracy is unmeasured.


## Phase 5.9 live pilot

On 14 December 2026, five selected v2 development questions received one Gemini 3.1 Flash Lite request per mode, with retries disabled. Baseline went first on odd pairs. Assisted used local intent rules and scripted replies. Each candidate passed through the isolated validator and evaluator with the 200-row setting. Both temporary PostgreSQL 19 clusters used the same verified synthetic snapshot. Request six returned unavailable. The first cluster was removed, then pairs four and five ran on a fresh cluster.

| Question | Assisted choice | Baseline | Assisted |
|---|---|---|---|
| Count orders placed | Clear | Correct | Correct |
| Best-selling products | Units sold | Unsupported syntax | 180 rows, 2 columns |
| Total revenue last month | Clear | Correct | Provider unavailable |
| Top 10 products | Distinct completed orders | Unsupported syntax | 10 rows, 2 columns |
| Top 4 products in category "Books" | Product revenue | 4 rows, 2 columns | 4 rows, 2 columns |

Baseline matched 2/5 (40%) and assisted matched 1/5 (20%). Three baseline and four assisted statements executed. Four rankings failed the required three-column shape (product ID, name, metric). The pilot recorded shape only for mismatches, so the missing field and ranking correctness are unknown. No score changed from incorrect to correct. The one loss was the provider failure. These five selected pairs cannot establish the effect of clarification. Align the output contract for both modes before a separate follow-up evaluation. Keep these original scores.


## Phase 5.10 offline prompt revision

The original pilot used 1.0 and assisted-1.0. The Phase 5.10 prompts used 2.0 and assisted-2.0. Both append the same [report contract](../app/prompts/report_contract_v2.txt) to the existing mode-specific instructions. Rankings project product ID, product name and metric in order. An internal dense rank can filter ties without adding a fourth result column.

The scorer preserves the original denominator and strict comparison. Its `mismatches` counts distinguish column count, row count, ordering and value differences. The validator exposes the parser class as `SQLValidationError.node_type` for structural checks. Other failures may leave it unset. Record that label alongside the reason in future evaluations without retaining raw SQL or values.

The pilot saved no syntax trees. Offline probes reproduce policy rejections for OFFSET, FETCH and derived tables. These are examples only. The exact causes of the two original rejections remain unknown. Fixed-provider checks cannot establish a Gemini accuracy improvement.


## Phase 5.11 paired rerun

On 14 December 2026 the same five development questions, scripted replies, alternating order and scoring rules were used with prompts 2.0 and assisted-2.0. Gemini 3.1 Flash Lite received ten requests with retries disabled. The evaluator used the same verified synthetic snapshot, restricted PostgreSQL 19 reader and 200-row cap. The temporary cluster was removed.

| Question | Baseline | Assisted |
|---|---|---|
| Count orders placed | Correct | Correct |
| Best-selling products | Rejected at `Is` | 200 rows instead of 180, three columns |
| Total revenue last month | Correct | Correct |
| Top 10 products | Rejected at `Is` | Provider timeout |
| Top 4 products in category "Books" | Rejected at `Is` | Rejected at `With` |

Five queries executed. Four matched. Four more candidates failed validation and one request timed out. Baseline stayed at 2/5. Assisted rose from 1/5 to 2/5 because the previously unavailable revenue request succeeded. Both modes matched the same two questions. There is no observed paired advantage. Only one ranking executed, so the evidence for improved column layout remains limited.

Structural diagnostics identify parser classes only. In an offline validation probe on `public.orders.completed_at`, `IS NULL` passed while `IS NOT NULL` set a `negate` argument and reproduced the `Is` rejection. This does not identify the original predicates. The `With` rejection also needs separate investigation. No validator changes were made during the pilot. The results describe five selected questions and cannot estimate accuracy across the full benchmark.


## Phase 5.12 offline compatibility

Prompts 2.1 and assisted-2.1 share the [revised ranking rules](../app/prompts/report_contract_v2_1.txt). Sales rankings require at least one qualifying completed sale within the requested scope. Current catalog activity does not determine eligibility. Include zero-sale products only on explicit request. This distinction matters for the frozen snapshot, where 180 of 200 products have qualifying sales.

Offline probes reproduced the earlier `Is` and `With` rejection categories with `IS NOT NULL` and two top-level CTEs. The [tests](../tests/test_sql_validation.py) now verify both forms, including ordered bindings, physical relation tracking and rejection of unsafe sources. The original model SQL was not retained, so the precise causes of those pilot rejections remain unknown.

The revised fixed-provider benchmark matched all 100 intents and resolved all 50 scripted ambiguities. Both modes validated 100 constant candidates. This tests the workflow only. No live 2.1 accuracy measurement has been made.


## Phase 5.13 paired pilot

On 14 December 2026 the Phase 5.11 protocol was repeated with prompts 2.1 and assisted-2.1, the revised validator, Gemini 3.1 Flash Lite and the same verified synthetic snapshot. All ten requests ran once with retries disabled. All ten statements passed validation and executed through the isolated PostgreSQL 19 reader with the 200-row evaluation cap. The temporary cluster was removed.

| Question | Assisted choice | Baseline | Assisted |
|---|---|---|---|
| Count orders placed | Clear | Correct | Correct |
| Best-selling products | Units sold | Correct, 180 rows | Correct, 180 rows |
| Total revenue last month | Clear | Correct | Correct |
| Top 10 products | Distinct completed orders | Value mismatch | Correct |
| Top 4 products in category "Books" | Product revenue | Correct | Correct |

Baseline matched 4/5 (80%) and assisted matched 5/5 (100%). One pair improved and none regressed. Both top-ten results had ten rows and three columns. The baseline differed in values. The diagnostics do not establish which metric it selected. These five development questions informed prompt revisions and use scripted replies. Each mode ran only once per question. The observed 20 percentage point gap cannot establish a general advantage or isolate the effect of prompt and validation changes. Full benchmark execution accuracy remains unmeasured.


## Full paired execution benchmark

The [live runner](../scripts/benchmark_live.py) uses the revised 100 assignments, alternating which mode runs first. It verifies the isolated synthetic snapshot and uses the 200-row evaluator. After authorization and isolated reader setup, run `python -B -m scripts.benchmark_live --allow-live-gemini --allow-execution`. It permits up to 200 requests with retries disabled and spaces request starts by 13 seconds. Each mode reports exact matches per 100 assignments, errors, submitted candidates, median and p95 processing seconds. Use rejected count divided by candidates for safety rejection rate. Early termination leaves missing assignments in both denominators. A quota stop produces a partial report.

The Phase 8 offline rehearsal traversed all 200 paths. A constant count fixture returning 5,000 matched one expected answer per mode and missed 99. The revised intent benchmark matched 100/100 and resolved 50/50 ambiguous cases. In that run baseline median and p95 were 2.061 and 4.241 milliseconds, and assisted median and p95 were 2.274 and 4.702 milliseconds. Timings cover local processing only.


## Phase 8 live results

The full paired run completed on 15 December 2026 using Gemini 3.1 Flash Lite, baseline 2.1 and assisted-2.1, 200 requests, zero retries and all 100 revised development questions. The temporary PostgreSQL 19 snapshot matched its frozen fingerprint and all reference answers fit the 200-row evaluation limit.

| Measure | Baseline | Assisted |
|---|---:|---:|
| Exact ordered matches per assignment | 48/100 | 79/100 |
| Executed queries with incorrect results | 28 | 2 |
| Rejected per submitted candidate | 9/85 | 6/87 |
| Provider failures | 14 | 13 |
| Provider unsupported | 1 | 0 |
| Median processing time | 3.80 s | 4.07 s |
| P95 processing time | 11.73 s | 17.68 s |

Forty assignments changed from incorrect or failed to correct, and nine changed from correct to incorrect or failed. Thirty-nine matched in both modes and twelve missed in both. Baseline mismatches comprised 21 value and seven row-count errors. Both assisted mismatches were ordering errors. Both modes saw eleven unavailable responses. Baseline had three timeouts and assisted had two. Six syntax rejections occurred in each mode, with three additional disallowed functions in baseline. All failures count in the primary denominator. Latency excludes request pacing and simulated user wait.

On the same assignments the local clarification rules had precision 50/50, recall 50/50, F1 1.0, resolution 50/50 and unnecessary clarification 0/50. All 100 resolved intents matched. These development questions use 20 stems across five periods and scripted replies. The 31 percentage point gain describes this run on the synthetic snapshot. Generalization to new wording and real user clarifications remains open.
