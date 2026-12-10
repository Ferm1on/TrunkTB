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

"""Exact event-sweep concurrency engine for daily peaks and intraday step curves."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from trunktb.report_models import (
    CallRecord,
    DayResult,
    IntradayStepSeries,
    LoadedDataset,
    PeakPeriod,
    filter_call_records,
)
from trunktb.settings import CallOutcomeFilter
from trunktb.time_utils import (
    EASTERN_TZ,
    UTC,
    last_covered_local_date,
    local_day_bounds,
)

# Event tuple: (utc_timestamp, eastern_timestamp, delta) where end=-1 sorts before start=+1
_SweepEvent = tuple[datetime, datetime, int]


@dataclass(slots=True)
class _DayCounters:
    """Mutable per-day counters accumulated while clipping call intervals."""

    qualifying_sessions: int = 0
    successful_sessions: int = 0
    failed_sessions: int = 0
    zero_duration_excluded: int = 0


@dataclass(frozen=True, slots=True)
class _CachedSweepState:
    """Cached per-day concurrency results and clipped events for a call-filter state."""

    daily_results: dict[date, DayResult]
    day_events: dict[date, list[_SweepEvent]]


def _clip_and_bucket_records(
    records: Sequence[CallRecord],
) -> tuple[dict[date, list[_SweepEvent]], dict[date, _DayCounters]]:
    """Split half-open [start, end) intervals across Eastern Time calendar days."""
    day_events: dict[date, list[_SweepEvent]] = defaultdict(list)
    day_counters: dict[date, _DayCounters] = defaultdict(_DayCounters)
    bounds_cache: dict[date, tuple[datetime, datetime, datetime, datetime]] = {}

    def get_bounds(local_date: date) -> tuple[datetime, datetime, datetime, datetime]:
        cached = bounds_cache.get(local_date)
        if cached is None:
            start_et, end_et = local_day_bounds(local_date, EASTERN_TZ)
            cached = (start_et, end_et, start_et.astimezone(UTC), end_et.astimezone(UTC))
            bounds_cache[local_date] = cached
        return cached

    for record in records:
        if record.is_zero_duration:
            day_counters[record.start_et.date()].zero_duration_excluded += 1
            continue

        start_et = record.start_et
        end_et = record.end_et
        start_utc = start_et.astimezone(UTC)
        end_utc = end_et.astimezone(UTC)
        if end_utc <= start_utc:
            continue

        first_day = start_et.date()
        last_day = last_covered_local_date(end_et, EASTERN_TZ)

        current_day = first_day
        while current_day <= last_day:
            day_start_et, day_end_et, day_start_utc, day_end_utc = get_bounds(current_day)

            if start_utc > day_start_utc:
                seg_start_utc, seg_start_et = start_utc, start_et
            else:
                seg_start_utc, seg_start_et = day_start_utc, day_start_et

            if end_utc < day_end_utc:
                seg_end_utc, seg_end_et = end_utc, end_et
            else:
                seg_end_utc, seg_end_et = day_end_utc, day_end_et

            if seg_start_utc < seg_end_utc:
                events = day_events[current_day]
                events.append((seg_start_utc, seg_start_et, 1))
                events.append((seg_end_utc, seg_end_et, -1))

                counters = day_counters[current_day]
                counters.qualifying_sessions += 1
                if record.is_successful:
                    counters.successful_sessions += 1
                elif record.is_failed:
                    counters.failed_sessions += 1

            current_day += timedelta(days=1)

    return day_events, day_counters


def _sweep_day_intervals(
    events: list[_SweepEvent],
) -> tuple[int, list[tuple[datetime, datetime, int]]]:
    """Run an exact O(K log K) event sweep on a single day's clipped events.

    Events are sorted by ``(utc_timestamp, delta)`` so end events (-1) always
    precede start events (+1) at identical timestamps.

    Returns:
        ``(peak_concurrency, merged_intervals)`` where each interval is
        ``(start_et, end_et, active_count)`` for ``active_count > 0``.
    """
    if not events:
        return 0, []

    sorted_events = sorted(events, key=lambda item: (item[0], item[2]))

    intervals: list[tuple[datetime, datetime, int]] = []
    peak = 0
    current_active = 0
    segment_start_et: datetime | None = None

    idx = 0
    total_events = len(sorted_events)
    while idx < total_events:
        utc_ts = sorted_events[idx][0]
        et_ts = sorted_events[idx][1]
        net_delta = 0

        # Aggregate all events at the exact same UTC instant (ends sorted before starts)
        while idx < total_events and sorted_events[idx][0] == utc_ts:
            net_delta += sorted_events[idx][2]
            idx += 1

        if net_delta == 0:
            # One or more calls ended at the exact same instant the same number began;
            # concurrency remained unchanged continuously across this instant.
            continue

        if segment_start_et is not None and current_active > 0:
            intervals.append((segment_start_et, et_ts, current_active))

        current_active += net_delta
        if current_active > peak:
            peak = current_active
        segment_start_et = et_ts

    return peak, intervals


def compute_daily_results(
    records: Sequence[CallRecord],
    start_date: date | None = None,
    end_date: date | None = None,
) -> tuple[dict[date, DayResult], dict[date, list[_SweepEvent]]]:
    """Compute exact daily peak results for every calendar date in the span.

    Every calendar date from ``start_date`` through ``end_date`` receives a
    ``DayResult``, including zero-use days with ``peak_concurrency = 0``.
    """
    day_events, day_counters = _clip_and_bucket_records(records)

    all_dates = set(day_events.keys()) | set(day_counters.keys())
    if start_date is None and all_dates:
        start_date = min(all_dates)
    if end_date is None and all_dates:
        end_date = max(all_dates)

    if start_date is None or end_date is None or start_date > end_date:
        return {}, {}

    daily_results: dict[date, DayResult] = {}
    current_day = start_date
    while current_day <= end_date:
        events = day_events.get(current_day, [])
        counters = day_counters.get(current_day)
        peak, intervals = _sweep_day_intervals(events)

        if peak > 0:
            peak_periods = tuple(
                PeakPeriod(start_et=iv_start, end_et=iv_end)
                for iv_start, iv_end, level in intervals
                if level == peak
            )
            first_peak_time = peak_periods[0].start_et if peak_periods else None
        else:
            peak_periods = ()
            first_peak_time = None

        daily_results[current_day] = DayResult(
            local_date=current_day,
            peak_concurrency=peak,
            first_peak_time_et=first_peak_time,
            peak_periods=peak_periods,
            qualifying_sessions=counters.qualifying_sessions if counters else 0,
            successful_sessions=counters.successful_sessions if counters else 0,
            failed_sessions=counters.failed_sessions if counters else 0,
            zero_duration_excluded=counters.zero_duration_excluded if counters else 0,
        )
        current_day += timedelta(days=1)

    return daily_results, dict(day_events)


def build_intraday_step_series(
    local_date: date,
    events: Sequence[_SweepEvent],
) -> IntradayStepSeries:
    """Build an exact step-graph series (for Matplotlib ``where='post'``) for one day."""
    day_start_et, day_end_et = local_day_bounds(local_date, EASTERN_TZ)
    day_start_utc = day_start_et.astimezone(UTC)
    day_end_utc = day_end_et.astimezone(UTC)

    if not events:
        return IntradayStepSeries(
            local_date=local_date,
            day_start_et=day_start_et,
            day_end_et=day_end_et,
            times_et=(day_start_et, day_end_et),
            counts=(0, 0),
            peak_concurrency=0,
            first_peak_time_et=None,
            peak_periods=(),
            has_calls=False,
        )

    peak, intervals = _sweep_day_intervals(list(events))
    if peak == 0 or not intervals:
        return IntradayStepSeries(
            local_date=local_date,
            day_start_et=day_start_et,
            day_end_et=day_end_et,
            times_et=(day_start_et, day_end_et),
            counts=(0, 0),
            peak_concurrency=0,
            first_peak_time_et=None,
            peak_periods=(),
            has_calls=False,
        )

    # Reconstruct exact step timeline directly from sorted events so zero-gaps are exact
    # without any floating-point timestamp round-trip.
    step_times: list[datetime] = []
    step_counts: list[int] = []
    sorted_events = sorted(events, key=lambda item: (item[0], item[2]))

    active = 0
    idx = 0
    total_events = len(sorted_events)

    # Check if concurrency is already non-zero right at 00:00:00 (cross-midnight call)
    if sorted_events[0][0] > day_start_utc:
        step_times.append(day_start_et)
        step_counts.append(0)

    last_level_before_day_end = 0
    while idx < total_events:
        utc_ts = sorted_events[idx][0]
        et_ts = sorted_events[idx][1]
        net_delta = 0
        while idx < total_events and sorted_events[idx][0] == utc_ts:
            net_delta += sorted_events[idx][2]
            idx += 1

        if net_delta == 0:
            continue

        if utc_ts == day_end_utc:
            # Keep the level active up to midnight so where='post' draws flat to day_end_et
            last_level_before_day_end = active
            active += net_delta
            continue

        active += net_delta
        step_times.append(et_ts)
        step_counts.append(active)
        last_level_before_day_end = active

    if not step_times:
        step_times = [day_start_et, day_end_et]
        step_counts = [0, 0]
    else:
        step_times.append(day_end_et)
        step_counts.append(last_level_before_day_end)

    peak_periods = tuple(
        PeakPeriod(start_et=iv_start, end_et=iv_end)
        for iv_start, iv_end, level in intervals
        if level == peak
    )
    first_peak_time = peak_periods[0].start_et if peak_periods else None

    return IntradayStepSeries(
        local_date=local_date,
        day_start_et=day_start_et,
        day_end_et=day_end_et,
        times_et=tuple(step_times),
        counts=tuple(step_counts),
        peak_concurrency=peak,
        first_peak_time_et=first_peak_time,
        peak_periods=peak_periods,
        has_calls=True,
    )


class ConcurrencyEngine:
    """Caches daily concurrency sweeps for a loaded dataset to keep UI updates fast."""

    def __init__(self, dataset: LoadedDataset) -> None:
        self._dataset = dataset
        self._cache: dict[
            tuple[CallOutcomeFilter, frozenset[str] | None], _CachedSweepState
        ] = {}

    @property
    def dataset(self) -> LoadedDataset:
        """Return the underlying LoadedDataset."""
        return self._dataset

    def _get_or_compute(
        self,
        outcome_filter: CallOutcomeFilter = CallOutcomeFilter.ALL,
        termination_reasons: frozenset[str] | None = None,
    ) -> _CachedSweepState:
        key = (outcome_filter, termination_reasons)
        cached = self._cache.get(key)
        if cached is not None:
            return cached

        filtered = filter_call_records(
            self._dataset.records,
            outcome_filter=outcome_filter,
            termination_reasons=termination_reasons,
        )
        daily_results, day_events = compute_daily_results(
            filtered,
            start_date=self._dataset.earliest_date,
            end_date=self._dataset.latest_date,
        )
        state = _CachedSweepState(daily_results=daily_results, day_events=day_events)
        self._cache[key] = state
        return state

    def precompute_base(self) -> dict[date, DayResult]:
        """Compute and cache base daily results for default filters (All outcomes & reasons)."""
        return self._get_or_compute(CallOutcomeFilter.ALL, None).daily_results

    def get_daily_results(
        self,
        outcome_filter: CallOutcomeFilter = CallOutcomeFilter.ALL,
        termination_reasons: frozenset[str] | None = None,
    ) -> dict[date, DayResult]:
        """Return cached or freshly computed daily results for the given call-level filters."""
        return self._get_or_compute(outcome_filter, termination_reasons).daily_results

    def get_intraday_series(
        self,
        local_date: date,
        outcome_filter: CallOutcomeFilter = CallOutcomeFilter.ALL,
        termination_reasons: frozenset[str] | None = None,
    ) -> IntradayStepSeries:
        """Return the exact step-plot concurrency series for a single calendar date."""
        state = self._get_or_compute(outcome_filter, termination_reasons)
        events = state.day_events.get(local_date, ())
        return build_intraday_step_series(local_date, events)

# (fermion)~$ echo 'Dream of electric sheep.'
