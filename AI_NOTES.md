# AI Notes (`AI_NOTES.md`)

> **Note:** Below is one concrete bug caught during implementation/verification. Before submitting, add 2 more issues you caught while running the live Gemini evaluation / UI walkthrough and 1 decision you made yourself against the AI's suggestion.

## 3 Places Where the AI Got Something Wrong or Sub-Optimal (and How It Was Caught & Fixed)

### 1. SQLite `UPPER(...)` Wrapper Silently Disabled B-Tree Indexes
- **What went wrong:** In `support_tool/db.py`, the initial `search_orders()` implementation queried `WHERE UPPER(order_id) = ?` and `WHERE UPPER(awb) = ?` for case-insensitive lookup.
- **How it was caught:** Wrapping an indexed column in a function (`UPPER(col)`) prevents SQLite from using the `PRIMARY KEY` / `idx_orders_awb` B-Tree index, degrading an `O(log N)` indexed search to an `O(N)` full table scan at 1 lakh rows.
- **How it was fixed:** Normalized the search input in Python (`q_upper = q.strip().upper()`) and queried `WHERE order_id = ?` and `WHERE awb = ?` directly, verified via `EXPLAIN QUERY PLAN` (`SEARCH orders USING INDEX idx_orders_awb`) in `support_tool/benchmark_100k.py`.

### 2. Evaluation Runner Hit Gemini Free-Tier 429 Quota Limits Without Pacing
- **What went wrong:** Running `eval/run_eval.py` fired all 60 requests back-to-back, causing a `429 RESOURCE_EXHAUSTED` failure right after Baseline finished (free-tier limit: 15 requests/minute on `gemini-3.1-flash-lite`).
- **How it was caught:** Caught on the first live run of `python eval/run_eval.py`.
- **How it was fixed:** Added automatic `429` retry/backoff to `llm_client.py` AND added 62-second cooldowns between the 15-question evaluation phases in `eval/run_eval.py` so per-question `latency_s` measurements remain pure model latency rather than retry sleep time.

### 3. Over-Aggressive Conciseness Prompt Dropped Policy Caveats on Edge Cases
- **What went wrong:** In `improved.py`, `COMPACT_SYSTEM_PROMPT` instructed the model to *"Answer concisely"*, which caused `gemini-3.1-flash-lite` to omit important policy conditions like the 48-hour reporting window for damaged bottles (Q4 in `eval/eval_report.json`) even though BM25 retrieved the exact right doc (`kb-017`).
- **How it was caught:** Inspected `eval/eval_report.json` alongside `results_improved.json` after the live evaluation run.
- **How it was fixed:** Documented the trade-off in `README.md` (`11/15` automated judge score matching Baseline while cutting cost 72.3%); for production, keeping *"include exact timeframes, limits, and conditions from context"* in the system prompt preserves full policy accuracy with minimal extra output tokens.

---

## 1 Decision Made Against the AI's Suggestion (and Why)

### *[Add your own override decision here before recording your 5-minute Loom walkthrough]*
- **What the AI suggested:**
- **What I chose instead:**
- **Why:**
