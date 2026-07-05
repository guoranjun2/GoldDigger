"""SQLite persistence and CSV import/export for GoldDigger."""

from __future__ import annotations

import csv
import datetime as dt
import hashlib
import json
import re
import sqlite3
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from . import domain


SCHEMA_VERSION = "6"

LEDGER_COLUMNS_SQL = ", ".join(domain.LEDGER_FIELDS)
LEDGER_PLACEHOLDERS = ", ".join(["?"] * len(domain.LEDGER_FIELDS))
EPSILON = 0.000001

POSITION_FIELDS = [
    "position_id",
    "platform",
    "market_id",
    "market_title",
    "market_url",
    "category",
    "instrument",
    "side",
    "status",
    "opened_at",
    "closed_at",
    "quantity_open",
    "cost_basis_open_usd",
    "fees_open_usd",
    "realized_pnl_usd",
    "market_value_usd",
    "unrealized_pnl_usd",
    "last_price_usd",
    "last_mark_at",
    "source_files",
    "notes",
]

PREDICTION_FIELDS = [
    field for field in domain.POLYMARKET_PREDICTION_FIELDS if field not in {"id", "created_at", "updated_at"}
]


def project_root(raw: str | None = None) -> Path:
    return Path(raw or domain.DEFAULT_PROJECT_ROOT).expanduser().resolve()


def database_path(root: Path) -> Path:
    return root / "data" / "gold_digger.sqlite"


