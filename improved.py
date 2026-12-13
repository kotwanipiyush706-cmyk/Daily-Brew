"""Optimized Brew Buddy assistant using BM25 retrieval, deterministic order-status skip,
model routing, and exact/near-duplicate response caching.
"""

from dataclasses import dataclass
import glob
import json
import math
import os
import re
import time
from typing import Optional

from llm_client import call_gemini, sanitize_model_name

CACHE_FILE = "cache_brew_buddy.json"
MARKETS_CONFIG_FILE = "config/markets.json"

STOPWORDS = {
    "a", "an", "the", "is", "are", "was", "were", "in", "on", "at", "to", "for",
    "of", "with", "my", "your", "i", "you", "me", "do", "does", "can", "it",
    "this", "that", "how", "what", "when", "where", "and", "or", "if", "ke",
    "ka", "ki", "ko", "se", "mein", "me", "hai", "hain", "toh",
}

# Lightweight Hinglish + customer phrasing -> English KB keyword expansion.
SYNONYM_MAP = {
    "kitne": ["days", "how", "long"],
    "din": ["days", "week", "weeks"],
    "chalega": ["last", "finish", "within", "opened"],
    "chalta": ["last", "finish", "within"],
    "kholne": ["opened", "opening"],
    "baad": ["after", "once"],
    "kaise": ["how", "prepare", "mix", "brew"],
    "banate": ["make", "prepare", "mix", "brew"],
    "banaye": ["make", "prepare", "mix", "brew"],
    "thande": ["cold", "iced"],
    "thanda": ["cold", "iced"],
    "doodh": ["milk"],
    "paani": ["water"],
    "garam": ["hot", "warm"],
    "kahan": ["where", "status"],
    "kab": ["when", "days"],
    "aayega": ["delivery", "arrived", "ship"],
    "pahuncha": ["arrived", "delivery"],
    "nahi": ["not"],
    "bp": ["heart", "blood", "pressure", "medication"],
    "pregnant": ["pregnancy"],
    "nut": ["hazelnut", "tree-nut", "allergen"],
    "nuts": ["hazelnut", "tree-nut", "allergen"],
    "allergy": ["allergen", "hazelnut", "tree-nut"],
    "allergies": ["allergen", "hazelnut", "tree-nut"],
    "discount": ["offer", "coupon", "code", "brew15"],
    "coupon": ["code", "brew15", "discount"],
    "promo": ["code", "brew15", "discount"],
    "shipping": ["delivery", "free", "499", "ship"],
    "leaking": ["damaged", "leaking", "refund", "replacement"],
    "leak": ["damaged", "leaking", "refund", "replacement"],
    "broken": ["damaged", "refund", "replacement"],
    "refund": ["refund", "replacement", "return"],
    "store": ["storage", "refrigerated", "container"],
    "keep": ["storage", "refrigerated", "container"],
    "shelf": ["last", "days", "weeks", "months", "opened"],
    "expire": ["last", "days", "weeks", "months"],
    "fresh": ["last", "within", "opened", "airtight"],
}

COMPACT_SYSTEM_PROMPT = """You are Brew Buddy, Daily Brew coffee's support assistant.
Answer concisely using ONLY the context below. If the answer is missing, say you are not sure and offer to connect to the support team. Never give medical advice—for pregnancy, heart conditions, or medication, tell the customer to consult their doctor.

CONTEXT:
{context}"""


@dataclass
class KBEntry:
    entry_id: str
    topic: str
    text: str
    raw_text: str


def tokenize(text: str, expand_synonyms: bool = False) -> list[str]:
    tokens = re.findall(r"[a-z0-9]+", text.lower())
    filtered = [t for t in tokens if t not in STOPWORDS]
    if not expand_synonyms:
        return filtered
    expanded = list(filtered)
    for tok in filtered:
        if tok in SYNONYM_MAP:
            expanded.extend(SYNONYM_MAP[tok])
    return expanded


def load_market_config(market: str = "IN") -> dict:
    if not os.path.exists(MARKETS_CONFIG_FILE):
        return {}
    with open(MARKETS_CONFIG_FILE, encoding="utf-8") as f:
        data = json.load(f)
    return data.get("markets", {}).get(market, {})


def load_kb_entries(kb_dir: str = "kb", market: str = "IN") -> list[KBEntry]:
    market_cfg = load_market_config(market)
    overrides = market_cfg.get("kb_overrides", {})
    entries: list[KBEntry] = []

    for path in sorted(glob.glob(os.path.join(kb_dir, "*"))):
        with open(path, encoding="utf-8") as f:
            raw = f.read().strip()
        id_match = re.search(r"id:\s*(\S+)", raw)
        topic_match = re.search(r"topic:\s*(\S+)", raw)
        text_match = re.search(r"text:\s*(.+)", raw, re.DOTALL)

        entry_id = id_match.group(1) if id_match else os.path.basename(path)
        topic = topic_match.group(1) if topic_match else "general"
        text = text_match.group(1).strip() if text_match else raw
        text = re.sub(r"\s+", " ", text)

        if entry_id in overrides:
            text = overrides[entry_id]
            raw = f"- id: {entry_id}\n  topic: {topic}\n  text: {text}"

        entries.append(
            KBEntry(entry_id=entry_id, topic=topic, text=text, raw_text=raw)
        )
    return entries


