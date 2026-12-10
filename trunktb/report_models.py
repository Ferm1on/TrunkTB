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

"""Domain data models, filtering logic, threshold calculations, and report summaries."""

from __future__ import annotations

import statistics
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path

from trunktb.settings import (
    CallOutcomeFilter,
    FilterCriteria,
    ProviderConfig,
    STATUS_FAIL,
    STATUS_SUCCESS,
    THRESHOLD_80_PERCENT,
    THRESHOLD_95_PERCENT,
    UtilizationCategory,
    WEEKDAY_NAMES,
    validate_capacity,
)
from trunktb.time_utils import (
    UTC,
    elapsed_timedelta,
    format_date_long,
    format_duration,
    format_time_eastern,
)


@dataclass(frozen=True, slots=True)
class CallRecord:
    """Compact representation of a qualifying provider-facing call record."""

    start_et: datetime
    end_et: datetime
    status: str
    termination_reason: str

    @property
    def is_zero_duration(self) -> bool:
        """Return True if start and end represent the exact same UTC instant."""
        return self.start_et.astimezone(UTC) == self.end_et.astimezone(UTC)

    @property
    def is_successful(self) -> bool:
        """Return True if normalized status equals 'success'."""
        return self.status == STATUS_SUCCESS

    @property
    def is_failed(self) -> bool:
        """Return True if normalized status equals 'fail'."""
        return self.status == STATUS_FAIL


@dataclass(frozen=True, slots=True)
class ImportDiagnostics:
    """Row-level accounting produced during CSV ingestion."""

    total_records_read: int
    qualifying_provider_records: int
    usable_concurrency_records: int
    non_provider_excluded: int
    duplicate_excluded: int
    zero_duration_excluded: int
    invalid_timestamp_excluded: int
    invalid_interval_excluded: int
    unrecognized_status_count: int

    @property
    def total_invalid_ignored(self) -> int:
        """Total records skipped due to missing/invalid timestamps or inverted intervals."""
        return self.invalid_timestamp_excluded + self.invalid_interval_excluded

    @property
    def total_excluded(self) -> int:
        """Total records excluded prior to qualifying provider-facing reporting."""
        return (
            self.non_provider_excluded
            + self.duplicate_excluded
            + self.invalid_timestamp_excluded
            + self.invalid_interval_excluded
        )


@dataclass(frozen=True, slots=True)
class LoadedDataset:
    """Complete result of loading and validating a SIP call CSV export."""

    file_path: Path
    file_name: str
    provider_config: ProviderConfig
    records: tuple[CallRecord, ...]
    diagnostics: ImportDiagnostics
    available_termination_reasons: tuple[str, ...]
    earliest_date: date | None
    latest_date: date | None


@dataclass(frozen=True, slots=True)
class PeakPeriod:
    """A continuous time interval during which a calendar day held its peak concurrency."""

    start_et: datetime
    end_et: datetime

    @property
    def duration(self) -> timedelta:
        """Return the exact DST-safe elapsed duration of this peak period."""
        return elapsed_timedelta(self.start_et, self.end_et)


@dataclass(frozen=True, slots=True)
class DayResult:
    """Exact concurrency and session statistics for a single Eastern Time calendar day."""

    local_date: date
    peak_concurrency: int
    first_peak_time_et: datetime | None
    peak_periods: tuple[PeakPeriod, ...]
    qualifying_sessions: int
    successful_sessions: int
    failed_sessions: int
    zero_duration_excluded: int

    @property
    def weekday(self) -> int:
        """Return Monday=0 .. Sunday=6."""
        return self.local_date.weekday()

    @property
    def weekday_name(self) -> str:
        """Return the English weekday name for this date."""
        return WEEKDAY_NAMES[self.local_date.weekday()]


@dataclass(frozen=True, slots=True)
class IntradayStepSeries:
    """Exact event-based step series for plotting concurrency across a single local day."""

    local_date: date
    day_start_et: datetime
    day_end_et: datetime
    times_et: tuple[datetime, ...]
    counts: tuple[int, ...]
    peak_concurrency: int
    first_peak_time_et: datetime | None
    peak_periods: tuple[PeakPeriod, ...]
    has_calls: bool


