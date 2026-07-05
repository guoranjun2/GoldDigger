"""Command-line interface for GoldDigger."""

from __future__ import annotations

import argparse
import json
from typing import Any

from . import domain, storage
from .web.server import serve


def command_init_db(args: argparse.Namespace) -> None:
    root = storage.project_root(args.project_root)
    storage.bootstrap_project(root)
    print(f"Initialized SQLite database at {storage.database_path(root)}")


def command_import_csv(args: argparse.Namespace) -> None:
    root = storage.project_root(args.project_root)
    storage.bootstrap_project(root)
    with storage.connect(root) as conn:
        storage.init_database(conn)
        result = storage.import_csv_project(conn, root, replace=args.replace)
    print(json.dumps(result, ensure_ascii=False))


def command_export_csv(args: argparse.Namespace) -> None:
    root = storage.project_root(args.project_root)
    with storage.connect(root) as conn:
        storage.init_database(conn)
        result = storage.export_csv_project(conn, root)
    print(json.dumps(result, ensure_ascii=False))


def command_snapshot(args: argparse.Namespace) -> None:
    root = storage.project_root(args.project_root)
    storage.bootstrap_project(root)
    with storage.connect(root) as conn:
        storage.init_database(conn)
        summary = storage.summarize_project(conn)
    if args.json:
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        return
    print("platform,cash,exposure,portfolio,return_pct,realized,unrealized,rows,sourced_rows")
    for platform in summary["platforms"]:
        print(
            ",".join(
                [
                    str(platform["platform"]),
                    domain.stringify(platform["cash_balance_usd"]),
                    domain.stringify(platform["exposure_usd"]),
                    domain.stringify(platform["portfolio_value_usd"]),
                    domain.stringify(platform["return_pct"]),
                    domain.stringify(platform["realized_pnl_usd"]),
                    domain.stringify(platform["unrealized_pnl_usd"]),
                    str(platform["rows"]),
                    str(platform["sourced_rows"]),
                ]
            )
        )


def command_add_entry(args: argparse.Namespace) -> None:
    root = storage.project_root(args.project_root)
    storage.bootstrap_project(root)
    raw = {
        key: value
        for key, value in vars(args).items()
        if key not in {"func", "project_root", "allow_negative_cash"}
    }
    with storage.connect(root) as conn:
        storage.init_database(conn)
        entry = storage.add_entry(conn, raw, allow_negative_cash=args.allow_negative_cash)
        conn.commit()
    print(f"Appended {entry['action']} row #{entry['id']} to {storage.database_path(root)}")


def command_trade(args: argparse.Namespace) -> None:
    root = storage.project_root(args.project_root)
    storage.bootstrap_project(root)
    raw = {
        key: value
        for key, value in vars(args).items()
        if key not in {"func", "project_root", "allow_negative_cash"}
    }
    with storage.connect(root) as conn:
        storage.init_database(conn)
        result = storage.record_trade(conn, raw, allow_negative_cash=args.allow_negative_cash)
        conn.commit()
    entry = result["entry"]
    position = result["position"] or {}
    print(
        "Recorded {action} row #{row_id} for position {position_id} "
        "(status {status}) in {database}".format(
            action=entry["action"],
            row_id=entry["id"],
            position_id=entry["position_id"],
            status=position.get("status", ""),
            database=storage.database_path(root),
        )
    )


def command_daily_report(args: argparse.Namespace) -> None:
    root = storage.project_root(args.project_root)
    storage.bootstrap_project(root)
    with storage.connect(root) as conn:
        storage.init_database(conn)
        output = storage.write_daily_report(conn, root, args.date, force=args.force)
    print(f"Wrote daily report to {output}")


def command_begin_run(args: argparse.Namespace) -> None:
    root = storage.project_root(args.project_root)
    storage.bootstrap_project(root)
    with storage.connect(root) as conn:
        storage.init_database(conn)
        row = storage.begin_run(
            conn,
            raw_date=args.date,
            run_type=args.run_type,
            platform=args.platform,
            notes=args.notes or "",
            force=args.force,
        )
        conn.commit()
    print(json.dumps(row, ensure_ascii=False))


def command_complete_run(args: argparse.Namespace) -> None:
    root = storage.project_root(args.project_root)
    storage.bootstrap_project(root)
    with storage.connect(root) as conn:
        storage.init_database(conn)
        row = storage.complete_run(
            conn,
            raw_date=args.date,
            run_type=args.run_type,
            platform=args.platform,
            notes=args.notes or "",
        )
        conn.commit()
    print(json.dumps(row, ensure_ascii=False))


def command_runs(args: argparse.Namespace) -> None:
    root = storage.project_root(args.project_root)
    storage.bootstrap_project(root)
    with storage.connect(root) as conn:
        storage.init_database(conn)
        rows = storage.list_runs(conn, limit=args.limit)
    print(json.dumps(rows, ensure_ascii=False, indent=2))


