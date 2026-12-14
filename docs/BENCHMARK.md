# Phase 8 offline comparison · 14 December 2026

The assisted path matched the entire labeled intent in 80 of 100 cases. The other 20 stopped before generation. Execution accuracy and the effect of clarification on SQL correctness remain unmeasured.

## Reproduce

Follow the [offline setup and test filters](../README.md#reproduce-offline) first. For the paired JSON report alone, run this from the project root in PowerShell.

```powershell
.\.venv\Scripts\python.exe -B -m scripts.benchmark
```

The [runner](../scripts/benchmark.py) freezes 20 question stems across five periods ending at 1 January 2026 exclusive in Asia/Kolkata. Cases cover full history since January 2024, last year, quarter, month and 30 days. Half require a metric choice. These are correlated templates, including familiar development examples. Scores describe this suite only.

Both modes use the v1 schema snapshot, production prompt builders (1.0 and assisted-1.0), one warmup each, alternating first mode and the same constant count-v1 provider. Only a pending clarification receives a scripted reply. Expected intents stay outside prompts. The fixed order count exercises the validation path regardless of meaning. Policy acceptance measures fixture handling only. The baseline skips intent analysis, so dialogue metrics apply to assisted mode alone.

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