@dataclass(frozen=True, slots=True)
class CapacityThresholds:
    """Whole-number trunk thresholds derived from a configured capacity."""

    capacity: int
    threshold_80: int
    threshold_95: int
    threshold_100: int

    def classify(self, peak: int) -> UtilizationCategory:
        """Assign a daily peak to exactly one mutually exclusive category."""
        if peak > self.capacity:
            return UtilizationCategory.OVER_CAPACITY
        if peak == self.capacity:
            return UtilizationCategory.AT_100
        if peak >= self.threshold_95:
            return UtilizationCategory.FROM_95_TO_100
        if peak >= self.threshold_80:
            return UtilizationCategory.FROM_80_TO_95
        return UtilizationCategory.BELOW_80

    def percent_of_capacity(self, peak: int) -> float:
        """Return peak concurrency expressed as a percentage of configured capacity."""
        return (peak / self.capacity) * 100.0


@dataclass(frozen=True, slots=True)
class ThresholdSummary:
    """Mutually exclusive and cumulative threshold counts and percentages."""

    total_days: int
    below_80_count: int
    below_80_pct: float
    from_80_to_95_count: int
    from_80_to_95_pct: float
    from_95_to_100_count: int
    from_95_to_100_pct: float
    at_100_count: int
    at_100_pct: float
    over_capacity_count: int
    over_capacity_pct: float
    at_or_above_80_count: int
    at_or_above_80_pct: float
    at_or_above_95_count: int
    at_or_above_95_pct: float


@dataclass(frozen=True, slots=True)
class PeriodSummary:
    """Aggregated reporting-period statistics across all selected calendar days."""

    file_name: str
    start_date: date
    end_date: date
    enabled_weekdays: frozenset[int]
    outcome_filter: CallOutcomeFilter
    termination_reasons: frozenset[str] | None
    thresholds: CapacityThresholds
    selected_day_count: int
    max_peak: int
    max_percent: float
    max_days: tuple[DayResult, ...]
    trunks_remaining_at_max: int | None
    trunks_over_at_max: int | None
    mean_daily_peak: float
    median_daily_peak: float
    min_peak: int
    min_days: tuple[DayResult, ...]
    threshold_summary: ThresholdSummary
    excluded_dates: tuple[date, ...] = ()


def calculate_thresholds(capacity: int) -> CapacityThresholds:
    """Calculate exact ceiling-rounded 80%, 95%, and 100% trunk thresholds.

    Uses exact integer ceiling division ``(capacity * pct + 99) // 100`` to avoid
    floating-point precision artifacts.
    """
    valid_capacity = validate_capacity(capacity)
    threshold_80 = (valid_capacity * THRESHOLD_80_PERCENT + 99) // 100
    threshold_95 = (valid_capacity * THRESHOLD_95_PERCENT + 99) // 100
    return CapacityThresholds(
        capacity=valid_capacity,
        threshold_80=threshold_80,
        threshold_95=threshold_95,
        threshold_100=valid_capacity,
    )


def filter_call_records(
    records: Sequence[CallRecord],
    outcome_filter: CallOutcomeFilter = CallOutcomeFilter.ALL,
    termination_reasons: frozenset[str] | None = None,
) -> tuple[CallRecord, ...]:
    """Filter qualifying provider records by call outcome and termination reasons."""
    if outcome_filter == CallOutcomeFilter.ALL and termination_reasons is None:
        return tuple(records)

    filtered: list[CallRecord] = []
    for record in records:
        if outcome_filter == CallOutcomeFilter.SUCCESSFUL and not record.is_successful:
            continue
        if outcome_filter == CallOutcomeFilter.FAILED and not record.is_failed:
            continue
        if termination_reasons is not None and record.termination_reason not in termination_reasons:
            continue
        filtered.append(record)
    return tuple(filtered)