def command_reset_data(args: argparse.Namespace) -> None:
    root = storage.project_root(args.project_root)
    storage.bootstrap_project(root)
    with storage.connect(root) as conn:
        storage.init_database(conn)
        result = storage.reset_project_data(conn, root, clear_files=not args.keep_files)
    print(json.dumps(result, ensure_ascii=False, indent=2))


def command_predictions(args: argparse.Namespace) -> None:
    root = storage.project_root(args.project_root)
    storage.bootstrap_project(root)
    limit = args.page_size or args.limit
    offset = max(0, args.page - 1) * limit if limit is not None else None
    with storage.connect(root) as conn:
        storage.init_database(conn)
        rows = storage.list_polymarket_predictions(
            conn,
            status=args.status,
            category=args.category,
            query=args.search,
            date_from=args.date_from,
            date_to=args.date_to,
            sort_by=args.sort_by,
            sort_direction=args.sort_direction,
            limit=limit,
            offset=offset,
        )
    print(json.dumps(rows, ensure_ascii=False, indent=2))


def command_prediction_add(args: argparse.Namespace) -> None:
    root = storage.project_root(args.project_root)
    storage.bootstrap_project(root)
    raw = {
        key: value
        for key, value in vars(args).items()
        if key not in {"func", "project_root"}
    }
    with storage.connect(root) as conn:
        storage.init_database(conn)
        prediction = storage.add_polymarket_prediction(conn, raw)
        conn.commit()
    print(json.dumps(prediction, ensure_ascii=False, indent=2))


def command_prediction_check(args: argparse.Namespace) -> None:
    root = storage.project_root(args.project_root)
    storage.bootstrap_project(root)
    raw = {
        key: value
        for key, value in vars(args).items()
        if key not in {"func", "project_root", "prediction_id"}
    }
    with storage.connect(root) as conn:
        storage.init_database(conn)
        prediction = storage.check_polymarket_prediction(conn, args.prediction_id, raw)
        conn.commit()
    print(json.dumps(prediction, ensure_ascii=False, indent=2))


def command_serve(args: argparse.Namespace) -> None:
    root = storage.project_root(args.project_root)
    storage.bootstrap_project(root)
    serve(root, host=args.host, port=args.port)


def add_entry_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--project-root")
    parser.add_argument("--platform", required=True)
    parser.add_argument("--date")
    parser.add_argument("--position-id")
    parser.add_argument("--idempotency-key")
    parser.add_argument("--action", required=True, choices=domain.ACTIONS)
    parser.add_argument("--market-id")
    parser.add_argument("--market-title")
    parser.add_argument("--market-url")
    parser.add_argument("--category", default="other")
    parser.add_argument("--instrument")
    parser.add_argument("--side")
    parser.add_argument("--quantity", type=float)
    parser.add_argument("--price-usd", type=float)
    parser.add_argument("--notional-usd", type=float)
    parser.add_argument("--fees-usd", type=float)
    parser.add_argument("--cash-delta-usd", type=float)
    parser.add_argument("--cash-balance-usd", type=float)
    parser.add_argument("--platform-exposure-usd", type=float)
    parser.add_argument("--realized-pnl-usd", type=float)
    parser.add_argument("--unrealized-pnl-usd", type=float)
    parser.add_argument("--portfolio-value-usd", type=float)
    parser.add_argument("--market-probability", type=float)
    parser.add_argument("--subjective-probability", type=float)
    parser.add_argument("--edge", type=float)
    parser.add_argument("--confidence", type=float)
    parser.add_argument("--horizon")
    parser.add_argument("--status")
    parser.add_argument("--thesis")
    parser.add_argument("--risks")
    parser.add_argument("--source-files")
    parser.add_argument("--notes")
    parser.add_argument("--allow-negative-cash", action="store_true")


