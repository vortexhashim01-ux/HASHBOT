"""The approval gate.

This module is the security boundary. The LLM can *ask* for a HIGH-risk action,
but only a row in ``pending_actions`` is created. The action runs only when the
UI calls ``execute`` after the user's click, using the arguments frozen when the
card was created. Claiming a row is a single guarded UPDATE, so a double click
or a second browser tab can never run the action twice.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import timedelta

from hashbot.config.settings import Settings
from hashbot.core.models import PendingAction, ToolResult
from hashbot.core.timeutil import human_dt, parse_iso, utc_now
from hashbot.db.repositories import Repositories
from hashbot.tools.registry import ToolRegistry

PENDING_TTL_MINUTES = 30


@dataclass(frozen=True)
class ExecutionResult:
    ok: bool
    message: str
    action_id: str
    status: str


def _dedupe_hash(user_id: str, tool: str, arguments: dict) -> str:
    # The user id is part of the hash so two users may queue identical actions
    # independently, and neither can be handed the other's approval card.
    payload = json.dumps(arguments, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(f"{user_id}\n{tool}\n{payload}".encode("utf-8")).hexdigest()


class ApprovalService:
    def __init__(self, repos: Repositories, registry: ToolRegistry, settings: Settings) -> None:
        self.repos = repos
        self.registry = registry
        self.settings = settings

    # ------------------------------------------------------------------ queue
    def queue(
        self,
        *,
        tool: str,
        arguments: dict,
        conversation_id: str | None,
    ) -> tuple[PendingAction, bool]:
        spec = self.registry.get(tool)
        if spec is None:
            raise ValueError(f"Unknown tool '{tool}'")

        prepared = spec.prepare(arguments) if spec.prepare else None
        if prepared is not None:
            preview, frozen = prepared.preview, prepared.arguments
        else:
            from hashbot.tools.registry import default_preview

            preview, frozen = default_preview(arguments), arguments

        expires = (utc_now() + timedelta(minutes=PENDING_TTL_MINUTES)).isoformat(timespec="seconds")
        action, created = self.repos.pending.insert(
            tool=tool,
            arguments=frozen,
            preview=preview,
            risk="HIGH",
            dedupe_hash=_dedupe_hash(self.repos.user_id, tool, frozen),
            conversation_id=conversation_id,
            expires_at=expires,
        )
        return action, created

    # --------------------------------------------------------------- queries
    def pending(self, conversation_id: str | None = None) -> list[PendingAction]:
        return self.repos.pending.list(statuses=["pending"], conversation_id=conversation_id)

    def history(self, limit: int = 200) -> list[PendingAction]:
        return self.repos.pending.list(limit=limit)

    def expire_overdue(self) -> int:
        return self.repos.pending.expire_due()

    # -------------------------------------------------------------- decisions
    def reject(self, action_id: str, *, note: str = "") -> bool:
        action = self.repos.pending.get(action_id)
        if action is None:
            return False
        changed = self.repos.pending.resolve(action_id, "rejected", "Rejected by the user.")
        if changed:
            self._notify(action, f"Rejected: {action.tool}. Nothing was changed.")
        return changed

    def execute(self, action_id: str) -> ExecutionResult:
        action = self.repos.pending.get(action_id)
        if action is None:
            return ExecutionResult(False, "That approval no longer exists.", action_id, "missing")
        if action.status != "pending":
            return ExecutionResult(
                False,
                f"This action was already {action.status}. Nothing else was done.",
                action_id,
                action.status,
            )
        if action.is_expired:
            self.repos.pending.resolve(action_id, "expired", "Expired before approval.")
            return ExecutionResult(
                False,
                "This approval expired after 30 minutes, so nothing was executed. Ask me again.",
                action_id,
                "expired",
            )
        if not self.repos.pending.claim(action_id):
            # Another tab/click got there first.
            return ExecutionResult(
                False,
                "This action is already being handled in another tab. Nothing else was done.",
                action_id,
                "executing",
            )

        spec = self.registry.get(action.tool)
        if spec is None or self.registry.risk_for(action.tool, action.arguments) != "HIGH":
            self.repos.pending.finish(action_id, "failed", "Tool is no longer a HIGH-risk tool.")
            self._notify(action, f"Could not run {action.tool}: the tool is no longer available.")
            return ExecutionResult(False, "That tool is no longer available.", action_id, "failed")

        result: ToolResult = self.registry.run(
            action.tool, action.arguments, timeout_seconds=self.settings.tool_timeout_seconds
        )
        status = "approved" if result.ok else "failed"
        self.repos.pending.finish(action_id, status, result.summary)
        self.repos.audit.add(
            tool=f"{action.tool} (approved)",
            args_summary=json.dumps(action.arguments, default=str)[:800],
            result_summary=result.summary,
            success=result.ok,
            conversation_id=action.conversation_id,
        )
        if result.ok:
            self._remember_recipients(action)
            self._notify(action, f"Approved and done: {action.tool}. {result.summary}".strip())
        else:
            self._notify(action, f"Approved, but {action.tool} failed: {result.content}")
        return ExecutionResult(result.ok, result.content, action_id, status)

    # ---------------------------------------------------------------- helpers
    def _remember_recipients(self, action: PendingAction) -> None:
        arguments = action.arguments
        if action.tool == "send_email":
            for key in ("to", "cc"):
                values = arguments.get(key) or []
                if isinstance(values, str):
                    values = [values]
                for address in values:
                    try:
                        self.repos.recipients.remember(str(address))
                    except Exception:  # noqa: BLE001 - never fail a send because of bookkeeping
                        pass

    def _notify(self, action: PendingAction, text: str) -> None:
        """Append a short note to the conversation so the chat stays truthful."""
        if not action.conversation_id:
            return
        try:
            self.repos.messages.add(action.conversation_id, "assistant", text)
            self.repos.conversations.touch(action.conversation_id)
        except Exception:  # noqa: BLE001
            pass


def describe_action(action: PendingAction, tz) -> str:  # noqa: ANN001 - ZoneInfo
    created = human_dt(parse_iso(action.created_at), tz)
    expires = human_dt(parse_iso(action.expires_at), tz)
    return f"{action.tool} - requested {created} - expires {expires}"


__all__ = [
    "ApprovalService",
    "ExecutionResult",
    "PENDING_TTL_MINUTES",
    "describe_action",
]