def validate_filter_criteria(
    criteria: FilterCriteria,
    earliest_date: date | None,
    latest_date: date | None,
) -> None:
    """Validate date range, weekday selection, and capacity before running a report.

    Raises:
        ValueError: With a clear user-facing explanation when criteria are invalid.
    """
    validate_capacity(criteria.capacity)

    if earliest_date is None or latest_date is None:
        raise ValueError("No qualifying provider-facing records were found in the loaded CSV.")

    if not criteria.enabled_weekdays:
        raise ValueError("At least one weekday must be selected to generate a report.")

    if criteria.start_date > criteria.end_date:
        raise ValueError(
            f"Start date ({criteria.start_date.isoformat()}) cannot be after "
            f"end date ({criteria.end_date.isoformat()})."
        )

    if criteria.start_date < earliest_date or criteria.end_date > latest_date:
        raise ValueError(
            f"Selected dates must fall within the available Eastern Time data range "
            f"({earliest_date.isoformat()} through {latest_date.isoformat()})."
        )


def active_excluded_dates(criteria: FilterCriteria) -> tuple[date, ...]:
    """Return sorted excluded dates falling within the active date range and enabled weekdays."""
    return tuple(
        sorted(
            d
            for d in criteria.excluded_dates
            if criteria.start_date <= d <= criteria.end_date
            and d.weekday() in criteria.enabled_weekdays
        )
    )


def select_days_for_criteria(
    daily_results: dict[date, DayResult],
    criteria: FilterCriteria,
) -> tuple[DayResult, ...]:
    """Return chronologically ordered DayResult objects matching date range, weekdays, and exclusions."""
    selected: list[DayResult] = []
    current = criteria.start_date
    while current <= criteria.end_date:
        if (
            current.weekday() in criteria.enabled_weekdays
            and current not in criteria.excluded_dates
        ):
            day_result = daily_results.get(current)
            if day_result is None:
                day_result = DayResult(
                    local_date=current,
                    peak_concurrency=0,
                    first_peak_time_et=None,
                    peak_periods=(),
                    qualifying_sessions=0,
                    successful_sessions=0,
                    failed_sessions=0,
                    zero_duration_excluded=0,
                )
            selected.append(day_result)
        current += timedelta(days=1)
    return tuple(selected)