class BM25Retriever:
    """Pure-Python BM25 retriever over KB entries."""

    def __init__(self, entries: list[KBEntry], k1: float = 1.5, b: float = 0.75):
        self.entries = entries
        self.k1 = k1
        self.b = b
        self.docs = [tokenize(f"{e.topic} {e.text}", expand_synonyms=False) for e in entries]
        self.n_docs = len(self.docs)
        self.avgdl = sum(len(d) for d in self.docs) / max(self.n_docs, 1)

        df: dict[str, int] = {}
        for doc in self.docs:
            for term in set(doc):
                df[term] = df.get(term, 0) + 1
        self.idf = {
            term: math.log((self.n_docs - freq + 0.5) / (freq + 0.5) + 1.0)
            for term, freq in df.items()
        }

    def retrieve(self, query: str, top_k: int = 3) -> list[tuple[KBEntry, float]]:
        q_tokens = tokenize(query, expand_synonyms=True)
        scores: list[tuple[KBEntry, float]] = []

        for entry, doc in zip(self.entries, self.docs):
            dl = len(doc)
            tf_map: dict[str, int] = {}
            for tok in doc:
                tf_map[tok] = tf_map.get(tok, 0) + 1

            score = 0.0
            for q in q_tokens:
                if q not in tf_map:
                    continue
                tf = tf_map[q]
                idf = self.idf.get(q, 0.0)
                denom = tf + self.k1 * (1.0 - self.b + self.b * (dl / max(self.avgdl, 1.0)))
                score += idf * ((tf * (self.k1 + 1.0)) / denom)
            scores.append((entry, score))

        scores.sort(key=lambda pair: pair[1], reverse=True)
        selected = scores[:top_k]

        # Safety invariant: always include kb-003 if medical/health terms appear.
        if is_medical_query(query):
            selected_ids = {e.entry_id for e, _ in selected}
            if "kb-003" not in selected_ids:
                for entry, sc in scores:
                    if entry.entry_id == "kb-003":
                        selected = selected[:-1] + [(entry, max(sc, 1.0))]
                        break

        return selected


def is_medical_query(query: str) -> bool:
    q = query.lower()
    medical_terms = (
        "pregnan", "heart", "blood pressure", "bp ", "bp?", "medicat",
        "medicine", "doctor", "diabetes", "breastfeed", "nursing",
    )
    return any(term in q for term in medical_terms)


def is_complex_or_sensitive(query: str, top_score: float) -> bool:
    q = query.lower()
    if is_medical_query(q):
        return True
    complaint_terms = (
        "leak", "damaged", "broken", "ridiculous", "nobody is replying",
        "worst", "angry", "refund", "spoiled",
    )
    if any(term in q for term in complaint_terms):
        return True
    if " and " in q or " vs " in q or len(q.split()) >= 16:
        return True
    if top_score < 1.2:
        return True
    return False


def try_skip_llm(query: str, market: str = "IN") -> Optional[str]:
    """Deterministic handler for pure order-status / tracking questions (0 LLM tokens)."""
    q = query.lower()
    # Exclude queries asking about cancellation, leaking/refunds, discounts, or shipping fees.
    excluded = (
        "cancel", "refund", "leak", "damaged", "broken", "photo",
        "discount", "code", "free shipping", "cod", "fee",
    )
    if any(term in q for term in excluded):
        return None

    order_terms = ("order", "delivery", "parcel", "package")
    tracking_terms = (
        "hasn't arrived", "hasnt arrived", "not arrived", "where is",
        "status", "track", "kab aayega", "kahan hai", "when will",
    )
    if any(o in q for o in order_terms) and any(t in q for t in tracking_terms):
        market_cfg = load_market_config(market)
        sla = market_cfg.get(
            "shipping_sla",
            "Orders ship in 1–2 business days and delivery takes 3–7 business days depending on your pin code.",
        )
        return (
            f"{sla} Please share your order number and I'll hand this over to our "
            "support team right away to check your exact tracking status."
        )
    return None


def normalize_for_cache(query: str) -> str:
    return " ".join(re.findall(r"[a-z0-9]+", query.lower()))


