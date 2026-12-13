# Daily Brew Assignment — AI Agent Instructions (`AGENTS.md`)

## Project Overview
This repository implements the **Daily Brew** Tech Intern take-home assignment:
- **Part B (Mandatory):** *Brew Buddy* AI customer assistant optimization (`kb/`, `baseline.py`, `improved.py`, `eval/`), comparing a naive whole-KB baseline against an optimized version using retrieval, deterministic order-status skipping, model routing, and caching.
- **Part C (Chosen Track):** *"Where is my order?"* internal support tool (`support_tool/`) backed by CSV data + SQLite with B-Tree indexes, search by phone/order ID/AWB, status-aware editable replies for open tickets, and operational flags.

## Project Structure
- `kb/` — Individual knowledge base documents (`kb-001.txt` ... `kb-018.txt`) loaded by both `baseline.py` and `improved.py`.
- `eval/` — 15-question test suite (`questions.txt`), grading criteria (`expected.md`), and evaluation runner (`run_eval.py`).
- `baseline.py` — Starter naive Brew Buddy implementation (sends full KB every request). Keep its public interface intact.
- `improved.py` — Optimized Brew Buddy (BM25 + Hinglish synonym retrieval, deterministic order-status bypass, Gemini model routing, persistent exact/near-duplicate cache).
- `config/markets.json` — Multi-country configuration (India + Dubai expansion bonus).
- `support_tool/` — Internal support web app (`app.py`, `db.py`, `generate_data.py`, `templates/`, `static/`, `data/orders.csv`, `data/tickets.csv`).
- `tests/` — Automated unit and integration tests for retrieval, routing, caching, data generation, SQLite queries, and Flask APIs.

## Conventions & Rules
1. **Never commit secrets or API keys.** Read `GEMINI_API_KEY` from `.env` via `python-dotenv`. Keep `.env.example` updated.
2. **Never fabricate metrics or test outputs.** Only write measured numbers into `README.md` from actual runs (`results_baseline.json` and `results_improved.json`).
3. **Preserve `baseline.py` contract.** `load_kb()`, `SYSTEM_PROMPT`, `call_llm(system, user) -> (text, input_tokens, output_tokens)`, and `answer(question)` must remain faithful to the assignment starter code.
4. **Medical safety first.** Brew Buddy must never give medical advice on pregnancy, heart conditions, or medications; always direct customers to consult a doctor.
5. **Deterministic Part C data.** Keep the 4 seed orders (`DB10231`–`DB10234`) and 2 seed tickets (`T501`, `T502`) intact at the top of `orders.csv` and `tickets.csv`. Use a fixed random seed in `generate_data.py` so generated rows are reproducible.

## How to Run
- Install dependencies: `pip install -r requirements.txt`
- Part B dry-run / unit tests: `pytest` (or `python -m unittest discover -s tests`)
- Part B live eval (requires `GEMINI_API_KEY` in `.env`): `python eval/run_eval.py`
- Part C support tool: `python support_tool/app.py` (opens at `http://127.0.0.1:5000`)

## What Not to Do
- Do not hardcode API keys or commit `.env` or `support.db` if stale.
- Do not bypass `eval/questions.txt` edge cases (Hinglish, medical, off-topic, angry, unanswerable).
- Do not return only the matched order in Part C search—always return **all** orders for that customer, newest first.