def build_period_summary(
    file_name: str,
    selected_days: Sequence[DayResult],
    criteria: FilterCriteria,
) -> PeriodSummary:
    """Compute summary statistics and threshold counts across selected calendar days.

    Raises:
        ValueError: If ``selected_days`` is empty.
    """
    if not selected_days:
        raise ValueError(
            "No calendar days match the selected date range, enabled weekdays, and day exclusions."
        )

    thresholds = calculate_thresholds(criteria.capacity)
    peaks = [day.peak_concurrency for day in selected_days]
    total_days = len(selected_days)

    max_peak = max(peaks)
    min_peak = min(peaks)
    max_days = tuple(day for day in selected_days if day.peak_concurrency == max_peak)
    min_days = tuple(day for day in selected_days if day.peak_concurrency == min_peak)

    mean_peak = float(statistics.mean(peaks))
    median_peak = float(statistics.median(peaks))

    if max_peak > thresholds.capacity:
        trunks_remaining = None
        trunks_over = max_peak - thresholds.capacity
    else:
        trunks_remaining = thresholds.capacity - max_peak
        trunks_over = None

    below_80 = 0
    from_80_to_95 = 0
    from_95_to_100 = 0
    at_100 = 0
    over_capacity = 0
    at_or_above_80 = 0
    at_or_above_95 = 0

    for peak in peaks:
        category = thresholds.classify(peak)
        if category == UtilizationCategory.BELOW_80:
            below_80 += 1
        elif category == UtilizationCategory.FROM_80_TO_95:
            from_80_to_95 += 1
        elif category == UtilizationCategory.FROM_95_TO_100:
            from_95_to_100 += 1
        elif category == UtilizationCategory.AT_100:
            at_100 += 1
        else:
            over_capacity += 1

        if peak >= thresholds.threshold_80:
            at_or_above_80 += 1
        if peak >= thresholds.threshold_95:
            at_or_above_95 += 1

    def pct(count: int) -> float:
        return (count / total_days) * 100.0

    threshold_summary = ThresholdSummary(
        total_days=total_days,
        below_80_count=below_80,
        below_80_pct=pct(below_80),
        from_80_to_95_count=from_80_to_95,
        from_80_to_95_pct=pct(from_80_to_95),
        from_95_to_100_count=from_95_to_100,
        from_95_to_100_pct=pct(from_95_to_100),
        at_100_count=at_100,
        at_100_pct=pct(at_100),
        over_capacity_count=over_capacity,
        over_capacity_pct=pct(over_capacity),
        at_or_above_80_count=at_or_above_80,
        at_or_above_80_pct=pct(at_or_above_80),
        at_or_above_95_count=at_or_above_95,
        at_or_above_95_pct=pct(at_or_above_95),
    )

    return PeriodSummary(
        file_name=file_name,
        start_date=criteria.start_date,
        end_date=criteria.end_date,
        enabled_weekdays=criteria.enabled_weekdays,
        outcome_filter=criteria.outcome_filter,
        termination_reasons=criteria.termination_reasons,
        thresholds=thresholds,
        selected_day_count=total_days,
        max_peak=max_peak,
        max_percent=thresholds.percent_of_capacity(max_peak),
        max_days=max_days,
        trunks_remaining_at_max=trunks_remaining,
        trunks_over_at_max=trunks_over,
        mean_daily_peak=mean_peak,
        median_daily_peak=median_peak,
        min_peak=min_peak,
        min_days=min_days,
        threshold_summary=threshold_summary,
        excluded_dates=active_excluded_dates(criteria),
    )


def format_enabled_weekdays(enabled_weekdays: frozenset[int]) -> str:
    """Format enabled weekday indices into a readable label."""
    if len(enabled_weekdays) == 7:
        return "All Days (Mon–Sun)"
    if enabled_weekdays == frozenset(range(5)):
        return "Weekdays Only (Mon–Fri)"
    if enabled_weekdays == frozenset({5, 6}):
        return "Weekends Only (Sat–Sun)"
    ordered = [WEEKDAY_NAMES[i] for i in sorted(enabled_weekdays)]
    return ", ".join(ordered)


def format_excluded_dates(excluded_dates: Sequence[date]) -> str:
    """Format excluded calendar dates within the reporting period into a readable label."""
    if not excluded_dates:
        return "None"
    preview = ", ".join(d.isoformat() for d in excluded_dates[:4])
    if len(excluded_dates) > 4:
        return f"{len(excluded_dates)} ({preview}, ... +{len(excluded_dates) - 4} more)"
    return f"{len(excluded_dates)} ({preview})"