def prediction_args(parser: argparse.ArgumentParser, *, check: bool = False) -> None:
    parser.add_argument("--project-root")
    if check:
        parser.add_argument("--prediction-id", type=int, required=True)
        parser.add_argument("--status", required=True, choices=sorted(domain.PREDICTION_STATUSES))
        parser.add_argument("--verification-result")
        parser.add_argument("--verification-date")
        parser.add_argument("--verification-notes")
        parser.add_argument("--success-takeaway")
        parser.add_argument("--failure-review")
        parser.add_argument("--source-files")
        return
    parser.add_argument("--date")
    parser.add_argument("--market-id")
    parser.add_argument("--market-title", required=True)
    parser.add_argument("--market-url")
    parser.add_argument("--category", default="other")
    parser.add_argument("--side")
    parser.add_argument("--predicted-outcome", required=True)
    parser.add_argument("--market-probability", type=float)
    parser.add_argument("--subjective-probability", type=float)
    parser.add_argument("--confidence", type=float)
    parser.add_argument("--prediction-reason", required=True)
    parser.add_argument("--resolution-criteria")
    parser.add_argument("--due-date")
    parser.add_argument("--source-files")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="GoldDigger SQLite app")
    subparsers = parser.add_subparsers(dest="command", required=True)

    init_db = subparsers.add_parser("init-db", help="Create project folders and SQLite schema")
    init_db.add_argument("--project-root")
    init_db.set_defaults(func=command_init_db)

    import_csv = subparsers.add_parser("import-csv", help="Import existing CSV ledgers into SQLite")
    import_csv.add_argument("--project-root")
    import_csv.add_argument("--replace", action="store_true", help="Delete existing SQLite rows before import")
    import_csv.set_defaults(func=command_import_csv)

    export_csv = subparsers.add_parser("export-csv", help="Export SQLite platforms and ledgers back to CSV")
    export_csv.add_argument("--project-root")
    export_csv.set_defaults(func=command_export_csv)

    snapshot = subparsers.add_parser("snapshot", help="Print virtual account state")
    snapshot.add_argument("--project-root")
    snapshot.add_argument("--json", action="store_true")
    snapshot.set_defaults(func=command_snapshot)

    add = subparsers.add_parser("add-entry", help="Append a ledger row to SQLite")
    add_entry_args(add)
    add.set_defaults(func=command_add_entry)

    trade = subparsers.add_parser("trade", help="Record BUY, MARK, SELL, or SETTLE through the position engine")
    add_entry_args(trade)
    trade.add_argument("--close-all", action="store_true", help="Close the full open quantity for SELL or SETTLE")
    trade.set_defaults(func=command_trade)

    begin_run = subparsers.add_parser("begin-run", help="Start a guarded daily workflow run")
    begin_run.add_argument("--project-root")
    begin_run.add_argument("--date")
    begin_run.add_argument("--run-type", default="daily")
    begin_run.add_argument("--platform")
    begin_run.add_argument("--notes")
    begin_run.add_argument("--force", action="store_true", help="Intentional rerun; does not bypass ledger idempotency")
    begin_run.set_defaults(func=command_begin_run)

    complete_run = subparsers.add_parser("complete-run", help="Mark a guarded daily workflow run complete")
    complete_run.add_argument("--project-root")
    complete_run.add_argument("--date")
    complete_run.add_argument("--run-type", default="daily")
    complete_run.add_argument("--platform")
    complete_run.add_argument("--notes")
    complete_run.set_defaults(func=command_complete_run)

    runs = subparsers.add_parser("runs", help="List guarded workflow runs")
    runs.add_argument("--project-root")
    runs.add_argument("--limit", type=int, default=30)
    runs.set_defaults(func=command_runs)

    reset_data = subparsers.add_parser("reset-data", help="Clear GoldDigger business data and old source/report artifacts")
    reset_data.add_argument("--project-root")
    reset_data.add_argument("--keep-files", action="store_true", help="Only clear SQLite tables; keep reference/report/export files")
    reset_data.set_defaults(func=command_reset_data)

    predictions = subparsers.add_parser("predictions", help="List Polymarket prediction tracking rows")
    predictions.add_argument("--project-root")
    predictions.add_argument("--status", help="pending, success, failed, void, or unverified")
    predictions.add_argument("--category")
    predictions.add_argument("--search")
    predictions.add_argument("--date-from")
    predictions.add_argument("--date-to")
    predictions.add_argument("--sort-by")
    predictions.add_argument("--sort-direction", choices=["asc", "desc"])
    predictions.add_argument("--page", type=int, default=1)
    predictions.add_argument("--page-size", type=int)
    predictions.add_argument("--limit", type=int)
    predictions.set_defaults(func=command_predictions)

    prediction_add = subparsers.add_parser("prediction-add", help="Add a Polymarket prediction to track")
    prediction_args(prediction_add)
    prediction_add.set_defaults(func=command_prediction_add)

    prediction_check = subparsers.add_parser("prediction-check", help="Update a tracked Polymarket prediction")
    prediction_args(prediction_check, check=True)
    prediction_check.set_defaults(func=command_prediction_check)

    report = subparsers.add_parser("daily-report", help="Create a daily review report template")
    report.add_argument("--project-root")
    report.add_argument("--date")
    report.add_argument("--force", action="store_true")
    report.set_defaults(func=command_daily_report)

    server = subparsers.add_parser("serve", help="Run the local web app")
    server.add_argument("--project-root")
    server.add_argument("--host", default="127.0.0.1")
    server.add_argument("--port", type=int, default=8765)
    server.set_defaults(func=command_serve)

    return parser


def main(argv: list[str] | None = None) -> None:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        args.func(args)
    except domain.DomainError as exc:
        raise SystemExit(str(exc)) from exc


if __name__ == "__main__":
    main()
