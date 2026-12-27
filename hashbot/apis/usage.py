"""HASHBOT's own record of LLM requests (``api_usage`` table).

This is telemetry HASHBOT measures itself: when an account asked for a model
call, which provider/model answered, how long it took, how many tokens the
provider reported in its response, and whether it failed. It is deliberately
NOT presented as provider billing data or provider-side quota usage.
"""

from __future__ import annotations

import re
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any

from hashbot.core.timeutil import parse_iso, utc_iso, utc_now
from hashbot.db.schema import Database

#: Sources that never count towards per-account limits.
EXCLUDED_FROM_LIMITS_SQL = "source != 'connection_test' AND status != 'rate_limited'"

#: Defence in depth: never persist anything shaped like a provider API key in
#: an error message, even if a future client change echoed one by mistake.
_SECRET_RE = re.compile(
    r"(sk-ant-[A-Za-z0-9_\-]{6,}|AIza[0-9A-Za-z_\-]{8,}|AQ\.[0-9A-Za-z_\-]{8,})"
)


def redact_secrets(text: str) -> str:
    return _SECRET_RE.sub("[redacted]", text or "")


@dataclass(frozen=True)
class UsageEvent:
    id: int
    ts: str
    user_id: str
    provider: str
    model: str
    source: str
    credential_source: str
    ok: bool
    status: str
    http_status: int | None
    error_type: str
    error_message: str
    latency_ms: int
    input_tokens: int
    output_tokens: int


def _row_to_event(row: sqlite3.Row) -> UsageEvent:
    return UsageEvent(
        id=int(row["id"]),
        ts=row["ts"],
        user_id=row["user_id"],
        provider=row["provider"],
        model=row["model"],
        source=row["source"],
        credential_source=row["credential_source"],
        ok=bool(row["ok"]),
        status=row["status"],
        http_status=row["http_status"],
        error_type=row["error_type"] or "",
        error_message=row["error_message"] or "",
        latency_ms=int(row["latency_ms"] or 0),
        input_tokens=int(row["input_tokens"] or 0),
        output_tokens=int(row["output_tokens"] or 0),
    )