def format_period_summary_text(summary: PeriodSummary) -> str:
    """Format a PeriodSummary into a clear, readable multi-line report."""
    th = summary.thresholds
    ts = summary.threshold_summary
    term_label = (
        "All termination reasons"
        if summary.termination_reasons is None
        else f"{len(summary.termination_reasons)} selected"
    )

    lines: list[str] = [
        "REPORTING CONTEXT",
        f"  File:                {summary.file_name}",
        f"  Reporting Period:    {format_date_long(summary.start_date)} through {format_date_long(summary.end_date)}",
        f"  Enabled Weekdays:    {format_enabled_weekdays(summary.enabled_weekdays)}",
        f"  Excluded Days:       {format_excluded_dates(summary.excluded_dates)}",
        f"  Call Outcome:        {summary.outcome_filter.value}",
        f"  Termination Reasons: {term_label}",
        f"  SIP Trunk Capacity:  {th.capacity} trunks (80%: {th.threshold_80} | 95%: {th.threshold_95} | 100%: {th.threshold_100})",
        f"  Selected Days:       {summary.selected_day_count}",
        "",
        "DAILY PEAK STATISTICS",
        f"  Maximum daily peak:  {summary.max_peak} of {th.capacity} trunks ({summary.max_percent:.1f}%)",
    ]

    first_max = summary.max_days[0]
    if len(summary.max_days) == 1:
        lines.append(f"  Date:                {format_date_long(first_max.local_date)}")
    else:
        lines.append(
            f"  Dates ({len(summary.max_days)} matching):  "
            f"First on {format_date_long(first_max.local_date)} (use Peak Date selector to view all)"
        )
        for day in summary.max_days[:5]:
            time_str = (
                format_time_eastern(day.first_peak_time_et)
                if day.first_peak_time_et is not None
                else "N/A (no calls)"
            )
            lines.append(f"    • {format_date_long(day.local_date)} — first reached {time_str}")
        if len(summary.max_days) > 5:
            lines.append(f"    • ... and {len(summary.max_days) - 5} more matching dates")

    if first_max.first_peak_time_et is not None:
        lines.append(
            f"  First reached:       {format_time_eastern(first_max.first_peak_time_et)}"
        )
    else:
        lines.append("  First reached:       N/A (no qualifying calls)")

    if summary.trunks_over_at_max is not None:
        lines.append(f"  Over capacity by:    {summary.trunks_over_at_max} trunks")
    elif summary.trunks_remaining_at_max == 0:
        lines.append("  Remaining capacity:  0 trunks (at 100% capacity)")
    else:
        lines.append(f"  Remaining capacity:  {summary.trunks_remaining_at_max} trunks")

    median_display = (
        f"{int(summary.median_daily_peak)}"
        if summary.median_daily_peak.is_integer()
        else f"{summary.median_daily_peak:.1f}"
    )
    lines.extend(
        [
            f"  Mean daily peak:     {summary.mean_daily_peak:.2f} trunks",
            f"  Median daily peak:   {median_display} trunks",
            f"  Minimum daily peak:  {summary.min_peak} trunks",
        ]
    )

    if len(summary.min_days) == 1:
        lines.append(f"  Minimum date:        {format_date_long(summary.min_days[0].local_date)}")
    else:
        preview = ", ".join(
            f"{d.local_date.isoformat()} ({d.weekday_name[:3]})" for d in summary.min_days[:4]
        )
        suffix = f", ... (+{len(summary.min_days) - 4} more)" if len(summary.min_days) > 4 else ""
        lines.append(f"  Minimum dates ({len(summary.min_days)}):   {preview}{suffix}")

    def _band_range(low: int, high_exclusive: int) -> str:
        if low >= high_exclusive:
            return "none"
        if low == high_exclusive - 1:
            return str(low)
        return f"{low}–{high_exclusive - 1}"

    band_80_95 = _band_range(th.threshold_80, th.threshold_95)
    band_95_100 = _band_range(th.threshold_95, th.threshold_100)

    def _fmt_bucket(label: str, count: int, pct: float) -> str:
        return f"  {label:<30} {count:>4} days ({pct:5.1f}%)"

    lines.extend(
        [
            "",
            "UTILIZATION THRESHOLD SUMMARY (Mutually Exclusive)",
            _fmt_bucket(f"Below 80% (< {th.threshold_80}):", ts.below_80_count, ts.below_80_pct),
            _fmt_bucket(f"80% to < 95% ({band_80_95}):", ts.from_80_to_95_count, ts.from_80_to_95_pct),
            _fmt_bucket(f"95% to < 100% ({band_95_100}):", ts.from_95_to_100_count, ts.from_95_to_100_pct),
            _fmt_bucket(f"At 100% capacity ({th.threshold_100}):", ts.at_100_count, ts.at_100_pct),
            _fmt_bucket(f"Over capacity (> {th.threshold_100}):", ts.over_capacity_count, ts.over_capacity_pct),
            "",
            "CUMULATIVE THRESHOLD COUNTS",
            _fmt_bucket("Days at or above 80%:", ts.at_or_above_80_count, ts.at_or_above_80_pct),
            _fmt_bucket("Days at or above 95%:", ts.at_or_above_95_count, ts.at_or_above_95_pct),
            _fmt_bucket("Days at 100% capacity:", ts.at_100_count, ts.at_100_pct),
            _fmt_bucket("Days over capacity:", ts.over_capacity_count, ts.over_capacity_pct),
        ]
    )

    return "\n".join(lines)


