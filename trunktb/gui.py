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

"""Windows desktop Tkinter/ttk graphical interface for TrunkTB."""

from __future__ import annotations

import queue
import threading
import tkinter as tk
from datetime import date
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from typing import Any

from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg, NavigationToolbar2Tk
from matplotlib.figure import Figure

from trunktb.charts import (
    render_daily_peak_chart,
    render_empty_figure,
    render_intraday_chart,
)
from trunktb.concurrency import ConcurrencyEngine
from trunktb.csv_loader import CSVLoadCancelled, CSVLoadError, load_csv_file
from trunktb.date_picker import DateSelector
from trunktb.logging_config import format_user_error, get_logger
from trunktb.report_models import (
    DayResult,
    LoadedDataset,
    PeriodSummary,
    active_excluded_dates,
    build_period_summary,
    calculate_thresholds,
    format_day_detail_text,
    format_diagnostics_text,
    format_period_summary_text,
    select_days_for_criteria,
    validate_filter_criteria,
)
from trunktb.settings import (
    ALL_WEEKDAYS,
    APP_NAME,
    APP_VERSION,
    CallOutcomeFilter,
    DEFAULT_PROVIDER_DOMAINS,
    DEFAULT_PROVIDER_HOSTS,
    DEFAULT_TRUNK_CAPACITY,
    FilterCriteria,
    ProviderConfig,
    TIMEZONE_DISPLAY_LABEL,
    WEEKDAY_NAMES,
    WEEKEND_WEEKDAYS,
    WORK_WEEKDAYS,
    validate_capacity,
)

LOGGER = get_logger("gui")

_QUEUE_POLL_INTERVAL_MS = 50