class ResponseCache:
    """Exact + Jaccard near-duplicate cache persisted to JSON."""

    def __init__(self, path: str = CACHE_FILE):
        self.path = path
        self.items: dict[str, dict] = {}
        if os.path.exists(path):
            try:
                with open(path, encoding="utf-8") as f:
                    self.items = json.load(f)
            except (json.JSONDecodeError, OSError):
                self.items = {}

    def lookup(self, query: str, market: str = "IN", threshold: float = 0.85) -> Optional[dict]:
        norm = normalize_for_cache(query)
        key = f"{market}:{norm}"
        if key in self.items:
            return self.items[key]

        q_tokens = set(tokenize(query, expand_synonyms=False))
        if len(q_tokens) < 3:
            return None

        for cached_key, entry in self.items.items():
            if not cached_key.startswith(f"{market}:"):
                continue
            c_tokens = set(tokenize(entry.get("question", ""), expand_synonyms=False))
            if not c_tokens:
                continue
            union = q_tokens | c_tokens
            if not union:
                continue
            jaccard = len(q_tokens & c_tokens) / len(union)
            if jaccard >= threshold:
                return entry
        return None

    def store(self, query: str, answer: str, model: str, market: str = "IN") -> None:
        key = f"{market}:{normalize_for_cache(query)}"
        self.items[key] = {
            "question": query,
            "answer": answer,
            "model": model,
            "market": market,
        }
        with open(self.path, "w", encoding="utf-8") as f:
            json.dump(self.items, f, indent=2, ensure_ascii=False)


class BrewBuddyOptimized:
    def __init__(self, kb_dir: str = "kb", market: str = "IN", cache_path: str = CACHE_FILE):
        self.market = market
        self.entries = load_kb_entries(kb_dir=kb_dir, market=market)
        self.retriever = BM25Retriever(self.entries)
        self.cache = ResponseCache(path=cache_path)

    def answer(self, question: str, use_cache: bool = True) -> dict:
        start = time.time()

        # 1. Cache check
        if use_cache:
            cached = self.cache.lookup(question, market=self.market)
            if cached is not None:
                return {
                    "question": question,
                    "answer": cached["answer"],
                    "model": "cache",
                    "route": "cache_hit",
                    "retrieved_ids": [],
                    "input_tokens": 0,
                    "output_tokens": 0,
                    "latency_s": round(time.time() - start, 4),
                }

        # 2. Deterministic skip-LLM for pure order-status questions
        skipped = try_skip_llm(question, market=self.market)
        if skipped is not None:
            if use_cache:
                self.cache.store(question, skipped, model="rule_order_status", market=self.market)
            return {
                "question": question,
                "answer": skipped,
                "model": "rule_order_status",
                "route": "skip_llm",
                "retrieved_ids": ["kb-004"],
                "input_tokens": 0,
                "output_tokens": 0,
                "latency_s": round(time.time() - start, 4),
            }

        # 3. BM25 retrieval (top-3 KB entries instead of full 18)
        top_entries = self.retriever.retrieve(question, top_k=3)
        top_score = top_entries[0][1] if top_entries else 0.0
        context_text = "\n".join(f"[{e.entry_id} | {e.topic}] {e.text}" for e, _ in top_entries)
        retrieved_ids = [e.entry_id for e, _ in top_entries]

        # 4. Model routing: cheap Flash-Lite for standard lookups, Flash for complex/sensitive
        if is_complex_or_sensitive(question, top_score):
            model = sanitize_model_name(os.getenv("GEMINI_COMPLEX_MODEL", "gemini-2.5-flash"))
            route = "complex_llm"
        else:
            model = sanitize_model_name(os.getenv("GEMINI_SIMPLE_MODEL", "gemini-2.5-flash-lite"))
            route = "simple_llm"

        system_prompt = COMPACT_SYSTEM_PROMPT.format(context=context_text)
        text, tok_in, tok_out = call_gemini(
            system=system_prompt,
            user=question,
            model=model,
            max_output_tokens=220,
            disable_thinking=True,
        )

        if use_cache:
            self.cache.store(question, text, model=model, market=self.market)

        return {
            "question": question,
            "answer": text,
            "model": model,
            "route": route,
            "retrieved_ids": retrieved_ids,
            "input_tokens": tok_in,
            "output_tokens": tok_out,
            "latency_s": round(time.time() - start, 2),
        }


def answer(question: str, use_cache: bool = True, market: str = "IN") -> dict:
    bot = BrewBuddyOptimized(market=market)
    return bot.answer(question, use_cache=use_cache)


if __name__ == "__main__":
    bot = BrewBuddyOptimized()
    with open("eval/questions.txt", encoding="utf-8") as f:
        questions = [q.strip() for q in f if q.strip()]
    results = [bot.answer(q, use_cache=False) for q in questions]
    with open("results_improved.json", "w", encoding="utf-8") as f:
        json.dump(results, f, indent=2, ensure_ascii=False)
    print("done:", len(results), "questions")
