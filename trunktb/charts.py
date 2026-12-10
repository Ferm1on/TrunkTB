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

"""Matplotlib figure builders for the Daily Peak and Selected-Day Intraday graphs."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date, datetime, timedelta

import matplotlib.dates as mdates
from matplotlib.axes import Axes
from matplotlib.figure import Figure
from matplotlib.lines import Line2D
from matplotlib.patches import Patch
from matplotlib.ticker import FuncFormatter, MaxNLocator

from trunktb.report_models import (
    CapacityThresholds,
    DayResult,
    IntradayStepSeries,
)
from trunktb.settings import TIMEZONE_DISPLAY_LABEL, UtilizationCategory
from trunktb.time_utils import (
    EASTERN_TZ,
    UTC,
    format_date_long,
    format_time_eastern,
)

# Color palette designed for clear visual distinction of utilization bands
COLOR_BELOW_80 = "#2b6cb0"      # Clear blue
COLOR_80_TO_95 = "#d69e2e"      # Amber / gold
COLOR_95_TO_100 = "#dd6b20"     # Strong orange
COLOR_AT_100 = "#b83280"        # Magenta / crimson
COLOR_OVER_CAPACITY = "#c53030" # High-contrast red
COLOR_ZERO_DAY = "#a0aec0"      # Muted gray
COLOR_SELECTED_EDGE = "#1a202c" # Dark highlight outline

COLOR_LINE_80 = "#b7791f"
COLOR_LINE_95 = "#c05621"
COLOR_LINE_100 = "#9b2c2c"
COLOR_INTRADAY_LINE = "#1e4e8c"

BAR_CHART_MAX_DAYS = 150


def category_color(category: UtilizationCategory, peak: int) -> str:
    """Return a consistent color for a day's peak utilization category."""
    if peak == 0:
        return COLOR_ZERO_DAY
    if category == UtilizationCategory.OVER_CAPACITY:
        return COLOR_OVER_CAPACITY
    if category == UtilizationCategory.AT_100:
        return COLOR_AT_100
    if category == UtilizationCategory.FROM_95_TO_100:
        return COLOR_95_TO_100
    if category == UtilizationCategory.FROM_80_TO_95:
        return COLOR_80_TO_95
    return COLOR_BELOW_80


def _draw_threshold_lines(ax: Axes, thresholds: CapacityThresholds) -> list[Line2D]:
    """Draw horizontal 80%, 95%, and 100% capacity reference lines with labels."""
    handles: list[Line2D] = []

    line_80 = ax.axhline(
        thresholds.threshold_80,
        color=COLOR_LINE_80,
        linestyle="--",
        linewidth=1.3,
        alpha=0.9,
        zorder=3,
        label=f"80%: {thresholds.threshold_80} trunks",
    )
    line_95 = ax.axhline(
        thresholds.threshold_95,
        color=COLOR_LINE_95,
        linestyle="-.",
        linewidth=1.3,
        alpha=0.9,
        zorder=3,
        label=f"95%: {thresholds.threshold_95} trunks",
    )
    line_100 = ax.axhline(
        thresholds.threshold_100,
        color=COLOR_LINE_100,
        linestyle="-",
        linewidth=1.8,
        alpha=0.95,
        zorder=4,
        label=f"Capacity: {thresholds.threshold_100} trunks",
    )
    handles.extend([line_80, line_95, line_100])
    return handles


def render_empty_figure(fig: Figure, title: str, message: str) -> Axes:
    """Render a clean placeholder figure when no data is loaded or matched."""
    fig.clear()
    ax = fig.add_subplot(111)
    ax.set_title(title, fontsize=11, fontweight="bold", pad=10)
    ax.text(
        0.5,
        0.5,
        message,
        ha="center",
        va="center",
        transform=ax.transAxes,
        fontsize=10,
        color="#4a5568",
        bbox={"boxstyle": "round,pad=0.6", "facecolor": "#f7fafc", "edgecolor": "#cbd5e0"},
    )
    ax.set_xticks([])
    ax.set_yticks([])
    for spine in ax.spines.values():
        spine.set_color("#cbd5e0")
    fig.tight_layout()
    return ax