class TrunkAnalyzerApp:
    """Main Tkinter desktop window orchestrating CSV import, filtering, reports, and graphs."""

    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.root.title(f"{APP_NAME} v{APP_VERSION}")
        self.root.geometry("1340x860")
        self.root.minsize(1100, 720)

        # Protect GUI users from seeing raw Python tracebacks
        self.root.report_callback_exception = self._handle_tk_exception  # type: ignore[method-assign]

        # Application state
        self._provider_config = ProviderConfig()
        self._dataset: LoadedDataset | None = None
        self._engine: ConcurrencyEngine | None = None
        self._current_criteria: FilterCriteria | None = None
        self._excluded_dates: set[date] = set()
        self._in_range_days: tuple[DayResult, ...] = ()
        self._in_range_day_lookup: dict[date, DayResult] = {}
        self._selected_days: tuple[DayResult, ...] = ()
        self._day_lookup: dict[date, DayResult] = {}
        self._selected_date: date | None = None
        self._current_summary: PeriodSummary | None = None
        self._daily_clickable_points: list[tuple[float, date]] = []
        self._advanced_visible = False
        self._manage_days_dialog: tk.Toplevel | None = None

        # Background worker coordination
        self._worker_queue: queue.Queue[tuple[str, Any]] = queue.Queue()
        self._cancel_event: threading.Event | None = None
        self._is_busy = False

        # Tkinter variables
        self._file_name_var = tk.StringVar(value="No file loaded")
        self._date_range_var = tk.StringVar(value="Available range: —")
        self._diagnostics_banner_var = tk.StringVar(
            value="Select a SIP call CSV export to begin analysis."
        )
        self._capacity_var = tk.StringVar(value=str(DEFAULT_TRUNK_CAPACITY))
        self._outcome_var = tk.StringVar(value=CallOutcomeFilter.ALL.value)
        self._weekday_vars: list[tk.BooleanVar] = [tk.BooleanVar(value=True) for _ in range(7)]
        self._domains_var = tk.StringVar(value=self._provider_config.domains_as_text())
        self._hosts_var = tk.StringVar(value=self._provider_config.hosts_as_text())
        self._all_term_reasons_var = tk.BooleanVar(value=True)
        self._selected_day_combo_var = tk.StringVar(value="")
        self._selected_day_included_var = tk.BooleanVar(value=True)
        self._manage_days_btn_var = tk.StringVar(value="Excluded Days (0)...")
        self._max_tie_combo_var = tk.StringVar(value="")
        self._status_var = tk.StringVar(value="Ready.")
        self._progress_var = tk.DoubleVar(value=0.0)

        self._day_combo_values_map: dict[str, date] = {}
        self._max_tie_values_map: dict[str, date] = {}

        self._configure_styles()
        self._build_ui()
        self._set_report_controls_enabled(False)
        self._render_initial_placeholders()

        self.root.after(_QUEUE_POLL_INTERVAL_MS, self._poll_worker_queue)

    # ------------------------------------------------------------------
    # UI Construction
    # ------------------------------------------------------------------

    def _configure_styles(self) -> None:
        style = ttk.Style(self.root)
        available = style.theme_names()
        if "vista" in available:
            style.theme_use("vista")
        elif "clam" in available:
            style.theme_use("clam")

        style.configure("Header.TLabel", font=("Segoe UI", 9, "bold"))
        style.configure("Banner.TLabel", font=("Segoe UI", 9), foreground="#2d3748")
        style.configure("Primary.TButton", font=("Segoe UI", 9, "bold"))

    def _build_ui(self) -> None:
        self.root.columnconfigure(0, weight=1)
        self.root.rowconfigure(1, weight=1)

        self._build_top_control_area()
        self._build_main_reporting_area()
        self._build_status_bar()

    def _build_top_control_area(self) -> None:
        outer = ttk.Frame(self.root, padding=(10, 8, 10, 4))
        outer.grid(row=0, column=0, sticky="ew")
        outer.columnconfigure(0, weight=1)

        # Row 0: File picker & loaded file metadata
        file_frame = ttk.Frame(outer)
        file_frame.grid(row=0, column=0, sticky="ew", pady=(0, 4))
        file_frame.columnconfigure(2, weight=1)

        self._select_csv_btn = ttk.Button(
            file_frame,
            text="Select CSV...",
            style="Primary.TButton",
            command=self._on_select_csv,
        )
        self._select_csv_btn.grid(row=0, column=0, padx=(0, 10))

        ttk.Label(file_frame, text="File:", style="Header.TLabel").grid(row=0, column=1, padx=(0, 4))
        ttk.Label(file_frame, textvariable=self._file_name_var).grid(row=0, column=2, sticky="w")
        ttk.Label(file_frame, textvariable=self._date_range_var, style="Header.TLabel").grid(
            row=0, column=3, sticky="e", padx=(12, 0)
        )

        # Row 1: Primary filter controls (Start, End, Capacity, Outcome, Refresh)
        controls_frame = ttk.Frame(outer)
        controls_frame.grid(row=1, column=0, sticky="ew", pady=(2, 4))

        ttk.Label(controls_frame, text="Start Date (ET):").pack(side="left")
        self._start_date_picker = DateSelector(controls_frame)
        self._start_date_picker.pack(side="left", padx=(4, 12))
        self._start_date_picker.entry.bind("<Return>", lambda _e: self._on_apply_report())

        ttk.Label(controls_frame, text="End Date (ET):").pack(side="left")
        self._end_date_picker = DateSelector(controls_frame)
        self._end_date_picker.pack(side="left", padx=(4, 14))
        self._end_date_picker.entry.bind("<Return>", lambda _e: self._on_apply_report())

        ttk.Label(controls_frame, text="SIP Trunk Capacity:").pack(side="left")
        self._capacity_entry = ttk.Entry(controls_frame, textvariable=self._capacity_var, width=7)
        self._capacity_entry.pack(side="left", padx=(4, 4))
        self._capacity_entry.bind("<Return>", lambda _e: self._on_capacity_only_update())

        self._apply_capacity_btn = ttk.Button(
            controls_frame,
            text="Update Capacity",
            command=self._on_capacity_only_update,
        )
        self._apply_capacity_btn.pack(side="left", padx=(0, 14))

        ttk.Label(controls_frame, text="Call Outcome:").pack(side="left")
        self._outcome_combo = ttk.Combobox(
            controls_frame,
            textvariable=self._outcome_var,
            values=[opt.value for opt in CallOutcomeFilter],
            state="readonly",
            width=12,
        )
        self._outcome_combo.pack(side="left", padx=(4, 14))
        self._outcome_combo.bind("<<ComboboxSelected>>", lambda _e: self._on_apply_report())

        self._apply_btn = ttk.Button(
            controls_frame,
            text="Apply / Refresh Report",
            style="Primary.TButton",
            command=self._on_apply_report,
        )
        self._apply_btn.pack(side="left", padx=(0, 8))

        self._adv_toggle_btn = ttk.Button(
            controls_frame,
            text="Advanced Settings ▸",
            command=self._toggle_advanced_panel,
        )
        self._adv_toggle_btn.pack(side="right")

        # Row 2: Weekday checkboxes & convenience controls
        weekday_frame = ttk.Frame(outer)
        weekday_frame.grid(row=2, column=0, sticky="ew", pady=(0, 4))

        ttk.Label(weekday_frame, text="Weekdays:", style="Header.TLabel").pack(side="left", padx=(0, 6))
        self._weekday_checks: list[ttk.Checkbutton] = []
        for idx, day_name in enumerate(WEEKDAY_NAMES):
            chk = ttk.Checkbutton(
                weekday_frame,
                text=day_name,
                variable=self._weekday_vars[idx],
            )
            chk.pack(side="left", padx=(0, 6))
            self._weekday_checks.append(chk)

        ttk.Separator(weekday_frame, orient="vertical").pack(side="left", fill="y", padx=6)

        self._btn_all_days = ttk.Button(
            weekday_frame,
            text="Select All Days",
            command=lambda: self._set_weekdays(ALL_WEEKDAYS),
        )
        self._btn_all_days.pack(side="left", padx=(0, 4))

        self._btn_weekdays = ttk.Button(
            weekday_frame,
            text="Weekdays Only",
            command=lambda: self._set_weekdays(WORK_WEEKDAYS),
        )
        self._btn_weekdays.pack(side="left", padx=(0, 4))

        self._btn_weekends = ttk.Button(
            weekday_frame,
            text="Weekends Only",
            command=lambda: self._set_weekdays(WEEKEND_WEEKDAYS),
        )
        self._btn_weekends.pack(side="left", padx=(0, 4))

        self._btn_clear_days = ttk.Button(
            weekday_frame,
            text="Clear All",
            command=lambda: self._set_weekdays(frozenset()),
        )
        self._btn_clear_days.pack(side="left")

        # Row 3: Concise post-import diagnostics strip
        banner_frame = ttk.Frame(outer, relief="groove", padding=(8, 4))
        banner_frame.grid(row=3, column=0, sticky="ew", pady=(2, 2))
        ttk.Label(
            banner_frame,
            textvariable=self._diagnostics_banner_var,
            style="Banner.TLabel",
            wraplength=1280,
            justify="left",
        ).pack(anchor="w", fill="x")

        # Row 4: Expandable Advanced Settings panel (hidden initially)
        self._advanced_frame = ttk.LabelFrame(outer, text="Advanced Settings", padding=8)
        self._build_advanced_settings_content(self._advanced_frame)

    def _build_advanced_settings_content(self, parent: ttk.LabelFrame) -> None:
        parent.columnconfigure(0, weight=2)
        parent.columnconfigure(1, weight=2)
        parent.columnconfigure(2, weight=2)

        # Left column: Provider SIP Domains & Signaling Hosts
        prov_frame = ttk.LabelFrame(parent, text="Provider Identifiers (comma-separated)", padding=6)
        prov_frame.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        prov_frame.columnconfigure(1, weight=1)

        ttk.Label(prov_frame, text="Provider SIP Domain(s):").grid(row=0, column=0, sticky="w", pady=2)
        self._domains_entry = ttk.Entry(prov_frame, textvariable=self._domains_var)
        self._domains_entry.grid(row=0, column=1, sticky="ew", padx=(6, 0), pady=2)

        ttk.Label(prov_frame, text="Provider Signaling Host(s):").grid(row=1, column=0, sticky="w", pady=2)
        self._hosts_entry = ttk.Entry(prov_frame, textvariable=self._hosts_var)
        self._hosts_entry.grid(row=1, column=1, sticky="ew", padx=(6, 0), pady=2)

        prov_btns = ttk.Frame(prov_frame)
        prov_btns.grid(row=2, column=0, columnspan=2, sticky="w", pady=(6, 0))
        self._apply_provider_btn = ttk.Button(
            prov_btns,
            text="Apply & Reload CSV",
            command=self._on_apply_provider_settings,
        )
        self._apply_provider_btn.pack(side="left", padx=(0, 6))
        self._reset_provider_btn = ttk.Button(
            prov_btns,
            text="Reset Defaults",
            command=self._on_reset_provider_defaults,
        )
        self._reset_provider_btn.pack(side="left")

        # Middle column: Termination Reason multi-select filter
        term_frame = ttk.LabelFrame(parent, text="Termination Reason Filter", padding=6)
        term_frame.grid(row=0, column=1, sticky="nsew", padx=(0, 8))
        term_frame.columnconfigure(0, weight=1)
        term_frame.rowconfigure(1, weight=1)

        self._all_term_chk = ttk.Checkbutton(
            term_frame,
            text="All termination reasons",
            variable=self._all_term_reasons_var,
            command=self._on_toggle_all_termination_reasons,
        )
        self._all_term_chk.grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 4))

        self._term_listbox = tk.Listbox(
            term_frame,
            selectmode="extended",
            height=4,
            exportselection=False,
        )
        self._term_listbox.grid(row=1, column=0, sticky="nsew")
        term_scroll = ttk.Scrollbar(term_frame, orient="vertical", command=self._term_listbox.yview)
        term_scroll.grid(row=1, column=1, sticky="ns")
        self._term_listbox.configure(yscrollcommand=term_scroll.set, state="disabled")

        # Right column: Detailed Import Diagnostics
        diag_frame = ttk.LabelFrame(parent, text="Import Diagnostics", padding=6)
        diag_frame.grid(row=0, column=2, sticky="nsew")
        diag_frame.columnconfigure(0, weight=1)
        diag_frame.rowconfigure(0, weight=1)

        self._diag_text = tk.Text(
            diag_frame,
            height=6,
            width=44,
            wrap="word",
            font=("Consolas", 9),
            state="disabled",
            bg="#f8fafc",
            relief="flat",
        )
        self._diag_text.grid(row=0, column=0, sticky="nsew")
        diag_scroll = ttk.Scrollbar(diag_frame, orient="vertical", command=self._diag_text.yview)
        diag_scroll.grid(row=0, column=1, sticky="ns")
        self._diag_text.configure(yscrollcommand=diag_scroll.set)

    def _build_main_reporting_area(self) -> None:
        self._main_pane = ttk.PanedWindow(self.root, orient="vertical")
        self._main_pane.grid(row=1, column=0, sticky="nsew", padx=10, pady=(2, 4))

        # --- Upper portion: Graphs + Day selector bar ---
        graph_container = ttk.Frame(self._main_pane)
        graph_container.columnconfigure(0, weight=1)
        graph_container.rowconfigure(1, weight=1)

        day_nav = ttk.Frame(graph_container, padding=(0, 2, 0, 4))
        day_nav.grid(row=0, column=0, sticky="ew")

        ttk.Label(day_nav, text="Selected Day:", style="Header.TLabel").pack(side="left", padx=(0, 6))
        self._selected_day_combo = ttk.Combobox(
            day_nav,
            textvariable=self._selected_day_combo_var,
            state="readonly",
            width=36,
        )
        self._selected_day_combo.pack(side="left", padx=(0, 8))
        self._selected_day_combo.bind("<<ComboboxSelected>>", self._on_day_combo_selected)

        self._include_day_chk = ttk.Checkbutton(
            day_nav,
            text="Include Day",
            variable=self._selected_day_included_var,
            command=self._on_toggle_selected_day,
        )
        self._include_day_chk.pack(side="left", padx=(0, 8))

        ttk.Separator(day_nav, orient="vertical").pack(side="left", fill="y", padx=(0, 8))

        self._manage_days_btn = ttk.Button(
            day_nav,
            textvariable=self._manage_days_btn_var,
            command=self._on_open_manage_days_dialog,
        )
        self._manage_days_btn.pack(side="left", padx=(0, 4))

        self._restore_days_btn = ttk.Button(
            day_nav,
            text="Restore All",
            command=self._on_restore_excluded_days,
        )
        self._restore_days_btn.pack(side="left", padx=(0, 8))

        ttk.Separator(day_nav, orient="vertical").pack(side="left", fill="y", padx=(0, 8))

        self._max_tie_label = ttk.Label(day_nav, text="Peak Date(s):", style="Header.TLabel")
        self._max_tie_label.pack(side="left", padx=(0, 6))
        self._max_tie_combo = ttk.Combobox(
            day_nav,
            textvariable=self._max_tie_combo_var,
            state="readonly",
            width=28,
        )
        self._max_tie_combo.pack(side="left")
        self._max_tie_combo.bind("<<ComboboxSelected>>", self._on_max_tie_selected)

        self._notebook = ttk.Notebook(graph_container)
        self._notebook.grid(row=1, column=0, sticky="nsew")

        # Tab 1: Daily Peak Graph (default)
        self._daily_tab = ttk.Frame(self._notebook)
        self._daily_tab.columnconfigure(0, weight=1)
        self._daily_tab.rowconfigure(0, weight=1)
        self._daily_fig = Figure(figsize=(10.5, 4.1), dpi=100)
        self._daily_canvas = FigureCanvasTkAgg(self._daily_fig, master=self._daily_tab)
        self._daily_canvas.get_tk_widget().grid(row=0, column=0, sticky="nsew")
        daily_toolbar_frame = ttk.Frame(self._daily_tab)
        daily_toolbar_frame.grid(row=1, column=0, sticky="ew")
        self._daily_toolbar = NavigationToolbar2Tk(self._daily_canvas, daily_toolbar_frame)
        self._daily_toolbar.update()
        self._daily_canvas.mpl_connect("button_press_event", self._on_daily_chart_click)
        self._notebook.add(self._daily_tab, text="Daily Peak Graph")

        # Tab 2: Selected-Day Intraday Graph
        self._intraday_tab = ttk.Frame(self._notebook)
        self._intraday_tab.columnconfigure(0, weight=1)
        self._intraday_tab.rowconfigure(0, weight=1)
        self._intraday_fig = Figure(figsize=(10.5, 4.1), dpi=100)
        self._intraday_canvas = FigureCanvasTkAgg(self._intraday_fig, master=self._intraday_tab)
        self._intraday_canvas.get_tk_widget().grid(row=0, column=0, sticky="nsew")
        intraday_toolbar_frame = ttk.Frame(self._intraday_tab)
        intraday_toolbar_frame.grid(row=1, column=0, sticky="ew")
        self._intraday_toolbar = NavigationToolbar2Tk(self._intraday_canvas, intraday_toolbar_frame)
        self._intraday_toolbar.update()
        self._notebook.add(self._intraday_tab, text="Selected-Day Intraday Graph")

        # --- Lower portion: Persistent Period Summary + Selected-Day Details ---
        report_pane = ttk.PanedWindow(self._main_pane, orient="horizontal")

        summary_frame = ttk.LabelFrame(report_pane, text="Period Summary Report", padding=6)
        summary_frame.columnconfigure(0, weight=1)
        summary_frame.rowconfigure(0, weight=1)
        self._summary_text = tk.Text(
            summary_frame,
            wrap="word",
            font=("Consolas", 10),
            state="disabled",
            bg="#ffffff",
            relief="flat",
        )
        self._summary_text.grid(row=0, column=0, sticky="nsew")
        summary_scroll = ttk.Scrollbar(summary_frame, orient="vertical", command=self._summary_text.yview)
        summary_scroll.grid(row=0, column=1, sticky="ns")
        self._summary_text.configure(yscrollcommand=summary_scroll.set)

        day_detail_frame = ttk.LabelFrame(report_pane, text="Selected-Day Details", padding=6)
        day_detail_frame.columnconfigure(0, weight=1)
        day_detail_frame.rowconfigure(0, weight=1)
        self._day_detail_text = tk.Text(
            day_detail_frame,
            wrap="word",
            font=("Consolas", 10),
            state="disabled",
            bg="#ffffff",
            relief="flat",
        )
        self._day_detail_text.grid(row=0, column=0, sticky="nsew")
        day_scroll = ttk.Scrollbar(day_detail_frame, orient="vertical", command=self._day_detail_text.yview)
        day_scroll.grid(row=0, column=1, sticky="ns")
        self._day_detail_text.configure(yscrollcommand=day_scroll.set)

        report_pane.add(summary_frame, weight=3)
        report_pane.add(day_detail_frame, weight=2)

        self._main_pane.add(graph_container, weight=3)
        self._main_pane.add(report_pane, weight=2)

    def _build_status_bar(self) -> None:
        bar = ttk.Frame(self.root, relief="sunken", padding=(8, 4))
        bar.grid(row=2, column=0, sticky="ew")
        bar.columnconfigure(0, weight=1)

        ttk.Label(bar, textvariable=self._status_var, anchor="w").grid(row=0, column=0, sticky="ew")
        self._progress_bar = ttk.Progressbar(
            bar,
            variable=self._progress_var,
            maximum=100.0,
            length=220,
            mode="determinate",
        )
        self._progress_bar.grid(row=0, column=1, padx=(10, 0))

    # ------------------------------------------------------------------
    # State Helpers
    # ------------------------------------------------------------------

    def _set_text_widget(self, widget: tk.Text, content: str) -> None:
        widget.configure(state="normal")
        widget.delete("1.0", "end")
        widget.insert("1.0", content)
        widget.configure(state="disabled")

    def _set_report_controls_enabled(self, enabled: bool) -> None:
        state = "normal" if enabled else "disabled"
        combo_state = "readonly" if enabled else "disabled"

        self._start_date_picker.set_enabled(enabled)
        self._end_date_picker.set_enabled(enabled)
        self._capacity_entry.configure(state=state)
        self._apply_capacity_btn.configure(state=state)
        self._outcome_combo.configure(state=combo_state)
        self._apply_btn.configure(state=state)
        self._selected_day_combo.configure(state=combo_state)
        self._max_tie_combo.configure(state=combo_state)

        for chk in self._weekday_checks:
            chk.configure(state=state)
        for btn in (self._btn_all_days, self._btn_weekdays, self._btn_weekends, self._btn_clear_days):
            btn.configure(state=state)

        self._all_term_chk.configure(state=state)
        if not enabled:
            self._term_listbox.configure(state="disabled")
            self._include_day_chk.configure(state="disabled")
            self._manage_days_btn.configure(state="disabled")
            self._restore_days_btn.configure(state="disabled")
        else:
            self._on_toggle_all_termination_reasons()
            self._update_excluded_days_controls()

    def _update_excluded_days_controls(self) -> None:
        active_excluded = sum(
            1 for day in self._in_range_days if day.local_date in self._excluded_dates
        )
        total_excluded = len(self._excluded_dates)
        if active_excluded == total_excluded:
            self._manage_days_btn_var.set(f"Excluded Days ({active_excluded})...")
        else:
            self._manage_days_btn_var.set(f"Excluded Days ({active_excluded}/{total_excluded})...")

        can_interact = (
            not self._is_busy
            and self._dataset is not None
            and self._dataset.earliest_date is not None
        )
        self._include_day_chk.configure(
            state="normal" if (can_interact and self._selected_date is not None) else "disabled"
        )
        self._manage_days_btn.configure(
            state="normal" if (can_interact and bool(self._in_range_days)) else "disabled"
        )
        self._restore_days_btn.configure(
            state="normal" if (can_interact and bool(self._excluded_dates)) else "disabled"
        )
        if self._selected_date is not None:
            self._selected_day_included_var.set(self._selected_date not in self._excluded_dates)
        else:
            self._selected_day_included_var.set(True)

    def _set_busy(self, busy: bool, status_text: str = "") -> None:
        self._is_busy = busy
        self._select_csv_btn.configure(state="disabled" if busy else "normal")
        self._apply_provider_btn.configure(state="disabled" if busy else "normal")
        self._reset_provider_btn.configure(state="disabled" if busy else "normal")

        if busy:
            self._set_report_controls_enabled(False)
            self._status_var.set(status_text or "Processing...")
        else:
            has_data = self._dataset is not None and self._dataset.earliest_date is not None
            self._set_report_controls_enabled(has_data)
            self._progress_bar.stop()
            self._progress_bar.configure(mode="determinate")
            self._progress_var.set(0.0)
            if status_text:
                self._status_var.set(status_text)

    def _render_initial_placeholders(self) -> None:
        render_empty_figure(
            self._daily_fig,
            "Daily Peak Concurrent SIP Trunks",
            "Click 'Select CSV...' to load historical AudioCodes SBC call data.",
        )
        self._daily_canvas.draw_idle()

        render_empty_figure(
            self._intraday_fig,
            "Selected-Day Intraday Concurrency",
            "Load a CSV file and select a calendar day to view exact intraday concurrency.",
        )
        self._intraday_canvas.draw_idle()

        self._set_text_widget(
            self._summary_text,
            "No report generated yet.\n\nSelect a CSV file to view summary statistics and capacity thresholds.",
        )
        self._set_text_widget(
            self._day_detail_text,
            "No calendar day selected.",
        )

    # ------------------------------------------------------------------
    # Event Handlers — Advanced Settings & Weekday Helpers
    # ------------------------------------------------------------------

    def _toggle_advanced_panel(self) -> None:
        self._advanced_visible = not self._advanced_visible
        if self._advanced_visible:
            self._advanced_frame.grid(row=4, column=0, sticky="ew", pady=(4, 2))
            self._adv_toggle_btn.configure(text="Advanced Settings ▾")
        else:
            self._advanced_frame.grid_forget()
            self._adv_toggle_btn.configure(text="Advanced Settings ▸")

    def _set_weekdays(self, selected: frozenset[int]) -> None:
        for idx, var in enumerate(self._weekday_vars):
            var.set(idx in selected)

    def _on_toggle_all_termination_reasons(self) -> None:
        if self._all_term_reasons_var.get():
            self._term_listbox.configure(state="disabled")
        else:
            self._term_listbox.configure(state="normal")

    def _on_reset_provider_defaults(self) -> None:
        default_cfg = ProviderConfig(
            sip_domains=DEFAULT_PROVIDER_DOMAINS,
            signaling_hosts=DEFAULT_PROVIDER_HOSTS,
        )
        self._domains_var.set(default_cfg.domains_as_text())
        self._hosts_var.set(default_cfg.hosts_as_text())

    def _on_apply_provider_settings(self) -> None:
        try:
            new_config = ProviderConfig.from_text(self._domains_var.get(), self._hosts_var.get())
        except ValueError as exc:
            messagebox.showerror("Invalid Provider Settings", str(exc), parent=self.root)
            return

        self._provider_config = new_config
        self._domains_var.set(new_config.domains_as_text())
        self._hosts_var.set(new_config.hosts_as_text())

        if self._dataset is not None:
            self._start_csv_load(self._dataset.file_path)
        else:
            self._status_var.set("Provider identifiers updated. Select a CSV file to apply.")

    # ------------------------------------------------------------------
    # CSV Loading (Background Thread)
    # ------------------------------------------------------------------

    def _on_select_csv(self) -> None:
        if self._is_busy:
            return
        selected = filedialog.askopenfilename(
            parent=self.root,
            title="Select SIP Call CSV Export",
            filetypes=[("CSV Files", "*.csv"), ("All Files", "*.*")],
        )
        if not selected:
            return
        self._start_csv_load(Path(selected))

    def _start_csv_load(self, file_path: Path) -> None:
        # Ensure current provider identifiers are valid before loading
        try:
            self._provider_config = ProviderConfig.from_text(
                self._domains_var.get(), self._hosts_var.get()
            )
        except ValueError as exc:
            messagebox.showerror("Invalid Provider Settings", str(exc), parent=self.root)
            return

        if self._cancel_event is not None:
            self._cancel_event.set()
        cancel_event = threading.Event()
        self._cancel_event = cancel_event

        self._progress_bar.configure(mode="determinate")
        self._progress_var.set(0.0)
        self._set_busy(True, f"Loading {file_path.name}...")

        provider_cfg = self._provider_config

        def worker() -> None:
            try:
                def on_progress(bytes_read: int, total_bytes: int) -> None:
                    pct = (bytes_read / total_bytes * 100.0) if total_bytes > 0 else 0.0
                    self._worker_queue.put(("progress", pct))

                dataset = load_csv_file(
                    file_path,
                    provider_config=provider_cfg,
                    progress_callback=on_progress,
                    cancel_check=cancel_event.is_set,
                )
                self._worker_queue.put(("status_indeterminate", "Calculating base daily concurrency..."))
                engine = ConcurrencyEngine(dataset)
                if dataset.earliest_date is not None:
                    engine.precompute_base()
                self._worker_queue.put(("loaded", (dataset, engine)))
            except CSVLoadCancelled:
                self._worker_queue.put(("cancelled", None))
            except CSVLoadError as exc:
                self._worker_queue.put(("load_error", str(exc)))
            except Exception as exc:  # noqa: BLE001
                LOGGER.exception("Unexpected error while loading CSV %s", file_path)
                self._worker_queue.put(
                    (
                        "load_error",
                        format_user_error(
                            "An unexpected error occurred while loading the CSV file.",
                            str(exc),
                        ),
                    )
                )

        threading.Thread(target=worker, name="csv-loader-worker", daemon=True).start()

    def _poll_worker_queue(self) -> None:
        try:
            while True:
                event_type, payload = self._worker_queue.get_nowait()
                if event_type == "progress":
                    self._progress_var.set(float(payload))
                elif event_type == "status_indeterminate":
                    self._status_var.set(str(payload))
                    self._progress_bar.configure(mode="indeterminate")
                    self._progress_bar.start(12)
                elif event_type == "loaded":
                    dataset, engine = payload
                    self._on_dataset_loaded(dataset, engine)
                elif event_type == "load_error":
                    self._set_busy(False, "CSV import failed.")
                    messagebox.showerror("CSV Import Error", str(payload), parent=self.root)
                elif event_type == "cancelled":
                    self._set_busy(False, "Operation cancelled.")
        except queue.Empty:
            pass
        finally:
            self.root.after(_QUEUE_POLL_INTERVAL_MS, self._poll_worker_queue)

    def _on_dataset_loaded(self, dataset: LoadedDataset, engine: ConcurrencyEngine) -> None:
        if self._manage_days_dialog is not None and self._manage_days_dialog.winfo_exists():
            self._manage_days_dialog.destroy()
            self._manage_days_dialog = None

        self._dataset = dataset
        self._engine = engine
        self._current_criteria = None
        self._excluded_dates.clear()
        self._in_range_days = ()
        self._in_range_day_lookup = {}
        self._selected_days = ()
        self._day_lookup = {}
        self._selected_date = None
        self._current_summary = None

        diag = dataset.diagnostics
        self._file_name_var.set(dataset.file_name)

        if dataset.earliest_date and dataset.latest_date:
            self._date_range_var.set(
                f"Available range: {dataset.earliest_date.isoformat()} to "
                f"{dataset.latest_date.isoformat()} ({TIMEZONE_DISPLAY_LABEL})"
            )
        else:
            self._date_range_var.set("Available range: None")

        self._diagnostics_banner_var.set(
            f"Read: {diag.total_records_read:,}  |  "
            f"Qualifying Provider: {diag.qualifying_provider_records:,}  |  "
            f"Excluded: {diag.total_excluded:,}  |  "
            f"Invalid Ignored: {diag.total_invalid_ignored:,}  |  "
            f"Qualifying zero-duration records excluded from concurrency: {diag.zero_duration_excluded:,}"
        )
        self._set_text_widget(self._diag_text, format_diagnostics_text(dataset))

        # Populate termination reasons list
        self._term_listbox.configure(state="normal")
        self._term_listbox.delete(0, "end")
        for reason in dataset.available_termination_reasons:
            self._term_listbox.insert("end", reason)
        self._all_term_reasons_var.set(True)
        self._term_listbox.configure(state="disabled")

        # Initialize date controls to full available range
        self._start_date_picker.set_bounds(dataset.earliest_date, dataset.latest_date)
        self._end_date_picker.set_bounds(dataset.earliest_date, dataset.latest_date)
        self._start_date_picker.set_date(dataset.earliest_date)
        self._end_date_picker.set_date(dataset.latest_date)

        self._set_busy(False, f"Loaded {dataset.file_name} ({diag.total_records_read:,} records).")

        if dataset.earliest_date is None or dataset.latest_date is None:
            self._render_no_matching_records(
                "No records match the configured provider criteria "
                f"(Domains: {dataset.provider_config.domains_as_text()}; "
                f"Hosts: {dataset.provider_config.hosts_as_text()})."
            )
            messagebox.showwarning(
                "No Qualifying Provider Records",
                "The CSV was loaded successfully, but no records matched the configured "
                "provider SIP domain and signaling host criteria.\n\n"
                "You can adjust provider identifiers under Advanced Settings.",
                parent=self.root,
            )
            return

        # Default view: Daily Peak Graph
        self._notebook.select(0)
        self._on_apply_report()

    # ------------------------------------------------------------------
    # Report & Capacity Updates
    # ------------------------------------------------------------------

    def _collect_filter_criteria(self) -> FilterCriteria:
        start_d = self._start_date_picker.parse_date("Start Date")
        end_d = self._end_date_picker.parse_date("End Date")
        capacity = validate_capacity(self._capacity_var.get())

        enabled_weekdays = frozenset(
            idx for idx, var in enumerate(self._weekday_vars) if var.get()
        )
        outcome = CallOutcomeFilter(self._outcome_var.get())

        if self._all_term_reasons_var.get():
            term_reasons: frozenset[str] | None = None
        else:
            selected_indices = self._term_listbox.curselection()
            if not selected_indices:
                raise ValueError(
                    "Select at least one termination reason, or check 'All termination reasons'."
                )
            term_reasons = frozenset(self._term_listbox.get(i) for i in selected_indices)

        return FilterCriteria(
            start_date=start_d,
            end_date=end_d,
            enabled_weekdays=enabled_weekdays,
            outcome_filter=outcome,
            termination_reasons=term_reasons,
            capacity=capacity,
            excluded_dates=frozenset(self._excluded_dates),
        )

    def _on_capacity_only_update(self) -> None:
        """Recalculate capacity thresholds, summary, and reference lines without rereading CSV."""
        if self._is_busy or self._dataset is None or self._engine is None:
            return

        try:
            new_capacity = validate_capacity(self._capacity_var.get())
        except ValueError as exc:
            messagebox.showerror("Invalid SIP Trunk Capacity", str(exc), parent=self.root)
            return

        if self._current_criteria is None or (not self._selected_days and not self._in_range_days):
            self._on_apply_report()
            return

        updated_criteria = FilterCriteria(
            start_date=self._current_criteria.start_date,
            end_date=self._current_criteria.end_date,
            enabled_weekdays=self._current_criteria.enabled_weekdays,
            outcome_filter=self._current_criteria.outcome_filter,
            termination_reasons=self._current_criteria.termination_reasons,
            capacity=new_capacity,
            excluded_dates=self._current_criteria.excluded_dates,
        )
        self._current_criteria = updated_criteria
        if self._selected_days:
            self._refresh_summary_and_charts()
        else:
            self._refresh_selected_day_views()
        self._status_var.set(
            f"Updated SIP trunk capacity to {new_capacity} trunks (no CSV reread)."
        )

    def _on_apply_report(self) -> bool:
        if self._is_busy or self._dataset is None or self._engine is None:
            return False

        try:
            criteria = self._collect_filter_criteria()
            validate_filter_criteria(
                criteria,
                self._dataset.earliest_date,
                self._dataset.latest_date,
            )
        except ValueError as exc:
            messagebox.showerror("Invalid Filter Selection", str(exc), parent=self.root)
            return False

        # Fast path: if only capacity changed, skip event sweep and day slicing
        if (
            self._current_criteria is not None
            and self._selected_days
            and criteria.start_date == self._current_criteria.start_date
            and criteria.end_date == self._current_criteria.end_date
            and criteria.enabled_weekdays == self._current_criteria.enabled_weekdays
            and criteria.outcome_filter == self._current_criteria.outcome_filter
            and criteria.termination_reasons == self._current_criteria.termination_reasons
            and criteria.excluded_dates == self._current_criteria.excluded_dates
        ):
            self._current_criteria = criteria
            self._refresh_summary_and_charts()
            self._status_var.set(
                f"Updated SIP trunk capacity to {criteria.capacity} trunks."
            )
            return True

        self._status_var.set("Updating report...")
        self.root.update_idletasks()

        daily_results = self._engine.get_daily_results(
            outcome_filter=criteria.outcome_filter,
            termination_reasons=criteria.termination_reasons,
        )
        in_range_criteria = FilterCriteria(
            start_date=criteria.start_date,
            end_date=criteria.end_date,
            enabled_weekdays=criteria.enabled_weekdays,
            outcome_filter=criteria.outcome_filter,
            termination_reasons=criteria.termination_reasons,
            capacity=criteria.capacity,
            excluded_dates=frozenset(),
        )
        in_range_days = select_days_for_criteria(daily_results, in_range_criteria)
        selected_days = select_days_for_criteria(daily_results, criteria)

        if not in_range_days:
            self._render_no_matching_records(
                "No calendar days fall within the selected date range and enabled weekdays."
            )
            messagebox.showinfo(
                "No Matching Days",
                "No calendar dates match the selected date range and weekday checkboxes.",
                parent=self.root,
            )
            self._status_var.set("No calendar days matched the selected filters.")
            return True

        self._current_criteria = criteria
        self._in_range_days = in_range_days
        self._in_range_day_lookup = {day.local_date: day for day in in_range_days}
        self._selected_days = selected_days
        self._day_lookup = {day.local_date: day for day in selected_days}

        if not selected_days:
            if self._selected_date not in self._in_range_day_lookup:
                self._selected_date = in_range_days[0].local_date
            self._current_summary = None
            self._daily_clickable_points = []
            self._max_tie_combo.configure(values=[])
            self._max_tie_combo_var.set("")
            self._max_tie_label.configure(text="Max Peak Date:")

            self._populate_day_selector_controls()
            self._update_excluded_days_controls()

            all_off_msg = (
                "All matching calendar days in the selected reporting period are currently turned off.\n\n"
                "Re-check 'Include Day', open 'Excluded Days...', or click 'Restore All' to include days again."
            )
            render_empty_figure(self._daily_fig, "Daily Peak Concurrent SIP Trunks", all_off_msg)
            self._daily_canvas.draw_idle()
            self._set_text_widget(self._summary_text, all_off_msg)
            self._refresh_selected_day_views()
            self._status_var.set(
                f"All {len(in_range_days)} matching day"
                f"{'s' if len(in_range_days) != 1 else ''} in this period are currently turned off."
            )
            return True

        # Keep existing selected day if still in scope (even if toggled off); otherwise pick max day
        if self._selected_date not in self._in_range_day_lookup:
            max_peak = max(day.peak_concurrency for day in selected_days)
            first_max_day = next(
                day for day in selected_days if day.peak_concurrency == max_peak
            )
            self._selected_date = first_max_day.local_date

        self._populate_day_selector_controls()
        self._update_excluded_days_controls()
        self._refresh_summary_and_charts()

        active_excluded_count = len(active_excluded_dates(criteria))
        excluded_note = f", {active_excluded_count} excluded" if active_excluded_count > 0 else ""
        total_matching_sessions = sum(day.qualifying_sessions for day in selected_days)
        if total_matching_sessions == 0:
            self._status_var.set(
                f"Report updated ({len(selected_days)} days selected{excluded_note}; 0 calls match current filters)."
            )
        else:
            self._status_var.set(
                f"Report updated: {len(selected_days)} selected day"
                f"{'s' if len(selected_days) != 1 else ''}{excluded_note}, "
                f"capacity {criteria.capacity} trunks."
            )
        return True

    def _populate_day_selector_controls(self) -> None:
        self._day_combo_values_map.clear()
        labels: list[str] = []
        selected_label = ""
        for day in self._in_range_days:
            suffix = " [Excluded]" if day.local_date in self._excluded_dates else ""
            label = (
                f"{day.local_date.isoformat()} ({day.weekday_name[:3]}) — "
                f"Peak: {day.peak_concurrency}{suffix}"
            )
            labels.append(label)
            self._day_combo_values_map[label] = day.local_date
            if day.local_date == self._selected_date:
                selected_label = label

        self._selected_day_combo.configure(values=labels)
        self._selected_day_combo_var.set(selected_label)

    def _refresh_summary_and_charts(self) -> None:
        if self._dataset is None or self._engine is None or self._current_criteria is None:
            return
        if not self._selected_days:
            return

        summary = build_period_summary(
            file_name=self._dataset.file_name,
            selected_days=self._selected_days,
            criteria=self._current_criteria,
        )
        self._current_summary = summary

        # Update Period Summary panel (remains visible as selected day changes)
        self._set_text_widget(self._summary_text, format_period_summary_text(summary))

        # Populate tied-maximum date jump selector
        self._max_tie_values_map.clear()
        max_labels: list[str] = []
        for day in summary.max_days:
            lbl = f"{day.local_date.isoformat()} ({day.weekday_name[:3]}) — Peak {day.peak_concurrency}"
            max_labels.append(lbl)
            self._max_tie_values_map[lbl] = day.local_date

        tie_count = len(summary.max_days)
        self._max_tie_label.configure(
            text=f"Max Peak Date ({tie_count} tied):" if tie_count > 1 else "Max Peak Date:"
        )
        self._max_tie_combo.configure(values=max_labels)
        if max_labels:
            self._max_tie_combo_var.set(max_labels[0])

        # Render Daily Peak Graph
        _, self._daily_clickable_points = render_daily_peak_chart(
            self._daily_fig,
            self._selected_days,
            summary.thresholds,
            selected_date=self._selected_date,
            excluded_count=len(summary.excluded_dates),
        )
        self._daily_canvas.draw_idle()

        # Render Selected-Day Details & Intraday Graph
        self._refresh_selected_day_views()

    def _refresh_selected_day_views(self) -> None:
        if (
            self._engine is None
            or self._current_criteria is None
            or self._selected_date is None
        ):
            return

        day = self._in_range_day_lookup.get(self._selected_date)
        if day is None:
            return

        is_excluded = day.local_date in self._excluded_dates
        thresholds = calculate_thresholds(self._current_criteria.capacity)
        self._set_text_widget(
            self._day_detail_text,
            format_day_detail_text(day, thresholds, is_excluded=is_excluded),
        )

        series = self._engine.get_intraday_series(
            day.local_date,
            outcome_filter=self._current_criteria.outcome_filter,
            termination_reasons=self._current_criteria.termination_reasons,
        )
        render_intraday_chart(self._intraday_fig, series, thresholds, is_excluded=is_excluded)
        self._intraday_canvas.draw_idle()

        self._selected_day_included_var.set(not is_excluded)

        # Sync dropdown label
        for label, d in self._day_combo_values_map.items():
            if d == self._selected_date:
                self._selected_day_combo_var.set(label)
                break

    def _select_day(self, target_date: date, *, switch_to_intraday: bool = False) -> None:
        if target_date not in self._in_range_day_lookup:
            return
        self._selected_date = target_date
        if self._current_summary is not None and self._selected_days:
            # Update highlight marker on Daily Peak Graph
            _, self._daily_clickable_points = render_daily_peak_chart(
                self._daily_fig,
                self._selected_days,
                self._current_summary.thresholds,
                selected_date=self._selected_date,
                excluded_count=len(self._current_summary.excluded_dates),
            )
            self._daily_canvas.draw_idle()
        self._update_excluded_days_controls()
        self._refresh_selected_day_views()
        if switch_to_intraday:
            self._notebook.select(1)

    def _on_toggle_selected_day(self) -> None:
        if (
            self._is_busy
            or self._dataset is None
            or self._engine is None
            or self._selected_date is None
        ):
            return

        target = self._selected_date
        include_day = self._selected_day_included_var.get()
        previous_excluded = set(self._excluded_dates)

        if include_day:
            self._excluded_dates.discard(target)
        else:
            self._excluded_dates.add(target)

        if not self._on_apply_report():
            self._excluded_dates = previous_excluded
            self._update_excluded_days_controls()

    def _on_restore_excluded_days(self) -> None:
        if self._is_busy or self._dataset is None or self._engine is None:
            return
        if not self._excluded_dates:
            return

        previous_excluded = set(self._excluded_dates)
        self._excluded_dates.clear()
        if not self._on_apply_report():
            self._excluded_dates = previous_excluded
            self._update_excluded_days_controls()

    def _on_open_manage_days_dialog(self) -> None:
        if self._is_busy or self._dataset is None or not self._in_range_days:
            return

        if self._manage_days_dialog is not None and self._manage_days_dialog.winfo_exists():
            self._manage_days_dialog.lift()
            self._manage_days_dialog.focus_set()
            return

        dialog = tk.Toplevel(self.root)
        dialog.title("Include / Exclude Specific Days")
        dialog.transient(self.root)
        dialog.geometry("560x500")
        dialog.minsize(480, 360)
        dialog.grab_set()
        self._manage_days_dialog = dialog

        container = ttk.Frame(dialog, padding=10)
        container.pack(fill="both", expand=True)
        container.columnconfigure(0, weight=1)
        container.rowconfigure(2, weight=1)

        ttk.Label(
            container,
            text=(
                "Click the Included column, double-click a day, or select rows and use the buttons "
                "below to turn individual days on or off. Excluded days are removed from the graph "
                "and all summary calculations."
            ),
            wraplength=530,
            justify="left",
        ).grid(row=0, column=0, sticky="ew", pady=(0, 8))

        filter_bar = ttk.Frame(container)
        filter_bar.grid(row=1, column=0, sticky="ew", pady=(0, 6))

        ttk.Label(filter_bar, text="Filter:").pack(side="left", padx=(0, 4))
        search_var = tk.StringVar(value="")
        search_entry = ttk.Entry(filter_bar, textvariable=search_var, width=18)
        search_entry.pack(side="left", padx=(0, 10))

        excluded_only_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(
            filter_bar,
            text="Show excluded only",
            variable=excluded_only_var,
        ).pack(side="left")

        counts_var = tk.StringVar(value="")
        ttk.Label(filter_bar, textvariable=counts_var, style="Header.TLabel").pack(side="right")

        tree_frame = ttk.Frame(container)
        tree_frame.grid(row=2, column=0, sticky="nsew")
        tree_frame.columnconfigure(0, weight=1)
        tree_frame.rowconfigure(0, weight=1)

        tree = ttk.Treeview(
            tree_frame,
            columns=("included", "date", "weekday", "peak", "sessions"),
            show="headings",
            selectmode="extended",
        )
        tree.heading("included", text="Included")
        tree.heading("date", text="Date")
        tree.heading("weekday", text="Weekday")
        tree.heading("peak", text="Daily Peak")
        tree.heading("sessions", text="Sessions")

        tree.column("included", width=82, anchor="center", stretch=False)
        tree.column("date", width=110, anchor="center", stretch=False)
        tree.column("weekday", width=105, anchor="w", stretch=True)
        tree.column("peak", width=95, anchor="e", stretch=False)
        tree.column("sessions", width=95, anchor="e", stretch=False)
        tree.tag_configure("excluded", foreground="#718096")

        tree.grid(row=0, column=0, sticky="nsew")
        tree_scroll = ttk.Scrollbar(tree_frame, orient="vertical", command=tree.yview)
        tree_scroll.grid(row=0, column=1, sticky="ns")
        tree.configure(yscrollcommand=tree_scroll.set)

        out_of_range_var = tk.StringVar(value="")
        out_of_range_lbl = ttk.Label(container, textvariable=out_of_range_var, style="Banner.TLabel")
        out_of_range_lbl.grid(row=3, column=0, sticky="w", pady=(6, 0))

        item_to_date: dict[str, date] = {}
        day_by_iid: dict[str, DayResult] = {}

        def _row_values_and_tags(day: DayResult) -> tuple[tuple[str, str, str, str, str], tuple[str, ...]]:
            is_excluded = day.local_date in self._excluded_dates
            status_text = "☐ Off" if is_excluded else "☑ Yes"
            values = (
                status_text,
                day.local_date.isoformat(),
                day.weekday_name,
                str(day.peak_concurrency),
                f"{day.qualifying_sessions:,}",
            )
            tags = ("excluded",) if is_excluded else ()
            return values, tags

        def _update_counts() -> None:
            excluded_in_range = sum(
                1 for d in self._in_range_days if d.local_date in self._excluded_dates
            )
            included_in_range = len(self._in_range_days) - excluded_in_range
            counts_var.set(f"{included_in_range} included, {excluded_in_range} excluded")

            outside_count = len(self._excluded_dates) - excluded_in_range
            if outside_count > 0:
                out_of_range_var.set(
                    f"Note: {outside_count} additional excluded date"
                    f"{'s are' if outside_count != 1 else ' is'} outside the current date/weekday filter."
                )
            else:
                out_of_range_var.set("")

        def _populate_tree() -> None:
            selected_dates = {item_to_date[iid] for iid in tree.selection() if iid in item_to_date}
            tree.delete(*tree.get_children())
            item_to_date.clear()
            day_by_iid.clear()

            query = search_var.get().strip().lower()
            only_excluded = excluded_only_var.get()

            to_reselect: list[str] = []
            for day in self._in_range_days:
                is_excluded = day.local_date in self._excluded_dates
                if only_excluded and not is_excluded:
                    continue
                if query:
                    haystack = f"{day.local_date.isoformat()} {day.weekday_name.lower()}"
                    if query not in haystack:
                        continue
                iid = day.local_date.isoformat()
                values, tags = _row_values_and_tags(day)
                tree.insert("", "end", iid=iid, values=values, tags=tags)
                item_to_date[iid] = day.local_date
                day_by_iid[iid] = day
                if day.local_date in selected_dates:
                    to_reselect.append(iid)

            if to_reselect:
                tree.selection_set(to_reselect)
            _update_counts()

        def _apply_day_changes(target_iids: tuple[str, ...] | list[str], mode: str) -> None:
            if not target_iids:
                return
            previous_excluded = set(self._excluded_dates)
            for iid in target_iids:
                target_date = item_to_date.get(iid)
                if target_date is None:
                    continue
                if mode == "toggle":
                    if target_date in self._excluded_dates:
                        self._excluded_dates.discard(target_date)
                    else:
                        self._excluded_dates.add(target_date)
                elif mode == "exclude":
                    self._excluded_dates.add(target_date)
                elif mode == "include":
                    self._excluded_dates.discard(target_date)

            if not self._on_apply_report():
                self._excluded_dates = previous_excluded
                self._update_excluded_days_controls()
                return

            if excluded_only_var.get():
                _populate_tree()
            else:
                for iid in target_iids:
                    day = day_by_iid.get(iid)
                    if day is not None and tree.exists(iid):
                        values, tags = _row_values_and_tags(day)
                        tree.item(iid, values=values, tags=tags)
                _update_counts()

        def _on_tree_click(event: tk.Event[Any]) -> str | None:
            region = tree.identify_region(event.x, event.y)
            col = tree.identify_column(event.x)
            iid = tree.identify_row(event.y)
            if region == "cell" and col == "#1" and iid:
                _apply_day_changes([iid], "toggle")
                return "break"
            return None

        def _on_tree_double_click(event: tk.Event[Any]) -> str | None:
            iid = tree.identify_row(event.y)
            if iid:
                _apply_day_changes([iid], "toggle")
                return "break"
            return None

        def _on_include_all() -> None:
            if not self._excluded_dates:
                return
            previous_excluded = set(self._excluded_dates)
            self._excluded_dates.clear()
            if not self._on_apply_report():
                self._excluded_dates = previous_excluded
                self._update_excluded_days_controls()
                return
            _populate_tree()

        def _close_dialog() -> None:
            if dialog.winfo_exists():
                dialog.destroy()
            self._manage_days_dialog = None

        tree.bind("<Button-1>", _on_tree_click)
        tree.bind("<Double-1>", _on_tree_double_click)
        tree.bind("<space>", lambda _e: (_apply_day_changes(tree.selection(), "toggle"), "break")[1])
        tree.bind("<Return>", lambda _e: (_apply_day_changes(tree.selection(), "toggle"), "break")[1])

        search_var.trace_add("write", lambda *_args: _populate_tree())
        excluded_only_var.trace_add("write", lambda *_args: _populate_tree())

        btn_bar = ttk.Frame(container)
        btn_bar.grid(row=4, column=0, sticky="ew", pady=(10, 0))

        ttk.Button(
            btn_bar,
            text="Turn Off Selected",
            command=lambda: _apply_day_changes(tree.selection(), "exclude"),
        ).pack(side="left", padx=(0, 4))
        ttk.Button(
            btn_bar,
            text="Turn On Selected",
            command=lambda: _apply_day_changes(tree.selection(), "include"),
        ).pack(side="left", padx=(0, 4))
        ttk.Button(
            btn_bar,
            text="Toggle Selected",
            command=lambda: _apply_day_changes(tree.selection(), "toggle"),
        ).pack(side="left")

        ttk.Button(btn_bar, text="Close", style="Primary.TButton", command=_close_dialog).pack(
            side="right"
        )
        ttk.Button(btn_bar, text="Include All Days", command=_on_include_all).pack(
            side="right", padx=(0, 6)
        )

        _populate_tree()
        dialog.protocol("WM_DELETE_WINDOW", _close_dialog)
        dialog.bind("<Escape>", lambda _e: _close_dialog())
        search_entry.focus_set()

    def _on_day_combo_selected(self, _event: tk.Event[Any]) -> None:
        chosen = self._day_combo_values_map.get(self._selected_day_combo_var.get())
        if chosen is not None:
            self._select_day(chosen)

    def _on_max_tie_selected(self, _event: tk.Event[Any]) -> None:
        chosen = self._max_tie_values_map.get(self._max_tie_combo_var.get())
        if chosen is not None:
            self._select_day(chosen)

    def _on_daily_chart_click(self, event: Any) -> None:
        # Ignore clicks outside plot area or while zoom/pan tool is active
        if event.inaxes is None or event.xdata is None or event.button != 1:
            return
        if getattr(self._daily_toolbar, "mode", ""):
            return
        if not self._daily_clickable_points:
            return

        nearest_x, nearest_date = min(
            self._daily_clickable_points,
            key=lambda item: abs(item[0] - float(event.xdata)),
        )
        # Only select if click is reasonably close to a day bar/point
        if abs(nearest_x - float(event.xdata)) <= max(1.0, len(self._daily_clickable_points) * 0.03):
            self._select_day(nearest_date)

    def _render_no_matching_records(self, message: str) -> None:
        self._in_range_days = ()
        self._in_range_day_lookup = {}
        self._selected_days = ()
        self._day_lookup = {}
        self._selected_date = None
        self._current_summary = None
        self._daily_clickable_points = []
        self._selected_day_combo.configure(values=[])
        self._selected_day_combo_var.set("")
        self._max_tie_combo.configure(values=[])
        self._max_tie_combo_var.set("")
        self._update_excluded_days_controls()

        render_empty_figure(self._daily_fig, "Daily Peak Concurrent SIP Trunks", message)
        self._daily_canvas.draw_idle()
        render_empty_figure(self._intraday_fig, "Selected-Day Intraday Concurrency", message)
        self._intraday_canvas.draw_idle()
        self._set_text_widget(self._summary_text, message)
        self._set_text_widget(self._day_detail_text, "No calendar day available.")

    # ------------------------------------------------------------------
    # Global Tkinter Error Boundary
    # ------------------------------------------------------------------

    def _handle_tk_exception(
        self,
        exc_type: type[BaseException],
        exc_value: BaseException,
        exc_tb: Any,
    ) -> None:
        LOGGER.error("Unhandled GUI exception", exc_info=(exc_type, exc_value, exc_tb))
        messagebox.showerror(
            "Unexpected Error",
            format_user_error(
                "An unexpected error occurred while updating the interface.",
                str(exc_value),
            ),
            parent=self.root,
        )

# (fermion)~$ echo 'Dream of electric sheep.'
