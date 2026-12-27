#!/usr/bin/env python3
"""test_prices.py - fail if cost-simulator/index.html embeds any price that differs from kit.json.

Run: python3 test_prices.py
"""
from __future__ import annotations

import json
import re
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import build_from_kit as gen  # noqa: E402


def extract_block(html: str) -> str:
    m = re.search(re.escape(gen.BEGIN_MARK) + r"(.*?)" + re.escape(gen.END_MARK), html, re.S)
    if not m:
        raise AssertionError("generated BEGIN/END marker block missing from index.html")
    return m.group(1)


def extract_js_json(block: str, name: str):
    m = re.search(r"const " + re.escape(name) + r" = (\[.*?\]);", block, re.S)
    if not m:
        raise AssertionError(f"const {name} = [...] not found in generated block")
    return json.loads(m.group(1))


def extract_js_meta(block: str) -> dict:
    m = re.search(r"const KIT_META = (\{.*?\});", block, re.S)
    if not m:
        raise AssertionError("const KIT_META = {...} not found in generated block")
    return json.loads(m.group(1))


class CostSimulatorPrices(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.kit, cls.sha = gen.load_kit()
        cls.html = (HERE / "index.html").read_text(encoding="utf-8")
        cls.block = extract_block(cls.html)
        cls.svcs = extract_js_json(cls.block, "SVCS")
        cls.unverified = extract_js_json(cls.block, "UNVERIFIED")
        cls.meta = extract_js_meta(cls.block)
        cls.kit_prices = {(e["service"], e["sku"]): e["price_usdc"] for e in cls.kit["entries"]}

    def test_header_names_kit_sha256_and_dates(self):
        self.assertEqual(self.meta["source"], gen.KIT_LABEL)
        self.assertEqual(self.meta["sha256"], self.sha)
        self.assertEqual(self.meta["data_date"], self.kit["generated_at"])
        self.assertIn(f"// sha256: {self.sha}", self.block)
        self.assertIn(f"// data date: {self.kit['generated_at']}", self.block)
        self.assertIn(f"// generation date: {self.meta['generated']}", self.block)
        self.assertIn(f"sha256 <code>{self.sha}</code>", self.html)
        self.assertIn(f"Data date: <b>{self.kit['generated_at'][:10]}</b>", self.html)

    def test_every_embedded_price_matches_kit_json(self):
        embedded = {(s["service"], s["sku"]): s["price_usdc"] for s in self.svcs}
        self.assertEqual(embedded, self.kit_prices)

    def test_svc_count_equals_kit_entries(self):
        self.assertEqual(len(self.svcs), len(self.kit["entries"]))
        self.assertEqual(len({s["service"] for s in self.svcs}), 7)

    def test_known_prices(self):
        got = {(s["service"], s["sku"]): s["price_usdc"] for s in self.svcs}
        self.assertEqual(got[("royal-ruby", "ping")], 0.001)
        self.assertEqual(got[("royal-ruby", "law-lookup")], 0.005)
        self.assertEqual(got[("dispute-forge", "dispute-pack")], 0.01)
        self.assertEqual(got[("nanobanana", "generate-image")], 0.01)
        self.assertEqual(got[("briefsnap", "summarize")], 1.0)
        self.assertEqual(got[("sentry-forge", "dispute-pack")], 5.0)

    def test_dollar_001_tier_present(self):
        self.assertIn(0.001, [s["price_usdc"] for s in self.svcs])
        self.assertNotRegex(self.html, r"\{\{KIT_[A-Z0-9_]+\}\}")
        self.assertIn("$0.001", self.html)

    def test_unverified_entries_have_no_price_and_are_not_in_kit(self):
        self.assertTrue(self.unverified, "expected services advertised outside kit.json to be listed")
        for u in self.unverified:
            self.assertIsNone(u["price_usdc"])
            self.assertEqual(u["note"], gen.NOT_IN_KIT)
            self.assertNotIn((u["service"], u.get("sku")), self.kit_prices)

    def test_comparison_is_uncapped_and_has_annual_and_gas(self):
        self.assertNotIn("Math.min(m,", self.html)
        self.assertIn('id="peryear"', self.html)
        self.assertIn("365", self.html)
        self.assertIn("Gas caveat", self.html)
        self.assertIn("EIP-3009", self.html)

    def test_stale_claims_removed(self):
        self.assertNotIn("verified 2026-11-10", self.html)
        self.assertNotIn("live <code>/.well-known/x402.json</code> manifest", self.html)
        self.assertNotIn("Eleven paid APIs", self.html)
        self.assertNotIn("all 11", self.html)

    def test_generated_output_is_current(self):
        template = (HERE / "index.html").read_text(encoding="utf-8")
        expected = gen.render_index(template, self.kit, self.sha, self.meta["generated"])
        self.assertEqual(expected, self.html)


if __name__ == "__main__":
    unittest.main(verbosity=2)
