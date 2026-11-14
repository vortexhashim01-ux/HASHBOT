"""Pure date helpers: free-slot calculation.

Deliberately free of Google imports so it can be unit-tested with plain
datetimes. The Calendar client does the I/O and calls this function.
"""

from __future__ import annotations

from datetime import datetime, timedelta

Slot = tuple[datetime, datetime]


def compute_free_slots(
    busy: list[Slot],
    window_start: datetime,
    window_end: datetime,
    duration_minutes: int,
) -> list[Slot]:
    """Return gaps of at least ``duration_minutes`` inside the window.

    Busy blocks are clipped to the window and merged when they overlap, so a
    double-booked calendar still produces sensible free slots.
    """
    if duration_minutes <= 0 or window_end <= window_start:
        return []

    clipped: list[Slot] = []
    for start, end in busy:
        if end <= window_start or start >= window_end:
            continue
        clipped.append((max(start, window_start), min(end, window_end)))
    clipped.sort(key=lambda slot: slot[0])

    merged: list[Slot] = []
    for start, end in clipped:
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))

    duration = timedelta(minutes=duration_minutes)
    free: list[Slot] = []
    cursor = window_start
    for start, end in merged:
        if start - cursor >= duration:
            free.append((cursor, start))
        cursor = max(cursor, end)
    if window_end - cursor >= duration:
        free.append((cursor, window_end))
    return free


def overlaps(a_start: datetime, a_end: datetime, b_start: datetime, b_end: datetime) -> bool:
    return a_start < b_end and b_start < a_end


def clamp_window(
    start: datetime, end: datetime, work_start: datetime, work_end: datetime
) -> Slot | None:
    """Intersect a requested range with working hours."""
    low = max(start, work_start)
    high = min(end, work_end)
    return (low, high) if high > low else None
