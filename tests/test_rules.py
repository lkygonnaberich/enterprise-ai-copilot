"""阶段 A 只验证结构化输入，预期值独立于制度样本。"""

import hashlib
import json
import unittest
from datetime import date, datetime
from pathlib import Path

from rules_reference import quote_stay, to_fen

SOURCE = Path(__file__).resolve().parents[1] / "knowledge" / "policies.json"
TODAY = datetime.fromisoformat("2026-12-27T10:00:00+08:00").date()
OLD = date(2026, 9, 30)


class RuleExamples(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rules = json.loads(SOURCE.read_text(encoding="utf-8"))

    def quote(self, *prices, start=TODAY, city="深圳", **options):
        return quote_stay(self.rules.values(), city, start, len(prices), prices, **options)

    def test_source_and_fingerprints(self):
        self.assertEqual(len(self.rules), 6)
        for key, item in self.rules.items():
            payload = {k: v for k, v in item.items() if k != "content_hash"}
            raw = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
            self.assertEqual(item["content_hash"], hashlib.sha256(raw.encode()).hexdigest())
            self.assertEqual(item["clause_id"], key)
            self.assertEqual(item["chunk_id"], key + "-01")
            self.assertEqual(item["source_path"], "knowledge/policies.json#/" + key)
            self.assertEqual(item["label"], "模拟制度")

    def test_t01_current(self):
        self.assertEqual(self.quote("600").nights, ((50000, "TRAVEL-v2.1-12"),))

    def test_t02_last_old_night(self):
        self.assertEqual(self.quote("600", start=OLD).nights, ((45000, "TRAVEL-v2.0-12"),))

    def test_t03_changeover(self):
        q = self.quote("480", "480", start=OLD)
        self.assertEqual(q.nights, ((45000, "TRAVEL-v2.0-12"), (50000, "TRAVEL-v2.1-12")))
        self.assertEqual((q.known, q.within, q.excess), (96000, 93000, 3000))

    def test_all_city_limits_on_both_sides_of_boundary(self):
        expected = {"深圳": (450, 500), "上海": (500, 550), "长沙": (320, 350), "武汉": (330, 380)}
        for city, (old_cap, new_cap) in expected.items():
            with self.subTest(city=city):
                q = self.quote("700", "700", start=OLD, city=city)
                self.assertEqual(
                    q.nights, ((old_cap * 100, "TRAVEL-v2.0-12"), (new_cap * 100, "TRAVEL-v2.1-12"))
                )
                self.assertEqual(q.known, q.within + q.excess + q.pending)

    def test_t04_pending_train(self):
        q = self.quote("650", "650", rail="860")
        self.assertEqual((q.known, q.within, q.excess, q.pending), (216000, 100000, 30000, 86000))
        self.assertEqual(q.conditional, 186000)

    def test_t05_repriced_with_declaration(self):
        q = self.quote("480", "480", rail="860", seat="second", declared=True)
        self.assertEqual((q.known, q.within, q.excess, q.pending), (182000, 182000, 0, 0))
        self.assertIsNone(q.conditional)

    def test_t06_no_offset(self):
        q = self.quote("400", "600")
        self.assertEqual((q.known, q.within, q.excess), (100000, 90000, 10000))

    def test_t07_incomplete_rates(self):
        for invalid in (["1000"], "65"):
            with self.assertRaisesRegex(ValueError, "NEED_NIGHTLY_RATES"):
                quote_stay(self.rules.values(), "深圳", TODAY, 2, invalid)

    def test_t08_at_limit(self):
        self.assertEqual(self.quote("500", "500").excess, 0)

    def test_t09_bad_input(self):
        with self.assertRaisesRegex(ValueError, "INVALID_NIGHTS"):
            quote_stay(self.rules.values(), "深圳", TODAY, 0, ["100"])
        for price in ("-1", "0.001", "NaN", "1e3", " 1", 0.1):
            with self.subTest(price=price), self.assertRaisesRegex(ValueError, "INVALID_MONEY"):
                to_fen(price)

    def test_t10_no_fallback(self):
        for city, day in (("东京", TODAY), ("深圳", date(2025, 12, 31))):
            with self.assertRaisesRegex(ValueError, "NO_POLICY"):
                self.quote("200", start=day, city=city)

    def test_t18_isolated_conflict(self):
        rule = self.rules["TRAVEL-v2.1-12"]
        shadow = {**rule, "clause_id": "TEST-ONLY", "limits_cny": {"深圳": "501.00"}}
        with self.assertRaisesRegex(ValueError, "POLICY_CONFLICT"):
            quote_stay([*self.rules.values(), shadow], "深圳", TODAY, 1, ["600"])

    def test_t25_only_price_changes(self):
        q = self.quote("480", "480", rail="860")
        self.assertEqual((q.known, q.within, q.excess, q.pending), (182000, 96000, 0, 86000))

    def test_other_city_precision_and_three_nights(self):
        q = self.quote("499.50", "499.50", "499.50", city="武汉")
        self.assertEqual((q.known, q.within, q.excess), (149850, 114000, 35850))

    def test_unknown_zero_and_nonstandard_seat(self):
        self.assertIsNone(self.quote("100").rail)
        self.assertEqual(self.quote("100", rail="0").rail, 0)
        q = self.quote("100", rail="860", seat="other", declared=True)
        self.assertEqual(q.pending, 86000)
        self.assertIsNone(q.conditional)
