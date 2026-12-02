"""Tests for the Early Momentum paper trader: paper host only, sizing, separation."""

import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

from momentum_trader import broker as B


class Trader(unittest.TestCase):
    def test_only_the_paper_host(self):
        with open(os.path.join(ROOT, "momentum_trader", "broker.py"), encoding="utf-8") as fh:
            src = fh.read()
        hosts = set(re.findall(r"https://([a-z0-9.-]+)", src))
        self.assertEqual(hosts, {"paper-api.alpaca.markets"})
        self.assertNotIn("api.alpaca.markets/", src.replace("paper-api.alpaca.markets/", ""))

    def test_no_secret_in_code(self):
        for f in os.listdir(os.path.join(ROOT, "momentum_trader")):
            if f.endswith(".py"):
                with open(os.path.join(ROOT, "momentum_trader", f), encoding="utf-8") as fh:
                    self.assertIsNone(re.search(r"PK[A-Z0-9]{16,}", fh.read()), f)

    def test_sizing(self):
        self.assertEqual(B.size(2.50, 1000), 300)      # $750 per-stock cap
        self.assertEqual(B.size(2.50, 400), 160)       # what is left of today's budget
        self.assertEqual(B.size(800, 1000), 0)         # one share does not fit the $750 cap
        self.assertEqual(B.size(5, 3), 0)

    def test_trailing_stop_is_5_percent(self):
        self.assertEqual(B.TRAIL_PERCENT, 5.0)

    def test_scanner_never_imports_the_trader(self):
        pkg = os.path.join(ROOT, "early_momentum")
        for f in os.listdir(pkg):
            if f.endswith(".py"):
                with open(os.path.join(pkg, f), encoding="utf-8") as fh:
                    self.assertNotIn("momentum_trader", fh.read(), f)


if __name__ == "__main__":
    unittest.main()
