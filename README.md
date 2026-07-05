# GoldDigger

GoldDigger is a local simulated investment research app for A-shares, US stocks, crypto assets, and Polymarket.

SQLite is the primary runtime store. CSV files are audit exports and bootstrap seeds only. All trades, cash, holdings, prediction records, and PnL are simulated.

## Quick Start

```bash
python3 scripts/gold_digger.py init-db --project-root /Users/peter/dev/GoldDigger
python3 scripts/gold_digger.py import-csv --project-root /Users/peter/dev/GoldDigger
python3 scripts/gold_digger.py serve --project-root /Users/peter/dev/GoldDigger --port 8765
```

Open `http://127.0.0.1:8765`.

The web app is split into four pages:

- `/` - all-platform overview.
- `/a-shares` - A-shares research, ledger, charts, and decision entry.
- `/us-stocks` - US stocks research, ledger, charts, and decision entry.
- `/crypto` - crypto asset research, ledger, charts, and decision entry.
- `/polymarket` - Polymarket research, ledger, charts, and decision entry.
- `/polymarket-predictions` - Polymarket prediction audit table with pending checks, outcomes, postmortems, category/date filters, sortable columns, search, and pagination.
- `/reports` - automatic daily, weekly, and monthly report review.

Daily, weekly, and monthly reports are stored in SQLite. The frontend displays report status from the database; normal runs do not create Markdown report files.

## Common Commands

```bash
python3 scripts/gold_digger.py snapshot --project-root /Users/peter/dev/GoldDigger
python3 scripts/gold_digger.py begin-run --project-root /Users/peter/dev/GoldDigger --run-type daily
python3 scripts/gold_digger.py add-entry --project-root /Users/peter/dev/GoldDigger --platform polymarket --action NO_TRADE --market-title "Daily scan"
python3 scripts/gold_digger.py trade --project-root /Users/peter/dev/GoldDigger --platform polymarket --action BUY --market-title "Example market" --side YES --quantity 10 --price-usd 0.42 --fees-usd 0.10
python3 scripts/gold_digger.py trade --project-root /Users/peter/dev/GoldDigger --platform polymarket --action MARK --position-id polymarket-20260705-example-market-yes --quantity 10 --price-usd 0.50
python3 scripts/gold_digger.py trade --project-root /Users/peter/dev/GoldDigger --platform polymarket --action SETTLE --position-id polymarket-20260705-example-market-yes --close-all --price-usd 1
python3 scripts/gold_digger.py predictions --project-root /Users/peter/dev/GoldDigger --status pending --category macro --search Fed --sort-by date --sort-direction desc --page-size 20
python3 scripts/gold_digger.py prediction-add --project-root /Users/peter/dev/GoldDigger --market-title "Fed no change in July?" --predicted-outcome "No change" --prediction-reason "Tracked macro prediction."
python3 scripts/gold_digger.py prediction-check --project-root /Users/peter/dev/GoldDigger --prediction-id 1 --status success --verification-result "Resolved as expected" --success-takeaway "Reasoning pattern worth reusing."
python3 scripts/gold_digger.py complete-run --project-root /Users/peter/dev/GoldDigger --run-type daily --notes "Daily review complete"
python3 scripts/gold_digger.py export-csv --project-root /Users/peter/dev/GoldDigger
python3 scripts/gold_digger.py reset-data --project-root /Users/peter/dev/GoldDigger
```

Use `trade` for every simulated `BUY`, `MARK`, `SELL`, and `SETTLE`. It writes the ledger row and updates the position engine in one transaction, so realized PnL is deferred until a later sell or settlement has enough price, quantity, fee, and cost-basis information. Keep `add-entry` for `NO_TRADE`, corrections, and low-level audit rows.

Use `begin-run` before a daily workflow and `complete-run` at the end. If the same date/run type is started again by accident, the CLI stops before appending duplicate decisions. Ledger rows also receive an `idempotency_key`, so repeated `NO_TRADE`, `BUY`, `MARK`, `SELL`, or `SETTLE` payloads are rejected instead of being appended twice.

## Data Layout

- `data/gold_digger.sqlite` - local runtime database, ignored by Git.
- `data/platforms.csv` - auditable platform seed/export.
- `data/polymarket_predictions.csv` - auditable prediction export.
- `ledgers/{platform}/investments.csv` - auditable ledger export.
- `positions` and `position_events` SQLite tables - position-level cost basis, marks, closes, and deferred PnL state.
- `polymarket_predictions` and `polymarket_prediction_checks` SQLite tables - immutable prediction calls, follow-up checks, verification status, success takeaways, and failure postmortems.
- `research_sources` SQLite table - source metadata, key facts, relevance notes, and captured `html_content`.
- `reports` SQLite table - daily, weekly, and monthly reports.
- `daily_runs` SQLite table - guarded daily workflow starts/completions to stop accidental duplicate runs.
- `src/gold_digger/` - application package.

## Documentation

Current documentation is kept in `docs/README.md`. The older split `doc/` and version-by-version `docs/*.md` files were removed to keep one documentation source.

Do not connect this app to real-money trading without a separate authorization, review, and confirmation flow.