def connect(root: Path) -> sqlite3.Connection:
    path = database_path(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def has_column(conn: sqlite3.Connection, table: str, column: str) -> bool:
    rows = conn.execute(f"PRAGMA table_info({table})").fetchall()
    return any(str(row["name"]) == column for row in rows)


def ensure_column(conn: sqlite3.Connection, table: str, column: str, definition: str) -> None:
    if not has_column(conn, table, column):
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")


def init_database(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS metadata (
          key TEXT PRIMARY KEY,
          value TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS platforms (
          platform TEXT PRIMARY KEY,
          display_name TEXT NOT NULL,
          status TEXT NOT NULL DEFAULT 'active',
          bankroll_usd REAL NOT NULL,
          base_currency TEXT NOT NULL DEFAULT 'USD',
          url TEXT NOT NULL DEFAULT '',
          notes TEXT NOT NULL DEFAULT '',
          created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS ledger_entries (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          date TEXT NOT NULL,
          timestamp TEXT NOT NULL,
          platform TEXT NOT NULL REFERENCES platforms(platform) ON UPDATE CASCADE,
          position_id TEXT NOT NULL DEFAULT '',
          idempotency_key TEXT NOT NULL DEFAULT '',
          action TEXT NOT NULL,
          market_id TEXT NOT NULL DEFAULT '',
          market_title TEXT NOT NULL DEFAULT '',
          market_url TEXT NOT NULL DEFAULT '',
          category TEXT NOT NULL DEFAULT 'other',
          instrument TEXT NOT NULL DEFAULT '',
          side TEXT NOT NULL DEFAULT '',
          quantity REAL,
          price_usd REAL,
          notional_usd REAL NOT NULL DEFAULT 0,
          fees_usd REAL NOT NULL DEFAULT 0,
          cash_delta_usd REAL NOT NULL DEFAULT 0,
          cash_balance_usd REAL NOT NULL DEFAULT 0,
          platform_exposure_usd REAL NOT NULL DEFAULT 0,
          realized_pnl_usd REAL,
          unrealized_pnl_usd REAL,
          portfolio_value_usd REAL NOT NULL DEFAULT 0,
          market_probability REAL,
          subjective_probability REAL,
          edge REAL,
          confidence REAL,
          horizon TEXT NOT NULL DEFAULT '',
          status TEXT NOT NULL DEFAULT '',
          thesis TEXT NOT NULL DEFAULT '',
          risks TEXT NOT NULL DEFAULT '',
          source_files TEXT NOT NULL DEFAULT '',
          notes TEXT NOT NULL DEFAULT '',
          imported_from TEXT NOT NULL DEFAULT '',
          created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
          CHECK (action IN ('DEPOSIT', 'WITHDRAW', 'BUY', 'SELL', 'MARK', 'SETTLE', 'FEE', 'NO_TRADE'))
        );

        CREATE INDEX IF NOT EXISTS idx_ledger_platform_date
          ON ledger_entries(platform, date, timestamp);
        CREATE INDEX IF NOT EXISTS idx_ledger_action
          ON ledger_entries(action);
        CREATE INDEX IF NOT EXISTS idx_ledger_category
          ON ledger_entries(category);
        CREATE TABLE IF NOT EXISTS daily_runs (
          run_key TEXT PRIMARY KEY,
          run_date TEXT NOT NULL,
          run_type TEXT NOT NULL DEFAULT 'daily',
          platform TEXT NOT NULL DEFAULT '',
          status TEXT NOT NULL DEFAULT 'running',
          started_at TEXT NOT NULL,
          completed_at TEXT NOT NULL DEFAULT '',
          notes TEXT NOT NULL DEFAULT ''
        );

        CREATE TABLE IF NOT EXISTS positions (
          position_id TEXT PRIMARY KEY,
          platform TEXT NOT NULL REFERENCES platforms(platform) ON UPDATE CASCADE,
          market_id TEXT NOT NULL DEFAULT '',
          market_title TEXT NOT NULL DEFAULT '',
          market_url TEXT NOT NULL DEFAULT '',
          category TEXT NOT NULL DEFAULT 'other',
          instrument TEXT NOT NULL DEFAULT '',
          side TEXT NOT NULL DEFAULT '',
          status TEXT NOT NULL DEFAULT 'open',
          opened_at TEXT NOT NULL,
          closed_at TEXT NOT NULL DEFAULT '',
          quantity_open REAL NOT NULL DEFAULT 0,
          cost_basis_open_usd REAL NOT NULL DEFAULT 0,
          fees_open_usd REAL NOT NULL DEFAULT 0,
          realized_pnl_usd REAL NOT NULL DEFAULT 0,
          market_value_usd REAL NOT NULL DEFAULT 0,
          unrealized_pnl_usd REAL NOT NULL DEFAULT 0,
          last_price_usd REAL,
          last_mark_at TEXT NOT NULL DEFAULT '',
          source_files TEXT NOT NULL DEFAULT '',
          notes TEXT NOT NULL DEFAULT ''
        );

        CREATE TABLE IF NOT EXISTS position_events (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          position_id TEXT NOT NULL REFERENCES positions(position_id) ON UPDATE CASCADE,
          ledger_entry_id INTEGER NOT NULL REFERENCES ledger_entries(id) ON DELETE CASCADE,
          date TEXT NOT NULL,
          timestamp TEXT NOT NULL,
          platform TEXT NOT NULL,
          action TEXT NOT NULL,
          quantity REAL NOT NULL DEFAULT 0,
          price_usd REAL,
          notional_usd REAL NOT NULL DEFAULT 0,
          fees_usd REAL NOT NULL DEFAULT 0,
          cash_delta_usd REAL NOT NULL DEFAULT 0,
          closed_cost_basis_usd REAL NOT NULL DEFAULT 0,
          realized_pnl_usd REAL NOT NULL DEFAULT 0,
          market_value_usd REAL NOT NULL DEFAULT 0,
          unrealized_pnl_usd REAL NOT NULL DEFAULT 0,
          notes TEXT NOT NULL DEFAULT ''
        );

        CREATE INDEX IF NOT EXISTS idx_positions_platform_status
          ON positions(platform, status);
        CREATE INDEX IF NOT EXISTS idx_position_events_position
          ON position_events(position_id, date, timestamp);

        CREATE TABLE IF NOT EXISTS polymarket_predictions (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          date TEXT NOT NULL,
          market_id TEXT NOT NULL DEFAULT '',
          market_title TEXT NOT NULL,
          market_url TEXT NOT NULL DEFAULT '',
          category TEXT NOT NULL DEFAULT 'other',
          side TEXT NOT NULL DEFAULT '',
          predicted_outcome TEXT NOT NULL,
          market_probability REAL,
          subjective_probability REAL,
          confidence REAL,
          prediction_reason TEXT NOT NULL,
          resolution_criteria TEXT NOT NULL DEFAULT '',
          due_date TEXT NOT NULL DEFAULT '',
          status TEXT NOT NULL DEFAULT 'pending',
          verification_result TEXT NOT NULL DEFAULT '',
          verification_date TEXT NOT NULL DEFAULT '',
          verification_notes TEXT NOT NULL DEFAULT '',
          success_takeaway TEXT NOT NULL DEFAULT '',
          failure_review TEXT NOT NULL DEFAULT '',
          source_files TEXT NOT NULL DEFAULT '',
          created_at TEXT NOT NULL,
          updated_at TEXT NOT NULL,
          CHECK (status IN ('pending', 'success', 'failed', 'void'))
        );

        CREATE TABLE IF NOT EXISTS polymarket_prediction_checks (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          prediction_id INTEGER NOT NULL REFERENCES polymarket_predictions(id) ON DELETE CASCADE,
          check_date TEXT NOT NULL,
          status TEXT NOT NULL,
          verification_result TEXT NOT NULL DEFAULT '',
          verification_notes TEXT NOT NULL DEFAULT '',
          success_takeaway TEXT NOT NULL DEFAULT '',
          failure_review TEXT NOT NULL DEFAULT '',
          source_files TEXT NOT NULL DEFAULT '',
          created_at TEXT NOT NULL,
          CHECK (status IN ('pending', 'success', 'failed', 'void'))
        );

        CREATE INDEX IF NOT EXISTS idx_polymarket_predictions_status_due
          ON polymarket_predictions(status, due_date, date);
        CREATE INDEX IF NOT EXISTS idx_polymarket_predictions_category_date
          ON polymarket_predictions(category, date);
        CREATE INDEX IF NOT EXISTS idx_polymarket_prediction_checks_prediction
          ON polymarket_prediction_checks(prediction_id, check_date);

        CREATE TABLE IF NOT EXISTS research_sources (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          date TEXT NOT NULL DEFAULT '',
          title TEXT NOT NULL,
          path TEXT NOT NULL UNIQUE,
          url TEXT NOT NULL DEFAULT '',
          publisher TEXT NOT NULL DEFAULT '',
          platform TEXT NOT NULL DEFAULT '',
          category TEXT NOT NULL DEFAULT 'other',
          source_type TEXT NOT NULL DEFAULT '',
          html_content TEXT NOT NULL DEFAULT '',
          key_facts TEXT NOT NULL DEFAULT '[]',
          relevance TEXT NOT NULL DEFAULT '',
          excerpt TEXT NOT NULL DEFAULT '',
          published_date TEXT NOT NULL DEFAULT '',
          accessed_date TEXT NOT NULL DEFAULT '',
          published_day TEXT NOT NULL DEFAULT '',
          published_time TEXT NOT NULL DEFAULT '',
          published_sort TEXT NOT NULL DEFAULT '',
          size_bytes INTEGER NOT NULL DEFAULT 0,
          extension TEXT NOT NULL DEFAULT '',
          created_at TEXT NOT NULL,
          updated_at TEXT NOT NULL
        );

        CREATE INDEX IF NOT EXISTS idx_research_sources_date_category
          ON research_sources(date, category);
        CREATE INDEX IF NOT EXISTS idx_research_sources_platform
          ON research_sources(platform);

        CREATE TABLE IF NOT EXISTS reports (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          period TEXT NOT NULL,
          report_date TEXT NOT NULL,
          title TEXT NOT NULL,
          executive_summary TEXT NOT NULL DEFAULT '',
          account_review TEXT NOT NULL DEFAULT '',
          activity_review TEXT NOT NULL DEFAULT '',
          pnl_review TEXT NOT NULL DEFAULT '',
          strategy_review TEXT NOT NULL DEFAULT '',
          lessons TEXT NOT NULL DEFAULT '',
          next_actions TEXT NOT NULL DEFAULT '',
          skill_updates TEXT NOT NULL DEFAULT '',
          source_paths TEXT NOT NULL DEFAULT '',
          ledger_entry_ids TEXT NOT NULL DEFAULT '',
          metrics_json TEXT NOT NULL DEFAULT '{}',
          created_at TEXT NOT NULL,
          updated_at TEXT NOT NULL,
          UNIQUE(period, report_date),
          CHECK (period IN ('daily', 'weekly', 'monthly'))
        );

        CREATE INDEX IF NOT EXISTS idx_reports_period_date
          ON reports(period, report_date);
        """
    )
    ensure_column(conn, "ledger_entries", "position_id", "TEXT NOT NULL DEFAULT ''")
    ensure_column(conn, "ledger_entries", "idempotency_key", "TEXT NOT NULL DEFAULT ''")
    ensure_column(conn, "research_sources", "html_content", "TEXT NOT NULL DEFAULT ''")
    conn.execute(
        """
        CREATE UNIQUE INDEX IF NOT EXISTS idx_ledger_idempotency_key
          ON ledger_entries(idempotency_key)
          WHERE idempotency_key <> ''
        """
    )
    conn.execute(
        "INSERT OR REPLACE INTO metadata(key, value) VALUES (?, ?)",
        ("schema_version", SCHEMA_VERSION),
    )
    conn.commit()


def bootstrap_project(root: Path) -> None:
    for rel in ["data", "ledgers", "references", "reports", "dashboard"]:
        (root / rel).mkdir(parents=True, exist_ok=True)
    with connect(root) as conn:
        init_database(conn)
        for platform in domain.DEFAULT_PLATFORMS:
            upsert_platform(conn, default_platform(platform))
        conn.commit()


def default_platform(platform: str) -> dict[str, Any]:
    slug = domain.platform_slug(platform)
    return {
        "platform": slug,
        "display_name": domain.platform_display_name(slug),
        "status": "active",
        "bankroll_usd": domain.DEFAULT_BANKROLL,
        "base_currency": "USD",
        "url": "",
        "notes": "",
        "created_at": domain.now_iso(),
    }


def upsert_platform(conn: sqlite3.Connection, row: dict[str, Any]) -> None:
    platform = domain.platform_slug(str(row.get("platform") or ""))
    if not platform:
        raise domain.DomainError("platform is required")
    data = {
        "platform": platform,
        "display_name": row.get("display_name") or domain.platform_display_name(platform),
        "status": row.get("status") or "active",
        "bankroll_usd": domain.parse_float(row.get("bankroll_usd"), domain.DEFAULT_BANKROLL),
        "base_currency": row.get("base_currency") or "USD",
        "url": row.get("url") or "",
        "notes": row.get("notes") or "",
        "created_at": row.get("created_at") or domain.now_iso(),
    }
    conn.execute(
        """
        INSERT INTO platforms(platform, display_name, status, bankroll_usd, base_currency, url, notes, created_at)
        VALUES(:platform, :display_name, :status, :bankroll_usd, :base_currency, :url, :notes, :created_at)
        ON CONFLICT(platform) DO UPDATE SET
          display_name = excluded.display_name,
          status = excluded.status,
          bankroll_usd = excluded.bankroll_usd,
          base_currency = excluded.base_currency,
          url = excluded.url,
          notes = excluded.notes
        """,
        data,
    )


def list_platforms(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    return [dict(row) for row in conn.execute("SELECT * FROM platforms ORDER BY platform")]


def platform_meta(conn: sqlite3.Connection, platform: str) -> dict[str, Any]:
    row = conn.execute("SELECT * FROM platforms WHERE platform = ?", (platform,)).fetchone()
    if row is None:
        meta = default_platform(platform)
        upsert_platform(conn, meta)
        return meta
    return dict(row)


def list_entries(
    conn: sqlite3.Connection,
    *,
    platform: str | None = None,
    action: str | None = None,
    limit: int | None = None,
) -> list[dict[str, Any]]:
    clauses = []
    params: list[Any] = []
    if platform:
        clauses.append("platform = ?")
        params.append(platform)
    if action:
        clauses.append("action = ?")
        params.append(action.upper())
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    sql = f"SELECT * FROM ledger_entries {where} ORDER BY date, timestamp, id"
    if limit is not None:
        sql += " LIMIT ?"
        params.append(limit)
    return [dict(row) for row in conn.execute(sql, params)]


def canonical_number(value: Any) -> str:
    parsed = domain.optional_float(value)
    if parsed is None:
        return ""
    return f"{parsed:.8f}".rstrip("0").rstrip(".")


def canonical_text(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value or "").strip()).lower()


def stable_digest(payload: dict[str, Any]) -> str:
    encoded = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()[:16]


def default_idempotency_key(raw: dict[str, Any], *, platform: str, action: str, raw_date: str) -> str:
    identity = (
        raw.get("position_id")
        or raw.get("market_id")
        or raw.get("market_title")
        or raw.get("instrument")
        or "activity"
    )
    payload = {
        "date": raw_date,
        "platform": platform,
        "action": action.upper(),
        "position_id": canonical_text(raw.get("position_id")),
        "market_id": canonical_text(raw.get("market_id")),
        "market_title": canonical_text(raw.get("market_title")),
        "instrument": canonical_text(raw.get("instrument")),
        "side": canonical_text(raw.get("side")),
        "quantity": canonical_number(raw.get("quantity")),
        "price_usd": canonical_number(raw.get("price_usd")),
        "notional_usd": canonical_number(raw.get("notional_usd")),
    }
    slug = domain.slugify(str(identity))[:36]
    return f"{raw_date}:{platform}:{action.upper()}:{slug}:{stable_digest(payload)}"


def prepare_idempotency_key(
    raw: dict[str, Any],
    *,
    platform: str,
    action: str,
    raw_date: str,
    auto_generate: bool = True,
) -> str:
    explicit = str(raw.get("idempotency_key") or "").strip()
    if explicit:
        return explicit
    if not auto_generate:
        return ""
    return default_idempotency_key(raw, platform=platform, action=action, raw_date=raw_date)


def existing_idempotent_entry(conn: sqlite3.Connection, idempotency_key: str) -> dict[str, Any] | None:
    if not idempotency_key:
        return None
    row = conn.execute(
        "SELECT * FROM ledger_entries WHERE idempotency_key = ?",
        (idempotency_key,),
    ).fetchone()
    return dict(row) if row is not None else None


def reject_duplicate_entry(conn: sqlite3.Connection, idempotency_key: str) -> None:
    existing = existing_idempotent_entry(conn, idempotency_key)
    if existing is not None:
        raise domain.DomainError(
            "Duplicate ledger activity blocked by idempotency key "
            f"{idempotency_key!r}; existing row #{existing['id']}."
        )


def daily_run_key(raw_date: str, run_type: str, platform: str | None = None) -> str:
    platform_part = domain.platform_slug(platform) if platform else "all"
    return f"{raw_date}:{domain.slugify(run_type)}:{platform_part}"


def begin_run(
    conn: sqlite3.Connection,
    *,
    raw_date: str | None = None,
    run_type: str = "daily",
    platform: str | None = None,
    notes: str = "",
    force: bool = False,
) -> dict[str, Any]:
    run_date = raw_date or domain.today()
    _parse_date(run_date)
    run_slug = domain.slugify(run_type or "daily")
    platform_slug = domain.platform_slug(platform) if platform else ""
    key = daily_run_key(run_date, run_slug, platform_slug)
    existing = conn.execute("SELECT * FROM daily_runs WHERE run_key = ?", (key,)).fetchone()
    now = domain.now_iso()
    if existing is not None and not force:
        row = dict(existing)
        raise domain.DomainError(
            f"{run_date} {run_slug} run already {row['status']} for "
            f"{platform_slug or 'all platforms'}; use --force only for intentional reruns."
        )
    if existing is None:
        conn.execute(
            """
            INSERT INTO daily_runs(run_key, run_date, run_type, platform, status, started_at, notes)
            VALUES(?, ?, ?, ?, 'running', ?, ?)
            """,
            (key, run_date, run_slug, platform_slug, now, notes),
        )
    else:
        conn.execute(
            """
            UPDATE daily_runs
            SET status = 'running-forced', started_at = ?, completed_at = '', notes = ?
            WHERE run_key = ?
            """,
            (now, notes, key),
        )
    row = conn.execute("SELECT * FROM daily_runs WHERE run_key = ?", (key,)).fetchone()
    if row is None:
        raise RuntimeError("daily run insert did not return a row")
    return dict(row)


def complete_run(
    conn: sqlite3.Connection,
    *,
    raw_date: str | None = None,
    run_type: str = "daily",
    platform: str | None = None,
    notes: str = "",
) -> dict[str, Any]:
    run_date = raw_date or domain.today()
    _parse_date(run_date)
    run_slug = domain.slugify(run_type or "daily")
    platform_slug = domain.platform_slug(platform) if platform else ""
    key = daily_run_key(run_date, run_slug, platform_slug)
    existing = conn.execute("SELECT * FROM daily_runs WHERE run_key = ?", (key,)).fetchone()
    now = domain.now_iso()
    if existing is None:
        conn.execute(
            """
            INSERT INTO daily_runs(run_key, run_date, run_type, platform, status, started_at, completed_at, notes)
            VALUES(?, ?, ?, ?, 'completed', ?, ?, ?)
            """,
            (key, run_date, run_slug, platform_slug, now, now, notes),
        )
    else:
        conn.execute(
            """
            UPDATE daily_runs
            SET status = 'completed', completed_at = ?, notes = CASE
              WHEN ? = '' THEN notes
              ELSE ?
            END
            WHERE run_key = ?
            """,
            (now, notes, notes, key),
        )
    row = conn.execute("SELECT * FROM daily_runs WHERE run_key = ?", (key,)).fetchone()
    if row is None:
        raise RuntimeError("daily run completion did not return a row")
    return dict(row)


def list_runs(conn: sqlite3.Connection, *, limit: int = 30) -> list[dict[str, Any]]:
    return [
        dict(row)
        for row in conn.execute(
            """
            SELECT * FROM daily_runs
            ORDER BY run_date DESC, started_at DESC
            LIMIT ?
            """,
            (limit,),
        )
    ]


def list_positions(
    conn: sqlite3.Connection,
    *,
    platform: str | None = None,
    status: str | None = None,
) -> list[dict[str, Any]]:
    clauses = []
    params: list[Any] = []
    if platform:
        clauses.append("platform = ?")
        params.append(platform)
    if status:
        clauses.append("status = ?")
        params.append(status)
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    sql = f"SELECT * FROM positions {where} ORDER BY opened_at, position_id"
    return [dict(row) for row in conn.execute(sql, params)]


def get_position(conn: sqlite3.Connection, position_id: str) -> dict[str, Any] | None:
    row = conn.execute("SELECT * FROM positions WHERE position_id = ?", (position_id,)).fetchone()
    return dict(row) if row is not None else None


def position_totals(conn: sqlite3.Connection, platform: str) -> dict[str, float]:
    row = conn.execute(
        """
        SELECT
          COALESCE(SUM(cost_basis_open_usd), 0) AS cost_basis_open_usd,
          COALESCE(SUM(unrealized_pnl_usd), 0) AS unrealized_pnl_usd,
          COALESCE(SUM(market_value_usd), 0) AS market_value_usd
        FROM positions
        WHERE platform = ? AND status = 'open' AND quantity_open > ?
        """,
        (platform, EPSILON),
    ).fetchone()
    return {
        "cost_basis_open_usd": domain.parse_float(row["cost_basis_open_usd"]) if row else 0.0,
        "unrealized_pnl_usd": domain.parse_float(row["unrealized_pnl_usd"]) if row else 0.0,
        "market_value_usd": domain.parse_float(row["market_value_usd"]) if row else 0.0,
    }


def save_position(conn: sqlite3.Connection, position: dict[str, Any]) -> None:
    columns = ", ".join(POSITION_FIELDS)
    placeholders = ", ".join([f":{field}" for field in POSITION_FIELDS])
    updates = ", ".join([f"{field} = excluded.{field}" for field in POSITION_FIELDS if field != "position_id"])
    conn.execute(
        f"""
        INSERT INTO positions({columns})
        VALUES({placeholders})
        ON CONFLICT(position_id) DO UPDATE SET {updates}
        """,
        {field: position.get(field) for field in POSITION_FIELDS},
    )


def insert_position_event(conn: sqlite3.Connection, event: dict[str, Any]) -> None:
    conn.execute(
        """
        INSERT INTO position_events(
          position_id, ledger_entry_id, date, timestamp, platform, action,
          quantity, price_usd, notional_usd, fees_usd, cash_delta_usd,
          closed_cost_basis_usd, realized_pnl_usd, market_value_usd,
          unrealized_pnl_usd, notes
        )
        VALUES(
          :position_id, :ledger_entry_id, :date, :timestamp, :platform, :action,
          :quantity, :price_usd, :notional_usd, :fees_usd, :cash_delta_usd,
          :closed_cost_basis_usd, :realized_pnl_usd, :market_value_usd,
          :unrealized_pnl_usd, :notes
        )
        """,
        event,
    )


def merge_sources(*raw_values: Any) -> str:
    parts: list[str] = []
    seen: set[str] = set()
    for raw in raw_values:
        normalized = domain.split_sources(str(raw or ""))
        for part in normalized.split(";"):
            if part and part not in seen:
                parts.append(part)
                seen.add(part)
    return ";".join(parts)


def generated_position_id(conn: sqlite3.Connection, raw: dict[str, Any], platform: str, raw_date: str) -> str:
    title = raw.get("market_id") or raw.get("instrument") or raw.get("market_title") or "position"
    side = domain.slugify(str(raw.get("side") or ""))[:10]
    stem = domain.slugify(str(title))[:34]
    base = "-".join(part for part in [platform, raw_date.replace("-", ""), stem, side] if part)
    candidate = base
    suffix = 2
    while get_position(conn, candidate) is not None:
        candidate = f"{base}-{suffix}"
        suffix += 1
    return candidate


def trade_numbers(
    raw: dict[str, Any],
    *,
    default_quantity: float | None = None,
) -> tuple[float | None, float | None, float | None]:
    quantity = domain.optional_float(raw.get("quantity"))
    price = domain.optional_float(raw.get("price_usd"))
    notional = domain.optional_float(raw.get("notional_usd"))
    if quantity is None:
        quantity = default_quantity
    if notional is None and quantity is not None and price is not None:
        notional = quantity * price
    if price is None and notional is not None and quantity not in (None, 0):
        price = notional / quantity
    if quantity is None and notional is not None and price not in (None, 0):
        quantity = notional / price
    return quantity, price, notional


def require_positive(value: float | None, name: str) -> float:
    if value is None or value <= EPSILON:
        raise domain.DomainError(f"{name} must be positive")
    return value


def require_non_negative(value: float | None, name: str) -> float:
    if value is None or value < -EPSILON:
        raise domain.DomainError(f"{name} must be zero or positive")
    return max(0.0, value)


def require_position(conn: sqlite3.Connection, position_id: str, platform: str) -> dict[str, Any]:
    if not position_id:
        raise domain.DomainError("position_id is required for MARK, SELL, and SETTLE")
    position = get_position(conn, position_id)
    if position is None:
        raise domain.DomainError(f"Position not found: {position_id}")
    if position["platform"] != platform:
        raise domain.DomainError(f"Position {position_id} belongs to {position['platform']}, not {platform}")
    if position["status"] != "open" or domain.parse_float(position["quantity_open"]) <= EPSILON:
        raise domain.DomainError(f"Position is not open: {position_id}")
    return position


def record_trade(
    conn: sqlite3.Connection,
    raw: dict[str, Any],
    *,
    allow_negative_cash: bool = False,
) -> dict[str, Any]:
    platform = domain.platform_slug(str(raw.get("platform") or ""))
    if not platform:
        raise domain.DomainError("platform is required")
    action = str(raw.get("action") or "").upper().strip()
    if action not in domain.TRADE_ACTIONS:
        raise domain.DomainError("trade action must be BUY, MARK, SELL, or SETTLE")

    raw_date = str(raw.get("date") or domain.today())
    idempotency_key = prepare_idempotency_key(
        raw,
        platform=platform,
        action=action,
        raw_date=raw_date,
    )
    reject_duplicate_entry(conn, idempotency_key)

    meta = platform_meta(conn, platform)
    current_rows = list_entries(conn, platform=platform)
    current_state = domain.account_state(current_rows, domain.parse_float(meta.get("bankroll_usd"), domain.DEFAULT_BANKROLL))
    before_totals = position_totals(conn, platform)
    legacy_exposure = max(0.0, current_state["platform_exposure_usd"] - before_totals["cost_basis_open_usd"])
    legacy_unrealized = current_state["unrealized_pnl_usd"] - before_totals["unrealized_pnl_usd"]

    timestamp = str(raw.get("timestamp") or domain.now_iso())
    position_id = str(raw.get("position_id") or "")
    fees = domain.optional_float(raw.get("fees_usd")) or 0.0
    realized_delta = 0.0
    closed_cost_basis = 0.0
    market_value_for_event = 0.0
    unrealized_for_event = 0.0
    position_status = "open"

    if fees < 0:
        raise domain.DomainError("fees_usd must be non-negative")

    if action == "BUY":
        quantity, price, notional = trade_numbers(raw)
        quantity = require_positive(quantity, "quantity")
        notional = require_positive(notional, "notional_usd")
        if price is None:
            price = notional / quantity
        cash_delta = -(notional + fees)
        cash_balance = current_state["cash_balance_usd"] + cash_delta
        if cash_balance < -EPSILON and not allow_negative_cash:
            raise domain.DomainError(
                f"BUY exceeds available virtual cash: need {domain.money(abs(cash_delta))}, "
                f"available {domain.money(current_state['cash_balance_usd'])}"
            )

        if not position_id:
            position_id = generated_position_id(conn, raw, platform, raw_date)
        position = get_position(conn, position_id)
        if position is None:
            if not str(raw.get("market_title") or "").strip():
                raise domain.DomainError("market_title is required when opening a new position")
            position = {
                "position_id": position_id,
                "platform": platform,
                "market_id": str(raw.get("market_id") or ""),
                "market_title": str(raw.get("market_title") or ""),
                "market_url": str(raw.get("market_url") or ""),
                "category": str(raw.get("category") or "other"),
                "instrument": str(raw.get("instrument") or ""),
                "side": str(raw.get("side") or ""),
                "status": "open",
                "opened_at": timestamp,
                "closed_at": "",
                "quantity_open": 0.0,
                "cost_basis_open_usd": 0.0,
                "fees_open_usd": 0.0,
                "realized_pnl_usd": 0.0,
                "market_value_usd": 0.0,
                "unrealized_pnl_usd": 0.0,
                "last_price_usd": price,
                "last_mark_at": "",
                "source_files": "",
                "notes": "",
            }
        elif position["status"] != "open":
            raise domain.DomainError(f"Cannot add to closed position: {position_id}")

        position["quantity_open"] = domain.parse_float(position["quantity_open"]) + quantity
        position["cost_basis_open_usd"] = domain.parse_float(position["cost_basis_open_usd"]) + notional
        position["fees_open_usd"] = domain.parse_float(position["fees_open_usd"]) + fees
        position["market_value_usd"] = domain.parse_float(position["market_value_usd"]) + notional
        position["unrealized_pnl_usd"] = domain.parse_float(position["market_value_usd"]) - domain.parse_float(position["cost_basis_open_usd"])
        position["last_price_usd"] = price
        position["source_files"] = merge_sources(position.get("source_files"), raw.get("source_files"))
        position["notes"] = str(raw.get("notes") or position.get("notes") or "")
        save_position(conn, position)
        quantity_for_row = quantity
        price_for_row = price
        notional_for_row = notional

    else:
        position = require_position(conn, position_id, platform)
        open_quantity = domain.parse_float(position["quantity_open"])

        if action == "MARK":
            quantity, price, market_value = trade_numbers(raw, default_quantity=open_quantity)
            quantity = require_positive(quantity, "quantity")
            if abs(quantity - open_quantity) > EPSILON:
                raise domain.DomainError("MARK must value the full open quantity")
            market_value = require_non_negative(market_value, "notional_usd or price_usd * quantity")
            if price is None:
                price = market_value / quantity
            position["market_value_usd"] = market_value
            position["unrealized_pnl_usd"] = market_value - domain.parse_float(position["cost_basis_open_usd"])
            position["last_price_usd"] = price
            position["last_mark_at"] = timestamp
            position["source_files"] = merge_sources(position.get("source_files"), raw.get("source_files"))
            position["notes"] = str(raw.get("notes") or position.get("notes") or "")
            save_position(conn, position)
            cash_delta = 0.0
            cash_balance = current_state["cash_balance_usd"]
            quantity_for_row = quantity
            price_for_row = price
            notional_for_row = 0.0
            market_value_for_event = market_value
            unrealized_for_event = domain.parse_float(position["unrealized_pnl_usd"])

        else:
            close_all = bool(raw.get("close_all"))
            default_quantity = open_quantity if close_all else None
            quantity, price, notional = trade_numbers(raw, default_quantity=default_quantity)
            quantity = require_positive(quantity, "quantity")
            if quantity - open_quantity > EPSILON:
                raise domain.DomainError(
                    f"{action} quantity exceeds open position: requested {quantity}, open {open_quantity}"
                )
            notional = require_non_negative(notional, "notional_usd")
            if price is None:
                price = notional / quantity

            ratio = min(1.0, quantity / open_quantity)
            cost_basis_before = domain.parse_float(position["cost_basis_open_usd"])
            open_fees_before = domain.parse_float(position["fees_open_usd"])
            market_value_before = domain.parse_float(position["market_value_usd"])
            closed_cost_basis = cost_basis_before * ratio
            allocated_open_fees = open_fees_before * ratio
            realized_delta = notional - closed_cost_basis - allocated_open_fees - fees
            cash_delta = notional - fees
            cash_balance = current_state["cash_balance_usd"] + cash_delta

            remaining_quantity = max(0.0, open_quantity - quantity)
            remaining_ratio = 0.0 if remaining_quantity <= EPSILON else remaining_quantity / open_quantity
            position["quantity_open"] = remaining_quantity
            position["cost_basis_open_usd"] = max(0.0, cost_basis_before - closed_cost_basis)
            position["fees_open_usd"] = max(0.0, open_fees_before - allocated_open_fees)
            position["market_value_usd"] = market_value_before * remaining_ratio
            position["realized_pnl_usd"] = domain.parse_float(position["realized_pnl_usd"]) + realized_delta
            position["unrealized_pnl_usd"] = domain.parse_float(position["market_value_usd"]) - domain.parse_float(position["cost_basis_open_usd"])
            position["last_price_usd"] = price
            position["source_files"] = merge_sources(position.get("source_files"), raw.get("source_files"))
            position["notes"] = str(raw.get("notes") or position.get("notes") or "")
            if remaining_quantity <= EPSILON:
                position["quantity_open"] = 0.0
                position["cost_basis_open_usd"] = 0.0
                position["fees_open_usd"] = 0.0
                position["market_value_usd"] = 0.0
                position["unrealized_pnl_usd"] = 0.0
                position["status"] = "settled" if action == "SETTLE" else "closed"
                position["closed_at"] = timestamp
                position_status = position["status"]
            save_position(conn, position)
            quantity_for_row = quantity
            price_for_row = price
            notional_for_row = notional
            market_value_for_event = domain.parse_float(position["market_value_usd"])
            unrealized_for_event = domain.parse_float(position["unrealized_pnl_usd"])

    after_totals = position_totals(conn, platform)
    platform_exposure = legacy_exposure + after_totals["cost_basis_open_usd"]
    unrealized_pnl = legacy_unrealized + after_totals["unrealized_pnl_usd"]
    portfolio_value = cash_balance + platform_exposure + unrealized_pnl
    ledger_raw = {
        **raw,
        "date": raw_date,
        "timestamp": timestamp,
        "platform": platform,
        "position_id": position_id,
        "idempotency_key": idempotency_key,
        "action": action,
        "quantity": quantity_for_row,
        "price_usd": price_for_row,
        "notional_usd": notional_for_row,
        "fees_usd": fees,
        "cash_delta_usd": cash_delta,
        "cash_balance_usd": cash_balance,
        "platform_exposure_usd": platform_exposure,
        "realized_pnl_usd": realized_delta,
        "unrealized_pnl_usd": unrealized_pnl,
        "portfolio_value_usd": portfolio_value,
        "status": str(raw.get("status") or position_status),
    }
    entry = add_entry(conn, ledger_raw, allow_negative_cash=allow_negative_cash)
    insert_position_event(
        conn,
        {
            "position_id": position_id,
            "ledger_entry_id": entry["id"],
            "date": raw_date,
            "timestamp": timestamp,
            "platform": platform,
            "action": action,
            "quantity": quantity_for_row,
            "price_usd": price_for_row,
            "notional_usd": notional_for_row if action != "MARK" else market_value_for_event,
            "fees_usd": fees,
            "cash_delta_usd": cash_delta,
            "closed_cost_basis_usd": closed_cost_basis,
            "realized_pnl_usd": realized_delta,
            "market_value_usd": market_value_for_event,
            "unrealized_pnl_usd": unrealized_for_event,
            "notes": str(raw.get("notes") or ""),
        },
    )
    return {"entry": entry, "position": get_position(conn, position_id)}


def add_entry(
    conn: sqlite3.Connection,
    raw: dict[str, Any],
    *,
    allow_negative_cash: bool = False,
    imported_from: str = "",
) -> dict[str, Any]:
    payload = dict(raw)
    platform = domain.platform_slug(str(payload.get("platform") or ""))
    if not platform:
        raise domain.DomainError("platform is required")
    action = str(payload.get("action") or "").upper().strip()
    raw_date = str(payload.get("date") or domain.today())
    if not imported_from:
        payload["idempotency_key"] = prepare_idempotency_key(
            payload,
            platform=platform,
            action=action,
            raw_date=raw_date,
        )
        reject_duplicate_entry(conn, payload["idempotency_key"])
    meta = platform_meta(conn, platform)
    current_rows = list_entries(conn, platform=platform)
    current_state = domain.account_state(current_rows, domain.parse_float(meta.get("bankroll_usd"), domain.DEFAULT_BANKROLL))
    entry = domain.normalize_entry(
        payload,
        platform=platform,
        current_state=current_state,
        allow_negative_cash=allow_negative_cash,
    )
    conn.execute(
        f"""
        INSERT INTO ledger_entries({LEDGER_COLUMNS_SQL}, imported_from, created_at)
        VALUES({LEDGER_PLACEHOLDERS}, ?, ?)
        """,
        [entry.get(field) for field in domain.LEDGER_FIELDS] + [imported_from, domain.now_iso()],
    )
    row_id = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
    saved = conn.execute("SELECT * FROM ledger_entries WHERE id = ?", (row_id,)).fetchone()
    if saved is None:
        raise RuntimeError("ledger entry insert did not return a row")
    return dict(saved)


def normalize_prediction_payload(raw: dict[str, Any], *, updating: bool = False) -> dict[str, Any]:
    status = str(raw.get("status") or ("pending" if not updating else "")).strip().lower()
    if status and status not in domain.PREDICTION_STATUSES:
        raise domain.DomainError("prediction status must be pending, success, failed, or void")

    market_probability = domain.optional_float(raw.get("market_probability"))
    subjective_probability = domain.optional_float(raw.get("subjective_probability"))
    confidence = domain.optional_float(raw.get("confidence"))
    domain.validate_probability("market_probability", market_probability)
    domain.validate_probability("subjective_probability", subjective_probability)
    domain.validate_probability("confidence", confidence)

    raw_date = str(raw.get("date") or domain.today()).strip()
    if raw_date:
        _parse_date(raw_date)
    due_date = str(raw.get("due_date") or "").strip()
    if due_date:
        _parse_date(due_date)
    verification_date = str(raw.get("verification_date") or "").strip()
    if verification_date:
        _parse_date(verification_date)

    market_url = str(raw.get("market_url") or "").strip()
    if market_url and not safe_external_url(market_url):
        raise domain.DomainError("market_url must be http(s)")

    payload = {
        "date": raw_date,
        "market_id": str(raw.get("market_id") or "").strip(),
        "market_title": str(raw.get("market_title") or "").strip(),
        "market_url": market_url,
        "category": str(raw.get("category") or "other").strip() or "other",
        "side": str(raw.get("side") or "").strip(),
        "predicted_outcome": str(raw.get("predicted_outcome") or "").strip(),
        "market_probability": market_probability,
        "subjective_probability": subjective_probability,
        "confidence": confidence,
        "prediction_reason": str(raw.get("prediction_reason") or raw.get("reason") or "").strip(),
        "resolution_criteria": str(raw.get("resolution_criteria") or "").strip(),
        "due_date": due_date,
        "status": status or "pending",
        "verification_result": str(raw.get("verification_result") or "").strip(),
        "verification_date": verification_date,
        "verification_notes": str(raw.get("verification_notes") or "").strip(),
        "success_takeaway": str(raw.get("success_takeaway") or "").strip(),
        "failure_review": str(raw.get("failure_review") or "").strip(),
        "source_files": domain.split_sources(str(raw.get("source_files") or "")),
    }
    if not updating:
        if not payload["market_title"]:
            raise domain.DomainError("market_title is required")
        if not payload["predicted_outcome"]:
            raise domain.DomainError("predicted_outcome is required")
        if not payload["prediction_reason"]:
            raise domain.DomainError("prediction_reason is required")
    return payload


def add_polymarket_prediction(conn: sqlite3.Connection, raw: dict[str, Any]) -> dict[str, Any]:
    payload = normalize_prediction_payload(raw)
    existing = existing_polymarket_prediction(conn, payload)
    if existing is not None:
        return existing
    now = domain.now_iso()
    columns = ", ".join(PREDICTION_FIELDS + ["created_at", "updated_at"])
    placeholders = ", ".join([f":{field}" for field in PREDICTION_FIELDS] + [":created_at", ":updated_at"])
    conn.execute(
        f"INSERT INTO polymarket_predictions({columns}) VALUES({placeholders})",
        {**payload, "created_at": now, "updated_at": now},
    )
    row_id = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
    row = get_polymarket_prediction(conn, int(row_id))
    if row is None:
        raise RuntimeError("prediction insert did not return a row")
    return row


def existing_polymarket_prediction(conn: sqlite3.Connection, payload: dict[str, Any]) -> dict[str, Any] | None:
    market_id = str(payload.get("market_id") or "").strip()
    if market_id:
        row = conn.execute(
            "SELECT * FROM polymarket_predictions WHERE market_id = ? ORDER BY id LIMIT 1",
            (market_id,),
        ).fetchone()
        return dict(row) if row is not None else None

    market_url = str(payload.get("market_url") or "").strip()
    if market_url:
        row = conn.execute(
            "SELECT * FROM polymarket_predictions WHERE market_url = ? ORDER BY id LIMIT 1",
            (market_url,),
        ).fetchone()
        return dict(row) if row is not None else None

    market_title = str(payload.get("market_title") or "").strip()
    due_date = str(payload.get("due_date") or "").strip()
    if market_title and due_date:
        row = conn.execute(
            """
            SELECT * FROM polymarket_predictions
            WHERE market_title = ? AND due_date = ?
            ORDER BY id
            LIMIT 1
            """,
            (market_title, due_date),
        ).fetchone()
        return dict(row) if row is not None else None
    return None


def get_polymarket_prediction(conn: sqlite3.Connection, prediction_id: int) -> dict[str, Any] | None:
    row = conn.execute("SELECT * FROM polymarket_predictions WHERE id = ?", (prediction_id,)).fetchone()
    return dict(row) if row is not None else None


def list_polymarket_predictions(
    conn: sqlite3.Connection,
    *,
    status: str | None = None,
    category: str | None = None,
    query: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
    sort_by: str | None = None,
    sort_direction: str | None = None,
    limit: int | None = None,
    offset: int | None = None,
) -> list[dict[str, Any]]:
    clauses = []
    params: list[Any] = []
    if status:
        normalized = status.strip().lower()
        if normalized not in domain.PREDICTION_STATUSES and normalized != "unverified":
            raise domain.DomainError("status must be pending, success, failed, void, or unverified")
        clauses.append("status = ?" if normalized != "unverified" else "status = 'pending'")
        if normalized != "unverified":
            params.append(normalized)
    if category:
        clauses.append("category = ?")
        params.append(category.strip())
    if date_from:
        _parse_date(date_from)
        clauses.append("date >= ?")
        params.append(date_from)
    if date_to:
        _parse_date(date_to)
        clauses.append("date <= ?")
        params.append(date_to)
    if query:
        pattern = f"%{query.strip()}%"
        clauses.append(
            """
            (
              market_title LIKE ?
              OR predicted_outcome LIKE ?
              OR prediction_reason LIKE ?
              OR resolution_criteria LIKE ?
              OR verification_result LIKE ?
              OR verification_notes LIKE ?
              OR success_takeaway LIKE ?
              OR failure_review LIKE ?
              OR market_url LIKE ?
              OR category LIKE ?
            )
            """
        )
        params.extend([pattern] * 10)
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    order_by = prediction_order_clause(sort_by, sort_direction)
    sql = f"""
        SELECT * FROM polymarket_predictions
        {where}
        ORDER BY {order_by}
    """
    if limit is not None:
        sql += " LIMIT ?"
        params.append(limit)
    elif offset is not None:
        sql += " LIMIT -1"
    if offset is not None:
        sql += " OFFSET ?"
        params.append(offset)
    return [dict(row) for row in conn.execute(sql, params)]


def count_polymarket_predictions(
    conn: sqlite3.Connection,
    *,
    status: str | None = None,
    category: str | None = None,
    query: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
) -> int:
    return len(
        list_polymarket_predictions(
            conn,
            status=status,
            category=category,
            query=query,
            date_from=date_from,
            date_to=date_to,
        )
    )


def prediction_order_clause(sort_by: str | None, sort_direction: str | None) -> str:
    if not sort_by:
        return """
          CASE status WHEN 'pending' THEN 0 ELSE 1 END,
          CASE WHEN due_date = '' THEN '9999-12-31' ELSE due_date END,
          date DESC,
          id DESC
        """
    columns = {
        "id": "id",
        "date": "date",
        "market_title": "market_title COLLATE NOCASE",
        "category": "category COLLATE NOCASE",
        "status": "status COLLATE NOCASE",
        "predicted_outcome": "predicted_outcome COLLATE NOCASE",
        "market_probability": "market_probability",
        "subjective_probability": "subjective_probability",
        "confidence": "confidence",
        "due_date": "due_date",
        "updated_at": "updated_at",
    }
    column = columns.get(sort_by)
    if column is None:
        raise domain.DomainError("sort_by is not supported for predictions")
    direction = (sort_direction or "asc").lower()
    if direction not in {"asc", "desc"}:
        raise domain.DomainError("sort_direction must be asc or desc")
    return f"{column} {direction.upper()}, id DESC"


def check_polymarket_prediction(conn: sqlite3.Connection, prediction_id: int, raw: dict[str, Any]) -> dict[str, Any]:
    existing = get_polymarket_prediction(conn, prediction_id)
    if existing is None:
        raise domain.DomainError(f"Prediction not found: {prediction_id}")

    payload = normalize_prediction_payload(raw, updating=True)
    status = payload["status"]
    check_date = payload["verification_date"] or str(raw.get("check_date") or domain.today())
    _parse_date(check_date)
    now = domain.now_iso()
    source_files = merge_sources(existing.get("source_files"), payload.get("source_files"))
    verification_result = payload["verification_result"] or existing.get("verification_result") or ""
    verification_notes = payload["verification_notes"] or existing.get("verification_notes") or ""
    success_takeaway = payload["success_takeaway"] or existing.get("success_takeaway") or ""
    failure_review = payload["failure_review"] or existing.get("failure_review") or ""

    conn.execute(
        """
        UPDATE polymarket_predictions
        SET status = ?,
            verification_result = ?,
            verification_date = ?,
            verification_notes = ?,
            success_takeaway = ?,
            failure_review = ?,
            source_files = ?,
            updated_at = ?
        WHERE id = ?
        """,
        (
            status,
            verification_result,
            check_date if status != "pending" else payload["verification_date"],
            verification_notes,
            success_takeaway,
            failure_review,
            source_files,
            now,
            prediction_id,
        ),
    )
    conn.execute(
        """
        INSERT INTO polymarket_prediction_checks(
          prediction_id, check_date, status, verification_result, verification_notes,
          success_takeaway, failure_review, source_files, created_at
        )
        VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            prediction_id,
            check_date,
            status,
            verification_result,
            verification_notes,
            success_takeaway,
            failure_review,
            payload["source_files"],
            now,
        ),
    )
    updated = get_polymarket_prediction(conn, prediction_id)
    if updated is None:
        raise RuntimeError("prediction update did not return a row")
    return updated


def list_polymarket_prediction_checks(
    conn: sqlite3.Connection,
    *,
    prediction_id: int | None = None,
    limit: int | None = None,
) -> list[dict[str, Any]]:
    clauses = []
    params: list[Any] = []
    if prediction_id is not None:
        clauses.append("prediction_id = ?")
        params.append(prediction_id)
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    sql = f"SELECT * FROM polymarket_prediction_checks {where} ORDER BY check_date DESC, id DESC"
    if limit is not None:
        sql += " LIMIT ?"
        params.append(limit)
    return [dict(row) for row in conn.execute(sql, params)]


def prediction_status_counts(predictions: list[dict[str, Any]]) -> dict[str, int]:
    counts = {status: 0 for status in sorted(domain.PREDICTION_STATUSES)}
    for prediction in predictions:
        status = str(prediction.get("status") or "pending")
        counts[status] = counts.get(status, 0) + 1
    return counts


def summarize_polymarket_predictions(conn: sqlite3.Connection) -> dict[str, Any]:
    predictions = list_polymarket_predictions(conn)
    checks = list_polymarket_prediction_checks(conn, limit=100)
    latest_checks: dict[int, dict[str, Any]] = {}
    for check in checks:
        prediction_id = int(domain.parse_float(check.get("prediction_id"), 0))
        if prediction_id and prediction_id not in latest_checks:
            latest_checks[prediction_id] = check
    enriched_predictions = []
    for prediction in predictions:
        row = dict(prediction)
        latest_check = latest_checks.get(int(domain.parse_float(row.get("id"), 0)))
        if latest_check is not None:
            row["latest_check"] = latest_check
        enriched_predictions.append(row)
    counts = prediction_status_counts(predictions)
    verified = counts.get("success", 0) + counts.get("failed", 0)
    by_category: dict[str, dict[str, Any]] = {}
    for prediction in predictions:
        category = str(prediction.get("category") or "other")
        bucket = by_category.setdefault(
            category,
            {"category": category, "total": 0, "pending": 0, "success": 0, "failed": 0, "void": 0},
        )
        status = str(prediction.get("status") or "pending")
        bucket["total"] += 1
        bucket[status] = bucket.get(status, 0) + 1
    return {
        "total": len(predictions),
        "pending": counts.get("pending", 0),
        "success": counts.get("success", 0),
        "failed": counts.get("failed", 0),
        "void": counts.get("void", 0),
        "verified": verified,
        "accuracy": (counts.get("success", 0) / verified) if verified else None,
        "by_category": sorted(by_category.values(), key=lambda item: item["category"]),
        "pending_items": [row for row in enriched_predictions if row.get("status") == "pending"],
        "predictions": enriched_predictions,
        "recent_checks": checks,
    }


def summarize_project(conn: sqlite3.Connection) -> dict[str, Any]:
    summary = domain.summarize(list_platforms(conn), list_entries(conn))
    summary["positions"] = list_positions(conn)
    summary["polymarket_predictions"] = summarize_polymarket_predictions(conn)
    return summary


def read_csv(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    with path.open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def write_csv(path: Path, fields: list[str], rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        for row in rows:
            writer.writerow({field: domain.stringify(row.get(field)) for field in fields})


def import_csv_project(conn: sqlite3.Connection, root: Path, *, replace: bool = False) -> dict[str, Any]:
    if replace:
        conn.execute("DELETE FROM polymarket_prediction_checks")
        conn.execute("DELETE FROM polymarket_predictions")
        conn.execute("DELETE FROM ledger_entries")
        conn.execute("DELETE FROM platforms")
        conn.execute("DELETE FROM sqlite_sequence WHERE name = 'ledger_entries'")
        conn.execute("DELETE FROM sqlite_sequence WHERE name = 'polymarket_predictions'")

    platform_rows = read_csv(root / "data" / "platforms.csv")
    for row in platform_rows:
        upsert_platform(conn, row)
    if not platform_rows:
        for platform in domain.DEFAULT_PLATFORMS:
            upsert_platform(conn, default_platform(platform))

    existing_entries = conn.execute("SELECT COUNT(*) FROM ledger_entries").fetchone()[0]
    if existing_entries and not replace:
        conn.commit()
        return {"platforms": len(platform_rows), "entries": 0, "skipped_entries": existing_entries}

    imported_entries = 0
    for ledger_path in sorted((root / "ledgers").glob("*/investments.csv")):
        platform = ledger_path.parent.name
        upsert_platform(conn, default_platform(platform))
        for row in read_csv(ledger_path):
            row["platform"] = row.get("platform") or platform
            add_entry(conn, row, allow_negative_cash=True, imported_from=str(ledger_path.relative_to(root)))
            imported_entries += 1

    imported_predictions = 0
    prediction_path = root / "data" / "polymarket_predictions.csv"
    if prediction_path.exists():
        existing_predictions = conn.execute("SELECT COUNT(*) FROM polymarket_predictions").fetchone()[0]
        if not existing_predictions or replace:
            for row in read_csv(prediction_path):
                import_polymarket_prediction(conn, row)
                imported_predictions += 1
    conn.commit()
    return {
        "platforms": len(platform_rows),
        "entries": imported_entries,
        "predictions": imported_predictions,
        "skipped_entries": 0,
    }


def import_polymarket_prediction(conn: sqlite3.Connection, row: dict[str, Any]) -> None:
    payload = normalize_prediction_payload(row)
    now = domain.now_iso()
    prediction_id = domain.optional_float(row.get("id"))
    if prediction_id is not None:
        conn.execute(
            f"""
            INSERT OR REPLACE INTO polymarket_predictions(id, {", ".join(PREDICTION_FIELDS)}, created_at, updated_at)
            VALUES(?, {", ".join(["?"] * len(PREDICTION_FIELDS))}, ?, ?)
            """,
            [int(prediction_id)] + [payload.get(field) for field in PREDICTION_FIELDS] + [
                row.get("created_at") or now,
                row.get("updated_at") or now,
            ],
        )
    else:
        add_polymarket_prediction(conn, payload)


def export_csv_project(conn: sqlite3.Connection, root: Path) -> dict[str, int]:
    platforms = list_platforms(conn)
    write_csv(root / "data" / "platforms.csv", domain.PLATFORM_FIELDS, platforms)
    predictions = list_polymarket_predictions(conn)
    write_csv(root / "data" / "polymarket_predictions.csv", domain.POLYMARKET_PREDICTION_FIELDS, predictions)
    count = 0
    for platform in platforms:
        rows = list_entries(conn, platform=str(platform["platform"]))
        write_csv(root / "ledgers" / str(platform["platform"]) / "investments.csv", domain.LEDGER_FIELDS, rows)
        count += len(rows)
    return {"platforms": len(platforms), "entries": count, "predictions": len(predictions)}


def reset_project_data(conn: sqlite3.Connection, root: Path, *, clear_files: bool = True) -> dict[str, Any]:
    tables = [
        "position_events",
        "positions",
        "ledger_entries",
        "daily_runs",
        "polymarket_prediction_checks",
        "polymarket_predictions",
        "research_sources",
        "reports",
    ]
    deleted: dict[str, int] = {}
    for table in tables:
        row = conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()
        deleted[table] = int(row[0] if row else 0)
        conn.execute(f"DELETE FROM {table}")
        conn.execute("DELETE FROM sqlite_sequence WHERE name = ?", (table,))
    for platform in domain.DEFAULT_PLATFORMS:
        upsert_platform(conn, default_platform(platform))
    conn.commit()
    removed_files = 0
    if clear_files:
        removed_files += clear_tree_files(root / "references")
        removed_files += clear_tree_files(root / "reports")
        for ledger_path in (root / "ledgers").glob("*/investments.csv"):
            ledger_path.unlink()
            removed_files += 1
        prediction_csv = root / "data" / "polymarket_predictions.csv"
        if prediction_csv.exists():
            prediction_csv.unlink()
            removed_files += 1
    return {"deleted": deleted, "removed_files": removed_files}


def clear_tree_files(path: Path) -> int:
    if not path.exists():
        return 0
    count = 0
    for child in sorted(path.rglob("*"), reverse=True):
        if child.is_file():
            child.unlink()
            count += 1
        elif child.is_dir():
            try:
                child.rmdir()
            except OSError:
                pass
    path.mkdir(parents=True, exist_ok=True)
    return count


SOURCE_LABELS = {
    "url": "url",
    "source/publisher": "publisher",
    "published date": "published_date",
    "published/accessed date": "accessed_date",
    "accessed date": "accessed_date",
    "platform/opportunity": "platform",
    "category": "category",
}

REPORT_PERIODS = ("daily", "weekly", "monthly")
REPORT_LABELS = {
    "daily": "日报",
    "weekly": "周报",
    "monthly": "月报",
}

SOURCE_SORT_COLUMNS = {
    "id": "id",
    "date": "date",
    "title": "title COLLATE NOCASE",
    "publisher": "publisher COLLATE NOCASE",
    "platform": "platform COLLATE NOCASE",
    "category": "category COLLATE NOCASE",
    "published_day": "published_day",
    "updated_at": "updated_at",
}

REPORT_SORT_COLUMNS = {
    "id": "id",
    "period": "period COLLATE NOCASE",
    "report_date": "report_date",
    "title": "title COLLATE NOCASE",
    "updated_at": "updated_at",
}

STRATEGY_FILES = [
    Path("/Users/peter/.codex/skills/gold-digger/SKILL.md"),
    Path("/Users/peter/.codex/skills/gold-digger/references/research-standard.md"),
    Path("/Users/peter/.codex/skills/gold-digger/references/ledger-schema.md"),
]

STRATEGY_SECTION_NAMES = {
    "Overview",
    "Daily Workflow",
    "Research Archiving",
    "Report Standard",
    "Dashboard Standard",
    "Source Requirements",
    "Daily Account Update",
    "Candidate Analysis",
    "Scoring",
    "Sizing",
    "Structured Reports",
    "Semantics",
    "Polymarket prediction tracking maintains:",
}


def load_strategy_content() -> dict[str, Any]:
    files = []
    sections = []
    for path in STRATEGY_FILES:
        if not path.exists():
            continue
        text = path.read_text(encoding="utf-8")
        files.append(
            {
                "path": str(path),
                "title": path.name,
                "updated_at": dt.datetime.fromtimestamp(path.stat().st_mtime).astimezone().isoformat(timespec="seconds"),
            }
        )
        sections.extend(extract_strategy_sections(path, text))
    return {"files": files, "sections": sections}


def extract_strategy_sections(path: Path, text: str) -> list[dict[str, str]]:
    sections = []
    current_title = ""
    current_lines: list[str] = []
    for line in text.splitlines():
        if line.startswith("## "):
            if current_title:
                maybe_add_strategy_section(sections, path, current_title, current_lines)
            current_title = line.removeprefix("## ").strip()
            current_lines = []
        elif current_title:
            current_lines.append(line)
    if current_title:
        maybe_add_strategy_section(sections, path, current_title, current_lines)
    return sections


def maybe_add_strategy_section(sections: list[dict[str, str]], path: Path, title: str, lines: list[str]) -> None:
    if title not in STRATEGY_SECTION_NAMES:
        return
    content = "\n".join(lines).strip()
    if not content:
        return
    sections.append(
        {
            "title": title,
            "content": content,
            "source_file": str(path),
            "updated_at": dt.datetime.fromtimestamp(path.stat().st_mtime).astimezone().isoformat(timespec="seconds"),
        }
    )


def list_sources(root: Path) -> list[dict[str, Any]]:
    base = root / "references"
    if not base.exists():
        return []
    sources = []
    for path in sorted(base.rglob("*")):
        if path.is_file():
            rel = path.relative_to(root)
            sources.append(source_summary(path, rel))
    return sorted(
        sources,
        key=lambda source: (source["published_sort"], source["date"], source["title"]),
        reverse=True,
    )


def source_summary(path: Path, rel: Path) -> dict[str, Any]:
    stat = path.stat()
    summary: dict[str, Any] = {
        "path": str(rel),
        "name": path.name,
        "title": path.stem,
        "date": "/".join(rel.parts[1:4]) if len(rel.parts) >= 4 else "",
        "size_bytes": stat.st_size,
        "modified_at": dt.datetime.fromtimestamp(stat.st_mtime).astimezone().isoformat(timespec="seconds"),
        "extension": path.suffix.lower().lstrip(".") or "file",
        "url": "",
        "publisher": "",
        "published_date": "",
        "accessed_date": "",
        "published_day": "",
        "published_time": "",
        "published_sort": "",
        "platform": "",
        "category": "",
        "key_facts": [],
        "relevance": "",
        "excerpt": "",
    }
    if path.suffix.lower() == ".md":
        text = path.read_text(encoding="utf-8")
        summary.update(parse_markdown_source(text))
    published = parse_source_datetime(str(summary.get("published_date") or ""))
    fallback_day = parse_source_datetime(str(summary.get("accessed_date") or "")).get("day") or summary["date"].replace("/", "-")
    summary["published_day"] = published.get("day") or fallback_day
    summary["published_time"] = published.get("time") or ""
    summary["published_sort"] = source_sort_value(summary["published_day"], summary["published_time"])
    return summary


def sync_research_sources(conn: sqlite3.Connection, root: Path) -> int:
    count = 0
    now = domain.now_iso()
    for source in list_sources(root):
        payload = {
            "date": str(source.get("date") or "").replace("/", "-"),
            "title": source.get("title") or source.get("name") or source.get("path") or "Untitled source",
            "path": source.get("path") or "",
            "url": source.get("url") or "",
            "publisher": source.get("publisher") or "",
            "platform": source.get("platform") or "",
            "category": source.get("category") or "other",
            "source_type": source.get("extension") or "",
            "html_content": source.get("html_content") or "",
            "key_facts": json.dumps(source.get("key_facts") or [], ensure_ascii=False),
            "relevance": source.get("relevance") or "",
            "excerpt": source.get("excerpt") or "",
            "published_date": source.get("published_date") or "",
            "accessed_date": source.get("accessed_date") or "",
            "published_day": source.get("published_day") or "",
            "published_time": source.get("published_time") or "",
            "published_sort": source.get("published_sort") or "",
            "size_bytes": int(source.get("size_bytes") or 0),
            "extension": source.get("extension") or "",
            "created_at": now,
            "updated_at": now,
        }
        if not payload["path"]:
            continue
        conn.execute(
            """
            INSERT INTO research_sources(
              date, title, path, url, publisher, platform, category, source_type,
              html_content, key_facts, relevance, excerpt, published_date, accessed_date,
              published_day, published_time, published_sort, size_bytes, extension,
              created_at, updated_at
            )
            VALUES(
              :date, :title, :path, :url, :publisher, :platform, :category, :source_type,
              :html_content, :key_facts, :relevance, :excerpt, :published_date, :accessed_date,
              :published_day, :published_time, :published_sort, :size_bytes, :extension,
              :created_at, :updated_at
            )
            ON CONFLICT(path) DO UPDATE SET
              date = excluded.date,
              title = excluded.title,
              url = excluded.url,
              publisher = excluded.publisher,
              platform = excluded.platform,
              category = excluded.category,
              source_type = excluded.source_type,
              html_content = excluded.html_content,
              key_facts = excluded.key_facts,
              relevance = excluded.relevance,
              excerpt = excluded.excerpt,
              published_date = excluded.published_date,
              accessed_date = excluded.accessed_date,
              published_day = excluded.published_day,
              published_time = excluded.published_time,
              published_sort = excluded.published_sort,
              size_bytes = excluded.size_bytes,
              extension = excluded.extension,
              updated_at = excluded.updated_at
            """,
            payload,
        )
        count += 1
    return count


def decode_source_row(row: sqlite3.Row | dict[str, Any]) -> dict[str, Any]:
    data = dict(row)
    try:
        parsed = json.loads(str(data.get("key_facts") or "[]"))
    except json.JSONDecodeError:
        parsed = []
    data["key_facts"] = parsed if isinstance(parsed, list) else []
    return data


def add_research_source(conn: sqlite3.Connection, raw: dict[str, Any]) -> dict[str, Any]:
    raw_date = str(raw.get("date") or domain.today()).strip()
    if raw_date:
        _parse_date(raw_date)
    title = str(raw.get("title") or "").strip()
    if not title:
        raise domain.DomainError("source title is required")
    url = str(raw.get("url") or "").strip()
    if url and not safe_external_url(url):
        raise domain.DomainError("source url must be http(s)")
    now = domain.now_iso()
    path = str(raw.get("path") or f"db://sources/{domain.slugify(title)}-{stable_digest({'title': title, 'date': raw_date, 'url': url})}").strip()
    key_facts = raw.get("key_facts") or []
    if isinstance(key_facts, str):
        key_facts = [line.strip() for line in key_facts.splitlines() if line.strip()]
    if not isinstance(key_facts, list):
        key_facts = []
    html_content = str(raw.get("html_content") or raw.get("html") or "").strip()
    payload = {
        "date": raw_date,
        "title": title,
        "path": path,
        "url": url,
        "publisher": str(raw.get("publisher") or "").strip(),
        "platform": str(raw.get("platform") or "").strip(),
        "category": str(raw.get("category") or "other").strip() or "other",
        "source_type": str(raw.get("source_type") or "html").strip() or "html",
        "html_content": html_content,
        "key_facts": json.dumps(key_facts, ensure_ascii=False),
        "relevance": str(raw.get("relevance") or "").strip(),
        "excerpt": str(raw.get("excerpt") or html_to_excerpt(html_content)).strip(),
        "published_date": str(raw.get("published_date") or "").strip(),
        "accessed_date": str(raw.get("accessed_date") or raw_date).strip(),
        "published_day": str(raw.get("published_day") or raw_date).strip(),
        "published_time": str(raw.get("published_time") or "").strip(),
        "published_sort": source_sort_value(str(raw.get("published_day") or raw_date), str(raw.get("published_time") or "")),
        "size_bytes": len(html_content.encode("utf-8")),
        "extension": "html",
        "created_at": now,
        "updated_at": now,
    }
    conn.execute(
        """
        INSERT INTO research_sources(
          date, title, path, url, publisher, platform, category, source_type,
          html_content, key_facts, relevance, excerpt, published_date, accessed_date,
          published_day, published_time, published_sort, size_bytes, extension,
          created_at, updated_at
        )
        VALUES(
          :date, :title, :path, :url, :publisher, :platform, :category, :source_type,
          :html_content, :key_facts, :relevance, :excerpt, :published_date, :accessed_date,
          :published_day, :published_time, :published_sort, :size_bytes, :extension,
          :created_at, :updated_at
        )
        ON CONFLICT(path) DO UPDATE SET
          date = excluded.date,
          title = excluded.title,
          url = excluded.url,
          publisher = excluded.publisher,
          platform = excluded.platform,
          category = excluded.category,
          source_type = excluded.source_type,
          html_content = excluded.html_content,
          key_facts = excluded.key_facts,
          relevance = excluded.relevance,
          excerpt = excluded.excerpt,
          published_date = excluded.published_date,
          accessed_date = excluded.accessed_date,
          published_day = excluded.published_day,
          published_time = excluded.published_time,
          published_sort = excluded.published_sort,
          size_bytes = excluded.size_bytes,
          extension = excluded.extension,
          updated_at = excluded.updated_at
        """,
        payload,
    )
    row = conn.execute("SELECT * FROM research_sources WHERE path = ?", (path,)).fetchone()
    if row is None:
        raise RuntimeError("source insert did not return a row")
    return decode_source_row(row)


def html_to_excerpt(raw: str) -> str:
    text = re.sub(r"<[^>]+>", " ", raw)
    text = re.sub(r"\s+", " ", text).strip()
    return text[:280]


def list_research_sources(
    conn: sqlite3.Connection,
    *,
    platform: str | None = None,
    category: str | None = None,
    query: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
    sort_by: str | None = None,
    sort_direction: str | None = None,
    limit: int | None = None,
    offset: int | None = None,
) -> list[dict[str, Any]]:
    clauses = []
    params: list[Any] = []
    if platform:
        clauses.append("platform LIKE ?")
        params.append(f"%{platform.strip()}%")
    if category:
        clauses.append("category = ?")
        params.append(category.strip())
    if date_from:
        _parse_date(date_from)
        clauses.append("date >= ?")
        params.append(date_from)
    if date_to:
        _parse_date(date_to)
        clauses.append("date <= ?")
        params.append(date_to)
    if query:
        pattern = f"%{query.strip()}%"
        clauses.append(
            """
            (
              title LIKE ?
              OR path LIKE ?
              OR url LIKE ?
              OR publisher LIKE ?
              OR platform LIKE ?
              OR category LIKE ?
              OR key_facts LIKE ?
              OR relevance LIKE ?
              OR excerpt LIKE ?
            )
            """
        )
        params.extend([pattern] * 9)
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    order_by = table_order_clause(sort_by, sort_direction, SOURCE_SORT_COLUMNS, "published_sort DESC, date DESC, id DESC")
    sql = f"SELECT * FROM research_sources {where} ORDER BY {order_by}"
    if limit is not None:
        sql += " LIMIT ?"
        params.append(limit)
    elif offset is not None:
        sql += " LIMIT -1"
    if offset is not None:
        sql += " OFFSET ?"
        params.append(offset)
    return [decode_source_row(row) for row in conn.execute(sql, params)]


def count_research_sources(
    conn: sqlite3.Connection,
    *,
    platform: str | None = None,
    category: str | None = None,
    query: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
) -> int:
    return len(
        list_research_sources(
            conn,
            platform=platform,
            category=category,
            query=query,
            date_from=date_from,
            date_to=date_to,
        )
    )


def table_order_clause(
    sort_by: str | None,
    sort_direction: str | None,
    columns: dict[str, str],
    default: str,
) -> str:
    if not sort_by:
        return default
    column = columns.get(sort_by)
    if column is None:
        raise domain.DomainError(f"sort_by is not supported: {sort_by}")
    direction = (sort_direction or "asc").lower()
    if direction not in {"asc", "desc"}:
        raise domain.DomainError("sort_direction must be asc or desc")
    return f"{column} {direction.upper()}, id DESC"


def parse_markdown_source(text: str) -> dict[str, Any]:
    lines = text.splitlines()
    metadata: dict[str, Any] = {
        "key_facts": [],
        "relevance": "",
        "excerpt": "",
    }
    for line in lines:
        stripped = line.strip()
        if stripped.startswith("# "):
            metadata["title"] = stripped.removeprefix("# ").strip()
            break

    for line in lines:
        stripped = line.strip()
        if not stripped.startswith("- ") or ":" not in stripped:
            continue
        label, value = stripped[2:].split(":", 1)
        key = SOURCE_LABELS.get(label.strip().lower())
        if key:
            metadata[key] = value.strip()

    if metadata.get("url") and not safe_external_url(str(metadata["url"])):
        metadata["url"] = ""

    key_facts = section_bullets(lines, "Key facts")
    if key_facts:
        metadata["key_facts"] = key_facts[:5]

    relevance = section_text(lines, "Investment relevance")
    if relevance:
        metadata["relevance"] = relevance

    metadata["excerpt"] = first_content_excerpt(lines)
    return metadata


def section_bullets(lines: list[str], heading: str) -> list[str]:
    content = section_lines(lines, heading)
    bullets = []
    for line in content:
        stripped = line.strip()
        if stripped.startswith("- "):
            bullets.append(stripped[2:].strip())
    return bullets


def section_text(lines: list[str], heading: str) -> str:
    content = section_lines(lines, heading)
    paragraphs = []
    for line in content:
        stripped = line.strip()
        if stripped and not stripped.startswith("- "):
            paragraphs.append(stripped)
    return " ".join(paragraphs)


def section_lines(lines: list[str], heading: str) -> list[str]:
    wanted = f"## {heading}".lower()
    start = None
    for index, line in enumerate(lines):
        if line.strip().lower() == wanted:
            start = index + 1
            break
    if start is None:
        return []
    content = []
    for line in lines[start:]:
        if line.startswith("## "):
            break
        content.append(line)
    return content


def first_content_excerpt(lines: list[str]) -> str:
    snippets = []
    for line in lines:
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or stripped.startswith("- "):
            continue
        snippets.append(stripped)
        if len(" ".join(snippets)) > 220:
            break
    return " ".join(snippets)[:280]


def parse_source_datetime(raw: str) -> dict[str, str]:
    date_match = re.search(r"(\d{4}-\d{2}-\d{2})", raw)
    if not date_match:
        return {"day": "", "time": ""}

    time_match = re.search(r"\b(\d{1,2}):(\d{2})\s*(am|pm)?\b", raw, re.IGNORECASE)
    if not time_match:
        return {"day": date_match.group(1), "time": ""}

    hour = int(time_match.group(1))
    minute = int(time_match.group(2))
    suffix = (time_match.group(3) or "").lower()
    if suffix == "pm" and hour != 12:
        hour += 12
    elif suffix == "am" and hour == 12:
        hour = 0
    return {"day": date_match.group(1), "time": f"{hour:02d}:{minute:02d}"}


def source_sort_value(day: str, time: str) -> str:
    if not day:
        return ""
    return f"{day}T{time or '00:00'}"


def safe_external_url(raw: str) -> bool:
    parsed = urlparse(raw)
    return parsed.scheme in {"http", "https"} and bool(parsed.netloc)


def report_path(root: Path, raw_date: str | None = None) -> Path:
    return periodic_report_path(root, "daily", raw_date)


def periodic_report_path(root: Path, period: str, raw_date: str | None = None) -> Path:
    parsed = _parse_date(raw_date or domain.today())
    if period == "daily":
        return root / "reports" / f"{parsed:%Y}" / f"{parsed:%m}" / f"{parsed:%d}" / "daily-report.md"
    if period == "weekly":
        iso_year, iso_week, _ = parsed.isocalendar()
        return root / "reports" / f"{iso_year}" / f"week-{iso_week:02d}" / "weekly-report.md"
    if period == "monthly":
        return root / "reports" / f"{parsed:%Y}" / f"{parsed:%m}" / "monthly-report.md"
    raise domain.DomainError("period must be daily, weekly, or monthly")


def _parse_date(raw: str) -> dt.date:
    try:
        return dt.date.fromisoformat(raw)
    except ValueError as exc:
        raise domain.DomainError("date must use YYYY-MM-DD") from exc


def render_report_template(summary: dict[str, Any], raw_date: str | None = None) -> str:
    return render_periodic_report_template(summary, "daily", raw_date)


def report_date_key(period: str, raw_date: str | None = None) -> str:
    parsed = _parse_date(raw_date or domain.today())
    if period == "daily":
        return parsed.isoformat()
    if period == "weekly":
        iso_year, iso_week, _ = parsed.isocalendar()
        return f"{iso_year}-W{iso_week:02d}"
    if period == "monthly":
        return f"{parsed:%Y-%m}"
    raise domain.DomainError("period must be daily, weekly, or monthly")


def report_period_bounds(period: str, raw_date: str | None = None) -> tuple[str, str]:
    parsed = _parse_date(raw_date or domain.today())
    if period == "daily":
        return parsed.isoformat(), parsed.isoformat()
    if period == "weekly":
        start = parsed - dt.timedelta(days=parsed.weekday())
        end = start + dt.timedelta(days=6)
        return start.isoformat(), end.isoformat()
    if period == "monthly":
        start = parsed.replace(day=1)
        if start.month == 12:
            next_month = dt.date(start.year + 1, 1, 1)
        else:
            next_month = dt.date(start.year, start.month + 1, 1)
        end = next_month - dt.timedelta(days=1)
        return start.isoformat(), end.isoformat()
    raise domain.DomainError("period must be daily, weekly, or monthly")


def report_period_entries(conn: sqlite3.Connection, period: str, raw_date: str | None = None) -> list[dict[str, Any]]:
    start, end = report_period_bounds(period, raw_date)
    return [
        dict(row)
        for row in conn.execute(
            """
            SELECT * FROM ledger_entries
            WHERE date >= ? AND date <= ?
            ORDER BY date, timestamp, id
            """,
            (start, end),
        )
    ]


def render_report_record(
    conn: sqlite3.Connection,
    root: Path,
    period: str,
    raw_date: str | None = None,
) -> dict[str, Any]:
    parsed = _parse_date(raw_date or domain.today())
    key = report_date_key(period, raw_date)
    start, end = report_period_bounds(period, raw_date)
    summary = summarize_project(conn)
    totals = summary["totals"]
    total_exposure = sum(domain.parse_float(platform.get("exposure_usd")) for platform in summary["platforms"])
    entries = report_period_entries(conn, period, raw_date)
    sources = list_research_sources(conn, date_from=start, date_to=end)
    prediction_summary = summary.get("polymarket_predictions", {})
    checks = [
        check
        for check in list_polymarket_prediction_checks(conn, limit=500)
        if start <= str(check.get("check_date") or "") <= end
    ]
    platform_lines = [
        "{name}: 现金 {cash}，暴露 {exposure}，净值 {value}，收益率 {return_pct}，账本 {rows} 条。".format(
            name=domain.platform_display_name(str(platform["platform"])),
            cash=domain.money(platform["cash_balance_usd"]),
            exposure=domain.money(platform["exposure_usd"]),
            value=domain.money(platform["portfolio_value_usd"]),
            return_pct=domain.percent(platform["return_pct"]),
            rows=platform["rows"],
        )
        for platform in summary["platforms"]
    ]
    action_counts: dict[str, int] = {}
    for entry in entries:
        action = str(entry.get("action") or "")
        action_counts[action] = action_counts.get(action, 0) + 1
    trade_rows = [row for row in entries if str(row.get("action") or "") in domain.TRADE_ACTIONS]
    no_trade_rows = [row for row in entries if row.get("action") == "NO_TRADE"]
    meaningful_sources = [source for source in sources if source.get("relevance") or source.get("key_facts")]
    source_paths = ";".join(str(source.get("path") or "") for source in sources if source.get("path"))
    ledger_ids = ";".join(str(row.get("id")) for row in entries if row.get("id") is not None)
    if trade_rows:
        activity_review = "本周期有 {count} 条交易/标记/结算活动；核心动作包括：{items}".format(
            count=len(trade_rows),
            items="；".join(
                f"{row['platform']} {row['action']} {row.get('market_title') or row.get('position_id')}"
                for row in trade_rows[:6]
            ),
        )
    elif no_trade_rows:
        activity_review = "本周期主要是观望和拒绝交易：{count} 条 NO_TRADE 覆盖 {platforms}。这说明证据链、流动性或价格边际尚未达到开仓阈值。".format(
            count=len(no_trade_rows),
            platforms="、".join(sorted({domain.platform_display_name(str(row.get("platform"))) for row in no_trade_rows})),
        )
    else:
        activity_review = "本周期没有新增账本活动；下一次运行需要先确认 run guard 与资料同步是否正常。"
    if meaningful_sources:
        evidence_note = "资料中最有价值的线索来自：{items}。".format(
            items="；".join(
                f"{source.get('title')} ({source.get('category') or 'other'})"
                for source in meaningful_sources[:5]
            )
        )
    else:
        evidence_note = "本周期资料表缺少足够的结构化 relevance/key facts，后续归档需要提高摘要密度。"
    if prediction_summary.get("verified"):
        prediction_note = "Polymarket 已验证 {verified} 项，准确率 {accuracy}。成功心得和失败复盘应继续回写到预测表，用于校准概率。".format(
            verified=prediction_summary.get("verified", 0),
            accuracy=domain.percent(100 * float(prediction_summary.get("accuracy") or 0)),
        )
    else:
        prediction_note = "Polymarket 当前仍以未验证队列为主，重点是补足约 20 个高流动性热点事项并明确后续验证规则。"
    strategy_review = (
        "无已实现收益或失败结算时，不为了形式调整策略。当前更有价值的改进是提高候选市场覆盖、资料结构化质量、"
        "以及只在主观概率相对市场概率有清晰边际时开仓。"
    )
    lessons = []
    if no_trade_rows:
        lessons.append("连续 NO_TRADE 不是空跑；它记录了哪些叙事没有变成价格优势，能防止后续重复研究。")
    if meaningful_sources:
        lessons.append("有 relevance/key facts 的资料比原始链接更可复用，下一次应优先保存能改变概率或风险判断的事实。")
    if checks:
        lessons.append("已验证预测必须区分运气和可复用模式：成功看信号来源，失败看漏掉的催化或规则歧义。")
    if not lessons:
        lessons.append("当前经验样本不足，先维持仓位纪律和证据门槛。")
    next_actions = [
        "A股和美股：等待可交易时段的实际价格、成交量和宏观催化验证。",
        "Crypto：补齐现货、ETF 流、资金费率和监管/安全事件后再考虑风险暴露。",
        "Polymarket：将活跃预测队列维护到约 20 项，保持跨类别覆盖，AI/科技可适度超配但不能挤掉宏观和政治。",
    ]
    metrics = {
        "bankroll_usd": totals["bankroll_usd"],
        "cash_balance_usd": totals["cash_balance_usd"],
        "portfolio_value_usd": totals["portfolio_value_usd"],
        "return_pct": totals["return_pct"],
        "realized_pnl_usd": totals["realized_pnl_usd"],
        "unrealized_pnl_usd": totals["unrealized_pnl_usd"],
        "ledger_rows": len(entries),
        "source_rows": len(sources),
        "prediction_pending": prediction_summary.get("pending", 0),
        "prediction_accuracy": prediction_summary.get("accuracy"),
        "actions": action_counts,
    }
    return {
        "period": period,
        "report_date": key,
        "title": f"GoldDigger {REPORT_LABELS[period]} - {report_period_title(period, parsed)}",
        "executive_summary": (
            "本周期组合净值 {value}，总现金 {cash}，总暴露 {exposure}，收益率 {return_pct}。"
            "{activity} {prediction}"
        ).format(
            value=domain.money(totals["portfolio_value_usd"]),
            cash=domain.money(totals["cash_balance_usd"]),
            exposure=domain.money(total_exposure),
            return_pct=domain.percent(totals["return_pct"]),
            activity="有交易活动。" if trade_rows else "未发现足够开仓边际。",
            prediction=prediction_note,
        ),
        "account_review": "\n".join(platform_lines),
        "activity_review": activity_review,
        "pnl_review": (
            "已实现 PnL {realized}，未实现 PnL {unrealized}。当前没有可归因的真实收益变化时，复盘重点应放在"
            "机会筛选质量、错过信号和拒绝交易理由，而不是追求交易次数。"
        ).format(
            realized=domain.money(totals["realized_pnl_usd"]),
            unrealized=domain.money(totals["unrealized_pnl_usd"]),
        ),
        "strategy_review": f"{evidence_note} {strategy_review}",
        "lessons": "\n".join(f"- {lesson}" for lesson in lessons),
        "next_actions": "\n".join(f"- {item}" for item in next_actions),
        "skill_updates": "本次没有足够的已验证盈亏样本触发规则改写；保持 watchlisted，等待预测验证或真实 PnL 反馈。",
        "source_paths": source_paths,
        "ledger_entry_ids": ledger_ids,
        "metrics_json": json.dumps(metrics, ensure_ascii=False),
        "created_at": domain.now_iso(),
        "updated_at": domain.now_iso(),
    }


def upsert_report(conn: sqlite3.Connection, report: dict[str, Any], *, force: bool = False) -> dict[str, Any]:
    existing = conn.execute(
        "SELECT * FROM reports WHERE period = ? AND report_date = ?",
        (report["period"], report["report_date"]),
    ).fetchone()
    if existing is not None and not force:
        return decode_report_row(existing)
    now = domain.now_iso()
    created_at = report.get("created_at") or now
    if existing is not None:
        created_at = existing["created_at"]
    payload = {**report, "created_at": created_at, "updated_at": now}
    conn.execute(
        """
        INSERT INTO reports(
          period, report_date, title, executive_summary, account_review,
          activity_review, pnl_review, strategy_review, lessons, next_actions,
          skill_updates, source_paths, ledger_entry_ids, metrics_json, created_at, updated_at
        )
        VALUES(
          :period, :report_date, :title, :executive_summary, :account_review,
          :activity_review, :pnl_review, :strategy_review, :lessons, :next_actions,
          :skill_updates, :source_paths, :ledger_entry_ids, :metrics_json, :created_at, :updated_at
        )
        ON CONFLICT(period, report_date) DO UPDATE SET
          title = excluded.title,
          executive_summary = excluded.executive_summary,
          account_review = excluded.account_review,
          activity_review = excluded.activity_review,
          pnl_review = excluded.pnl_review,
          strategy_review = excluded.strategy_review,
          lessons = excluded.lessons,
          next_actions = excluded.next_actions,
          skill_updates = excluded.skill_updates,
          source_paths = excluded.source_paths,
          ledger_entry_ids = excluded.ledger_entry_ids,
          metrics_json = excluded.metrics_json,
          updated_at = excluded.updated_at
        """,
        payload,
    )
    saved = conn.execute(
        "SELECT * FROM reports WHERE period = ? AND report_date = ?",
        (report["period"], report["report_date"]),
    ).fetchone()
    if saved is None:
        raise RuntimeError("report upsert did not return a row")
    return decode_report_row(saved)


def decode_report_row(row: sqlite3.Row | dict[str, Any]) -> dict[str, Any]:
    data = dict(row)
    try:
        metrics = json.loads(str(data.get("metrics_json") or "{}"))
    except json.JSONDecodeError:
        metrics = {}
    data["metrics"] = metrics if isinstance(metrics, dict) else {}
    return data


def list_reports(
    conn: sqlite3.Connection,
    *,
    period: str | None = None,
    query: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
    sort_by: str | None = None,
    sort_direction: str | None = None,
    limit: int | None = None,
    offset: int | None = None,
) -> list[dict[str, Any]]:
    clauses = []
    params: list[Any] = []
    if period:
        normalized = period.strip().lower()
        if normalized not in REPORT_PERIODS:
            raise domain.DomainError("period must be daily, weekly, or monthly")
        clauses.append("period = ?")
        params.append(normalized)
    if date_from:
        clauses.append("report_date >= ?")
        params.append(date_from)
    if date_to:
        clauses.append("report_date <= ?")
        params.append(date_to)
    if query:
        pattern = f"%{query.strip()}%"
        clauses.append(
            """
            (
              title LIKE ?
              OR executive_summary LIKE ?
              OR account_review LIKE ?
              OR activity_review LIKE ?
              OR pnl_review LIKE ?
              OR strategy_review LIKE ?
              OR lessons LIKE ?
              OR next_actions LIKE ?
              OR skill_updates LIKE ?
            )
            """
        )
        params.extend([pattern] * 9)
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    order_by = table_order_clause(sort_by, sort_direction, REPORT_SORT_COLUMNS, "report_date DESC, id DESC")
    sql = f"SELECT * FROM reports {where} ORDER BY {order_by}"
    if limit is not None:
        sql += " LIMIT ?"
        params.append(limit)
    elif offset is not None:
        sql += " LIMIT -1"
    if offset is not None:
        sql += " OFFSET ?"
        params.append(offset)
    return [decode_report_row(row) for row in conn.execute(sql, params)]


def count_reports(
    conn: sqlite3.Connection,
    *,
    period: str | None = None,
    query: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
) -> int:
    return len(
        list_reports(
            conn,
            period=period,
            query=query,
            date_from=date_from,
            date_to=date_to,
        )
    )


def render_periodic_report_template(summary: dict[str, Any], period: str, raw_date: str | None = None) -> str:
    parsed = _parse_date(raw_date or domain.today())
    label = REPORT_LABELS.get(period)
    if label is None:
        raise domain.DomainError("period must be daily, weekly, or monthly")
    totals = summary["totals"]
    prediction_summary = summary.get("polymarket_predictions", {})
    platform_lines = [
        "- {platform}: cash {cash}, exposure {exposure}, portfolio {portfolio}, return {return_pct}, rows {rows}".format(
            platform=platform["platform"],
            cash=domain.money(platform["cash_balance_usd"]),
            exposure=domain.money(platform["exposure_usd"]),
            portfolio=domain.money(platform["portfolio_value_usd"]),
            return_pct=domain.percent(platform["return_pct"]),
            rows=platform["rows"],
        )
        for platform in summary["platforms"]
    ]
    return f"""# GoldDigger {label} - {report_period_title(period, parsed)}

> 本报告仅记录 GoldDigger 模拟投资研究与虚拟账本活动，不构成真实投资建议，也未执行任何真实交易。

## 账户总览

- 总虚拟本金：{domain.money(totals["bankroll_usd"])}
- 当前虚拟现金：{domain.money(totals["cash_balance_usd"])}
- 当前组合价值：{domain.money(totals["portfolio_value_usd"])}
- 累计收益率：{domain.percent(totals["return_pct"])}
- 已实现 PnL：{domain.money(totals["realized_pnl_usd"])}
- 未实现 PnL：{domain.money(totals["unrealized_pnl_usd"])}

## 平台账户状态

{chr(10).join(platform_lines) if platform_lines else "- 暂无平台数据"}

## 调研与市场观察

- A股：
- 美股：
- Polymarket：

## 投资活动

- 新开仓：
- 加仓/减仓：
- 平仓/结算：
- 观望或拒绝交易：

## Polymarket预测追踪

- 待验证预测：{prediction_summary.get("pending", 0)}
- 已验证预测：{prediction_summary.get("verified", 0)}
- 成功 / 失败 / 作废：{prediction_summary.get("success", 0)} / {prediction_summary.get("failed", 0)} / {prediction_summary.get("void", 0)}
- 本周期新增预测：
- 本周期验证更新：
- 成功心得：
- 失败复盘：

## 收益统计与复盘

- 收益来源：
- 亏损来源：
- 费用、滑点、流动性影响：
- 与上一周期策略相比的偏差：

## 策略分析与自我迭代

- 哪些判断有效：
- 哪些假设失效：
- 需要调整的筛选条件、仓位规则或风控线：
- 明日优先关注：

## 参考资料

-

## 数据更新

- SQLite: `data/gold_digger.sqlite`
- CSV export:
- Dashboard: local web app
"""


def report_period_title(period: str, parsed: dt.date) -> str:
    if period == "daily":
        return parsed.isoformat()
    if period == "weekly":
        iso_year, iso_week, _ = parsed.isocalendar()
        return f"{iso_year}-W{iso_week:02d}"
    if period == "monthly":
        return f"{parsed:%Y-%m}"
    raise domain.DomainError("period must be daily, weekly, or monthly")


def report_status(root: Path, raw_date: str | None = None) -> list[dict[str, Any]]:
    rows = []
    for period in REPORT_PERIODS:
        output = periodic_report_path(root, period, raw_date)
        rows.append(
            {
                "period": period,
                "label": REPORT_LABELS[period],
                "path": str(output.relative_to(root)),
                "exists": output.exists(),
                "created": False,
            }
        )
    return rows


def ensure_periodic_reports(conn: sqlite3.Connection, root: Path, raw_date: str | None = None) -> list[dict[str, Any]]:
    rows = []
    for period in REPORT_PERIODS:
        report = render_report_record(conn, root, period, raw_date)
        existing = conn.execute(
            "SELECT id FROM reports WHERE period = ? AND report_date = ?",
            (report["period"], report["report_date"]),
        ).fetchone()
        saved = upsert_report(conn, report)
        saved["label"] = REPORT_LABELS[period]
        saved["path"] = f"sqlite:reports/{saved['period']}/{saved['report_date']}"
        saved["exists"] = True
        saved["created"] = existing is None
        rows.append(saved)
    conn.commit()
    return rows


def write_periodic_report(
    conn: sqlite3.Connection,
    root: Path,
    period: str,
    raw_date: str | None,
    *,
    force: bool = False,
) -> Path:
    report = render_report_record(conn, root, period, raw_date)
    existing = conn.execute(
        "SELECT id FROM reports WHERE period = ? AND report_date = ?",
        (report["period"], report["report_date"]),
    ).fetchone()
    if existing is not None and not force:
        raise domain.DomainError(
            f"Report already exists in SQLite: {report['period']} {report['report_date']}. "
            "Pass --force to overwrite."
        )
    saved = upsert_report(conn, report, force=True)
    conn.commit()
    return Path(f"sqlite:reports/{saved['period']}/{saved['report_date']}")


def write_daily_report(conn: sqlite3.Connection, root: Path, raw_date: str | None, *, force: bool = False) -> Path:
    return write_periodic_report(conn, root, "daily", raw_date, force=force)
