import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import agent


class TestAgent(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pools = agent.normalize(agent.load_sample())

    def test_normalize_sample(self):
        self.assertEqual(len(self.pools), 12)
        alpha = next(p for p in self.pools if p.base_symbol == "DALPHA")
        self.assertEqual(alpha.reserve_usd, 640000)
        self.assertEqual(alpha.dex, "Raydium")

    def test_majors_filtered_out(self):
        ranked, scanned, kept = agent.run_agent(self.pools)
        self.assertEqual(scanned, 12)
        self.assertNotIn("SOL", [p.base_symbol for p in ranked])

    def test_scores_sorted_and_bounded(self):
        ranked, _, _ = agent.run_agent(self.pools)
        scores = [p.score for p in ranked]
        self.assertEqual(scores, sorted(scores, reverse=True))
        self.assertTrue(all(0 <= s <= 100 for s in scores))

    def test_risky_pool_flagged(self):
        delta = agent.score_pool(next(p for p in self.pools if p.base_symbol == "DDELTA"))
        joined = " ".join(delta.flags)
        self.assertIn("Thin liquidity", joined)
        self.assertIn("Extreme 24h move", joined)

    def test_sell_pressure_flagged(self):
        eps = agent.score_pool(next(p for p in self.pools if p.base_symbol == "DEPS"))
        self.assertTrue(any("Sell pressure" in f for f in eps.flags))

    def test_evidence_present(self):
        ranked, _, _ = agent.run_agent(self.pools)
        self.assertTrue(all(len(p.evidence) >= 5 for p in ranked))

    def test_report_mentions_disclaimer(self):
        ranked, scanned, kept = agent.run_agent(self.pools)
        memo = agent.build_report(ranked, scanned, kept, "sample",
                                  {"min_reserve": 10000, "max_fdv": 50000000})
        self.assertIn("not financial advice", memo)
        self.assertIn("CoinGecko", memo)

    def test_live_requires_key(self):
        with self.assertRaises(RuntimeError):
            agent.fetch_live("")


if __name__ == "__main__":
    unittest.main()
