"""Admin-only API management and monitoring API (the backend for the admin pages).

Every public method takes the acting ``User`` and re-checks, against the
database, that the account still exists, is active and holds the ADMIN role.
A USER (or a stale / forged actor object) therefore cannot read any of this
data, even if a page or a caller forgets to hide a button.

What this module reports:

* HASHBOT's own telemetry (``api_usage``): requests, successes, failures,
  HASHBOT-enforced rate-limit blocks, latency and response token counts.
* Account / personal-key *existence and connection status* - never key values
  and not even the last-four hint (that stays private to the key's owner).
* Provider-side quotas, RPM/RPD limits and billing are NOT exposed to HASHBOT
  by the provider APIs, so they are returned explicitly as "Not available".
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any

from hashbot.apis.guard import RateLimits, effective_llm_limits
from hashbot.apis.providers import PROVIDER_ORDER, get_provider
from hashbot.apis.usage import ApiUsageStore, UsageEvent, day_start_iso, local_day_bounds
from hashbot.auth.models import ADMIN, User
from hashbot.config.settings import Settings
from hashbot.core.timeutil import parse_iso, utc_iso, utc_now
from hashbot.db.repositories import Repositories
from hashbot.db.schema import Database

PROVIDER_METRIC_UNAVAILABLE = "Not available"


def _utc_iso(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat(timespec="seconds")


@dataclass(frozen=True)
class QuotaInfoRow:
    metric: str
    value: str
    note: str


class AdminApi:
    def __init__(
        self,
        db: Database,
        settings: Settings,
        usage: ApiUsageStore | None = None,
    ) -> None:
        self.db = db
        self.settings = settings
        self.usage = usage or ApiUsageStore(db)

    # ---------------------------------------------------------------- security
    def _require_admin(self, actor: User | None) -> User:
        if actor is None or not getattr(actor, "id", ""):
            raise PermissionError("Administrator access required.")
        if actor.role != ADMIN or not actor.is_admin:
            raise PermissionError("Administrator access required.")
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT id, email, role, status FROM users WHERE id = ?", (actor.id,)
            ).fetchone()
        if row is None or row["role"] != ADMIN or row["status"] != "active":
            raise PermissionError("Administrator access required.")
        return actor

    # ----------------------------------------------------------------- helpers
    def _emails(self) -> dict[str, str]:
        with self.db.connect() as conn:
            rows = conn.execute("SELECT id, email FROM users").fetchall()
        return {row["id"]: row["email"] for row in rows}

    @staticmethod
    def _summary(events: list[UsageEvent]) -> dict[str, Any]:
        ai = [
            event
            for event in events
            if event.source != "connection_test"
            and event.status not in ("rate_limited", "cancelled")
        ]
        ok_events = [event for event in ai if event.ok]
        failures = [event for event in ai if not event.ok]
        slowest = max((event.latency_ms for event in ok_events), default=0)
        avg_latency = (
            int(round(sum(event.latency_ms for event in ok_events) / len(ok_events)))
            if ok_events
            else 0
        )
        return {
            "ai_requests": len(ai),
            "successful": len(ok_events),
            "failed": len(failures),
            "rate_limited": sum(1 for event in events if event.status == "rate_limited"),
            "connection_tests": sum(
                1 for event in events if event.source == "connection_test"
            ),
            "cancelled": sum(1 for event in events if event.status == "cancelled"),
            "total_attempts": len(events),
            "input_tokens": sum(event.input_tokens for event in events if event.ok),
            "output_tokens": sum(event.output_tokens for event in events if event.ok),
            "avg_latency_ms": avg_latency,
            "slowest_latency_ms": slowest,
            "success_rate": (
                round(len(ok_events) / len(ai), 4) if ai else None
            ),
        }

    @staticmethod
    def _event_dict(event: UsageEvent, emails: dict[str, str]) -> dict[str, Any]:
        return {
            "ts": event.ts,
            "user_id": event.user_id,
            "user_email": emails.get(event.user_id, "(system / unassigned)"),
            "provider": event.provider,
            "model": event.model,
            "source": event.source,
            "credential_source": event.credential_source,
            "ok": event.ok,
            "status": event.status,
            "http_status": event.http_status,
            "error_type": event.error_type,
            "error_message": event.error_message,
            "latency_ms": event.latency_ms,
            "input_tokens": event.input_tokens,
            "output_tokens": event.output_tokens,
        }

    def _today_events(self) -> list[UsageEvent]:
        start, end = local_day_bounds(self.settings.tz)
        return self.usage.requests_between(start_iso=_utc_iso(start), end_iso=_utc_iso(end))

    # ---------------------------------------------------------------- overview
    def overview(self, actor: User) -> dict[str, Any]:
        self._require_admin(actor)
        with self.db.connect() as conn:
            accounts = conn.execute("SELECT id, role, status FROM users").fetchall()
            key_rows = conn.execute(
                "SELECT provider, status, COUNT(*) AS n FROM api_credentials "
                "GROUP BY provider, status"
            ).fetchall()
        today = self._summary(self._today_events())
        by_provider = {name: 0 for name in PROVIDER_ORDER}
        connected = failed = untested = 0
        for row in key_rows:
            count = int(row["n"])
            if row["provider"] in by_provider:
                by_provider[row["provider"]] += count
            if row["status"] == "connected":
                connected += count
            elif row["status"] == "failed":
                failed += count
            else:
                untested += count

        recent_errors = self.usage.recent(limit=1, status="errors")
        last_error = (
            self._event_dict(recent_errors[0], self._emails()) if recent_errors else None
        )
        return {
            "accounts_total": len(accounts),
            "accounts_active": sum(1 for row in accounts if row["status"] == "active"),
            "accounts_disabled": sum(1 for row in accounts if row["status"] != "active"),
            "accounts_admins": sum(1 for row in accounts if row["role"] == ADMIN),
            "personal_keys_total": sum(by_provider.values()),
            "personal_keys_by_provider": by_provider,
            "keys_connected": connected,
            "keys_failed": failed,
            "keys_untested": untested,
            "today": today,
            "last_error": last_error,
        }

    # --------------------------------------------------------------- providers
    def provider_overview(self, actor: User) -> list[dict[str, Any]]:
        self._require_admin(actor)
        emails = self._emails()
        today_events = self._today_events()
        with self.db.connect() as conn:
            key_rows = conn.execute(
                "SELECT provider, status, COUNT(*) AS n FROM api_credentials "
                "GROUP BY provider, status"
            ).fetchall()
        rows: list[dict[str, Any]] = []
        for name in PROVIDER_ORDER:
            info = get_provider(name)
            app_configured = bool(
                self.settings.gemini_api_key
                if name == "gemini"
                else self.settings.anthropic_api_key
            )
            provider_events = [event for event in today_events if event.provider == name]
            summary = self._summary(provider_events)
            ok_events = [event for event in provider_events if event.ok]
            last_request = max((event.ts for event in provider_events), default=None)
            failed_events = [
                event for event in provider_events if not event.ok and event.status == "error"
            ]
            last_error = None
            if failed_events:
                latest = failed_events[-1]
                last_error = {
                    "ts": latest.ts,
                    "error_type": latest.error_type or "provider_error",
                    "error_message": latest.error_message,
                    "user_email": emails.get(latest.user_id, "(system / unassigned)"),
                    "http_status": latest.http_status,
                }
            rows.append(
                {
                    "provider": name,
                    "name": info.name,
                    "selected": self.settings.llm_provider == name,
                    "model": (
                        self.settings.gemini_model
                        if name == "gemini"
                        else self.settings.anthropic_model
                    ),
                    "app_key_configured": app_configured,
                    "app_key_env": info.key_env,
                    "model_env": info.model_env,
                    "personal_key_count": sum(
                        int(row["n"]) for row in key_rows if row["provider"] == name
                    ),
                    "keys_connected": sum(
                        int(row["n"])
                        for row in key_rows
                        if row["provider"] == name and row["status"] == "connected"
                    ),
                    "keys_failed": sum(
                        int(row["n"])
                        for row in key_rows
                        if row["provider"] == name and row["status"] == "failed"
                    ),
                    "keys_untested": sum(
                        int(row["n"])
                        for row in key_rows
                        if row["provider"] == name and row["status"] == "untested"
                    ),
                    "today": summary,
                    "last_request_at": last_request,
                    "last_ok_at": max((event.ts for event in ok_events), default=None),
                    "last_error": last_error,
                }
            )
        return rows

    def provider_quota_info(self, actor: User) -> list[QuotaInfoRow]:
        """Provider-side values HASHBOT cannot see. Never estimated."""
        self._require_admin(actor)
        note = (
            "HASHBOT is not given this by the provider API. Open the provider's "
            "own console to see it; HASHBOT never guesses or fabricates it."
        )
        return [
            QuotaInfoRow("Provider-side requests per minute (RPM)", PROVIDER_METRIC_UNAVAILABLE, note),
            QuotaInfoRow("Provider-side requests per day (RPD)", PROVIDER_METRIC_UNAVAILABLE, note),
            QuotaInfoRow("Provider-side token quota (TPM / TPD)", PROVIDER_METRIC_UNAVAILABLE, note),
            QuotaInfoRow("Provider billing and spend", PROVIDER_METRIC_UNAVAILABLE, note),
            QuotaInfoRow("Provider-reported request history", PROVIDER_METRIC_UNAVAILABLE, note),
        ]

    # ---------------------------------------------------------------- analytics
    def usage_analytics(
        self, actor: User, *, days: int = 7, provider: str | None = None
    ) -> dict[str, Any]:
        self._require_admin(actor)
        days = max(1, min(90, int(days)))
        chosen = (provider or "").strip().lower() or None
        if chosen is not None and chosen not in PROVIDER_ORDER:
            chosen = None
        start = (utc_now() - timedelta(days=days)).replace(microsecond=0)
        events = self.usage.requests_between(
            start_iso=start.isoformat(timespec="seconds"), provider=chosen
        )
        emails = self._emails()
        tz = self.settings.tz

        by_provider = [
            {
                "provider": name,
                "name": get_provider(name).name,
                **self._summary([event for event in events if event.provider == name]),
            }
            for name in PROVIDER_ORDER
        ]

        sources = sorted({event.source for event in events})
        by_source = [
            {"source": source, **self._summary([event for event in events if event.source == source])}
            for source in sources
        ]

        day_buckets: dict[str, list[UsageEvent]] = {}
        for event in events:
            day_buckets.setdefault(day_start_iso(event.ts, tz), []).append(event)
        by_day = [
            {"day": day, **self._summary(day_buckets[day])} for day in sorted(day_buckets)
        ]

        user_buckets: dict[str, list[UsageEvent]] = {}
        for event in events:
            user_buckets.setdefault(event.user_id, []).append(event)
        by_user = []
        for user_id, user_events in user_buckets.items():
            by_user.append(
                {
                    "user_id": user_id,
                    "user_email": emails.get(user_id, "(system / unassigned)"),
                    **self._summary(user_events),
                    "last_request_at": max(event.ts for event in user_events),
                }
            )
        by_user.sort(key=lambda row: (-row["ai_requests"], row["user_email"]))

        return {
            "days": days,
            "provider": chosen,
            "start_iso": start.isoformat(timespec="seconds"),
            "summary": self._summary(events),
            "by_provider": by_provider,
            "by_source": by_source,
            "by_day": by_day,
            "by_user": by_user,
        }

    def recent_requests(
        self,
        actor: User,
        *,
        limit: int = 50,
        provider: str | None = None,
        status: str | None = None,
    ) -> list[dict[str, Any]]:
        self._require_admin(actor)
        chosen_provider = (provider or "").strip().lower() or None
        if chosen_provider not in PROVIDER_ORDER:
            chosen_provider = None
        events = self.usage.recent(
            limit=max(1, min(500, int(limit))),
            provider=chosen_provider,
            status=(status or None),
        )
        emails = self._emails()
        return [self._event_dict(event, emails) for event in events]

    # ------------------------------------------------------------- user usage
    def user_usage(self, actor: User, *, days: int = 7) -> list[dict[str, Any]]:
        self._require_admin(actor)
        days = max(1, min(90, int(days)))
        start = (utc_now() - timedelta(days=days)).replace(microsecond=0)
        events = self.usage.requests_between(start_iso=start.isoformat(timespec="seconds"))
        buckets: dict[str, list[UsageEvent]] = {}
        for event in events:
            buckets.setdefault(event.user_id, []).append(event)

        with self.db.connect() as conn:
            users = conn.execute(
                "SELECT id, email, role, status, auth_provider, created_at, last_login_at "
                "FROM users ORDER BY created_at, email"
            ).fetchall()
            key_rows = conn.execute(
                "SELECT user_id, provider, status FROM api_credentials"
            ).fetchall()
        key_map: dict[tuple[str, str], str] = {
            (row["user_id"], row["provider"]): row["status"] for row in key_rows
        }

        rows: list[dict[str, Any]] = []
        for user in users:
            user_events = buckets.get(user["id"], [])
            summary = self._summary(user_events)
            rows.append(
                {
                    "user_id": user["id"],
                    "user_email": user["email"],
                    "role": user["role"],
                    "status": user["status"],
                    "auth_provider": user["auth_provider"],
                    "keys": {
                        name: {
                            "configured": (user["id"], name) in key_map,
                            "status": key_map.get((user["id"], name), "none"),
                        }
                        for name in PROVIDER_ORDER
                    },
                    **summary,
                    "last_request_at": max(
                        (event.ts for event in user_events), default=None
                    ),
                }
            )
        rows.sort(key=lambda row: (-row["ai_requests"], row["user_email"]))

        legacy = buckets.get("", [])
        if legacy:
            rows.append(
                {
                    "user_id": "",
                    "user_email": "(system / unassigned)",
                    "role": "SYSTEM",
                    "status": "n/a",
                    "auth_provider": "",
                    "keys": {
                        name: {"configured": False, "status": "none"} for name in PROVIDER_ORDER
                    },
                    **self._summary(legacy),
                    "last_request_at": max(event.ts for event in legacy),
                }
            )
        return rows

    # ------------------------------------------------------------ system health
    def system_health(self, actor: User) -> dict[str, Any]:
        self._require_admin(actor)
        repos = Repositories(self.db)
        heartbeat = repos.heartbeat.get()
        worker: dict[str, Any] = {
            "status": "never_ran",
            "last_beat": None,
            "age_seconds": None,
            "detail": "",
            "healthy": False,
        }
        if heartbeat:
            age: int | None = None
            try:
                age = max(0, int((utc_now() - parse_iso(heartbeat["last_beat"])).total_seconds()))
            except Exception:  # noqa: BLE001 - a bad timestamp is simply "unknown"
                age = None
            worker = {
                "status": heartbeat.get("status", ""),
                "last_beat": heartbeat.get("last_beat"),
                "age_seconds": age,
                "detail": (heartbeat.get("detail") or "")[:300],
                "healthy": bool(
                    age is not None and age <= 300 and heartbeat.get("status") == "running"
                ),
            }
        database_ok = True
        try:
            with self.db.connect() as conn:
                conn.execute("SELECT 1").fetchone()
        except Exception:  # noqa: BLE001
            database_ok = False
        limits = effective_llm_limits(self.db, self.settings)
        return {
            "worker": worker,
            "database_ok": database_ok,
            "limits": limits,
            "llm_provider": self.settings.llm_provider,
            "app_keys": {
                "gemini": bool(self.settings.gemini_api_key),
                "anthropic": bool(self.settings.anthropic_api_key),
            },
            "checked_at": utc_iso(),
        }

    # ---------------------------------------------------------- recent events
    def recent_events(self, actor: User, *, limit: int = 50) -> list[dict[str, Any]]:
        self._require_admin(actor)
        emails = self._emails()
        entries = Repositories(self.db).audit.recent(
            limit=max(1, min(200, int(limit))), all_users=True
        )
        return [
            {
                "ts": entry.ts,
                "user_email": emails.get(entry.user_id, "(system / unassigned)"),
                "tool": entry.tool,
                "summary": entry.result_summary,
                "success": entry.success,
            }
            for entry in entries
        ]

    # ------------------------------------------------------------ effective limits
    def effective_limits(self, actor: User) -> RateLimits:
        self._require_admin(actor)
        return effective_llm_limits(self.db, self.settings)


__all__ = [
    "AdminApi",
    "PROVIDER_METRIC_UNAVAILABLE",
    "QuotaInfoRow",
]
