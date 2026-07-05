"""Small local HTTP server for the GoldDigger web app."""

from __future__ import annotations

import json
import mimetypes
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from .. import domain, storage


STATIC_ROOT = Path(__file__).resolve().parent / "static"
APP_ROUTES = {"/", "/a-shares", "/us-stocks", "/crypto", "/polymarket", "/polymarket-predictions", "/reports", "/strategy"}


class GoldDiggerHandler(BaseHTTPRequestHandler):
    project_root: Path

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        route_path = "/" if parsed.path == "/" else parsed.path.rstrip("/")
        if route_path in APP_ROUTES:
            self.serve_static("index.html")
            return
        if parsed.path.startswith("/static/"):
            self.serve_static(parsed.path.removeprefix("/static/"))
            return
        if parsed.path == "/api/health":
            self.write_json({"ok": True})
            return
        if parsed.path == "/api/summary":
            self.write_json(self.load_summary())
            return
        if parsed.path == "/api/strategy":
            self.write_json(storage.load_strategy_content())
            return
        if parsed.path == "/api/platforms":
            with storage.connect(self.project_root) as conn:
                storage.init_database(conn)
                self.write_json(storage.list_platforms(conn))
            return
        if parsed.path == "/api/ledger":
            query = parse_qs(parsed.query)
            platform = query.get("platform", [None])[0]
            action = query.get("action", [None])[0]
            limit = parse_int(query.get("limit", [None])[0])
            with storage.connect(self.project_root) as conn:
                storage.init_database(conn)
                self.write_json(storage.list_entries(conn, platform=platform, action=action, limit=limit))
            return
        if parsed.path == "/api/positions":
            query = parse_qs(parsed.query)
            platform = query.get("platform", [None])[0]
            status = query.get("status", [None])[0]
            with storage.connect(self.project_root) as conn:
                storage.init_database(conn)
                self.write_json(storage.list_positions(conn, platform=platform, status=status))
            return
        if parsed.path == "/api/polymarket-predictions":
            query = parse_qs(parsed.query)
            status = query.get("status", [None])[0]
            category = query.get("category", [None])[0]
            search = query.get("search", [None])[0]
            date_from = query.get("date_from", [None])[0]
            date_to = query.get("date_to", [None])[0]
            sort_by = query.get("sort_by", [None])[0]
            sort_direction = query.get("sort_direction", [None])[0]
            page = parse_int(query.get("page", [None])[0]) or 1
            page_size = parse_int(query.get("page_size", [None])[0])
            limit = parse_int(query.get("limit", [None])[0])
            if page_size is not None:
                limit = page_size
            offset = max(0, page - 1) * limit if limit is not None else None
            try:
                with storage.connect(self.project_root) as conn:
                    storage.init_database(conn)
                    rows = storage.list_polymarket_predictions(
                        conn,
                        status=status,
                        category=category,
                        query=search,
                        date_from=date_from,
                        date_to=date_to,
                        sort_by=sort_by,
                        sort_direction=sort_direction,
                        limit=limit,
                        offset=offset,
                    )
                    total = storage.count_polymarket_predictions(
                        conn,
                        status=status,
                        category=category,
                        query=search,
                        date_from=date_from,
                        date_to=date_to,
                    )
                    self.write_json(
                        {
                            "rows": rows,
                            "total": total,
                            "page": page,
                            "page_size": limit or total,
                        }
                    )
            except domain.DomainError as exc:
                self.write_error(HTTPStatus.BAD_REQUEST, str(exc))
            return
        if parsed.path == "/api/polymarket-prediction-checks":
            query = parse_qs(parsed.query)
            prediction_id = parse_int(query.get("prediction_id", [None])[0])
            limit = parse_int(query.get("limit", [None])[0])
            with storage.connect(self.project_root) as conn:
                storage.init_database(conn)
                self.write_json(storage.list_polymarket_prediction_checks(conn, prediction_id=prediction_id, limit=limit))
            return
        if parsed.path == "/api/sources":
            query = parse_qs(parsed.query)
            platform = query.get("platform", [None])[0]
            category = query.get("category", [None])[0]
            search = query.get("search", [None])[0]
            date_from = query.get("date_from", [None])[0]
            date_to = query.get("date_to", [None])[0]
            sort_by = query.get("sort_by", [None])[0]
            sort_direction = query.get("sort_direction", [None])[0]
            page, page_size, offset = parse_pagination(query)
            try:
                with storage.connect(self.project_root) as conn:
                    storage.init_database(conn)
                    rows = storage.list_research_sources(
                        conn,
                        platform=platform,
                        category=category,
                        query=search,
                        date_from=date_from,
                        date_to=date_to,
                        sort_by=sort_by,
                        sort_direction=sort_direction,
                        limit=page_size,
                        offset=offset,
                    )
                    total = storage.count_research_sources(
                        conn,
                        platform=platform,
                        category=category,
                        query=search,
                        date_from=date_from,
                        date_to=date_to,
                    )
                    conn.commit()
                self.write_json({"rows": rows, "total": total, "page": page, "page_size": page_size})
            except domain.DomainError as exc:
                self.write_error(HTTPStatus.BAD_REQUEST, str(exc))
            return
        if parsed.path == "/api/reports":
            query = parse_qs(parsed.query)
            period = query.get("period", [None])[0]
            search = query.get("search", [None])[0]
            date_from = query.get("date_from", [None])[0]
            date_to = query.get("date_to", [None])[0]
            sort_by = query.get("sort_by", [None])[0]
            sort_direction = query.get("sort_direction", [None])[0]
            page, page_size, offset = parse_pagination(query)
            try:
                with storage.connect(self.project_root) as conn:
                    storage.init_database(conn)
                    rows = storage.list_reports(
                        conn,
                        period=period,
                        query=search,
                        date_from=date_from,
                        date_to=date_to,
                        sort_by=sort_by,
                        sort_direction=sort_direction,
                        limit=page_size,
                        offset=offset,
                    )
                    total = storage.count_reports(
                        conn,
                        period=period,
                        query=search,
                        date_from=date_from,
                        date_to=date_to,
                    )
                self.write_json({"rows": rows, "total": total, "page": page, "page_size": page_size})
            except domain.DomainError as exc:
                self.write_error(HTTPStatus.BAD_REQUEST, str(exc))
            return
        if parsed.path == "/api/report":
            query = parse_qs(parsed.query)
            raw_date = query.get("date", [None])[0]
            period = query.get("period", ["daily"])[0]
            try:
                with storage.connect(self.project_root) as conn:
                    storage.init_database(conn)
                    report_date = storage.report_date_key(period, raw_date)
                    reports = storage.list_reports(conn, period=period, date_from=report_date, date_to=report_date, limit=1)
            except domain.DomainError as exc:
                self.write_error(HTTPStatus.BAD_REQUEST, str(exc))
                return
            if not reports:
                self.write_error(HTTPStatus.NOT_FOUND, "Report not found")
                return
            self.write_json(reports[0])
            return
        self.write_error(HTTPStatus.NOT_FOUND, "Not found")

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path == "/api/ledger-entries":
            payload = self.read_json_body()
            if payload is None:
                return
            try:
                with storage.connect(self.project_root) as conn:
                    storage.init_database(conn)
                    entry = storage.add_entry(conn, payload)
                    conn.commit()
                    summary = storage.summarize_project(conn)
                    reports = storage.ensure_periodic_reports(conn, self.project_root)
            except domain.DomainError as exc:
                self.write_error(HTTPStatus.BAD_REQUEST, str(exc))
                return
            self.write_json({"entry": entry, "summary": summary, "reports": reports}, status=HTTPStatus.CREATED)
            return
        if parsed.path == "/api/polymarket-predictions":
            payload = self.read_json_body()
            if payload is None:
                return
            try:
                with storage.connect(self.project_root) as conn:
                    storage.init_database(conn)
                    prediction = storage.add_polymarket_prediction(conn, payload)
                    conn.commit()
                    summary = storage.summarize_project(conn)
            except domain.DomainError as exc:
                self.write_error(HTTPStatus.BAD_REQUEST, str(exc))
                return
            self.write_json({"prediction": prediction, "summary": summary}, status=HTTPStatus.CREATED)
            return
        if parsed.path == "/api/polymarket-prediction-checks":
            payload = self.read_json_body()
            if payload is None:
                return
            prediction_id = parse_int(payload.get("prediction_id"))
            if prediction_id is None:
                self.write_error(HTTPStatus.BAD_REQUEST, "prediction_id is required")
                return
            try:
                with storage.connect(self.project_root) as conn:
                    storage.init_database(conn)
                    prediction = storage.check_polymarket_prediction(conn, prediction_id, payload)
                    conn.commit()
                    summary = storage.summarize_project(conn)
            except domain.DomainError as exc:
                self.write_error(HTTPStatus.BAD_REQUEST, str(exc))
                return
            self.write_json({"prediction": prediction, "summary": summary}, status=HTTPStatus.CREATED)
            return
        if parsed.path == "/api/sources":
            payload = self.read_json_body()
            if payload is None:
                return
            try:
                with storage.connect(self.project_root) as conn:
                    storage.init_database(conn)
                    source = storage.add_research_source(conn, payload)
                    conn.commit()
            except domain.DomainError as exc:
                self.write_error(HTTPStatus.BAD_REQUEST, str(exc))
                return
            self.write_json({"source": source}, status=HTTPStatus.CREATED)
            return
        if parsed.path == "/api/trades":
            payload = self.read_json_body()
            if payload is None:
                return
            try:
                with storage.connect(self.project_root) as conn:
                    storage.init_database(conn)
                    result = storage.record_trade(conn, payload)
                    conn.commit()
                    summary = storage.summarize_project(conn)
                    reports = storage.ensure_periodic_reports(conn, self.project_root)
            except domain.DomainError as exc:
                self.write_error(HTTPStatus.BAD_REQUEST, str(exc))
                return
            self.write_json(
                {
                    "entry": result["entry"],
                    "position": result["position"],
                    "summary": summary,
                    "reports": reports,
                },
                status=HTTPStatus.CREATED,
            )
            return
        if parsed.path == "/api/export-csv":
            with storage.connect(self.project_root) as conn:
                storage.init_database(conn)
                result = storage.export_csv_project(conn, self.project_root)
            self.write_json(result)
            return
        if parsed.path == "/api/daily-report":
            payload = self.read_json_body()
            if payload is None:
                return
            try:
                with storage.connect(self.project_root) as conn:
                    storage.init_database(conn)
                    output = storage.write_daily_report(
                        conn,
                        self.project_root,
                        payload.get("date"),
                        force=bool(payload.get("force")),
                    )
            except domain.DomainError as exc:
                self.write_error(HTTPStatus.BAD_REQUEST, str(exc))
                return
            self.write_json({"path": str(output)}, status=HTTPStatus.CREATED)
            return
        if parsed.path == "/api/reset-data":
            payload = self.read_json_body()
            if payload is None:
                return
            try:
                with storage.connect(self.project_root) as conn:
                    storage.init_database(conn)
                    result = storage.reset_project_data(
                        conn,
                        self.project_root,
                        clear_files=bool(payload.get("clear_files", True)),
                    )
            except domain.DomainError as exc:
                self.write_error(HTTPStatus.BAD_REQUEST, str(exc))
                return
            self.write_json(result)
            return
        self.write_error(HTTPStatus.NOT_FOUND, "Not found")

    def serve_static(self, relative: str) -> None:
        target = (STATIC_ROOT / relative).resolve()
        if not target.is_file() or STATIC_ROOT not in target.parents:
            self.write_error(HTTPStatus.NOT_FOUND, "Static file not found")
            return
        content_type = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
        data = target.read_bytes()
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", content_type)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def load_summary(self) -> dict[str, object]:
        with storage.connect(self.project_root) as conn:
            storage.init_database(conn)
            summary = storage.summarize_project(conn)
        summary["project_root"] = str(self.project_root)
        summary["database"] = str(storage.database_path(self.project_root))
        return summary

    def read_json_body(self) -> dict[str, object] | None:
        length = parse_int(self.headers.get("Content-Length")) or 0
        try:
            payload = json.loads(self.rfile.read(length).decode("utf-8") or "{}")
        except json.JSONDecodeError:
            self.write_error(HTTPStatus.BAD_REQUEST, "Invalid JSON body")
            return None
        if not isinstance(payload, dict):
            self.write_error(HTTPStatus.BAD_REQUEST, "JSON body must be an object")
            return None
        return payload

    def write_json(self, payload: object, status: HTTPStatus = HTTPStatus.OK) -> None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def write_error(self, status: HTTPStatus, message: str) -> None:
        self.write_json({"error": message}, status=status)

    def log_message(self, format: str, *args: object) -> None:
        print(f"{self.address_string()} - {format % args}")


def parse_int(value: str | None) -> int | None:
    if value is None or value == "":
        return None
    try:
        return int(value)
    except ValueError:
        return None


def parse_pagination(query: dict[str, list[str]]) -> tuple[int, int, int]:
    page = parse_int(query.get("page", [None])[0]) or 1
    page_size = parse_int(query.get("page_size", [None])[0]) or parse_int(query.get("limit", [None])[0]) or 25
    page = max(1, page)
    page_size = max(1, min(200, page_size))
    return page, page_size, (page - 1) * page_size


def serve(project_root: Path, *, host: str = "127.0.0.1", port: int = 8765) -> None:
    with storage.connect(project_root) as conn:
        storage.init_database(conn)
    handler = type("ConfiguredGoldDiggerHandler", (GoldDiggerHandler,), {"project_root": project_root})
    server = ThreadingHTTPServer((host, port), handler)
    print(f"GoldDigger running at http://{host}:{port}")
    print(f"Project root: {project_root}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping GoldDigger")
    finally:
        server.server_close()
