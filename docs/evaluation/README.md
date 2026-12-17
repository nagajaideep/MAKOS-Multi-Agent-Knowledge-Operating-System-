# MAKOS procurement evaluation

## A reproducible interview example

> I indexed 1,595,923 real purchasing events and implemented a shared answer for each item and evidence revision. In a local replay of 20 status requests around a goods receipt, MAKOS ran two investigations, including the refresh. Independent execution ran 20. The local model reported 454 tokens versus 4,540. We verified the resulting status and visible event count for every request.

Use the [raw model ledger](model.csv), [rules ledger](rules.csv) and [evaluation JSON](results.json) to check each figure. The CSV files contain test requests and observed service activity. Only the [original 4TU data](https://doi.org/10.4121/uuid:d06aff4b-79f0-45e6-8ec8-e19730c248f1) supplies purchase facts.

## Work avoided and elapsed time

Ten analyst sessions ask different status questions about **2000000007 / 00001** at event 10. Release event 11 and repeat. Each question maps to the same bounded status view. The independent baseline runs the same tools for every request. The shared workflow refreshes the watched answer on the event, keeping the applicable rule. Each mode starts with an empty workspace. The local model was already warm. Independent ran first.

| Local Qwen 2.5 0.5B check, one batch per mode | Independent | Shared |
|---|---:|---:|
| Requests with expected status and cutoff | 20/20 | 20/20 |
| Source timeline queries | 20 | 2 |
| BM25 searches | 20 | 1 |
| Model calls | 20 | 2 |
| Input tokens reported by Ollama | 4,340 | 434 |
| Output tokens reported by Ollama | 200 | 20 |
| Total reported tokens | 4,540 | 454 |
| Batch wall time including update | 17.223 s | 2.547 s |

**4,086 fewer tokens (90%)** and **14.677 seconds less elapsed time** in this single workload. Nineteen requests hit memory because the receipt triggered one proactive refresh before the second round. The shared path thus did one cold computation plus one refresh. Source query counts cover the evidence tool. Replay metadata, authorization, local case reads, audit writes and SQLite transaction overhead are distinct. Local inference incurred no provider bill. Real savings depend on repeat frequency, invalidation frequency, model and concurrency. The model cross-check is optional. Rules alone can solve this bounded problem with zero model tokens.

| Rules only, 30 batches per mode | Independent | Shared |
|---|---:|---:|
| Questions | 600 | 600 |
| Timeline queries | 600 | 60 |
| BM25 searches | 600 | 30 |
| Median recorded request time | 4.555 ms | 3.381 ms |
| p95 recorded request time | 7.354 ms | 5.301 ms |
| Median batch time | 258.524 ms | 226.053 ms |
| p95 batch time | 361.122 ms | 314.428 ms |

Request timing spans local planning, lock acquisition and evidence or memory retrieval up to the ledger insertion. Batch wall time also includes writes, commits and the source change. UI rendering, HTTP transport to the desk and browser ticketing are outside these timings. Percentiles use nearest rank. A single model batch supports a timing observation only. The concurrency test separately starts ten callers together and asserts one revision, one investigation and nine reuses.

## Accuracy and error analysis

- **Timeline reconciliation.** Across 251,734 complete item traces, 2,408 contain a cancellation of an invoice receipt after a clearance on the same item. An independent SQL min/max query and the Python sequence rule agreed on the item set, with zero differences. Multiple invoices can share an item. This measures agreement on a recorded ordering, and provides no ground truth about reasons, individual payment reversals or fraud.
- **Retrieval.** BM25 ranked the intended process description first on 11/12 manually written probes (91.67%, MRR 0.9583). “Two way match” placed the intended flow second. Runtime checks exact category and flags before citing a rule. Four short source summaries and twelve probes limit generalization.
- **Model check.** The model selected the recorded title on 15/20 real items. The fixed sample takes trace ranks 1, 101, 301, 501 and 701 within each category. All five consignment choices were wrong. The model sees the category, flags, descriptions and latest activity, so this measures instruction following and agreement, not independent classification. The deterministic route uses the recorded fields even when the model disagrees.
- **Workflow tests.** Separate browser sessions exercise approval and ticket read-back. Regression tests cover a dropped acknowledgement, restart recovery with one ticket, unauthorized decisions, stale approvals, rejected proposals, simultaneous reads, historical cutoffs and retention of earlier revisions. The recovery tests inject execution failures, never fabricated purchase entries.

## Reproduce

Measured on Windows, Intel Core i7-1065G7, approximately 12 GB RAM, Python 3.14.3, SQLite 3.50.4, Ollama 0.34.2, Qwen 2.5 0.5B Q4_K_M on CPU. The exact model digest and archive SHA-256 are in the JSON. From the repository root, in the installed environment, run the following commands. The second command requires the local model server on the stated port. Each invocation creates temporary case stores and writes results under its own output directory.

```powershell
python -m backend.procurement.evaluate --out data/runtime/rules-eval
python -m backend.procurement.evaluate --port 11489 --out data/runtime/model-eval
```

The Evaluation tab displays the committed benchmark snapshot. The workspace counters come from the current replay.
