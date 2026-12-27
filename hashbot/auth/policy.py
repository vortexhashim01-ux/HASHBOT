"""The one place that decides which pages a role may open.

The router builds its navigation from this list, and every page repeats the
check through ``hashbot.ui.page``. Keeping the policy in a pure function makes
it easy to test and impossible for the menu and the guard to drift apart.

Exactly two roles exist:

* ADMIN - the single configured administrator: the admin dashboard, API
  management and monitoring, accounts, environment, global settings, plus the
  shared assistant pages.
* USER - a normal account: its own dashboard, chat, approvals, replies, tasks
  (using its own Google connection), personal settings and personal API keys.
  It can never open an admin page and the admin never opens the USER dashboard.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping

from hashbot.auth.models import ADMIN, USER
from hashbot.config.settings import (
    ADMIN_ONLY_SETTING_KEYS,
    OVERRIDABLE_KEYS,
    USER_OVERRIDABLE_KEYS,
)

ADMIN_PAGES: tuple[str, ...] = (
    "admin-dashboard",
    "chat",
    "tasks",
    "approvals",
    "replies",
    "activity-log",
    "admin-api",
    "environment",
    "settings",
    "api-keys",
    "users",
)

USER_PAGES: tuple[str, ...] = (
    "dashboard",
    "chat",
    "tasks",
    "approvals",
    "replies",
    "settings",
    "api-keys",
)

#: Pages that require ADMIN, checked by ``ui.page(admin_only=True)`` as well.
ADMIN_ONLY_PAGES: frozenset[str] = frozenset(
    {"admin-dashboard", "admin-api", "activity-log", "environment", "users"}
)

#: Pages only a normal USER may open.
USER_ONLY_PAGES: frozenset[str] = frozenset({"dashboard"})

#: The page each role lands on after signing in.
DEFAULT_PAGES: dict[str, str] = {ADMIN: "admin-dashboard", USER: "dashboard"}


def allowed_page_keys(role: str) -> tuple[str, ...]:
    return ADMIN_PAGES if role == ADMIN else USER_PAGES


def default_page_key(role: str) -> str:
    return DEFAULT_PAGES.get(role, "dashboard")


def can_open(role: str, page_key: str) -> bool:
    if page_key in USER_ONLY_PAGES and role != USER:
        return False
    return page_key in allowed_page_keys(role)


def require_page(role: str, page_key: str) -> None:
    if page_key in USER_ONLY_PAGES and role != USER:
        raise PermissionError("This page is for standard user accounts.")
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
    "ADMIN_ONLY_SETTING_KEYS",
    "ADMIN_PAGES",
    "DEFAULT_PAGES",
    "USER_ONLY_PAGES",
    "USER_PAGES",
    "allowed_page_keys",
    "can_open",
    "default_page_key",
    "editable_setting_keys",
    "filter_setting_keys",
    "require_page",
    "require_setting_keys",
]
