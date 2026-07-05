"""Domain rules for the GoldDigger simulated portfolio."""

from __future__ import annotations

import datetime as dt
import re
from collections.abc import Iterable, Mapping
from typing import Any


DEFAULT_PROJECT_ROOT = "/Users/peter/dev/GoldDigger"
DEFAULT_BANKROLL = 10000.0
DEFAULT_PLATFORMS = ["a-shares", "us-stocks", "crypto", "polymarket"]

PLATFORM_ALIASES = {
    "a股": "a-shares",
    "a-share": "a-shares",
    "a-shares": "a-shares",
    "ashares": "a-shares",
    "cn-stocks": "a-shares",
    "china-stocks": "a-shares",
    "美股": "us-stocks",
    "us-stock": "us-stocks",
    "us-stocks": "us-stocks",
    "usstocks": "us-stocks",
    "crypto": "crypto",
    "crypto-assets": "crypto",
    "cryptocurrency": "crypto",
    "virtual-currency": "crypto",
    "虚拟货币": "crypto",
    "加密货币": "crypto",
    "数字货币": "crypto",
    "polymarket": "polymarket",
}

PLATFORM_DISPLAY_NAMES = {
    "a-shares": "A股",
    "us-stocks": "美股",
    "crypto": "虚拟货币",
    "polymarket": "Polymarket",
}

ACTIONS = ["DEPOSIT", "WITHDRAW", "BUY", "SELL", "MARK", "SETTLE", "FEE", "NO_TRADE"]
TRADE_ACTIONS = {"BUY", "SELL", "MARK", "SETTLE"}
PREDICTION_STATUSES = {"pending", "success", "failed", "void"}

PLATFORM_FIELDS = [
    "platform",
    "display_name",
    "status",
    "bankroll_usd",
    "base_currency",
    "url",
    "notes",
    "created_at",
]

LEDGER_FIELDS = [
    "date",
    "timestamp",
    "platform",
    "position_id",
    "idempotency_key",
    "action",
    "market_id",
    "market_title",
    "market_url",
    "category",
    "instrument",
    "side",
    "quantity",
    "price_usd",
    "notional_usd",
    "fees_usd",
    "cash_delta_usd",
    "cash_balance_usd",
    "platform_exposure_usd",
    "realized_pnl_usd",
    "unrealized_pnl_usd",
    "portfolio_value_usd",
    "market_probability",
    "subjective_probability",
    "edge",
    "confidence",
    "horizon",
    "status",
    "thesis",
    "risks",
    "source_files",
    "notes",
]

POLYMARKET_PREDICTION_FIELDS = [
    "id",
    "date",
    "market_id",
    "market_title",
    "market_url",
    "category",
    "side",
    "predicted_outcome",
    "market_probability",
    "subjective_probability",
    "confidence",
    "prediction_reason",
    "resolution_criteria",
    "due_date",
    "status",
    "verification_result",
    "verification_date",
    "verification_notes",
    "success_takeaway",
    "failure_review",
    "source_files",
    "created_at",
    "updated_at",
]

NUMERIC_FIELDS = {
    "quantity",
    "price_usd",
    "notional_usd",
    "fees_usd",
    "cash_delta_usd",
    "cash_balance_usd",
    "platform_exposure_usd",
    "realized_pnl_usd",
    "unrealized_pnl_usd",
    "portfolio_value_usd",
    "market_probability",
    "subjective_probability",
    "edge",
    "confidence",
}


class DomainError(ValueError):
    """Raised when user-provided portfolio data violates domain rules."""


def today() -> str:
    return dt.date.today().isoformat()


def now_iso() -> str:
    return dt.datetime.now().astimezone().isoformat(timespec="seconds")


