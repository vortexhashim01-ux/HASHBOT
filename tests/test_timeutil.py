"""Dates and timezones: parsing, converting, and formatting."""

from __future__ import annotations

from datetime import date
from zoneinfo import ZoneInfo

import pytest

from hashbot.core.timeutil import (
    TimeError,
    day_bounds,
    human_dt,
    human_time,
    parse_hhmm,
    parse_iso,
    resolve_timezone,
    to_local,
)

KOLKATA = ZoneInfo("Asia/Kolkata")


def test_naive_iso_is_read_in_the_user_timezone() -> None:
    parsed = parse_iso("2026-11-15T15:00:00", tz=KOLKATA)
    assert parsed.utcoffset().total_seconds() == 5.5 * 3600
    assert parsed.hour == 15


def test_zulu_timestamp_is_understood() -> None:
    parsed = parse_iso("2026-11-15T09:30:00Z")
    assert parsed.utcoffset().total_seconds() == 0
    assert human_time(parsed, KOLKATA) == "15:00"


def test_human_dt_converts_to_local_time() -> None:
    assert human_dt("2026-11-15T15:00:00+00:00", KOLKATA) == "Sun 15 Nov 2026, 20:30"


def test_to_local_handles_naive_values_as_utc() -> None:
    from datetime import datetime

    converted = to_local(datetime(2026, 11, 15, 5, 0), KOLKATA)
    assert converted.hour == 10
    assert converted.tzinfo is not None


def test_invalid_values_raise_a_readable_error() -> None:
    with pytest.raises(TimeError):
        parse_iso("")
    with pytest.raises(TimeError):
        parse_iso("next friday")
    with pytest.raises(TimeError):
        resolve_timezone("Mars/Olympus_Mons")
    with pytest.raises(TimeError):
        parse_hhmm("25:99")


def test_resolve_named_timezone() -> None:
    assert resolve_timezone("Asia/Kolkata").key == "Asia/Kolkata"


def test_day_bounds_cover_exactly_one_day() -> None:
    start, end = day_bounds(date(2026, 11, 15), KOLKATA)
    assert start.hour == 0 and start.minute == 0
    assert (end - start).total_seconds() == 24 * 3600
    assert start.utcoffset().total_seconds() == 5.5 * 3600
