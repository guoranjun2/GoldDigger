# GoldDigger Current Documentation

## Purpose

GoldDigger is a local simulated investment workflow for four platforms:

- A-shares
- US stocks
- Crypto assets
- Polymarket

Every account starts from simulated cash. The app must never execute real trades. All decisions, position events, research sources, prediction checks, and reports are kept for auditability.

## Runtime Model

SQLite is the source of truth:

- `platforms` stores platform cash and account metadata.
- `ledger_entries` stores simulated decisions and trade audit rows.
- `positions` and `position_events` store cost basis, marks, closes, settlements, and PnL.
- `polymarket_predictions` stores the original prediction call for each tracked event.
- `polymarket_prediction_checks` stores follow-up checks, verification notes, success reviews, and failure reviews.
- `research_sources` stores source metadata, key facts, relevance notes, URLs, publishers, platform tags, categories, and captured source content.
- `reports` stores daily, weekly, and monthly reports.
- `daily_runs` prevents accidental duplicate daily workflows.

CSV files are audit exports and bootstrap inputs. They are not the primary ledger.

## Daily Workflow

1. Initialize or inspect the SQLite database.
2. Review existing positions and prediction events before looking for new opportunities.
3. Research all four platforms with a broad source set, not only platform-native data.
4. Save research directly into `research_sources`.
5. Decide whether to buy, sell, mark, settle, or record no trade based on remaining simulated cash.
6. Update positions through the `trade` command so ledger and position state stay consistent.
7. Track roughly 20 active Polymarket prediction events across politics, macro, finance, crypto, sports, geopolitics, culture, technology, and AI.
8. Write daily, weekly, and monthly report records into `reports`.
9. Export CSV audit files after state changes.

Normal runs do not create dated `references/` folders, Markdown reports, or static dashboard HTML.

## Polymarket Prediction Rules

A prediction is made once. The original forecast side, outcome text, probability, confidence, reasoning, and creation date must not be changed later.

When a new candidate appears, the system checks for duplicates in this order:

1. `market_id`
2. `market_url`
3. `market_title` plus `due_date`

If a duplicate exists, the original row is reused and no new prediction is inserted. Later work belongs in `polymarket_prediction_checks`, where the system can update pending review notes, verification status, success takeaways, and failure postmortems after the event matures.

Display rules:

- Prediction direction is shown as `True` or `False`.
- The prediction and verification status are highlighted as compact status badges.
- Notes should explain reasoning, validation rules, catalysts, risks, and postmortems without repeating the `True:` or `False:` prefix.

## Research Standard

Research should use higher-value external evidence as well as platform data. Examples include official filings, exchange data, company releases, regulator notices, macro data, reputable financial media, market data APIs, odds/probability markets, and relevant peer or benchmark signals.

Short agent-authored fields should use the user's system language. Long raw source captures can remain in their original language, especially `html_content`.

## Local Commands

```bash
python3 scripts/gold_digger.py init-db --project-root /Users/peter/dev/GoldDigger
python3 scripts/gold_digger.py import-csv --project-root /Users/peter/dev/GoldDigger
python3 scripts/gold_digger.py snapshot --project-root /Users/peter/dev/GoldDigger
python3 scripts/gold_digger.py serve --project-root /Users/peter/dev/GoldDigger --port 8765
python3 scripts/gold_digger.py export-csv --project-root /Users/peter/dev/GoldDigger
python3 scripts/gold_digger.py reset-data --project-root /Users/peter/dev/GoldDigger
```

Open the app at `http://127.0.0.1:8765/`.

## Repository Hygiene

Tracked files contain source code, tests, documentation, seed/export CSVs, and static web assets. Runtime SQLite files and local tool artifacts are ignored.

Before publishing a clean state:

```bash
python3 scripts/gold_digger.py reset-data --project-root /Users/peter/dev/GoldDigger
python3 scripts/gold_digger.py export-csv --project-root /Users/peter/dev/GoldDigger
PYTHONPATH=src python3 -m unittest tests.test_storage tests.test_domain
```