def format_day_detail_text(
    day: DayResult,
    thresholds: CapacityThresholds,
    *,
    is_excluded: bool = False,
) -> str:
    """Format a selected day's details and peak periods into a clear multi-line report."""
    pct = thresholds.percent_of_capacity(day.peak_concurrency)
    category = thresholds.classify(day.peak_concurrency)

    first_peak_str = (
        format_time_eastern(day.first_peak_time_et)
        if day.first_peak_time_et is not None
        else "N/A (no qualifying calls)"
    )

    lines: list[str] = [
        "SELECTED DAY DETAILS",
    ]
    if is_excluded:
        lines.append("  Report Status:            EXCLUDED (removed from graph & calculations)")
    lines.extend(
        [
            f"  Date:                     {format_date_long(day.local_date)}",
            f"  Day of Week:              {day.weekday_name}",
            f"  Daily Peak:               {day.peak_concurrency} of {thresholds.capacity} trunks ({pct:.1f}%)",
            f"  Capacity Status:          {category.value}",
            f"  First Time Peak Reached:  {first_peak_str}",
            "",
            "QUALIFYING PROVIDER-FACING SESSIONS",
            f"  Total Active Sessions:    {day.qualifying_sessions}",
            f"  Successful Sessions:      {day.successful_sessions}",
            f"  Failed Sessions:          {day.failed_sessions}",
            f"  Zero-Duration Excluded:   {day.zero_duration_excluded}",
        ]
    )

    if day.peak_periods:
        lines.extend(["", f"PEAK CONCURRENCY PERIODS ({len(day.peak_periods)})"])
        for idx, period in enumerate(day.peak_periods[:10], start=1):
            start_s = format_time_eastern(period.start_et, include_tz_label=False)
            end_s = format_time_eastern(period.end_et, include_tz_label=False)
            dur_s = format_duration(period.duration)
            lines.append(f"  {idx}. {start_s} – {end_s} Eastern Time ({dur_s})")
        if len(day.peak_periods) > 10:
            lines.append(f"  ... and {len(day.peak_periods) - 10} additional peak periods")
    else:
        lines.extend(
            [
                "",
                "No qualifying provider-facing calls occurred on this date.",
            ]
        )

    return "\n".join(lines)


def format_diagnostics_text(dataset: LoadedDataset) -> str:
    """Format import diagnostic metrics for display in the GUI."""
    d = dataset.diagnostics
    date_range = (
        f"{dataset.earliest_date.isoformat()} through {dataset.latest_date.isoformat()} (Eastern Time)"
        if dataset.earliest_date and dataset.latest_date
        else "None (no qualifying records)"
    )
    return "\n".join(
        [
            f"File name: {dataset.file_name}",
            f"Available date range: {date_range}",
            f"Total records read: {d.total_records_read:,}",
            f"Qualifying provider-facing records: {d.qualifying_provider_records:,}",
            f"Usable concurrency records (End > Start): {d.usable_concurrency_records:,}",
            f"Non-provider records excluded: {d.non_provider_excluded:,}",
            f"Duplicate records excluded: {d.duplicate_excluded:,}",
            f"Qualifying zero-duration records excluded from concurrency: {d.zero_duration_excluded:,}",
            f"Invalid timestamp records excluded: {d.invalid_timestamp_excluded:,}",
            f"Invalid interval records excluded: {d.invalid_interval_excluded:,}",
            f"Total invalid records ignored: {d.total_invalid_ignored:,}",
            f"Records with unrecognized status values: {d.unrecognized_status_count:,}",
        ]
    )

# (fermion)~$ echo 'Dream of electric sheep.'
