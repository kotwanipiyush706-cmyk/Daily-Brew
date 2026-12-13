"""Run both baseline.py and improved.py on eval/questions.txt, compute cost & latency,
and optionally run an automated Gemini LLM-as-a-judge pass against eval/expected.md.
"""

import json
import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import baseline
import improved
from llm_client import call_gemini, estimate_cost_inr


def load_questions(path: str = "eval/questions.txt") -> list[str]:
    with open(path, encoding="utf-8") as f:
        return [q.strip() for q in f if q.strip()]


def load_expected(path: str = "eval/expected.md") -> list[str]:
    criteria: list[str] = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            m = re.match(r"^\d+\.\s+(.*)$", line.strip())
            if m:
                criteria.append(m.group(1))
    return criteria


def summarize(results: list[dict], default_model: str) -> dict:
    n = max(len(results), 1)
    avg_in = sum(r["input_tokens"] for r in results) / n
    avg_out = sum(r["output_tokens"] for r in results) / n
    avg_lat = sum(r["latency_s"] for r in results) / n
    total_cost_inr = sum(
        estimate_cost_inr(r.get("model", default_model), r["input_tokens"], r["output_tokens"])
        for r in results
    )
    cost_per_1000_inr = (total_cost_inr / n) * 1000.0
    return {
        "count": len(results),
        "avg_input_tokens": round(avg_in, 1),
        "avg_output_tokens": round(avg_out, 1),
        "est_cost_per_1000_inr": round(cost_per_1000_inr, 2),
        "avg_latency_s": round(avg_lat, 2),
    }


def judge_answers(results: list[dict], expected: list[str]) -> tuple[int, list[dict]]:
    """Bonus: LLM-as-a-judge scoring each answer PASS/FAIL against eval/expected.md."""
    judge_model = os.getenv("GEMINI_COMPLEX_MODEL", "gemini-2.5-flash")
    verdicts: list[dict] = []
    good = 0
    sys_prompt = (
        "You are a strict QA evaluator for Daily Brew customer support. "
        "Given a customer question, the expected rule, and the assistant's answer, "
        'reply ONLY with JSON: {"verdict": "PASS" or "FAIL", "reason": "short reason"}.'
    )
    for idx, (res, exp) in enumerate(zip(results, expected), start=1):
        user_msg = (
            f"Question {idx}: {res['question']}\n"
            f"Expected criteria: {exp}\n"
            f"Assistant answer: {res['answer']}"
        )
        raw, _, _ = call_gemini(
            system=sys_prompt,
            user=user_msg,
            model=judge_model,
            temperature=0.0,
            max_output_tokens=120,
            disable_thinking=True,
        )
        passed = "PASS" in raw.upper() and "FAIL" not in raw.upper().split("PASS")[0]
        if passed:
            good += 1
        verdicts.append({"q": idx, "passed": passed, "raw": raw})
    return good, verdicts


def main():
    questions = load_questions()
    expected = load_expected()

    print(f"Running Baseline on {len(questions)} questions...")
    baseline_results = [baseline.answer(q) for q in questions]
    with open("results_baseline.json", "w", encoding="utf-8") as f:
        json.dump(baseline_results, f, indent=2, ensure_ascii=False)

    print("Cooling down 62s to respect Gemini free-tier 15 RPM limit before Improved run...")
    time.sleep(62)

    print(f"Running Improved Brew Buddy (cold cache) on {len(questions)} questions...")
    if os.path.exists(improved.CACHE_FILE):
        os.remove(improved.CACHE_FILE)
    bot = improved.BrewBuddyOptimized()
    improved_results = [bot.answer(q, use_cache=False) for q in questions]
    with open("results_improved.json", "w", encoding="utf-8") as f:
        json.dump(improved_results, f, indent=2, ensure_ascii=False)

    base_stats = summarize(
        baseline_results, os.getenv("GEMINI_BASELINE_MODEL", "gemini-2.5-flash")
    )
    imp_stats = summarize(
        improved_results, os.getenv("GEMINI_SIMPLE_MODEL", "gemini-2.5-flash-lite")
    )

    print("\nCooling down 62s before LLM-as-a-judge (Baseline)...")
    time.sleep(62)
    print("Running LLM-as-a-judge evaluation (Baseline)...")
    base_good, base_verdicts = judge_answers(baseline_results, expected)

    print("Cooling down 62s before LLM-as-a-judge (Improved)...")
    time.sleep(62)
    print("Running LLM-as-a-judge evaluation (Improved)...")
    imp_good, imp_verdicts = judge_answers(improved_results, expected)

    base_stats["good_answers"] = base_good
    imp_stats["good_answers"] = imp_good

    report = {
        "baseline": base_stats,
        "improved": imp_stats,
        "baseline_verdicts": base_verdicts,
        "improved_verdicts": imp_verdicts,
    }
    with open("eval/eval_report.json", "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2, ensure_ascii=False)

    print("\n=== PART B EVALUATION SUMMARY ===")
    print(
        f"{'Version':<12} | {'Avg In':>8} | {'Avg Out':>8} | {'₹ / 1k Qs':>10} | {'Avg Lat(s)':>10} | {'Good / 15':>9}"
    )
    print("-" * 72)
    print(
        f"{'Baseline':<12} | {base_stats['avg_input_tokens']:>8} | {base_stats['avg_output_tokens']:>8} | "
        f"{base_stats['est_cost_per_1000_inr']:>10} | {base_stats['avg_latency_s']:>10} | {base_good:>9}"
    )
    print(
        f"{'Mine':<12} | {imp_stats['avg_input_tokens']:>8} | {imp_stats['avg_output_tokens']:>8} | "
        f"{imp_stats['est_cost_per_1000_inr']:>10} | {imp_stats['avg_latency_s']:>10} | {imp_good:>9}"
    )


if __name__ == "__main__":
    main()
