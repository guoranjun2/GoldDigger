from __future__ import annotations

import unittest

from gold_digger import domain


class DomainTests(unittest.TestCase):
    def test_buy_entry_derives_cash_and_exposure(self) -> None:
        current = domain.account_state([], 10000)
        entry = domain.normalize_entry(
            {
                "action": "BUY",
                "notional_usd": 250,
                "fees_usd": 1,
                "market_probability": 0.42,
                "subjective_probability": 0.5,
            },
            platform="polymarket",
            current_state=current,
        )

        self.assertEqual(entry["cash_delta_usd"], -251)
        self.assertEqual(entry["cash_balance_usd"], 9749)
        self.assertEqual(entry["platform_exposure_usd"], 250)
        self.assertAlmostEqual(entry["edge"], 0.08)

    def test_rejects_buy_above_virtual_cash(self) -> None:
        current = domain.account_state([], 100)

        with self.assertRaises(domain.DomainError):
            domain.normalize_entry(
                {"action": "BUY", "notional_usd": 101},
                platform="polymarket",
                current_state=current,
            )

    def test_source_paths_must_be_project_relative(self) -> None:
        with self.assertRaises(domain.DomainError):
            domain.split_sources("../secret.md")


if __name__ == "__main__":
    unittest.main()