def render_daily_peak_chart(
    fig: Figure,
    selected_days: Sequence[DayResult],
    thresholds: CapacityThresholds,
    selected_date: date | None = None,
    *,
    excluded_count: int = 0,
) -> tuple[Axes, list[tuple[float, date]]]:
    """Render the Daily Peak Concurrent Trunks chart into ``fig``.

    Returns:
        ``(axes, clickable_date_points)`` where ``clickable_date_points`` maps each
        plotted Matplotlib x-coordinate to its corresponding local calendar ``date``
        for direct click selection.
    """
    if not selected_days:
        ax = render_empty_figure(
            fig,
            "Daily Peak Concurrent SIP Trunks",
            "No calendar days match the current selection.",
        )
        return ax, []

    fig.clear()
    ax = fig.add_subplot(111)

    x_dates = [day.local_date for day in selected_days]
    x_nums = [float(mdates.date2num(d)) for d in x_dates]
    y_peaks = [day.peak_concurrency for day in selected_days]
    colors = [
        category_color(thresholds.classify(day.peak_concurrency), day.peak_concurrency)
        for day in selected_days
    ]

    day_count = len(selected_days)
    clickable_points: list[tuple[float, date]] = list(zip(x_nums, x_dates))

    if day_count <= BAR_CHART_MAX_DAYS:
        bar_width = 0.72 if day_count <= 45 else 0.82
        bars = ax.bar(
            x_nums,
            y_peaks,
            width=bar_width,
            color=colors,
            edgecolor="none",
            alpha=0.92,
            zorder=2,
        )
        # Mark zero-use days subtly on the baseline so they remain visible
        zero_x = [x for x, y in zip(x_nums, y_peaks) if y == 0]
        if zero_x:
            ax.scatter(
                zero_x,
                [0.0] * len(zero_x),
                color=COLOR_ZERO_DAY,
                s=22,
                marker="o",
                zorder=3,
            )

        # Highlight the currently selected day
        if selected_date is not None:
            for bar, day in zip(bars, selected_days):
                if day.local_date == selected_date:
                    bar.set_edgecolor(COLOR_SELECTED_EDGE)
                    bar.set_linewidth(2.0)
                    ax.scatter(
                        [bar.get_x() + bar.get_width() / 2.0],
                        [day.peak_concurrency],
                        color=COLOR_SELECTED_EDGE,
                        s=42,
                        zorder=6,
                    )
                    break
    else:
        # High-density range (many months/years): keep every daily point readable
        ax.plot(
            x_nums,
            y_peaks,
            color="#4a5568",
            linewidth=0.9,
            alpha=0.65,
            zorder=2,
        )
        ax.scatter(
            x_nums,
            y_peaks,
            c=colors,
            s=18,
            zorder=3,
        )
        if selected_date is not None:
            for x_val, day in zip(x_nums, selected_days):
                if day.local_date == selected_date:
                    ax.scatter(
                        [x_val],
                        [day.peak_concurrency],
                        facecolors="none",
                        edgecolors=COLOR_SELECTED_EDGE,
                        linewidths=2.0,
                        s=90,
                        zorder=6,
                    )
                    break

    # Explicitly call out over-capacity days with diamond markers on top
    over_x = [x for x, y in zip(x_nums, y_peaks) if y > thresholds.capacity]
    over_y = [y for y in y_peaks if y > thresholds.capacity]
    if over_x:
        ax.scatter(
            over_x,
            over_y,
            color=COLOR_OVER_CAPACITY,
            edgecolor="white",
            linewidths=0.7,
            marker="D",
            s=36,
            zorder=5,
        )

    line_handles = _draw_threshold_lines(ax, thresholds)

    max_y = max(max(y_peaks), thresholds.capacity, 1)
    y_headroom = max(2, int(max_y * 0.12))
    ax.set_ylim(bottom=0, top=max_y + y_headroom)
    ax.yaxis.set_major_locator(MaxNLocator(integer=True))

    # Configure readable date axis ticks without dropping any daily points
    if day_count == 1:
        ax.set_xlim(x_nums[0] - 0.8, x_nums[0] + 0.8)
        ax.set_xticks([x_nums[0]])
        ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y-%m-%d"))
    else:
        span_days = max(1.0, x_nums[-1] - x_nums[0])
        pad = max(0.6, span_days * 0.02)
        ax.set_xlim(x_nums[0] - pad, x_nums[-1] + pad)
        if day_count <= 14:
            ax.set_xticks(x_nums)
            ax.xaxis.set_major_formatter(mdates.DateFormatter("%b %d\n%a"))
        else:
            locator = mdates.AutoDateLocator(minticks=5, maxticks=12)
            ax.xaxis.set_major_locator(locator)
            ax.xaxis.set_major_formatter(mdates.ConciseDateFormatter(locator))

    excluded_suffix = f", {excluded_count} excluded" if excluded_count > 0 else ""
    ax.set_title(
        f"Daily Peak Concurrent SIP Trunks ({day_count} selected day"
        f"{'s' if day_count != 1 else ''}{excluded_suffix}) — Click a day to inspect",
        fontsize=11,
        fontweight="bold",
        pad=10,
    )
    ax.set_xlabel(f"Local Calendar Date ({TIMEZONE_DISPLAY_LABEL})", fontsize=9.5)
    ax.set_ylabel("Daily Peak Concurrent Sessions", fontsize=9.5)
    ax.grid(axis="y", linestyle=":", alpha=0.45, zorder=0)

    # Compact, unambiguous legend including threshold counts and over-capacity marker
    legend_handles: list[Line2D | Patch] = list(line_handles)
    legend_handles.append(Patch(facecolor=COLOR_BELOW_80, label="Below 80%"))
    legend_handles.append(Patch(facecolor=COLOR_80_TO_95, label="80% – <95%"))
    legend_handles.append(Patch(facecolor=COLOR_95_TO_100, label="95% – <100%"))
    legend_handles.append(Patch(facecolor=COLOR_AT_100, label="At 100%"))
    legend_handles.append(Patch(facecolor=COLOR_OVER_CAPACITY, label="Over Capacity"))
    ax.legend(
        handles=legend_handles,
        loc="upper right",
        fontsize=8,
        ncol=2,
        framealpha=0.92,
    )

    fig.tight_layout()
    return ax, clickable_points


