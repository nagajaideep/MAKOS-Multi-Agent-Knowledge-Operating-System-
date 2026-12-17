# MAKOS | Ten people ask about one invoice

**Proposed Stage II demonstration · Procurement · Five minutes**

> “Finance, purchasing and operations keep asking about the same invoice. Watch how many times MAKOS has to investigate it, what happens when the warehouse records a receipt, and who can act on the answer.”

MAKOS gives employees a shared, evidence-backed answer that stays current as records change. A tool-calling agent gathers facts. MAKOS stores the facts, the sources that support them and the conditions under which a colleague may reuse them. If someone requests an action, MAKOS checks the current evidence and approval separately.

## 1. Use one real procurement history

Use the [BPI Challenge 2019 dataset from B.F. van Dongen, 4TU](https://doi.org/10.4121/uuid:d06aff4b-79f0-45e6-8ec8-e19730c248f1) and the [organizers’ description of the four purchasing flows](https://icpmconference.org/2019/icpm-2019/contests-challenges/bpi-challenge-2019/). The organizers report 1,595,923 events for 251,734 line items across 76,349 purchase documents. The log comes from a multinational company in the Netherlands. It preserves the sequence of events while anonymizing identities and transforming values.

Use the purchase document and item together as the business key. Store each original event with its timestamp, activity, value, trace number, event position and file fingerprint. Retrieve the relevant process description by the item’s matching category. This supplies both structured records and documentary evidence without inventing transactions or linking unrelated organizations.

The presentation replays recorded events into a local source database in historical order. Show **Historical replay** and the exact UTC cutoff throughout. The query tools can only see events released so far. Keep future events outside the searchable database and document index. Use new, live interactions for the audience questions, approvals and local tickets. The source omits the company’s approval history. The review workflow is a MAKOS feature.

### Evidence checked during planning

I inspected the first 8 MiB of the [original XES file](https://data.4tu.nl/file/35ed7122-966a-484e-a0e1-749b64e3366d/864493d1-3a58-47f6-ad6f-27f95f995828), which contained 1,689 complete traces. The following entries use one-based positions in that file. Counts for the whole dataset above come from the publisher. The full import and runtime measurements belong to the build.

| Purchase document and item | Source position | UTC in 2018 | Recorded activity |
|---|---|---|---|
| 2000000007 / 00001 | Trace 11, event 8 | Jan 8, 13:12 | Create Purchase Order Item |
| Same item | Event 10 | Jan 17, 08:11 | Record Invoice Receipt |
| Same item | Event 11 | Feb 21, 12:53 | Record Goods Receipt |
| Same item | Event 12 | Feb 21, 12:55 | Remove Payment Block |
| Same item | Event 13 | Mar 8, 12:22 | Clear Invoice |
| 4507000548 / 00010 | Trace 1252, event 8 | Apr 5, 13:49 | Clear Invoice |
| Same item | Event 9 | Jul 23, 00:08 | Cancel Invoice Receipt |

The first item’s order, invoice receipt and goods receipt each carry the same anonymized value of 3,227. The invoice receipt precedes the goods receipt by 35 days, 4 hours and 42 minutes. The [published process description](https://www.tf-pm.org/competitions-awards/bpi-challenge/2019) explains why that order of events is possible for this category. The second trace records a subsequent cancellation. The log alone cannot explain the cause or establish whether money was reversed.

## 2. Run the five-minute demo

Use one screen with a question box, the answer and its sources, a timeline and a small live counter panel. Make each step below observable.

| Time | Presenter move | What the audience sees |
|---|---|---|
| 0:00–0:50 | Pause after the Jan 17 invoice receipt. Ask “What’s holding up the invoice for PO 2000000007, item 00001?” | “The invoice is recorded. This item requires a goods receipt. None is recorded yet.” Open the order and invoice events, the time-bounded search for a receipt and the matching rule. |
| 0:50–1:35 | Ask “Are we still waiting for receiving on this item?” from a second account. Run the remaining requests from eight other authorized sessions. | All ten see the same evidence revision. Counters show the source reads, document searches, model calls and reuses. A user outside the workspace gets no case details. |
| 1:35–2:25 | Advance to Feb 21 at 12:53. Keep two sessions visible. Then advance to 12:55. | The goods receipt arrives. Both views refresh to “Three values match. Block removal has yet to be recorded.” Two minutes later the log confirms removal. The viewer can still open the earlier answer and see why it changed. |
| 2:25–3:00 | Ask “Has the invoice actually cleared?” Advance to Mar 8. | MAKOS distinguishes block removal from clearance. Only the Mar 8 event establishes clearance. Show that an unrelated item’s stored answer survived these updates. |
| 3:00–4:25 | Open 4507000548 / 00010 after Jul 23. Ask “Why was this cancelled after clearance? Open a review.” Have a supervisor approve the proposal. | MAKOS shows both events, states that the reason is unknown and drafts a review with source links. A browser agent opens a separate local ticket system, submits the approved form, searches for the saved record and displays its ID. |
| 4:25–5:00 | Reopen the case after a restart. Show the ticket, approval and run comparison. | One verified ticket, a persistent timeline and measured costs with sharing on and off. End by asking the audience which repetitive status question consumes their team’s time. |

## 3. Build in this order

| Step | Deliverable | What must work before moving on |
|---|---|---|
| 1. Source and replay | Pin the [4TU release metadata](https://data.4tu.nl/v2/articles/12715853), validate the complete file, stream the XES into an archive and build the time-limited source database. Index the published process descriptions once. | Reproduce the seven events above from source positions. A Jan 17 query cannot see February evidence. |
| 2. First investigation | A planner maps the question to a defined intent and item. A read-only SQL tool fetches the timeline. The knowledge tool retrieves the applicable process paragraph. Deterministic checks derive the status. | A user can open every supporting event and rule. Multiple receipts, cancellations or ambiguous pairings trigger a narrower statement or review where the evidence is insufficient. |
| 3. Shared answers | Save a reusable answer with evidence, permissions, dependencies and revision history. Coalesce simultaneous requests so one worker investigates and the others receive the result. | Ten equivalent authorized requests, sequential and simultaneous, produce one investigation per valid revision. A different item, time scope or access scope cannot reuse an incompatible result. |
| 4. Change detection | Publish a change event in the same transaction as each source update. Invalidate affected answers immediately. Refresh watched items once and push the new revision to open screens. | A previously absent receipt invalidates the old answer when inserted. One unrelated update triggers zero refreshes for this item. A delayed worker cannot overwrite newer evidence. |
| 5. Computer use and governance | Persist the case and proposal. An independent supervisor approves the exact payload. The browser agent uses a separate local issue tracker through its visible UI. | A stale approval is blocked. After a lost acknowledgement the agent searches by operation key before any retry. If the outcome is uncertain, it stops for review. Show a single verified ticket after restart. |
| 6. Evidence and evaluation | Add a replay control, source viewer, access and action history, counters and a repeatable comparison with sharing disabled. | Run the same questions, model, permissions and historical cutoffs in both modes. Verify answer correctness before presenting savings. |

### The shared-answer mechanism

- **Match the meaning precisely.** Normalize common phrases locally into an intent, document, item, requested fields and time scope. Use a model for ambiguous wording when needed, and count its tokens. A missing item on a multi-item order prompts clarification. Similar wording alone cannot authorize reuse.
- **Share evidence safely.** Check access on every request. Reuse an answer only within the same workspace and effective data permissions. Store private notes, approvals and action state separately. Recheck access after a role change.
- **Remember what could change the answer.** Track item-level dependencies, including the absence of a receipt, plus the procedure version and rule version. Keep the historical answer tied to its original cutoff. A “latest” request follows the newest valid revision.
- **Refresh only affected work.** A new transaction updates the relevant facts and dependent answer. A changed document triggers reindexing of changed passages and invalidation of dependent answers. Repeated questions require neither operation. If the change feed falls behind, show the last confirmed cutoff and suspend claims of freshness until synchronized.
- **Keep writes independent.** The agent may reuse an explanation. Each proposed write needs current authorization, evidence, an approval bound to the payload and a verified outcome. Log the actor, time, source revision and result at each step.

### What the company can measure

Run ten equivalent questions at the first cutoff and ten more immediately after one relevant change. Compare independent investigations with shared answers. Count background refresh work in the same totals.

| Metric | Target or reporting rule |
|---|---|
| End-to-end investigations | 20 without sharing versus 2 with sharing, one per evidence revision. This is a test target. |
| Work avoided | 18 of 20 investigations, or 90%, if that target is met. Report source SQL executions, retrieval calls and indexing work separately from permission checks and local lookups. |
| Model cost and time | Measure actual input and output tokens, model calls, refresh costs, median and p95 latency. Compare identical workloads. If the run uses only templates, report zero model usage and leave token savings unclaimed. |
| Correctness | Zero future-event leaks, stale answers served as current, cross-workspace disclosures, unauthorized writes or duplicate tickets in the test suite. |

**Scope decision.** Keep the evidence, approval, recovery and verification ideas from the insurance brief. Procurement supplies a real sequence of changes for the central refresh demonstration. Defer the insurance model and queue simulator. Keep the buyer and vendor anonymized, use recorded events as evidence and restrict the browser action to filing a review.

## Delivery in this repository

The main application will open the invoice workspace. The original Indian vendor screening exercise stays available separately for compatibility. Its records, generated fields and estimates are excluded from this workflow and all its evaluations.

Use the existing FastAPI, SQLite, BM25 and Playwright stack. Keep the immutable event archive separate from application state. Enforce a per-item historical cutoff at the data tool. Publish the archive fingerprint, benchmark protocol, raw measurements and limitations with the final phase. Each numbered phase above ships as a separate commit to main.