def slugify(value: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", value.strip().lower()).strip("-")
    return slug or "item"


def platform_slug(value: str) -> str:
    raw = value.strip()
    key = raw.lower().replace(" ", "").replace("_", "-")
    return PLATFORM_ALIASES.get(raw) or PLATFORM_ALIASES.get(key) or slugify(raw)


def platform_display_name(platform: str) -> str:
    return PLATFORM_DISPLAY_NAMES.get(platform, platform)


def parse_float(value: Any, default: float = 0.0) -> float:
    if value is None:
        return default
    if isinstance(value, (int, float)):
        return float(value)
    raw = str(value).strip()
    if not raw:
        return default
    try:
        return float(raw)
    except ValueError:
        return default


def optional_float(value: Any) -> float | None:
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    raw = str(value).strip()
    if not raw:
        return None
    try:
        return float(raw)
    except ValueError as exc:
        raise DomainError(f"Expected a numeric value, got {value!r}") from exc


def stringify(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, float):
        return f"{value:.8f}".rstrip("0").rstrip(".")
    return str(value)


def money(value: Any) -> str:
    return f"${parse_float(value):,.0f}"


def percent(value: Any) -> str:
    return f"{parse_float(value):+.2f}%"


def split_sources(raw: str | None) -> str:
    if not raw:
        return ""
    parts = [part.strip() for part in raw.replace(",", ";").split(";") if part.strip()]
    for part in parts:
        if part.startswith("/") or ".." in part.split("/"):
            raise DomainError("source_files must be project-relative paths without '..'")
    return ";".join(parts)


def row_sort_key(row: Mapping[str, Any]) -> tuple[str, str, int]:
    return str(row.get("date") or ""), str(row.get("timestamp") or ""), int(parse_float(row.get("id"), 0))


def row_cash_delta(row: Mapping[str, Any]) -> float:
    raw = row.get("cash_delta_usd")
    if raw not in (None, ""):
        return parse_float(raw)

    action = str(row.get("action") or "").upper()
    notional = parse_float(row.get("notional_usd"))
    fees = parse_float(row.get("fees_usd"))
    return derive_cash_delta(action, notional, fees)


def derive_cash_delta(action: str, notional: float, fees: float) -> float:
    action = action.upper()
    if action == "BUY":
        return -(notional + fees)
    if action == "SELL":
        return notional - fees
    if action == "DEPOSIT":
        return notional
    if action == "WITHDRAW":
        return -notional
    if action == "FEE":
        return -(fees or notional)
    return 0.0


def derive_exposure(action: str, current_exposure: float, notional: float) -> float:
    action = action.upper()
    if action == "BUY":
        return current_exposure + notional
    if action in {"SELL", "SETTLE"}:
        return max(0.0, current_exposure - notional)
    return current_exposure


def apply_account_row(state: dict[str, float], row: Mapping[str, Any]) -> None:
    action = str(row.get("action") or "").upper()
    notional = parse_float(row.get("notional_usd"))
    state["cash_balance_usd"] += row_cash_delta(row)
    state["realized_pnl_usd"] += parse_float(row.get("realized_pnl_usd"))
    state["fees_usd"] += parse_float(row.get("fees_usd"))

    exposure = row.get("platform_exposure_usd")
    if exposure not in (None, ""):
        state["platform_exposure_usd"] = parse_float(exposure)
    elif action == "BUY":
        state["platform_exposure_usd"] += notional
    elif action in {"SELL", "SETTLE"}:
        state["platform_exposure_usd"] = max(0.0, state["platform_exposure_usd"] - notional)

    unrealized = row.get("unrealized_pnl_usd")
    if unrealized not in (None, ""):
        state["unrealized_pnl_usd"] = parse_float(unrealized)

    portfolio_value = row.get("portfolio_value_usd")
    if portfolio_value not in (None, ""):
        state["portfolio_value_usd"] = parse_float(portfolio_value)
    else:
        state["portfolio_value_usd"] = (
            state["cash_balance_usd"]
            + state["platform_exposure_usd"]
            + state["unrealized_pnl_usd"]
        )


def account_state(rows: Iterable[Mapping[str, Any]], bankroll: float) -> dict[str, float]:
    state = {
        "bankroll_usd": bankroll,
        "cash_balance_usd": bankroll,
        "platform_exposure_usd": 0.0,
        "portfolio_value_usd": bankroll,
        "realized_pnl_usd": 0.0,
        "unrealized_pnl_usd": 0.0,
        "fees_usd": 0.0,
    }
    for row in sorted(rows, key=row_sort_key):
        apply_account_row(state, row)
    return state


def validate_probability(name: str, value: float | None) -> None:
    if value is not None and not 0.0 <= value <= 1.0:
        raise DomainError(f"{name} must be between 0 and 1")


def normalize_entry(
    raw: Mapping[str, Any],
    *,
    platform: str,
    current_state: Mapping[str, float],
    allow_negative_cash: bool = False,
) -> dict[str, Any]:
    action = str(raw.get("action") or "").upper().strip()
    if action not in ACTIONS:
        raise DomainError(f"action must be one of {', '.join(ACTIONS)}")

    notional = optional_float(raw.get("notional_usd")) or 0.0
    fees = optional_float(raw.get("fees_usd")) or 0.0
    if notional < 0 or fees < 0:
        raise DomainError("notional_usd and fees_usd must be non-negative")

    market_probability = optional_float(raw.get("market_probability"))
    subjective_probability = optional_float(raw.get("subjective_probability"))
    confidence = optional_float(raw.get("confidence"))
    validate_probability("market_probability", market_probability)
    validate_probability("subjective_probability", subjective_probability)
    validate_probability("confidence", confidence)

    edge = optional_float(raw.get("edge"))
    if edge is None and market_probability is not None and subjective_probability is not None:
        edge = subjective_probability - market_probability

    cash_delta = optional_float(raw.get("cash_delta_usd"))
    if cash_delta is None:
        cash_delta = derive_cash_delta(action, notional, fees)

    cash_balance = optional_float(raw.get("cash_balance_usd"))
    if cash_balance is None:
        cash_balance = parse_float(current_state.get("cash_balance_usd")) + cash_delta

    if action == "BUY" and cash_balance < -0.000001 and not allow_negative_cash:
        needed = abs(cash_delta)
        available = parse_float(current_state.get("cash_balance_usd"))
        raise DomainError(f"BUY exceeds available virtual cash: need {money(needed)}, available {money(available)}")

    platform_exposure = optional_float(raw.get("platform_exposure_usd"))
    if platform_exposure is None:
        platform_exposure = derive_exposure(action, parse_float(current_state.get("platform_exposure_usd")), notional)

    unrealized_pnl = optional_float(raw.get("unrealized_pnl_usd"))
    if unrealized_pnl is None:
        unrealized_pnl = parse_float(current_state.get("unrealized_pnl_usd"))

    portfolio_value = optional_float(raw.get("portfolio_value_usd"))
    if portfolio_value is None:
        portfolio_value = cash_balance + platform_exposure + unrealized_pnl

    return {
        "date": str(raw.get("date") or today()),
        "timestamp": str(raw.get("timestamp") or now_iso()),
        "platform": platform,
        "position_id": str(raw.get("position_id") or ""),
        "idempotency_key": str(raw.get("idempotency_key") or ""),
        "action": action,
        "market_id": str(raw.get("market_id") or ""),
        "market_title": str(raw.get("market_title") or ""),
        "market_url": str(raw.get("market_url") or ""),
        "category": str(raw.get("category") or "other"),
        "instrument": str(raw.get("instrument") or ""),
        "side": str(raw.get("side") or ""),
        "quantity": optional_float(raw.get("quantity")),
        "price_usd": optional_float(raw.get("price_usd")),
        "notional_usd": notional,
        "fees_usd": fees,
        "cash_delta_usd": cash_delta,
        "cash_balance_usd": cash_balance,
        "platform_exposure_usd": platform_exposure,
        "realized_pnl_usd": optional_float(raw.get("realized_pnl_usd")),
        "unrealized_pnl_usd": unrealized_pnl,
        "portfolio_value_usd": portfolio_value,
        "market_probability": market_probability,
        "subjective_probability": subjective_probability,
        "edge": edge,
        "confidence": confidence,
        "horizon": str(raw.get("horizon") or ""),
        "status": str(raw.get("status") or ""),
        "thesis": str(raw.get("thesis") or ""),
        "risks": str(raw.get("risks") or ""),
        "source_files": split_sources(str(raw.get("source_files") or "")),
        "notes": str(raw.get("notes") or ""),
    }


def summarize(platforms: Iterable[Mapping[str, Any]], rows: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    platform_list = [dict(platform) for platform in platforms]
    row_list = sorted([dict(row) for row in rows], key=row_sort_key)
    platform_map = {row["platform"]: row for row in platform_list}
    by_platform: dict[str, list[dict[str, Any]]] = {}
    for row in row_list:
        by_platform.setdefault(str(row.get("platform") or "unknown"), []).append(row)

    platform_summary = []
    total_bankroll = 0.0
    total_value = 0.0
    total_realized = 0.0
    total_unrealized = 0.0
    total_fees = 0.0
    total_cash = 0.0

    for platform, meta in sorted(platform_map.items()):
        bankroll = parse_float(meta.get("bankroll_usd"), DEFAULT_BANKROLL)
        state = account_state(by_platform.get(platform, []), bankroll)
        latest_value = state["portfolio_value_usd"]
        return_pct = ((latest_value - bankroll) / bankroll * 100.0) if bankroll else 0.0
        source_rows = [row for row in by_platform.get(platform, []) if str(row.get("source_files") or "").strip()]

        total_bankroll += bankroll
        total_cash += state["cash_balance_usd"]
        total_value += latest_value
        total_realized += state["realized_pnl_usd"]
        total_unrealized += state["unrealized_pnl_usd"]
        total_fees += state["fees_usd"]

        platform_summary.append(
            {
                "platform": platform,
                "display_name": meta.get("display_name") or platform_display_name(platform),
                "bankroll_usd": bankroll,
                "cash_balance_usd": state["cash_balance_usd"],
                "portfolio_value_usd": latest_value,
                "return_pct": return_pct,
                "realized_pnl_usd": state["realized_pnl_usd"],
                "unrealized_pnl_usd": state["unrealized_pnl_usd"],
                "fees_usd": state["fees_usd"],
                "exposure_usd": state["platform_exposure_usd"],
                "rows": len(by_platform.get(platform, [])),
                "sourced_rows": len(source_rows),
            }
        )

    return {
        "generated_at": now_iso(),
        "totals": {
            "bankroll_usd": total_bankroll,
            "cash_balance_usd": total_cash,
            "portfolio_value_usd": total_value,
            "return_pct": ((total_value - total_bankroll) / total_bankroll * 100.0) if total_bankroll else 0.0,
            "realized_pnl_usd": total_realized,
            "unrealized_pnl_usd": total_unrealized,
            "fees_usd": total_fees,
            "ledger_rows": len(row_list),
        },
        "platforms": platform_summary,
        "equity": build_equity_series(platform_map, by_platform),
        "categories": aggregate(row_list, "category", "notional_usd"),
        "actions": aggregate(row_list, "action", "notional_usd"),
        "edge_scatter": [
            {
                "platform": row.get("platform", ""),
                "date": row.get("date", ""),
                "category": row.get("category", ""),
                "market_title": row.get("market_title", ""),
                "edge": parse_float(row.get("edge")),
                "confidence": parse_float(row.get("confidence")),
                "notional_usd": parse_float(row.get("notional_usd")),
            }
            for row in row_list
            if row.get("edge") not in (None, "") or row.get("confidence") not in (None, "")
        ],
        "source_coverage": {
            "with_sources": sum(1 for row in row_list if str(row.get("source_files") or "").strip()),
            "without_sources": sum(1 for row in row_list if not str(row.get("source_files") or "").strip()),
        },
        "latest_rows": row_list[-100:],
    }


def aggregate(rows: Iterable[Mapping[str, Any]], key: str, value: str) -> list[dict[str, Any]]:
    totals: dict[str, float] = {}
    for row in rows:
        label = str(row.get(key) or "unknown").strip() or "unknown"
        totals[label] = totals.get(label, 0.0) + abs(parse_float(row.get(value)))
    return [{"name": name, "value": amount} for name, amount in sorted(totals.items())]


def build_equity_series(
    platforms: Mapping[str, Mapping[str, Any]],
    by_platform: Mapping[str, list[Mapping[str, Any]]],
) -> list[dict[str, Any]]:
    series = []
    for platform, rows in sorted(by_platform.items()):
        bankroll = parse_float(platforms.get(platform, {}).get("bankroll_usd"), DEFAULT_BANKROLL)
        last_by_day: dict[str, Mapping[str, Any]] = {}
        for row in sorted(rows, key=row_sort_key):
            date = str(row.get("date") or "")
            if date and row.get("portfolio_value_usd") not in (None, ""):
                last_by_day[date] = row
        for date, row in sorted(last_by_day.items()):
            value = parse_float(row.get("portfolio_value_usd"), bankroll)
            series.append(
                {
                    "date": date,
                    "platform": platform,
                    "portfolio_value_usd": value,
                    "return_pct": ((value - bankroll) / bankroll * 100.0) if bankroll else 0.0,
                }
            )
    return sorted(series, key=lambda row: (str(row["date"]), str(row["platform"])))
