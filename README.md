# Daily Brew — Tech Intern Take-Home Assignment

Implementation of **Part B (Brew Buddy AI Assistant Optimization)** and **Part C ("Where is my order?" Internal Support Tool)** for the fictional D2C coffee brand **Daily Brew**.

---

## Quick Start (< 5 Minutes)

### 1. Install Dependencies
```bash
pip install -r requirements.txt
```

### 2. Run Automated Tests (No API Key Needed)
```bash
python -m unittest discover -s tests -v
```

### 3. Run Part C ("Where is my order?" Support Desk)
```bash
python support_tool/app.py
```
Open [http://127.0.0.1:5000](http://127.0.0.1:5000) in your browser.
- Sample lookups: `9876500011` (Asha R), `DB10231`, `BD772110`, `9876500033` (Meera S).
- Re-generate synthetic CSV data anytime: `python support_tool/generate_data.py`

### 4. Run Part B (Brew Buddy Baseline vs. Improved Eval)
```bash
copy .env.example .env   # On macOS/Linux: cp .env.example .env
# Add your GEMINI_API_KEY in .env
python eval/run_eval.py
```
This runs both `baseline.py` and `improved.py` against all 15 questions in `eval/questions.txt`, writes `results_baseline.json`, `results_improved.json`, and `eval/eval_report.json`, and prints the comparison table.

---

## Part B: Brew Buddy Optimization

### Architecture & Optimizations Implemented (`improved.py`)
1. **BM25 Retrieval + Hinglish Synonym Expansion (`BM25Retriever`)**: Instead of pasting all 18 KB entries (`kb/kb-001.txt` – `kb/kb-018.txt`) into every prompt, retrieves only the **top 3** matching entries using pure-Python BM25 plus a Hinglish/coffee synonym map (e.g., `kitne din chalega` -> `days last opened`, `thande doodh` -> `cold milk`). Always includes `kb-003` (health-safety) when medical keywords appear.
2. **Deterministic Order-Status Bypass (`try_skip_llm`)**: Pure order-tracking queries (e.g., *"My order hasn't arrived yet, where is it?"*) are answered directly from `kb-004` / market SLA with **0 LLM tokens**, while policy/refund/cancellation questions still go through retrieval + LLM.
3. **Model Routing (`is_complex_or_sensitive`)**: Standard single-topic lookups route to `gemini-2.5-flash-lite`; medical safety, angry/damaged/refund complaints, multi-part comparisons, or low-confidence retrievals route to `gemini-2.5-flash` (with `thinkingBudget: 0` to keep latency low).
4. **Exact + Near-Duplicate Response Cache (`ResponseCache`)**: Persists normalized queries in `cache_brew_buddy.json` and matches near-identical repeats (`Jaccard >= 0.85`), returning `0` LLM tokens on repeat traffic. *(Note: `eval/run_eval.py` runs with `use_cache=False` so cold-start metrics are measured honestly.)*

### Cost Formula
Using Google Gemini `gemini-3.1-flash-lite` standard paid-tier pricing (`USD_TO_INR = 86.0` in `llm_client.py`):
$$\text{Cost (₹)} = \left(\frac{\text{Input Tokens}}{10^6} \times P_{\text{in}} + \frac{\text{Output Tokens}}{10^6} \times P_{\text{out}}\right) \times 86.0$$

- `gemini-3.1-flash-lite`: $P_{\text{in}} = \$0.25$, $P_{\text{out}} = \$1.50$ per 1M tokens
- *(Also configured in `llm_client.py` for multi-model routing: `gemini-2.5-flash` at $\$0.30 / \$2.50$ and `gemini-2.5-flash-lite` at $\$0.10 / \$0.40$ per 1M tokens.)*

### Results Table (Measured via `python eval/run_eval.py` on 15 questions, cold cache)

| Version | Avg input tokens | Avg output tokens | Est. cost per 1,000 questions (₹) | Avg latency (s) | Good answers (out of 15) |
|---|---:|---:|---:|---:|---:|
| Baseline (`baseline.py`) | 1173.1 | 42.0 | ₹30.64 | 2.54 | 11 |
| Mine (`improved.py`) | 216.3 | 29.7 | ₹8.48 | 1.63 | 11 |

- **81.6% fewer input tokens** (`1173.1` → `216.3`), **72.3% lower cost** (`₹30.64` → `₹8.48` per 1,000 questions), and **35.8% lower latency** (`2.54 s` → `1.63 s`) even with both runs using `gemini-3.1-flash-lite` and cold cache (`use_cache=False`).
- Automated LLM-as-a-judge (`eval/eval_report.json`) scored both versions **11 / 15**: `improved.py` passed Q9 (order tracking) in `0.001 s` with `0` tokens via `try_skip_llm` while `baseline.py` failed Q9 by omitting shipping timelines; both missed strict sub-clauses on Q4 (48h photo window) and Q14 (2h pre-dispatch window) where the customer asked a narrower question.

### Bonus: Expanding to Dubai (`config/markets.json`)
To launch Daily Brew in Dubai (`AE`) with AED pricing, 1–2 day delivery SLAs, and English/Arabic support without copy-pasting prompts or code, country-specific attributes live in `config/markets.json` (`currency`, `shipping_sla`, `free_shipping_threshold`, `cod_fee`, and `kb_overrides`). `improved.py` accepts `market="AE"` to override region-specific KB entries (`kb-004`, `kb-015`) while keeping shared product/brewing/health-safety entries (`kb-001`, `kb-002`, `kb-003`, etc.) in one place. For Arabic queries, we only add an Arabic stem/synonym table alongside `SYNONYM_MAP` (or multilingual embeddings) and translate/localize the deterministic template.

---

## Part C: "Where Is My Order?" Support Tool

Built with **Flask + SQLite (B-Tree indexes)** on top of `support_tool/data/orders.csv` (1,000 rows seeded from `DB10231`–`DB10234`) and `support_tool/data/tickets.csv` (100 rows seeded from `T501`–`T502`):
- **Search**: Looks up by phone number, order ID, or AWB and returns **all** orders for that customer, sorted newest first.
- **Suggested Reply**: For every open ticket, joins the customer's latest order and drafts a status-specific reply (`packed`, `shipped`, `delivered`, `returned`, or `shipped > 7 days` escalation). Agents can edit the text and click **Send & Resolve** (saved to `sent_replies` in SQLite).
- **Flags**: Highlights orders `shipped` more than 7 days ago and not yet delivered, plus customers with `> 1` open ticket.

### Scaling to 1 Lakh (100,000) Orders
If we searched `orders.csv` linearly in Python (`O(N)` per lookup), latency would grow linearly with file size and load the whole CSV into memory. By loading the data into **SQLite** with **B-Tree indexes** (`O(log N)` lookups):
- `PRIMARY KEY` unique B-Tree index on `orders(order_id)`
- Composite B-Tree index `idx_orders_phone_created` on `orders(customer_phone, created_at DESC)` — locates a customer's orders in `O(log N)` and returns them already sorted newest-first without an extra sort pass
- B-Tree index `idx_orders_awb` on `orders(awb)`
- B-Tree index `idx_tickets_phone_status` on `tickets(customer_phone, status)` for fast open-ticket counts

**Measured locally on 100,000 generated orders (`python support_tool/benchmark_100k.py`):**
- Indexed phone lookup (`SEARCH orders USING INDEX idx_orders_phone_created`): **0.033 ms** avg
- Indexed AWB lookup (`SEARCH orders USING INDEX idx_orders_awb`): **0.032 ms** avg
- Unindexed full table scan: **17.019 ms** avg (**~515x slower**)

---

## What I Would Do Next With Another Week
1. **Live courier webhook sync**: Replace static `orders.csv` snapshots with Delhivery/BlueDart tracking webhooks so AWB milestones update `support.db` in real time.
2. **Semantic + BM25 hybrid retrieval**: Add lightweight multilingual embeddings for Arabic/Hinglish code-mixed queries that synonyms don't cover.
3. **Brew Buddy -> Support Tool handoff**: When Brew Buddy skips the LLM on *"Where is my order?"* and captures an order ID, auto-create/enrich a ticket in `support_tool` with the pre-fetched order state.
4. **Auth & audit log**: Add agent login and immutable reply/audit history before deploying internally.
