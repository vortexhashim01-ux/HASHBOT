"""The one place that decides which pages a role may open.

The router builds its navigation from this list, and every page repeats the
check through ``hashbot.ui.page``. Keeping the policy in a pure function makes
it easy to test and impossible for the menu and the guard to drift apart.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping

from hashbot.auth.models import ADMIN
from hashbot.config.settings import (
    ADMIN_ONLY_SETTING_KEYS,
    OVERRIDABLE_KEYS,
    USER_OVERRIDABLE_KEYS,
)

ADMIN_PAGES: tuple[str, ...] = (
    "chat",
    "tasks",
    "approvals",
    "activity-log",
    "environment",
    "settings",
    "replies",
    "users",
)

USER_PAGES: tuple[str, ...] = (
    "chat",
    "approvals",
    "replies",
    "settings",
)

#: Pages that require ADMIN, checked by ``ui.page(admin_only=True)`` as well.
ADMIN_ONLY_PAGES: frozenset[str] = frozenset(
    {"tasks", "activity-log", "environment", "users"}
)


def allowed_page_keys(role: str) -> tuple[str, ...]:
    return ADMIN_PAGES if role == ADMIN else USER_PAGES


def can_open(role: str, page_key: str) -> bool:
    return page_key in allowed_page_keys(role)


def require_page(role: str, page_key: str) -> None:
    if not can_open(role, page_key):
        raise PermissionError("This role cannot open that page.")
    if page_key in ADMIN_ONLY_PAGES and role != ADMIN:
        raise PermissionError("Administrator access required.")


# ---------------------------------------------------------------- settings
def editable_setting_keys(role: str) -> frozenset[str]:
    """Settings keys this role may save; ADMIN may save application-wide ones."""
    if role == ADMIN:
        return OVERRIDABLE_KEYS
    return USER_OVERRIDABLE_KEYS


def require_setting_keys(role: str, keys: Iterable[str]) -> None:
    """Raise PermissionError if a role tries to write application-wide settings."""
    allowed = editable_setting_keys(role)
    blocked = sorted({key.upper() for key in keys} - allowed)
    if blocked:
        raise PermissionError(
            "Administrator access required for application-wide settings: "
            + ", ".join(blocked)
        )


def filter_setting_keys(role: str, values: Mapping[str, str]) -> dict[str, str]:
    """Drop keys the role may not save (defence against stale or injected rows)."""
    allowed = editable_setting_keys(role)
    return {key: value for key, value in values.items() if key in allowed}


__all__ = [
    "ADMIN_ONLY_PAGES",
    "ADMIN_PAGES",
    "ADMIN_ONLY_SETTING_KEYS",
    "USER_PAGES",
    "allowed_page_keys",
    "can_open",
    "editable_setting_keys",
    "filter_setting_keys",
    "require_page",
    "require_setting_keys",
]
