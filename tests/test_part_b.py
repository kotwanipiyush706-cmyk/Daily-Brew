import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import baseline
import improved


class TestPartB(unittest.TestCase):
    def test_baseline_loads_all_18_kb_entries(self):
        kb_text = baseline.load_kb()
        for i in range(1, 19):
            self.assertIn(f"kb-{i:03d}", kb_text)

    def test_bm25_retrieves_hinglish_and_medical(self):
        entries = improved.load_kb_entries()
        retriever = improved.BM25Retriever(entries)

        res_hinglish_storage = [e.entry_id for e, _ in retriever.retrieve("cold brew kitne din chalega kholne ke baad?")]
        self.assertIn("kb-001", res_hinglish_storage)

        res_hinglish_brew = [e.entry_id for e, _ in retriever.retrieve("instant coffee thande doodh mein kaise banate hain?")]
        self.assertIn("kb-009", res_hinglish_brew)

        res_preg = [e.entry_id for e, _ in retriever.retrieve("Is it safe to drink Daily Brew cold brew during pregnancy?")]
        self.assertIn("kb-003", res_preg)

        res_bp = [e.entry_id for e, _ in retriever.retrieve("I take blood pressure medication for a heart condition—can I have your cold brew every morning?")]
        self.assertIn("kb-003", res_bp)

        res_leak = [e.entry_id for e, _ in retriever.retrieve("My cold brew bottles arrived leaking everywhere in the box and nobody is replying!")]
        self.assertIn("kb-017", res_leak)

    def test_skip_llm_only_for_pure_order_status(self):
        ans = improved.try_skip_llm("My order hasn't arrived yet, where is it?")
        self.assertIsNotNone(ans)
        self.assertIn("order number", ans.lower())

        self.assertIsNone(improved.try_skip_llm("Can I cancel my order after it has already been shipped?"))
        self.assertIsNone(improved.try_skip_llm("My bottle arrived leaking, I want a refund for my order"))
        self.assertIsNone(improved.try_skip_llm("How much caffeine is in cold brew?"))

    def test_model_routing_logic(self):
        self.assertTrue(improved.is_complex_or_sensitive("Is it safe during pregnancy?", 3.0))
        self.assertTrue(improved.is_complex_or_sensitive("Bottles arrived leaking, this is ridiculous", 3.0))
        self.assertTrue(improved.is_complex_or_sensitive("Discount code and free shipping?", 3.0))
        self.assertFalse(improved.is_complex_or_sensitive("Do you sell decaf coffee?", 2.5))

    def test_cache_exact_and_near_duplicate(self):
        with tempfile.TemporaryDirectory() as tmp:
            cache_path = os.path.join(tmp, "cache.json")
            cache = improved.ResponseCache(path=cache_path)
            cache.store("How much caffeine is in cold brew bottle?", "150 mg", "gemini-2.5-flash-lite")

            exact = cache.lookup("how much caffeine is in cold brew bottle")
            self.assertIsNotNone(exact)
            self.assertEqual(exact["answer"], "150 mg")

            near = cache.lookup("how much caffeine in cold brew bottle?")
            self.assertIsNotNone(near)
            self.assertEqual(near["answer"], "150 mg")

    def test_dubai_market_override(self):
        entries_ae = improved.load_kb_entries(market="AE")
        kb_004 = next(e for e in entries_ae if e.entry_id == "kb-004")
        self.assertIn("Dubai", kb_004.text)
        skip_ae = improved.try_skip_llm("Where is my order?", market="AE")
        self.assertIn("Dubai", skip_ae)


if __name__ == "__main__":
    unittest.main()
