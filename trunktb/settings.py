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

"""Application constants, defaults, enums, and validated configuration models."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from enum import Enum

APP_NAME: str = "TrunkTB"
APP_VERSION: str = "1.0.0"

# Time-zone configuration
DEFAULT_TIMEZONE_NAME: str = "America/New_York"
TIMEZONE_DISPLAY_LABEL: str = "Eastern Time"

# Default capacity and utilization thresholds
DEFAULT_TRUNK_CAPACITY: int = 50
MIN_TRUNK_CAPACITY: int = 1
THRESHOLD_80_PERCENT: int = 80
THRESHOLD_95_PERCENT: int = 95
THRESHOLD_100_PERCENT: int = 100

# Default provider identifiers
DEFAULT_PROVIDER_DOMAINS: tuple[str, ...] = ("ims.rr.com",)
DEFAULT_PROVIDER_HOSTS: tuple[str, ...] = ("10.10.1.40",)

# CSV column names (exact names after trimming surrounding whitespace)
COL_SESSION_ID: str = "Session ID"
COL_CALLER: str = "Caller"
COL_CALLEE: str = "Callee"
COL_START_TIME: str = "Start Time"
COL_END_TIME: str = "End Time"
COL_STATUS: str = "Status"
COL_CALLER_CALL_ID: str = "Caller Call Id"
COL_CALLEE_CALL_ID: str = "Callee Call Id"

COL_CONNECT_TIME: str = "Connect Time"
COL_DURATION: str = "Duration"
COL_CALL_TYPE: str = "Call Type"
COL_LINK: str = "Link"
COL_TERMINATION_REASON: str = "Termination Reason"
COL_TERMINATION_INITIATOR: str = "Termination Initiator"
COL_ORIGINAL_CALLEE_URI: str = "Original Callee URI"

REQUIRED_COLUMNS: tuple[str, ...] = (
    COL_SESSION_ID,
    COL_CALLER,
    COL_CALLEE,
    COL_START_TIME,
    COL_END_TIME,
    COL_STATUS,
    COL_CALLER_CALL_ID,
    COL_CALLEE_CALL_ID,
)

OPTIONAL_COLUMNS: tuple[str, ...] = (
    COL_CONNECT_TIME,
    COL_DURATION,
    COL_CALL_TYPE,
    COL_LINK,
    COL_TERMINATION_REASON,
    COL_TERMINATION_INITIATOR,
    COL_ORIGINAL_CALLEE_URI,
)

# Normalized status identifiers
STATUS_SUCCESS: str = "success"
STATUS_FAIL: str = "fail"
BLANK_TERMINATION_LABEL: str = "(Blank)"

# Weekday constants (matching datetime.date.weekday(): Monday=0 .. Sunday=6)
WEEKDAY_NAMES: tuple[str, ...] = (
    "Monday",
    "Tuesday",
    "Wednesday",
    "Thursday",
    "Friday",
    "Saturday",
    "Sunday",
)
ALL_WEEKDAYS: frozenset[int] = frozenset(range(7))
WORK_WEEKDAYS: frozenset[int] = frozenset(range(5))
WEEKEND_WEEKDAYS: frozenset[int] = frozenset({5, 6})

_SPLIT_IDENTIFIERS_RE = re.compile(r"[,;\r\n]+")


class CallOutcomeFilter(str, Enum):
    """Supported call-outcome filter options."""

    ALL = "All"
    SUCCESSFUL = "Successful"
    FAILED = "Failed"


class UtilizationCategory(str, Enum):
    """Mutually exclusive daily peak capacity-utilization categories."""

    BELOW_80 = "Below 80%"
    FROM_80_TO_95 = "80% to below 95%"
    FROM_95_TO_100 = "95% to below 100%"
    AT_100 = "At 100% capacity"
    OVER_CAPACITY = "Over capacity"


@dataclass(frozen=True, slots=True)
class ProviderConfig:
    """Normalized provider SIP domain and signaling host criteria."""

    sip_domains: tuple[str, ...] = DEFAULT_PROVIDER_DOMAINS
    signaling_hosts: tuple[str, ...] = DEFAULT_PROVIDER_HOSTS

    def __post_init__(self) -> None:
        normalized_domains = _normalize_identifier_tuple(self.sip_domains)
        normalized_hosts = _normalize_identifier_tuple(self.signaling_hosts)
        if not normalized_domains:
            raise ValueError("At least one provider SIP domain must be specified.")
        if not normalized_hosts:
            raise ValueError("At least one provider signaling host must be specified.")
        object.__setattr__(self, "sip_domains", normalized_domains)
        object.__setattr__(self, "signaling_hosts", normalized_hosts)

    @classmethod
    def from_text(cls, domains_text: str, hosts_text: str) -> ProviderConfig:
        """Create a ProviderConfig from comma-, semicolon-, or newline-separated text."""
        domains = tuple(
            token.strip()
            for token in _SPLIT_IDENTIFIERS_RE.split(domains_text)
            if token.strip()
        )
        hosts = tuple(
            token.strip()
            for token in _SPLIT_IDENTIFIERS_RE.split(hosts_text)
            if token.strip()
        )
        return cls(sip_domains=domains, signaling_hosts=hosts)

    def domains_as_text(self) -> str:
        """Return configured SIP domains as a comma-separated string."""
        return ", ".join(self.sip_domains)

    def hosts_as_text(self) -> str:
        """Return configured signaling hosts as a comma-separated string."""
        return ", ".join(self.signaling_hosts)


@dataclass(frozen=True, slots=True)
class FilterCriteria:
    """User-selected reporting filters and capacity settings."""

    start_date: date
    end_date: date
    enabled_weekdays: frozenset[int] = ALL_WEEKDAYS
    outcome_filter: CallOutcomeFilter = CallOutcomeFilter.ALL
    termination_reasons: frozenset[str] | None = None
    capacity: int = DEFAULT_TRUNK_CAPACITY
    excluded_dates: frozenset[date] = frozenset()

    def __post_init__(self) -> None:
        validated_capacity = validate_capacity(self.capacity)
        object.__setattr__(self, "capacity", validated_capacity)


def _normalize_identifier_tuple(values: tuple[str, ...]) -> tuple[str, ...]:
    """Strip, lowercase, and deduplicate identifier values while preserving order."""
    seen: set[str] = set()
    cleaned: list[str] = []
    for raw in values:
        item = raw.strip().lower()
        if item and item not in seen:
            seen.add(item)
            cleaned.append(item)
    return tuple(cleaned)


def validate_capacity(raw_value: str | int) -> int:
    """Validate that SIP trunk capacity is a whole integer >= 1.

    Raises:
        ValueError: With a concise user-facing message when invalid.
    """
    if isinstance(raw_value, bool):
        raise ValueError("SIP trunk capacity must be a whole number of at least 1.")

    if isinstance(raw_value, int):
        value = raw_value
    elif isinstance(raw_value, str):
        text = raw_value.strip()
        if not text:
            raise ValueError("SIP trunk capacity cannot be blank. Enter a whole number of at least 1.")
        if text.startswith("+"):
            text = text[1:]
        if not text.isdigit():
            raise ValueError(
                "SIP trunk capacity must be a positive whole number (no decimals, signs, or letters)."
            )
        value = int(text)
    else:
        raise ValueError("SIP trunk capacity must be a whole number of at least 1.")

    if value < MIN_TRUNK_CAPACITY:
        raise ValueError(f"SIP trunk capacity must be at least {MIN_TRUNK_CAPACITY}.")

    return value

# (fermion)~$ echo 'Dream of electric sheep.'
