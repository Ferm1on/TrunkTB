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

"""Lightweight pure-Tkinter date entry and calendar popup selector."""

from __future__ import annotations

import calendar
import tkinter as tk
from collections.abc import Callable
from datetime import date
from tkinter import ttk


class DateSelector(ttk.Frame):
    """A validated YYYY-MM-DD entry paired with a stdlib calendar popup."""

    def __init__(
        self,
        master: tk.Misc,
        *,
        on_change: Callable[[date], None] | None = None,
        width: int = 12,
    ) -> None:
        super().__init__(master)
        self._on_change = on_change
        self._min_date: date | None = None
        self._max_date: date | None = None
        self._popup: tk.Toplevel | None = None

        self._var = tk.StringVar(value="")
        self._entry = ttk.Entry(self, textvariable=self._var, width=width)
        self._entry.pack(side="left")

        self._button = ttk.Button(
            self,
            text="...",
            width=3,
            command=self._open_calendar_popup,
        )
        self._button.pack(side="left", padx=(2, 0))

    @property
    def entry(self) -> ttk.Entry:
        """Expose underlying Entry for key bindings."""
        return self._entry

    def get_text(self) -> str:
        """Return the raw text entered in the date field."""
        return self._var.get().strip()

    def set_date(self, value: date | None) -> None:
        """Display a date formatted as YYYY-MM-DD (or clear when None)."""
        self._var.set(value.isoformat() if value is not None else "")

    def set_bounds(self, min_date: date | None, max_date: date | None) -> None:
        """Set optional inclusive calendar bounds for popup date highlighting."""
        self._min_date = min_date
        self._max_date = max_date

    def set_enabled(self, enabled: bool) -> None:
        """Enable or disable user interaction."""
        state = "normal" if enabled else "disabled"
        self._entry.configure(state=state)
        self._button.configure(state=state)

    def parse_date(self, field_label: str = "Date") -> date:
        """Parse and return the entered YYYY-MM-DD date or raise ValueError."""
        text = self.get_text()
        if not text:
            raise ValueError(f"{field_label} cannot be blank. Use YYYY-MM-DD format.")
        try:
            return date.fromisoformat(text)
        except ValueError as exc:
            raise ValueError(
                f"{field_label} ({text!r}) is not a valid date. Use YYYY-MM-DD format (e.g. 2026-11-13)."
            ) from exc

    def _open_calendar_popup(self) -> None:
        if self._popup is not None and self._popup.winfo_exists():
            self._popup.destroy()
            self._popup = None
            return

        try:
            current = self.parse_date()
        except ValueError:
            current = self._min_date or date.today()

        popup = tk.Toplevel(self)
        popup.title("Select Date")
        popup.transient(self.winfo_toplevel())
        popup.resizable(False, False)
        self._popup = popup

        # Position near the date entry
        x = self._entry.winfo_rootx()
        y = self._entry.winfo_rooty() + self._entry.winfo_height() + 2
        popup.geometry(f"+{x}+{y}")

        view_state = {"year": current.year, "month": current.month}

        nav_frame = ttk.Frame(popup, padding=(6, 6, 6, 0))
        nav_frame.pack(fill="x")
        nav_frame.columnconfigure(1, weight=1)

        header_label = ttk.Label(nav_frame, font=("Segoe UI", 10, "bold"), anchor="center")
        grid_frame = ttk.Frame(popup, padding=6)

        def shift_month(delta: int) -> None:
            month = view_state["month"] + delta
            year = view_state["year"]
            if month < 1:
                month = 12
                year -= 1
            elif month > 12:
                month = 1
                year += 1
            view_state["year"] = year
            view_state["month"] = month
            render_month()

        ttk.Button(nav_frame, text="<", width=3, command=lambda: shift_month(-1)).grid(
            row=0, column=0, sticky="w"
        )
        header_label.grid(row=0, column=1, sticky="ew", padx=6)
        ttk.Button(nav_frame, text=">", width=3, command=lambda: shift_month(1)).grid(
            row=0, column=2, sticky="e"
        )

        grid_frame.pack(fill="both", expand=True)

        cal = calendar.Calendar(firstweekday=6)  # Sunday first

        def select_day(chosen: date) -> None:
            self.set_date(chosen)
            if self._popup is not None and self._popup.winfo_exists():
                self._popup.destroy()
                self._popup = None
            if self._on_change is not None:
                self._on_change(chosen)

        def render_month() -> None:
            for child in grid_frame.winfo_children():
                child.destroy()

            year = view_state["year"]
            month = view_state["month"]
            header_label.configure(text=f"{calendar.month_name[month]} {year}")

            for col_idx, day_abbr in enumerate(("Su", "Mo", "Tu", "We", "Th", "Fr", "Sa")):
                ttk.Label(
                    grid_frame,
                    text=day_abbr,
                    width=4,
                    anchor="center",
                    font=("Segoe UI", 8, "bold"),
                ).grid(row=0, column=col_idx, pady=(0, 4))

            weeks = cal.monthdatescalendar(year, month)
            for row_idx, week in enumerate(weeks, start=1):
                for col_idx, day_obj in enumerate(week):
                    in_month = day_obj.month == month
                    in_bounds = (
                        (self._min_date is None or day_obj >= self._min_date)
                        and (self._max_date is None or day_obj <= self._max_date)
                    )
                    is_selected = day_obj == current

                    btn = tk.Button(
                        grid_frame,
                        text=str(day_obj.day),
                        width=3,
                        relief="solid" if is_selected else "flat",
                        bd=1 if is_selected else 0,
                        bg="#2b6cb0" if is_selected else ("#ffffff" if in_month else "#f7fafc"),
                        fg="#ffffff" if is_selected else ("#1a202c" if (in_month and in_bounds) else "#a0aec0"),
                        state="normal" if in_bounds else "disabled",
                        command=lambda d=day_obj: select_day(d),
                    )
                    btn.grid(row=row_idx, column=col_idx, padx=1, pady=1)

        render_month()
        popup.bind("<Escape>", lambda _e: popup.destroy())
        popup.focus_set()

# (fermion)~$ echo 'Dream of electric sheep.'