class ApiUsageStore:
    def __init__(self, db: Database) -> None:
        self.db = db

    # ------------------------------------------------------------------ write
    def record(
        self,
        *,
        user_id: str,
        provider: str,
        model: str,
        source: str,
        credential_source: str,
        ok: bool,
        status: str,
        latency_ms: int = 0,
        http_status: int | None = None,
        error_type: str = "",
        error_message: str = "",
        input_tokens: int = 0,
        output_tokens: int = 0,
        ts: str | None = None,
    ) -> int:
        with self.db.connect() as conn:
            cursor = conn.execute(
                "INSERT INTO api_usage "
                "(user_id, ts, provider, model, source, credential_source, ok, status, "
                " http_status, error_type, error_message, latency_ms, input_tokens, output_tokens) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    user_id or "",
                    ts or utc_iso(),
                    (provider or "").lower(),
                    (model or "")[:120],
                    (source or "chat")[:40],
                    (credential_source or "personal")[:30],
                    1 if ok else 0,
                    (status or "error")[:30],
                    http_status,
                    (error_type or "")[:60],
                    redact_secrets(error_message or "")[:500],
                    max(0, int(latency_ms)),
                    max(0, int(input_tokens)),
                    max(0, int(output_tokens)),
                ),
            )
            return int(cursor.lastrowid or 0)

    # ------------------------------------------------------------------- read
    def recent(
        self,
        *,
        limit: int = 100,
        user_id: str | None = None,
        provider: str | None = None,
        status: str | None = None,
    ) -> list[UsageEvent]:
        query = "SELECT * FROM api_usage"
        clauses: list[str] = []
        params: list[Any] = []
        if user_id is not None:
            clauses.append("user_id = ?")
            params.append(user_id)
        if provider:
            clauses.append("provider = ?")
            params.append(provider.strip().lower())
        if status == "ok":
            clauses.append("ok = 1")
        elif status == "errors":
            # Provider / HASHBOT failures only: rate-limit blocks and cancelled
            # streams are separate statuses and have their own filters.
            clauses.append("ok = 0 AND status = 'error'")
        elif status:
            clauses.append("status = ?")
            params.append(status)
        if clauses:
            query += " WHERE " + " AND ".join(clauses)
        query += " ORDER BY id DESC LIMIT ?"
        params.append(max(1, int(limit)))
        with self.db.connect() as conn:
            rows = conn.execute(query, params).fetchall()
        return [_row_to_event(row) for row in rows]

    def requests_between(
        self,
        *,
        start_iso: str,
        end_iso: str | None = None,
        user_id: str | None = None,
        provider: str | None = None,
        exclude_tests_and_limited: bool = False,
    ) -> list[UsageEvent]:
        query = "SELECT * FROM api_usage WHERE ts >= ?"
        params: list[Any] = [start_iso]
        if end_iso is not None:
            query += " AND ts < ?"
            params.append(end_iso)
        if user_id is not None:
            query += " AND user_id = ?"
            params.append(user_id)
        if provider:
            query += " AND provider = ?"
            params.append(provider.strip().lower())
        if exclude_tests_and_limited:
            query += f" AND {EXCLUDED_FROM_LIMITS_SQL}"
        query += " ORDER BY id ASC"
        with self.db.connect() as conn:
            rows = conn.execute(query, params).fetchall()
        return [_row_to_event(row) for row in rows]

    # --------------------------------------------------------------- counters
    def count_minute(self, *, user_id: str, now: datetime | None = None) -> int:
        """Requests in the rolling last 60 seconds, excluding tests and blocks."""
        current = (now or utc_now()).astimezone(timezone.utc).replace(microsecond=0)
        since = current - timedelta(seconds=60)
        end = current + timedelta(seconds=1)
        return self._count(
            user_id=user_id,
            start_iso=since.isoformat(timespec="seconds"),
            end_iso=end.isoformat(timespec="seconds"),
        )

    def count_day(
        self,
        *,
        user_id: str,
        day_start: datetime,
        day_end: datetime,
    ) -> int:
        """Requests in one local day ``[day_start, day_end)``."""
        return self._count(
            user_id=user_id,
            start_iso=day_start.astimezone(timezone.utc).isoformat(timespec="seconds"),
            end_iso=day_end.astimezone(timezone.utc).isoformat(timespec="seconds"),
        )

    def _count(self, *, user_id: str, start_iso: str, end_iso: str) -> int:
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT COUNT(*) AS n FROM api_usage "
                "WHERE user_id = ? AND ts >= ? AND ts < ? "
                f"AND {EXCLUDED_FROM_LIMITS_SQL}",
                (user_id or "", start_iso, end_iso),
            ).fetchone()
        return int(row["n"]) if row else 0

    def count_today_for(self, *, user_id: str, tz) -> int:  # noqa: ANN001 - ZoneInfo
        start, end = local_day_bounds(tz)
        return self.count_day(user_id=user_id, day_start=start, day_end=end)


def local_day_bounds(tz) -> tuple[datetime, datetime]:  # noqa: ANN001 - ZoneInfo
    """Start of today and start of tomorrow in ``tz`` (aware datetimes)."""
    now_local = datetime.now(tz)
    start = now_local.replace(hour=0, minute=0, second=0, microsecond=0)
    end = start + timedelta(days=1)
    return start, end


def day_start_iso(ts: str, tz) -> str:  # noqa: ANN001 - ZoneInfo
    """Local-day key (YYYY-MM-DD) for a stored UTC timestamp."""
    try:
        parsed = parse_iso(ts)
    except Exception:  # noqa: BLE001 - malformed timestamps group separately
        return "unknown"
    return parsed.astimezone(tz).date().isoformat()


__all__ = [
    "ApiUsageStore",
    "EXCLUDED_FROM_LIMITS_SQL",
    "UsageEvent",
    "day_start_iso",
    "local_day_bounds",
    "redact_secrets",
]
