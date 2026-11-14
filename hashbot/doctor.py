"""``python -m hashbot.doctor``

Prints the same Environment report as the Streamlit page and exits with code 1
when chat cannot work or a configured service fails its test.
"""

from __future__ import annotations

import sys

from hashbot.config.api_registry import CATEGORY_ORDER, entries_for_category
from hashbot.config.settings import load_settings
from hashbot.core.health import (
    overall_ok,
    run_checks,
    status_rows,
    summary_line,
    validation_errors,
)

LABELS = {
    "filled": "Filled",
    "missing_required": "Missing, required",
    "missing_optional": "Missing, optional",
    "default": "Using default",
}

BAR = "=" * 78


def _print_rows(rows) -> None:  # noqa: ANN001
    for category in CATEGORY_ORDER:
        entries = entries_for_category(category)
        if not entries:
            continue
        print(f"\n[{category}]")
        for info in entries:
            row = next(item for item in rows if item.info.key == info.key)
            label = LABELS[row.status]
            shown = row.display or "-"
            print(f"  {label:<18} {info.key}")
            print(f"  {'':<18} value: {shown}   (source: {row.source})")
            if row.status in {"missing_required", "missing_optional"}:
                print(f"  {'':<18} impact: {info.impact_if_missing}")


def main(argv: list[str] | None = None) -> int:
    del argv
    settings = load_settings()
    rows = status_rows(settings)
    errors = validation_errors(settings)

    print(BAR)
    print("HASHBOT doctor")
    print(BAR)
    print(f"Database: {settings.db_path}")
    print(f"Timezone: {settings.tz}")
    print(f"Provider: {settings.llm_provider}")
    print(f"Model:    {settings.llm_model}")
    print(f"Summary:  {summary_line(rows, settings)}")

    _print_rows(rows)

    if errors:
        print("\n[Invalid values]")
        for key, message in errors.items():
            print(f"  {key}: {message}")

    print("\n" + BAR)
    print("Connection tests")
    print(BAR)
    checks = run_checks(settings)
    for check in checks:
        if not check.configured and not check.ok:
            label = "NOT SET UP"
        else:
            label = "PASS" if check.ok else "FAIL"
        print(f"  [{label:<10}] {check.service}: {check.message}")

    missing_required = [
        settings.required_llm_key
    ] if not settings.is_filled(settings.required_llm_key) else []
    failures = [check for check in checks if check.configured and not check.ok]

    print("\n" + BAR)
    if missing_required:
        print("Result: chat cannot work yet. Set: " + ", ".join(missing_required))
    elif failures:
        print("Result: chat works, but configured service(s) failed: "
              + ", ".join(check.service for check in failures))
    else:
        print("Result: everything that is configured works. Chat is ready.")
    print(BAR)

    return 0 if overall_ok(checks, settings) else 1


if __name__ == "__main__":
    sys.exit(main())
