"""Async database client for Turso HTTP Pipeline API (/v2/pipeline) with local SQLite fallback.

When TURSO_DATABASE_URL is empty or uses a sqlite:// (or file:) prefix, the client
transparently executes queries against local sqlite3 so offline development and
pytest suites work without external network dependencies.
"""

from __future__ import annotations

import base64
import contextlib
from dataclasses import dataclass
from pathlib import Path
import sqlite3
import threading
from typing import Any, Sequence

import httpx

from backend.core.config import Settings, get_settings


class TursoDatabaseError(RuntimeError):
    """Raised when a Turso HTTP Pipeline or SQLite operation fails."""


@dataclass(frozen=True)
class QueryResult:
    """Standardized query execution result."""

    rows: list[dict[str, Any]]
    affected_row_count: int = 0
    last_insert_rowid: int | None = None


def _encode_hrana_arg(value: Any) -> dict[str, Any]:
    """Encode a Python value into Turso Hrana v2 HTTP Pipeline arg format."""
    if value is None:
        return {"type": "null"}
    if isinstance(value, bool):
        return {"type": "integer", "value": "1" if value else "0"}
    if isinstance(value, int):
        return {"type": "integer", "value": str(value)}
    if isinstance(value, float):
        return {"type": "float", "value": value}
    if isinstance(value, (bytes, bytearray)):
        return {"type": "blob", "base64": base64.b64encode(bytes(value)).decode("ascii")}
    return {"type": "text", "value": str(value)}


def _decode_hrana_cell(cell: dict[str, Any]) -> Any:
    """Decode a Turso Hrana v2 result cell into a native Python value."""
    cell_type = cell.get("type")
    if cell_type == "null":
        return None
    if cell_type == "integer":
        return int(cell["value"])
    if cell_type == "float":
        return float(cell["value"])
    if cell_type == "text":
        return str(cell["value"])
    if cell_type == "blob":
        return base64.b64decode(cell["base64"])
    return cell.get("value")


def _resolve_sqlite_path(database_url: str, fallback_path: str) -> str:
    """Extract filesystem path or ':memory:' from a sqlite:// URL or empty string."""
    raw = database_url.strip()
    if not raw:
        return fallback_path
    lower = raw.lower()
    if raw == ":memory:" or lower in {"sqlite:///:memory:", "sqlite://:memory:"}:
        return ":memory:"
    if lower.startswith("sqlite:///"):
        return raw[len("sqlite:///") :]
    if lower.startswith("sqlite://"):
        return raw[len("sqlite://") :]
    if lower.startswith("file:"):
        return raw[len("file:") :]
    return raw


def _normalize_turso_pipeline_url(database_url: str) -> str:
    """Convert libsql:// or https:// Turso URL into the /v2/pipeline endpoint."""
    raw = database_url.strip().rstrip("/")
    if raw.startswith("libsql://"):
        raw = "https://" + raw[len("libsql://") :]
    elif not raw.startswith(("https://", "http://")):
        raw = "https://" + raw
    if raw.endswith("/v2/pipeline"):
        return raw
    return f"{raw}/v2/pipeline"


def _split_sql_statements(sql_script: str) -> list[str]:
    """Split a DDL/DML SQL script into executable statements cleanly."""
    statements: list[str] = []
    buffer: list[str] = []
    for line in sql_script.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("--"):
            continue
        buffer.append(line)
        joined = "\n".join(buffer)
        if sqlite3.complete_statement(joined):
            cleaned = joined.strip().rstrip(";").strip()
            if cleaned:
                statements.append(cleaned)
            buffer.clear()
    remainder = "\n".join(buffer).strip().rstrip(";").strip()
    if remainder:
        statements.append(remainder)
    return statements


