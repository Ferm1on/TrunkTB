# TrunkTB — User Manual

**TrunkTB** is a Windows desktop application for analyzing historical AudioCodes SBC call-log CSV exports. It measures exact concurrent provider-facing SIP trunk usage in Eastern Time (`America/New_York`), compares daily peaks against your configured trunk capacity (80%, 95%, and 100% thresholds), and plots both multi-day peak trends and exact intraday step charts.

---

## Python & Third-Party Dependencies

The application targets **Python 3.15.2+** on Windows with **Tkinter** (`tcl/tk`, included by default in the standard Windows Python installer).

### Dependencies Not Included in the Python Standard Library

| Package | Version | Purpose |
| :--- | :--- | :--- |
| **`matplotlib`** | `>= 3.11.2` | Renders the embedded Daily Peak and Selected-Day Intraday concurrency charts inside the GUI. *(Installing via `pip` automatically pulls in Matplotlib's own sub-dependencies such as `numpy` and `pillow`.)* |
| **`tzdata`** | `>= 2025.1` | Supplies the IANA time-zone database required by Python's built-in `zoneinfo` module on Windows for `America/New_York` Eastern Time and Daylight Saving Time rules. |

*Optional build dependency:* **`setuptools >= 68.0`** is only needed if installing the package via `pip install .` using `pyproject.toml`.

All other modules used by the application (`tkinter`, `csv`, `datetime`, `zoneinfo`, `calendar`, `statistics`, `logging`, `threading`, `unittest`, etc.) are part of the standard Python installation.

---

## Installation & Launch

1. **(Recommended) Create and activate a virtual environment:**
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   ```
2. **Install third-party dependencies:**
   ```powershell
   pip install -r requirements.txt
   ```
3. **Launch the application:**
   ```powershell
   python TrunkTB.py
   ```
   You can also run it as a module (`python -m trunktb`), or install it locally with `pip install .` and launch it via `TrunkTB`.

---

## Input CSV Requirements

The application reads UTF-8 CSV exports from an AudioCodes SBC (from local or network drives).

### Required Columns
Headers are matched by exact name after trimming whitespace:

`Session ID`, `Caller`, `Callee`, `Start Time`, `End Time`, `Status`, `Caller Call Id`, `Callee Call Id`

*(Optional: `Termination Reason` is used if present to populate the Termination Reason filter.)*

### How Provider Calls Are Identified
To exclude internal SBC traffic (e.g., CUCM ↔ SBC or Teams ↔ SBC), a record counts as a provider-facing PSTN trunk session only when **both** of the following match (case-insensitive, exact match after the final `@`):

1. `Caller` **or** `Callee` matches a configured **Provider SIP Domain** (default: `ims.rr.com`).
2. `Caller Call Id` **or** `Callee Call Id` matches a configured **Provider Signaling Host** (default: `10.10.1.40`).

### Time Zones & Data Handling
- `Start Time` and `End Time` must include explicit UTC offsets (e.g., `+0000`) and are converted to **Eastern Time** (`America/New_York`), properly handling 23-hour and 25-hour DST days and calls crossing midnight.
- Exact duplicate provider records (`Session ID`, `Start Time`, `End Time`), non-provider legs, and malformed rows are excluded automatically and summarized in the diagnostics strip.
- Qualifying zero-duration calls (`Start Time == End Time`) are tracked in diagnostics but excluded from active concurrency counts.

---

## Using the Application

### 1. Load Data
Click **Select CSV...** in the top-left corner and choose your call export. Once loaded, the available Eastern Time date range and import summary appear at the top, and the full date range is analyzed automatically.

### 2. Filter the Reporting Period & Capacity
- **Start Date / End Date (ET):** Type dates in `YYYY-MM-DD` format or click **`...`** to pick from the popup calendar.
- **SIP Trunk Capacity:** Enter your trunk count (default `50`) and click **Update Capacity** to recalculate the 80%, 95%, and 100% thresholds immediately without rereading the CSV.
- **Call Outcome:** Filter by `All`, `Successful`, or `Failed`.
- **Weekdays:** Check or uncheck individual days of the week, or use the quick buttons (**Select All Days**, **Weekdays Only**, **Weekends Only**, **Clear All**).
- Click **Apply / Refresh Report** to update the report after changing dates or weekday selections.

### 3. Turn Off / On Individual Calendar Days
Just like toggling weekdays, you can exclude specific dates (such as holidays, outages, or anomalous spikes) from both the graph and all period calculations:

- **Quick Toggle:** Click a day on the **Daily Peak Graph** (or choose it in **Selected Day** / **Max Peak Date**) and uncheck **Include Day**. The day is immediately removed from the graph and summary calculations, and remains selected with `[Excluded]` so you can re-check it at any time.
- **Manage Multiple Days:** Click **Excluded Days (N)...** to open a searchable checklist of all days in the active reporting period. Click the **Included** column, double-click a row, press `Space`, or select multiple rows and use **Turn Off Selected** / **Turn On Selected**. Use **Show excluded only** to review turned-off days.
- **Restore All:** Click **Restore All** to re-enable all excluded days in one click.

### 4. Inspect Graphs & Reports
- **Daily Peak Graph:** Displays daily peak concurrent sessions color-coded by utilization band (`< 80%`, `80%–<95%`, `95%–<100%`, `At 100%`, `Over Capacity`) with horizontal threshold reference lines. Click any bar/point to inspect that day.
- **Selected-Day Intraday Graph:** Switch to this tab to view the exact event-based step chart of active trunks across the selected day, with over-capacity intervals shaded in red.
- **Period Summary Report (bottom left):** Shows reporting context, max/mean/median/min daily peaks, remaining or over-capacity trunks, and mutually exclusive + cumulative threshold day counts.
- **Selected-Day Details (bottom right):** Shows peak time, session counts, and the exact peak concurrency time periods for the selected day.

### 5. Advanced Settings
Click **Advanced Settings ▸** in the top-right corner to expand:
- **Provider Identifiers:** Enter one or more comma-separated SIP domains and signaling hosts, then click **Apply & Reload CSV** (or **Reset Defaults** to restore `ims.rr.com` and `10.10.1.40`).
- **Termination Reason Filter:** Uncheck **All termination reasons** to filter by one or more specific termination reasons.
- **Import Diagnostics:** View detailed counts of read, qualifying, excluded, duplicate, zero-duration, and invalid rows.

---

## Troubleshooting & Testing

- **Diagnostic Logs:** Application logs are written to `%LOCALAPPDATA%\TrunkTB\logs\trunktb.log` (or `./logs/` if `%LOCALAPPDATA%` is unavailable).
- **No Qualifying Records Found:** Check that your CSV's SIP domain and signaling host match the values configured under **Advanced Settings**.
- **Run Automated Tests:**
  ```powershell
  python -m unittest discover -s tests -v
  ```

---

## License

Copyright (C) 2026 Michael Rodrigues da Cunha

TrunkTB is free software: you can redistribute it and/or modify it under the terms of the **GNU General Public License v3.0** (or any later version) as published by the Free Software Foundation. See [LICENSE.md](LICENSE.md) for the full text.

TrunkTB is distributed in the hope that it will be useful, **but WITHOUT ANY WARRANTY**; without even the implied warranty of MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. Use at your own risk.

<!-- (fermion)~$ echo 'Dream of electric sheep.' -->