def _build_intraday_ticks(day_start_et: datetime, day_end_et: datetime) -> list[float]:
    """Generate Eastern Time tick positions every 2 or 3 hours across the local day."""
    start_utc = day_start_et.astimezone(UTC)
    end_utc = day_end_et.astimezone(UTC)
    total_hours = int(round((end_utc - start_utc).total_seconds() / 3600))
    step_hours = 3 if total_hours <= 25 else 4

    ticks: list[float] = []
    cursor_utc = start_utc
    while cursor_utc <= end_utc:
        ticks.append(float(mdates.date2num(cursor_utc)))
        cursor_utc += timedelta(hours=step_hours)
    if ticks[-1] < float(mdates.date2num(end_utc)) - 1e-6:
        ticks.append(float(mdates.date2num(end_utc)))
    return ticks


def render_intraday_chart(
    fig: Figure,
    series: IntradayStepSeries,
    thresholds: CapacityThresholds,
    *,
    is_excluded: bool = False,
) -> Axes:
    """Render the exact event-based Selected-Day Intraday step graph into ``fig``."""
    fig.clear()
    ax = fig.add_subplot(111)

    day_start_num = float(mdates.date2num(series.day_start_et.astimezone(UTC)))
    day_end_num = float(mdates.date2num(series.day_end_et.astimezone(UTC)))
    x_nums = [float(mdates.date2num(dt.astimezone(UTC))) for dt in series.times_et]
    counts = list(series.counts)

    is_dst_transition = (
        series.day_start_et.utcoffset() != series.day_end_et.utcoffset()
    )

    # Plot exact step curve
    ax.step(
        x_nums,
        counts,
        where="post",
        color=COLOR_INTRADAY_LINE,
        linewidth=1.7,
        zorder=4,
        label="Active Provider Sessions",
    )
    if series.has_calls:
        ax.fill_between(
            x_nums,
            0,
            counts,
            step="post",
            color=COLOR_INTRADAY_LINE,
            alpha=0.14,
            zorder=2,
        )

    # Shade every exact interval exceeding configured capacity
    over_label_used = False
    for idx in range(len(counts) - 1):
        level = counts[idx]
        if level > thresholds.capacity:
            ax.fill_between(
                [x_nums[idx], x_nums[idx + 1]],
                thresholds.capacity,
                level,
                color=COLOR_OVER_CAPACITY,
                alpha=0.32,
                zorder=3,
                label="Over Capacity Period" if not over_label_used else None,
            )
            over_label_used = True

    _draw_threshold_lines(ax, thresholds)

    # Highlight first peak occurrence
    if series.has_calls and series.first_peak_time_et is not None:
        peak_x = float(mdates.date2num(series.first_peak_time_et.astimezone(UTC)))
        peak_y = series.peak_concurrency
        ax.scatter(
            [peak_x],
            [peak_y],
            color=COLOR_OVER_CAPACITY if peak_y > thresholds.capacity else COLOR_SELECTED_EDGE,
            edgecolor="white",
            linewidths=0.9,
            s=52,
            zorder=6,
            label=f"Daily Peak: {peak_y}",
        )
        peak_time_str = format_time_eastern(
            series.first_peak_time_et,
            include_tz_label=False,
            include_zone_abbr=is_dst_transition,
        )
        # Position callout left or right depending on where the peak sits in the day
        day_midpoint = (day_start_num + day_end_num) / 2.0
        x_offset = -12 if peak_x > day_midpoint else 12
        ha_align = "right" if peak_x > day_midpoint else "left"
        ax.annotate(
            f"Peak: {peak_y}\nFirst: {peak_time_str} ET",
            xy=(peak_x, peak_y),
            xytext=(x_offset, 10),
            textcoords="offset points",
            ha=ha_align,
            va="bottom",
            fontsize=8.5,
            fontweight="bold",
            color="#1a202c",
            bbox={
                "boxstyle": "round,pad=0.3",
                "facecolor": "#fffaf0",
                "edgecolor": "#dd6b20",
                "alpha": 0.94,
            },
            arrowprops={"arrowstyle": "->", "color": "#4a5568", "lw": 1.0},
            zorder=7,
        )

    max_y = max(series.peak_concurrency, thresholds.capacity, 1)
    y_headroom = max(2, int(max_y * 0.18))
    ax.set_ylim(bottom=0, top=max_y + y_headroom)
    ax.yaxis.set_major_locator(MaxNLocator(integer=True))

    ax.set_xlim(day_start_num, day_end_num)
    ticks = _build_intraday_ticks(series.day_start_et, series.day_end_et)
    ax.set_xticks(ticks)

    def _format_et_tick(val: float, _pos: int) -> str:
        dt_et = mdates.num2date(val, tz=UTC).astimezone(EASTERN_TZ)
        hour12 = dt_et.hour % 12 or 12
        ampm = "AM" if dt_et.hour < 12 else "PM"
        label = f"{hour12}:{dt_et.minute:02d} {ampm}" if dt_et.minute else f"{hour12} {ampm}"
        if is_dst_transition:
            tz_abbr = dt_et.tzname() or ""
            return f"{label}\n{tz_abbr}"
        return label

    ax.xaxis.set_major_formatter(FuncFormatter(_format_et_tick))

    date_title = format_date_long(series.local_date)
    excluded_tag = " [EXCLUDED FROM REPORT]" if is_excluded else ""
    if series.has_calls and series.first_peak_time_et is not None:
        first_str = format_time_eastern(
            series.first_peak_time_et,
            include_tz_label=False,
            include_zone_abbr=is_dst_transition,
        )
        title = (
            f"Intraday SIP Trunk Concurrency — {date_title}{excluded_tag}\n"
            f"Peak: {series.peak_concurrency} of {thresholds.capacity} trunks "
            f"(First reached: {first_str} {TIMEZONE_DISPLAY_LABEL})"
        )
    else:
        title = f"Intraday SIP Trunk Concurrency — {date_title}{excluded_tag} (Peak: 0 trunks)"

    ax.set_title(title, fontsize=10.5, fontweight="bold", pad=8)
    ax.set_xlabel(f"Local Time of Day ({TIMEZONE_DISPLAY_LABEL})", fontsize=9.5)
    ax.set_ylabel("Concurrent Provider-Facing Sessions", fontsize=9.5)
    ax.grid(True, linestyle=":", alpha=0.45, zorder=0)

    if not series.has_calls:
        ax.text(
            0.5,
            0.48,
            f"No qualifying provider-facing calls occurred on {date_title}.",
            ha="center",
            va="center",
            transform=ax.transAxes,
            fontsize=10,
            color="#4a5568",
            bbox={
                "boxstyle": "round,pad=0.6",
                "facecolor": "#f7fafc",
                "edgecolor": "#cbd5e0",
            },
            zorder=8,
        )

    ax.legend(loc="upper right", fontsize=8, framealpha=0.92)
    fig.tight_layout()
    return ax

# (fermion)~$ echo 'Dream of electric sheep.'