class TursoClient:
    """Async client for Turso HTTP Pipeline API with automatic sqlite3 local fallback."""

    def __init__(
        self,
        database_url: str = "",
        auth_token: str = "",
        local_sqlite_path: str | Path | None = None,
        timeout_seconds: float = 15.0,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        settings = get_settings()
        self.database_url = database_url.strip()
        self.auth_token = auth_token.strip()
        self.timeout_seconds = timeout_seconds
        self._external_http_client = http_client

        lower_url = self.database_url.lower()
        self.is_local = (
            not self.database_url
            or lower_url.startswith("sqlite://")
            or lower_url.startswith("file:")
            or self.database_url == ":memory:"
        )

        self._lock = threading.Lock()
        self._memory_conn: sqlite3.Connection | None = None

        if self.is_local:
            fallback = str(local_sqlite_path or settings.local_sqlite_path)
            self.sqlite_path = _resolve_sqlite_path(self.database_url, fallback)
            if self.sqlite_path != ":memory:":
                Path(self.sqlite_path).parent.mkdir(parents=True, exist_ok=True)
            else:
                self._memory_conn = sqlite3.connect(":memory:", check_same_thread=False)
                self._memory_conn.row_factory = sqlite3.Row
                self._memory_conn.execute("PRAGMA foreign_keys = ON;")
            self.pipeline_url = ""
        else:
            self.sqlite_path = ""
            self.pipeline_url = _normalize_turso_pipeline_url(self.database_url)

    def _connect_local(self) -> sqlite3.Connection:
        if self._memory_conn is not None:
            return self._memory_conn
        conn = sqlite3.connect(self.sqlite_path, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        return conn

    def _execute_local_batch(
        self,
        statements: Sequence[tuple[str, Sequence[Any] | None]],
    ) -> list[QueryResult]:
        results: list[QueryResult] = []
        with self._lock:
            if self._memory_conn is not None:
                conn = self._memory_conn
                try:
                    for sql, params in statements:
                        cursor = conn.execute(sql, tuple(params or ()))
                        if cursor.description is not None:
                            rows = [dict(row) for row in cursor.fetchall()]
                        else:
                            rows = []
                        results.append(
                            QueryResult(
                                rows=rows,
                                affected_row_count=max(cursor.rowcount, 0),
                                last_insert_rowid=cursor.lastrowid,
                            )
                        )
                    conn.commit()
                except sqlite3.Error as exc:
                    conn.rollback()
                    raise TursoDatabaseError(f"SQLite error: {exc}") from exc
            else:
                with contextlib.closing(self._connect_local()) as conn:
                    try:
                        for sql, params in statements:
                            cursor = conn.execute(sql, tuple(params or ()))
                            if cursor.description is not None:
                                rows = [dict(row) for row in cursor.fetchall()]
                            else:
                                rows = []
                            results.append(
                                QueryResult(
                                    rows=rows,
                                    affected_row_count=max(cursor.rowcount, 0),
                                    last_insert_rowid=cursor.lastrowid,
                                )
                            )
                        conn.commit()
                    except sqlite3.Error as exc:
                        conn.rollback()
                        raise TursoDatabaseError(f"SQLite error: {exc}") from exc
        return results

    async def _execute_remote_batch(
        self,
        statements: Sequence[tuple[str, Sequence[Any] | None]],
    ) -> list[QueryResult]:
        requests_payload: list[dict[str, Any]] = []
        for sql, params in statements:
            stmt: dict[str, Any] = {"sql": sql}
            if params:
                stmt["args"] = [_encode_hrana_arg(p) for p in params]
            requests_payload.append({"type": "execute", "stmt": stmt})
        requests_payload.append({"type": "close"})

        headers = {"Content-Type": "application/json"}
        if self.auth_token:
            headers["Authorization"] = f"Bearer {self.auth_token}"

        payload = {"requests": requests_payload}

        if self._external_http_client is not None:
            response = await self._external_http_client.post(
                self.pipeline_url,
                headers=headers,
                json=payload,
                timeout=self.timeout_seconds,
            )
        else:
            async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
                response = await client.post(
                    self.pipeline_url,
                    headers=headers,
                    json=payload,
                )

        if response.status_code >= 400:
            raise TursoDatabaseError(
                f"Turso HTTP Pipeline error {response.status_code}: {response.text[:300]}"
            )

        body = response.json()
        raw_results = body.get("results", [])
        parsed: list[QueryResult] = []

        for item in raw_results[: len(statements)]:
            if item.get("type") == "error":
                err = item.get("error", {})
                raise TursoDatabaseError(f"Turso SQL error: {err.get('message', 'Unknown error')}")
            res_obj = item.get("response", {}).get("result", {})
            cols = [col["name"] for col in res_obj.get("cols", [])]
            rows_data: list[dict[str, Any]] = []
            for raw_row in res_obj.get("rows", []):
                decoded = [_decode_hrana_cell(cell) for cell in raw_row]
                rows_data.append(dict(zip(cols, decoded)))

            last_rowid = res_obj.get("last_insert_rowid")
            parsed.append(
                QueryResult(
                    rows=rows_data,
                    affected_row_count=int(res_obj.get("affected_row_count", 0)),
                    last_insert_rowid=int(last_rowid) if last_rowid is not None else None,
                )
            )
        return parsed

    async def execute_batch(
        self,
        statements: Sequence[tuple[str, Sequence[Any] | None]],
    ) -> list[QueryResult]:
        """Execute multiple parameterized SQL statements in a single pipeline/transaction."""
        if not statements:
            return []
        if self.is_local:
            return self._execute_local_batch(statements)
        return await self._execute_remote_batch(statements)

    async def execute(
        self,
        sql: str,
        params: Sequence[Any] | None = None,
    ) -> QueryResult:
        """Execute a single parameterized SQL statement."""
        results = await self.execute_batch([(sql, params)])
        return results[0]

    async def fetch_all(
        self,
        sql: str,
        params: Sequence[Any] | None = None,
    ) -> list[dict[str, Any]]:
        """Execute a SELECT query and return all rows as dictionaries."""
        return (await self.execute(sql, params)).rows

    async def fetch_one(
        self,
        sql: str,
        params: Sequence[Any] | None = None,
    ) -> dict[str, Any] | None:
        """Execute a SELECT query and return the first row or None."""
        rows = (await self.execute(sql, params)).rows
        return rows[0] if rows else None

    async def execute_script(self, sql_script: str) -> None:
        """Execute a multi-statement SQL script (e.g., migrations.sql)."""
        if self.is_local:
            with self._lock:
                if self._memory_conn is not None:
                    self._memory_conn.executescript(sql_script)
                    self._memory_conn.commit()
                else:
                    with contextlib.closing(self._connect_local()) as conn:
                        conn.executescript(sql_script)
                        conn.commit()
            return

        stmts = _split_sql_statements(sql_script)
        if stmts:
            await self.execute_batch([(stmt, None) for stmt in stmts])

    async def close(self) -> None:
        """Release in-memory SQLite connection if open."""
        with self._lock:
            if self._memory_conn is not None:
                self._memory_conn.close()
                self._memory_conn = None


_cached_client_key: tuple[str, str, str] | None = None
_cached_client: TursoClient | None = None


def create_db_client(settings: Settings | None = None) -> TursoClient:
    """Instantiate a new TursoClient from application settings."""
    cfg = settings or get_settings()
    return TursoClient(
        database_url=cfg.turso_database_url,
        auth_token=cfg.turso_auth_token,
        local_sqlite_path=cfg.local_sqlite_path,
    )


def get_db() -> TursoClient:
    """FastAPI dependency returning a cached TursoClient matching current settings."""
    global _cached_client_key, _cached_client
    cfg = get_settings()
    key = (cfg.turso_database_url, cfg.turso_auth_token, cfg.local_sqlite_path)
    if _cached_client is None or _cached_client_key != key:
        _cached_client = create_db_client(cfg)
        _cached_client_key = key
    return _cached_client


def reset_db_client() -> None:
    """Reset the cached database client singleton (useful in automated tests)."""
    global _cached_client_key, _cached_client
    _cached_client_key = None
    _cached_client = None
