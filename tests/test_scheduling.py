"""Free-slot calculation (pure functions, no Google calls)."""

from __future__ import annotations

from datetime import datetime

from hashbot.core.scheduling import clamp_window, compute_free_slots, overlaps

DAY = datetime(2026, 11, 15)


def at(hour: int, minute: int = 0) -> datetime:
    return DAY.replace(hour=hour, minute=minute)


def test_gaps_are_returned_around_busy_blocks() -> None:
    slots = compute_free_slots(
        busy=[(at(10), at(11))],
        window_start=at(9),
        window_end=at(18),
        duration_minutes=30,
    )
    assert slots == [(at(9), at(10)), (at(11), at(18))]


def test_overlapping_busy_blocks_are_merged() -> None:
    slots = compute_free_slots(
        busy=[(at(10), at(11)), (at(10, 30), at(11, 30))],
        window_start=at(9),
        window_end=at(18),
        duration_minutes=30,
    )
    assert slots == [(at(9), at(10)), (at(11, 30), at(18))]


def test_duration_filters_short_gaps() -> None:
    slots = compute_free_slots(
        busy=[(at(10), at(11))],
        window_start=at(9),
        window_end=at(18),
        duration_minutes=90,
    )
    assert slots == [(at(11), at(18))]


def test_busy_outside_the_window_is_ignored() -> None:
    slots = compute_free_slots(
        busy=[(at(7), at(8)), (at(19), at(20))],
        window_start=at(9),
        window_end=at(18),
        duration_minutes=30,
    )
    assert slots == [(at(9), at(18))]


def test_a_full_day_has_no_slots() -> None:
    assert (
        compute_free_slots(
            busy=[(at(9), at(18))],
            window_start=at(9),
            window_end=at(18),
            duration_minutes=30,
        )
        == []
    )


def test_invalid_windows_return_nothing() -> None:
    assert compute_free_slots([], at(18), at(9), 30) == []
    assert compute_free_slots([], at(9), at(18), 0) == []


def test_overlaps_and_clamp() -> None:
    assert overlaps(at(9), at(10), at(9, 30), at(11)) is True
    assert overlaps(at(9), at(10), at(10), at(11)) is False
    assert clamp_window(at(8), at(20), at(9), at(18)) == (at(9), at(18))
    assert clamp_window(at(19), at(20), at(9), at(18)) is None
