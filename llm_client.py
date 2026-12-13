"""Shared Google Gemini REST API client and pricing calculator for Part B."""

import os
import time
import requests
from dotenv import load_dotenv

load_dotenv()

GEMINI_API_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"

# Official Gemini standard paid-tier pricing (USD per 1M tokens)
MODEL_PRICING_USD_PER_1M = {
    "gemini-2.5-pro": {"input": 1.25, "output": 10.00},
    "gemini-2.5-flash": {"input": 0.30, "output": 2.50},
    "gemini-2.5-flash-lite": {"input": 0.10, "output": 0.40},
    "gemini-3.1-flash-lite": {"input": 0.25, "output": 1.50},
    "gemini-3.1-flash-lite-preview": {"input": 0.25, "output": 1.50},
}


def sanitize_model_name(model: str) -> str:
    """Strip accidental bullet prefixes, whitespace, or 'models/' prefix from env config."""
    cleaned = model.strip().lstrip("•-* \t").strip()
    if cleaned.startswith("models/"):
        cleaned = cleaned[len("models/"):]
    return cleaned


def get_usd_to_inr() -> float:
    """Return USD->INR exchange rate from env or sensible default."""
    try:
        return float(os.getenv("USD_TO_INR", "86.0"))
    except ValueError:
        return 86.0


def call_gemini(
    system: str,
    user: str,
    model: str,
    temperature: float = 0.2,
    max_output_tokens: int = 350,
    disable_thinking: bool = False,
    timeout: int = 60,
) -> tuple[str, int, int]:
    """Call Google Gemini generateContent API and return (text, input_tokens, output_tokens)."""
    model = sanitize_model_name(model)
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key or api_key == "your_gemini_api_key_here":
        raise RuntimeError(
            "GEMINI_API_KEY is not set. Copy .env.example to .env and add your Gemini API key."
        )

    generation_config: dict = {
        "temperature": temperature,
        "maxOutputTokens": max_output_tokens,
    }
    if disable_thinking and "flash" in model and "lite" not in model:
        generation_config["thinkingConfig"] = {"thinkingBudget": 0}

    payload = {
        "system_instruction": {"parts": [{"text": system}]},
        "contents": [{"role": "user", "parts": [{"text": user}]}],
        "generationConfig": generation_config,
    }

    url = GEMINI_API_URL.format(model=model)
    resp = None
    for attempt in range(4):
        resp = requests.post(url, params={"key": api_key}, json=payload, timeout=timeout)
        if resp.status_code != 429:
            break
        if attempt < 3:
            time.sleep(20 * (attempt + 1))

    if resp is None or resp.status_code != 200:
        status = resp.status_code if resp is not None else "unknown"
        body = resp.text[:500] if resp is not None else ""
        raise RuntimeError(f"Gemini API error ({status}) for {model}: {body}")

    data = resp.json()
    candidates = data.get("candidates") or []
    if not candidates:
        raise RuntimeError(f"Gemini returned no candidates: {data}")

    parts = candidates[0].get("content", {}).get("parts", [])
    answer_text = "".join(part.get("text", "") for part in parts).strip()

    usage = data.get("usageMetadata", {})
    input_tokens = int(usage.get("promptTokenCount", 0))
    # Gemini 2.5 bills candidates + thinking tokens as output tokens.
    output_tokens = int(usage.get("candidatesTokenCount", 0)) + int(
        usage.get("thoughtsTokenCount", 0)
    )
    return answer_text, input_tokens, output_tokens


def estimate_cost_inr(model: str, input_tokens: int, output_tokens: int) -> float:
    """Compute estimated cost in INR for a single call."""
    model = sanitize_model_name(model)
    pricing = MODEL_PRICING_USD_PER_1M.get(
        model, MODEL_PRICING_USD_PER_1M["gemini-2.5-flash"]
    )
    usd = (input_tokens / 1_000_000.0) * pricing["input"] + (
        output_tokens / 1_000_000.0
    ) * pricing["output"]
    return usd * get_usd_to_inr()
