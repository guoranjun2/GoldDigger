from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from gold_digger import domain, storage


class StorageTests(unittest.TestCase):
    def test_bootstrap_project_creates_crypto_platform(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            storage.bootstrap_project(root)

            with storage.connect(root) as conn:
                platforms = {row["platform"] for row in storage.list_platforms(conn)}

            self.assertIn("crypto", platforms)

    def test_import_csv_and_snapshot_summary(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            (root / "data").mkdir()
            (root / "ledgers" / "polymarket").mkdir(parents=True)
            (root / "data" / "platforms.csv").write_text(
                "platform,display_name,status,bankroll_usd,base_currency,url,notes,created_at\n"
                "polymarket,Polymarket,active,10000,USD,,,2026-07-04T00:00:00+00:00\n",
                encoding="utf-8",
            )
            (root / "ledgers" / "polymarket" / "investments.csv").write_text(
                "date,timestamp,platform,action,market_id,market_title,market_url,category,instrument,side,"
                "quantity,price_usd,notional_usd,fees_usd,cash_delta_usd,cash_balance_usd,"
                "platform_exposure_usd,realized_pnl_usd,unrealized_pnl_usd,portfolio_value_usd,"
                "market_probability,subjective_probability,edge,confidence,horizon,status,thesis,risks,source_files,notes\n"
                "2026-07-04,2026-07-04T00:01:00+00:00,polymarket,NO_TRADE,,Daily scan,,macro,,WATCH,"
                ",,0,,0,10000,0,,0,10000,,,,0.5,,watch,No edge,,references/2026/07/04/source.md,\n",
                encoding="utf-8",
            )

            storage.bootstrap_project(root)
            with storage.connect(root) as conn:
                storage.init_database(conn)
                result = storage.import_csv_project(conn, root, replace=True)
                summary = storage.summarize_project(conn)

            self.assertEqual(result["entries"], 1)
            self.assertEqual(summary["totals"]["portfolio_value_usd"], 10000)
            self.assertEqual(summary["platforms"][0]["rows"], 1)

    def test_export_csv_writes_ledger(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            storage.bootstrap_project(root)
            with storage.connect(root) as conn:
                storage.init_database(conn)
                storage.add_entry(
                    conn,
                    {
                        "platform": "polymarket",
                        "action": "NO_TRADE",
                        "market_title": "Daily scan",
                        "source_files": "references/2026/07/04/source.md",
                    },
                )
                conn.commit()
                result = storage.export_csv_project(conn, root)

            ledger = root / "ledgers" / "polymarket" / "investments.csv"
            self.assertGreaterEqual(result["entries"], 1)
            self.assertIn("Daily scan", ledger.read_text(encoding="utf-8"))

    def test_polymarket_prediction_lifecycle_and_export(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            storage.bootstrap_project(root)
            with storage.connect(root) as conn:
                storage.init_database(conn)
                prediction = storage.add_polymarket_prediction(
                    conn,
                    {
                        "date": "2026-07-05",
                        "market_title": "Fed no change in July?",
                        "market_url": "https://polymarket.com/event/fed",
                        "category": "macro",
                        "side": "YES",
                        "predicted_outcome": "No change",
                        "market_probability": 0.9,
                        "subjective_probability": 0.89,
                        "confidence": 0.57,
                        "prediction_reason": "Market price is close to subjective probability, so track without trading.",
                        "resolution_criteria": "Use FOMC statement after July meeting.",
                        "due_date": "2026-07-29",
                        "source_files": "references/2026/07/05/source.md",
                    },
                )
                pending = storage.list_polymarket_predictions(conn, status="pending")
                checked = storage.check_polymarket_prediction(
                    conn,
                    int(prediction["id"]),
                    {
                        "status": "success",
                        "verification_date": "2026-07-29",
                        "verification_result": "FOMC held rates unchanged.",
                        "success_takeaway": "High-probability macro holds can be tracked without forcing a trade.",
                    },
                )
                summary = storage.summarize_project(conn)["polymarket_predictions"]
                result = storage.export_csv_project(conn, root)

            prediction_csv = root / "data" / "polymarket_predictions.csv"
            self.assertEqual(len(pending), 1)
            self.assertEqual(checked["status"], "success")
            self.assertEqual(summary["success"], 1)
            self.assertEqual(summary["pending"], 0)
            self.assertEqual(summary["accuracy"], 1)
            self.assertEqual(summary["predictions"][0]["latest_check"]["verification_result"], "FOMC held rates unchanged.")
            self.assertEqual(result["predictions"], 1)
            self.assertIn("Fed no change in July?", prediction_csv.read_text(encoding="utf-8"))

    def test_duplicate_polymarket_prediction_keeps_original_forecast(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            storage.bootstrap_project(root)
            with storage.connect(root) as conn:
                storage.init_database(conn)
                first = storage.add_polymarket_prediction(
                    conn,
                    {
                        "date": "2026-07-05",
                        "market_id": "market-1",
                        "market_title": "Will example resolve yes?",
                        "market_url": "https://polymarket.com/event/example",
                        "category": "macro",
                        "side": "YES",
                        "predicted_outcome": "True: resolves yes",
                        "market_probability": 0.6,
                        "subjective_probability": 0.64,
                        "confidence": 0.58,
                        "prediction_reason": "Original forecast.",
                        "due_date": "2026-07-31",
                    },
                )
                duplicate = storage.add_polymarket_prediction(
                    conn,
                    {
                        "date": "2026-07-06",
                        "market_id": "market-1",
                        "market_title": "Will example resolve yes?",
                        "market_url": "https://polymarket.com/event/example",
                        "category": "macro",
                        "side": "NO",
                        "predicted_outcome": "False: resolves no",
                        "market_probability": 0.4,
                        "subjective_probability": 0.36,
                        "confidence": 0.7,
                        "prediction_reason": "Changed forecast should not overwrite.",
                        "due_date": "2026-07-31",
                    },
                )
                checked = storage.check_polymarket_prediction(
                    conn,
                    int(first["id"]),
                    {
                        "status": "failed",
                        "verification_date": "2026-07-31",
                        "verification_result": "Resolved no.",
                        "failure_review": "The original forecast was wrong.",
                    },
                )
                rows = storage.list_polymarket_predictions(conn)

            self.assertEqual(duplicate["id"], first["id"])
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["date"], "2026-07-05")
            self.assertEqual(rows[0]["side"], "YES")
            self.assertEqual(rows[0]["predicted_outcome"], "True: resolves yes")
            self.assertEqual(rows[0]["prediction_reason"], "Original forecast.")
            self.assertEqual(checked["status"], "failed")
            self.assertEqual(checked["verification_result"], "Resolved no.")

    def test_polymarket_predictions_filter_sort_and_page(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            storage.bootstrap_project(root)
            with storage.connect(root) as conn:
                storage.init_database(conn)
                storage.add_polymarket_prediction(
                    conn,
                    {
                        "date": "2026-07-05",
                        "market_title": "AI model release this month?",
                        "category": "technology-ai",
                        "predicted_outcome": "YES",
                        "confidence": 0.61,
                        "prediction_reason": "Large model release news flow is elevated.",
                    },
                )
                storage.add_polymarket_prediction(
                    conn,
                    {
                        "date": "2026-07-06",
                        "market_title": "Fed no change?",
                        "category": "macro",
                        "predicted_outcome": "YES",
                        "confidence": 0.55,
                        "prediction_reason": "Macro pricing is stable.",
                    },
                )

                rows = storage.list_polymarket_predictions(
                    conn,
                    category="technology-ai",
                    query="model",
                    date_from="2026-07-05",
                    date_to="2026-07-05",
                    sort_by="confidence",
                    sort_direction="desc",
                    limit=1,
                    offset=0,
                )
                count = storage.count_polymarket_predictions(conn, category="technology-ai", query="model")

            self.assertEqual(count, 1)
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["market_title"], "AI model release this month?")

    def test_add_entry_rejects_duplicate_no_trade(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            storage.bootstrap_project(root)
            payload = {
                "platform": "polymarket",
                "date": "2026-07-05",
                "action": "NO_TRADE",
                "market_title": "Daily scan",
                "side": "WATCH",
            }
            with storage.connect(root) as conn:
                storage.init_database(conn)
                first = storage.add_entry(conn, payload)

                with self.assertRaisesRegex(domain.DomainError, "Duplicate ledger activity"):
                    storage.add_entry(conn, payload)

                rows = storage.list_entries(conn, platform="polymarket")

            self.assertTrue(first["idempotency_key"])
            self.assertEqual(len(rows), 1)

    def test_list_sources_extracts_markdown_metadata(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            source = root / "references" / "2026" / "07" / "05" / "source.md"
            source.parent.mkdir(parents=True)
            source.write_text(
                "# Example Source\n\n"
                "- URL: https://example.com/news\n"
                "- Source/publisher: Example News\n"
                "- Published date: 2026-07-05\n"
                "- Accessed date: 2026-07-05\n"
                "- Platform/opportunity: polymarket; rates\n"
                "- Category: macro\n\n"
                "## Key facts\n\n"
                "- First fact.\n"
                "- Second fact.\n\n"
                "## Investment relevance\n\n"
                "Changes sizing and risk review.\n",
                encoding="utf-8",
            )

            sources = storage.list_sources(root)

            self.assertEqual(len(sources), 1)
            self.assertEqual(sources[0]["title"], "Example Source")
            self.assertEqual(sources[0]["url"], "https://example.com/news")
            self.assertEqual(sources[0]["publisher"], "Example News")
            self.assertEqual(sources[0]["category"], "macro")
            self.assertEqual(sources[0]["published_day"], "2026-07-05")
            self.assertEqual(sources[0]["published_time"], "")
            self.assertEqual(sources[0]["key_facts"], ["First fact.", "Second fact."])
            self.assertIn("Changes sizing", sources[0]["relevance"])

    def test_list_sources_extracts_published_time(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            source = root / "references" / "2026" / "07" / "05" / "source.md"
            source.parent.mkdir(parents=True)
            source.write_text(
                "# Timed Source\n\n"
                "- URL: https://example.com/news\n"
                "- Source/publisher: Example News\n"
                "- Published date: 2026-07-05 12:15 pm\n"
                "- Platform/opportunity: us-stocks\n"
                "- Category: macro\n",
                encoding="utf-8",
            )

            sources = storage.list_sources(root)

            self.assertEqual(sources[0]["published_day"], "2026-07-05")
            self.assertEqual(sources[0]["published_time"], "12:15")

    def test_combined_published_accessed_label_is_accessed_metadata(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            source = root / "references" / "2026" / "07" / "05" / "source.md"
            source.parent.mkdir(parents=True)
            source.write_text(
                "# Accessed Source\n\n"
                "- Published/accessed date: accessed 2026-07-05\n"
                "- Source/publisher: Example News\n",
                encoding="utf-8",
            )

            sources = storage.list_sources(root)

            self.assertEqual(sources[0]["published_date"], "")
            self.assertEqual(sources[0]["accessed_date"], "accessed 2026-07-05")

    def test_list_sources_drops_unsafe_urls(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            source = root / "references" / "2026" / "07" / "05" / "source.md"
            source.parent.mkdir(parents=True)
            source.write_text(
                "# Unsafe Source\n\n"
                "- URL: javascript:alert(1)\n"
                "- Source/publisher: Example News\n",
                encoding="utf-8",
            )

            sources = storage.list_sources(root)

            self.assertEqual(sources[0]["url"], "")

    def test_ensure_periodic_reports_writes_sqlite_records(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            storage.bootstrap_project(root)
            existing = root / "reports" / "2026" / "07" / "05" / "daily-report.md"
            existing.parent.mkdir(parents=True)
            existing.write_text("manual notes", encoding="utf-8")

            with storage.connect(root) as conn:
                storage.init_database(conn)
                reports = storage.ensure_periodic_reports(conn, root, "2026-07-05")
                stored = storage.list_reports(conn)

            self.assertEqual({report["period"] for report in reports}, {"daily", "weekly", "monthly"})
            self.assertEqual(existing.read_text(encoding="utf-8"), "manual notes")
            self.assertEqual(len(stored), 3)
            self.assertTrue(all(report["path"].startswith("sqlite:reports/") for report in reports))
            self.assertIn("GoldDigger", stored[0]["title"])

    def test_sync_research_sources_writes_sqlite_table(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            storage.bootstrap_project(root)
            source = root / "references" / "2026" / "07" / "05" / "source.md"
            source.parent.mkdir(parents=True)
            source.write_text(
                "# Example Source\n\n"
                "- URL: https://example.com/news\n"
                "- Source/publisher: Example News\n"
                "- Published date: 2026-07-05\n"
                "- Platform/opportunity: polymarket\n"
                "- Category: macro\n\n"
                "## Key facts\n\n"
                "- First fact.\n\n"
                "## Investment relevance\n\n"
                "Changes probability.\n",
                encoding="utf-8",
            )

            with storage.connect(root) as conn:
                storage.init_database(conn)
                synced = storage.sync_research_sources(conn, root)
                rows = storage.list_research_sources(conn, query="probability", sort_by="title")

            self.assertEqual(synced, 1)
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["title"], "Example Source")
            self.assertEqual(rows[0]["key_facts"], ["First fact."])

    def test_trade_buy_creates_position_and_preserves_deferred_pnl(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            storage.bootstrap_project(root)
            with storage.connect(root) as conn:
                storage.init_database(conn)
                result = storage.record_trade(
                    conn,
                    {
                        "platform": "polymarket",
                        "action": "BUY",
                        "market_title": "Example market",
                        "side": "YES",
                        "quantity": 10,
                        "price_usd": 10,
                        "fees_usd": 1,
                    },
                )
                summary = storage.summarize_project(conn)

            entry = result["entry"]
            position = result["position"]
            polymarket = next(row for row in summary["platforms"] if row["platform"] == "polymarket")
            self.assertEqual(entry["action"], "BUY")
            self.assertTrue(entry["position_id"])
            self.assertEqual(position["quantity_open"], 10)
            self.assertEqual(position["cost_basis_open_usd"], 100)
            self.assertEqual(position["realized_pnl_usd"], 0)
            self.assertEqual(polymarket["cash_balance_usd"], 9899)
            self.assertEqual(polymarket["exposure_usd"], 100)
            self.assertEqual(polymarket["portfolio_value_usd"], 9999)

    def test_trade_rejects_duplicate_buy_before_second_position(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            storage.bootstrap_project(root)
            payload = {
                "platform": "polymarket",
                "date": "2026-07-05",
                "action": "BUY",
                "market_title": "Example market",
                "side": "YES",
                "quantity": 10,
                "price_usd": 10,
            }
            with storage.connect(root) as conn:
                storage.init_database(conn)
                first = storage.record_trade(conn, payload)

                with self.assertRaisesRegex(domain.DomainError, "Duplicate ledger activity"):
                    storage.record_trade(conn, payload)

                positions = storage.list_positions(conn, platform="polymarket")
                rows = storage.list_entries(conn, platform="polymarket")

            self.assertTrue(first["entry"]["idempotency_key"])
            self.assertEqual(len(positions), 1)
            self.assertEqual(len(rows), 1)

    def test_trade_sell_computes_realized_pnl_from_open_position(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            storage.bootstrap_project(root)
            with storage.connect(root) as conn:
                storage.init_database(conn)
                buy = storage.record_trade(
                    conn,
                    {
                        "platform": "polymarket",
                        "action": "BUY",
                        "market_title": "Example market",
                        "side": "YES",
                        "quantity": 10,
                        "price_usd": 10,
                        "fees_usd": 1,
                    },
                )
                sell = storage.record_trade(
                    conn,
                    {
                        "platform": "polymarket",
                        "action": "SELL",
                        "position_id": buy["entry"]["position_id"],
                        "quantity": 4,
                        "price_usd": 12,
                        "fees_usd": 0.5,
                    },
                )
                summary = storage.summarize_project(conn)

            position = sell["position"]
            polymarket = next(row for row in summary["platforms"] if row["platform"] == "polymarket")
            self.assertAlmostEqual(sell["entry"]["realized_pnl_usd"], 7.1)
            self.assertAlmostEqual(position["quantity_open"], 6)
            self.assertAlmostEqual(position["cost_basis_open_usd"], 60)
            self.assertAlmostEqual(position["fees_open_usd"], 0.6)
            self.assertAlmostEqual(position["realized_pnl_usd"], 7.1)
            self.assertAlmostEqual(polymarket["cash_balance_usd"], 9946.5)
            self.assertAlmostEqual(polymarket["exposure_usd"], 60)
            self.assertAlmostEqual(polymarket["portfolio_value_usd"], 10006.5)

    def test_trade_sell_rejects_more_than_open_position(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            storage.bootstrap_project(root)
            with storage.connect(root) as conn:
                storage.init_database(conn)
                buy = storage.record_trade(
                    conn,
                    {
                        "platform": "polymarket",
                        "action": "BUY",
                        "market_title": "Example market",
                        "side": "YES",
                        "quantity": 10,
                        "price_usd": 10,
                    },
                )

                with self.assertRaisesRegex(domain.DomainError, "exceeds open position"):
                    storage.record_trade(
                        conn,
                        {
                            "platform": "polymarket",
                            "action": "SELL",
                            "position_id": buy["entry"]["position_id"],
                            "quantity": 11,
                            "price_usd": 10,
                        },
                    )

    def test_trade_settle_allows_zero_value_outcome(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            storage.bootstrap_project(root)
            with storage.connect(root) as conn:
                storage.init_database(conn)
                buy = storage.record_trade(
                    conn,
                    {
                        "platform": "polymarket",
                        "action": "BUY",
                        "market_title": "Example market",
                        "side": "YES",
                        "quantity": 10,
                        "price_usd": 0.42,
                        "fees_usd": 0.1,
                    },
                )
                settled = storage.record_trade(
                    conn,
                    {
                        "platform": "polymarket",
                        "action": "SETTLE",
                        "position_id": buy["entry"]["position_id"],
                        "close_all": True,
                        "price_usd": 0,
                    },
                )
                summary = storage.summarize_project(conn)

            position = settled["position"]
            polymarket = next(row for row in summary["platforms"] if row["platform"] == "polymarket")
            self.assertEqual(position["status"], "settled")
            self.assertAlmostEqual(settled["entry"]["realized_pnl_usd"], -4.3)
            self.assertAlmostEqual(polymarket["portfolio_value_usd"], 9995.7)

    def test_daily_run_guard_blocks_accidental_duplicate_run(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            storage.bootstrap_project(root)
            with storage.connect(root) as conn:
                storage.init_database(conn)
                first = storage.begin_run(conn, raw_date="2026-07-05")

                with self.assertRaisesRegex(domain.DomainError, "already running"):
                    storage.begin_run(conn, raw_date="2026-07-05")

                completed = storage.complete_run(conn, raw_date="2026-07-05", notes="done")

                with self.assertRaisesRegex(domain.DomainError, "already completed"):
                    storage.begin_run(conn, raw_date="2026-07-05")

                forced = storage.begin_run(conn, raw_date="2026-07-05", force=True)

            self.assertEqual(first["status"], "running")
            self.assertEqual(completed["status"], "completed")
            self.assertEqual(forced["status"], "running-forced")


if __name__ == "__main__":
    unittest.main()
