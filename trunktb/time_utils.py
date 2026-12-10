# GNU GENERAL PUBLIC LICENSE
# Version 3, 29 June 2007
#
# Copyright (C) 2026 Michael Rodrigues da Cunha
#
# TrunkTB is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# any later version.
#
# TrunkTB is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License
# along with this program. If not, see <https://www.gnu.org/licenses/>.

"""Time-zone parsing, Eastern Time conversion, and DST-safe calendar helpers."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from trunktb.settings import DEFAULT_TIMEZONE_NAME, TIMEZONE_DISPLAY_LABEL

UTC = timezone.utc
EASTERN_TZ = ZoneInfo(DEFAULT_TIMEZONE_NAME)

_FALLBACK_FORMATS: tuple[str, ...] = (
    "%Y-%m-%d %H:%M:%S.%f %z",
    "%Y-%m-%d %H:%M:%S %z",
    "%Y-%m-%dT%H:%M:%S.%f%z",
    "%Y-%m-%dT%H:%M:%S%z",
    "%m/%d/%Y %H:%M:%S.%f %z",
    "%m/%d/%Y %H:%M:%S %z",
    "%m/%d/%Y %I:%M:%S %p %z",
)


def parse_timestamp_to_eastern(
    raw_value: str,
    target_tz: ZoneInfo = EASTERN_TZ,
) -> datetime:
    """Parse a timezone-aware timestamp string and convert it to Eastern Time.

    Naive timestamps (without an explicit UTC offset) are rejected.

    Raises:
        ValueError: If the timestamp is blank, unparseable, or lacks a timezone offset.
    """
    text = raw_value.strip()
    if not text:
        raise ValueError("Timestamp is blank.")

    parsed: datetime | None = None
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        for fmt in _FALLBACK_FORMATS:
            try:
                parsed = datetime.strptime(text, fmt)
                break
            except ValueError:
                continue

    if parsed is None:
        raise ValueError(f"Unable to parse timestamp: {raw_value!r}")

    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError(f"Timestamp is missing a time-zone offset: {raw_value!r}")

    return parsed.astimezone(target_tz)


def local_day_bounds(
    local_date: date,
    tz: ZoneInfo = EASTERN_TZ,
) -> tuple[datetime, datetime]:
    """Return timezone-aware [start, end) boundaries for a local calendar day.

    Correctly preserves 23-hour Spring-forward and 25-hour Fall-back DST days.
    """
    day_start = datetime(local_date.year, local_date.month, local_date.day, 0, 0, 0, tzinfo=tz)
    next_day = local_date + timedelta(days=1)
    day_end = datetime(next_day.year, next_day.month, next_day.day, 0, 0, 0, tzinfo=tz)
    return day_start, day_end


def elapsed_timedelta(start: datetime, end: datetime) -> timedelta:
    """Return the exact elapsed duration between two timezone-aware datetimes.

    Converts both endpoints to UTC before subtracting so DST offset transitions
    never distort elapsed durations.
    """
    return end.astimezone(UTC) - start.astimezone(UTC)


def last_covered_local_date(
    end_et: datetime,
    tz: ZoneInfo = EASTERN_TZ,
) -> date:
    """Return the last local calendar date covered by a half-open [start, end) interval.

    An interval ending at exact midnight (00:00:00) ends on the preceding calendar day.
    """
    last_instant_utc = end_et.astimezone(UTC) - timedelta(microseconds=1)
    return last_instant_utc.astimezone(tz).date()


def format_date_long(local_date: date) -> str:
    """Format a date as e.g. 'Tuesday, November 10, 2026'."""
    return f"{local_date:%A, %B} {local_date.day}, {local_date.year}"


def format_date_short(local_date: date) -> str:
    """Format a date unambiguously as 'YYYY-MM-DD'."""
    return local_date.isoformat()


def format_time_eastern(
    dt: datetime,
    *,
    include_tz_label: bool = True,
    include_zone_abbr: bool = False,
) -> str:
    """Format a timezone-aware datetime in 12-hour Eastern Time."""
    local_dt = dt.astimezone(EASTERN_TZ)
    hour12 = local_dt.hour % 12 or 12
    ampm = "AM" if local_dt.hour < 12 else "PM"
    base = f"{hour12}:{local_dt.minute:02d}:{local_dt.second:02d} {ampm}"

    suffix_parts: list[str] = []
    if include_zone_abbr:
        tz_abbr = local_dt.tzname()
        if tz_abbr:
            suffix_parts.append(tz_abbr)
    if include_tz_label:
        suffix_parts.append(TIMEZONE_DISPLAY_LABEL)

    if suffix_parts:
        return f"{base} {' '.join(suffix_parts)}"
    return base


def format_duration(delta: timedelta) -> str:
    """Format an elapsed duration into a concise human-readable string."""
    total_seconds = delta.total_seconds()
    if total_seconds <= 0:
        return "0s"
    if total_seconds < 1:
        return f"{total_seconds:.2f}s"

    whole_seconds = int(round(total_seconds))
    hours, rem = divmod(whole_seconds, 3600)
    minutes, seconds = divmod(rem, 60)

    if hours > 0:
        return f"{hours}h {minutes:02d}m {seconds:02d}s"
    if minutes > 0:
        return f"{minutes}m {seconds:02d}s"
    return f"{seconds}s"

# (fermion)~$ echo 'Dream of electric sheep.'
