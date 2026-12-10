# TrunkTB — Implementation Plan

**Target Environment:** Windows 11 Desktop Application · Python **3.15.2**  
**Source Specification:** [`TrunkTB_Requirements.md`](TrunkTB_Requirements.md)  
**Status:** Architecture & Planning (no application code written; no packages installed)

---

## 1. Core Architecture & Project Structure

### 1.1 Architectural Overview

The application follows a **strictly layered, GUI-independent architecture** designed for accuracy, maintainability, testability, and smooth responsiveness on large AudioCodes SBC CSV exports (31 MB / 77,454+ records and larger):

```text
┌─────────────────────────────────────────────────────────────────────────┐
│                        Presentation Layer (GUI)                         │
│   main.py · gui.py (Tkinter/ttk) · date_picker.py · charts.py (MPL)     │
│   • Single responsive window, non-blocking worker queue (root.after)    │
│   • Validates inputs & renders concise errors (never raw tracebacks)    │
└───────────────────────────────────┬─────────────────────────────────────┘
                                    │ immutable snapshots / filter requests
┌───────────────────────────────────▼─────────────────────────────────────┐
│                    Application & Analytics Layer                        │
│   concurrency.py · report_models.py · settings.py                       │
│   • Midnight-splitting & O(N log N) event-sweep concurrency engine      │
│   • Caches base daily peaks; recalculates capacity/thresholds in O(D)   │
│   • Computes period stats (max/mean/median/min/ties) & threshold tiers  │
└───────────────────────────────────┬─────────────────────────────────────┘
                                    │ compact CallRecord objects + diagnostics
┌───────────────────────────────────▼─────────────────────────────────────┐
│                    Data Ingestion & Normalization                       │
│   csv_loader.py · provider_filter.py · time_utils.py · logging_config.py│
│   • Streaming csv.reader (UTF-8-SIG safe), header validation            │
│   • Timezone-aware parsing -> America/New_York (zoneinfo + tzdata)      │
│   • Exact post-@ provider matching & (Session ID, Start, End) dedup     │
└─────────────────────────────────────────────────────────────────────────┘
```

### 1.2 Key Architectural Design Decisions

1. **Strict Logic / UI Separation:**
   - All CSV parsing, timezone conversion, provider matching, event-sweep concurrency calculations, filtering, and statistical aggregation live in pure Python modules with zero dependency on `tkinter` or `matplotlib`.
   - Every calculation module can be unit-tested headlessly and reused without instantiating a GUI.

2. **Streaming Ingestion & Compact Memory Footprint:**
   - `csv_loader.py` reads rows sequentially using `csv.reader` (resolving column indices once after stripping whitespace) rather than loading entire raw CSV tables or unused columns into memory.
   - Only qualifying provider-facing records are retained in memory as compact, immutable `@dataclass(slots=True, frozen=True)` objects (`CallRecord`), storing only the fields required for filtering, reporting, and graphing (`start_et`, `end_et`, `status`, `termination_reason`, `is_zero_duration`).
   - Exact duplicates sharing `(Session ID, Start Time, End Time)` are dropped during ingestion and counted in `ImportDiagnostics`.

3. **Timezone & DST Correctness (`America/New_York`):**
   - All timestamps are parsed as timezone-aware `datetime` objects (honoring `+0000` or any explicit UTC offset; naive timestamps are rejected as invalid).
   - Conversion uses Python's `zoneinfo.ZoneInfo("America/New_York")` backed by `tzdata` on Windows — never hardcoded `-4`/`-5` offsets.
   - Local calendar days run from `00:00:00` to immediately before the next day's `00:00:00` in Eastern Time, correctly handling 23-hour Spring-forward and 25-hour Fall-back DST transition days.

4. **Exact Event-Sweep Concurrency Engine ($O(N \log N)$):**
   - Trunk occupancy uses half-open intervals `[Start Time, End Time)` (never `Connect Time`; blank `Connect Time` never disqualifies a record).
   - Zero-duration records (`Start == End`) are excluded from concurrency events but retained in global and per-day diagnostics; invalid intervals (`End < Start`) increment the invalid-interval diagnostic counter and are skipped.
   - Calls crossing local midnight are split cleanly at Eastern Time midnight boundaries so each spanned calendar day accurately reflects the active session without double-counting at any instant.
   - Within the sweep, events are sorted by `(utc_timestamp, delta)` where end events (`-1`) sort strictly before start events (`+1`) at identical timestamps, ensuring adjacent calls (`10:00–10:05` and `10:05–10:10`) produce concurrency `1`, not `2`.
   - Every calendar date in the selected range receives a `DayResult` (including `0` for empty days), preserving peak count, first local peak timestamp, all tied peak periods with durations, and exact step-plot points for the intraday chart.

5. **Tiered Caching for Instant UI Responsiveness:**
   - **CSV Load / Provider Identifier Change** → runs streaming parse + base event sweep in a background thread (`threading.Thread` + `queue.Queue` + `root.after` polling).
   - **Call Outcome or Termination-Reason Filter Change** → recomputes daily peaks from in-memory `CallRecord` objects (no CSV reread).
   - **Date Range or Weekday Filter Change** → slices cached `DayResult` records and recomputes period summary statistics in milliseconds.
   - **SIP Trunk Capacity Change** → re-evaluates threshold counts, summary percentages, selected-day status, and chart reference lines immediately (no CSV reread, no event sweep).

6. **Exact Integer Threshold Math & Mutually Exclusive Classification:**
   - Ceiling thresholds are computed with exact integer arithmetic to prevent floating-point rounding drift:
     - `threshold_80 = (capacity * 80 + 99) // 100`
     - `threshold_95 = (capacity * 95 + 99) // 100`
     - `threshold_100 = capacity`
   - Classification evaluates from highest severity downward (`> capacity` → `== capacity` → `>= threshold_95` → `>= threshold_80` → `< threshold_80`), guaranteeing mutually exclusive categories even for very small configured capacities.

7. **Responsive Single-Window Desktop Layout:**
   - **Top Control Area:** CSV selector, file/date-range metadata, validated Start/End date controls, integer Capacity field, Call Outcome selector, Mon–Sun checkboxes + preset buttons (`Select All Days`, `Weekdays Only`, `Weekends Only`, `Clear All`), Refresh/Apply button, and a collapsible **Advanced Settings** drawer (editable multi-value Provider SIP Domains & Signaling Hosts, multi-select Termination Reason filter, and detailed Import Diagnostics).
   - **Upper Reporting Area:** `ttk.Notebook` with **Daily Peak Graph** (default tab) and **Selected-Day Intraday Graph** (second tab), synchronized with a Selected Date control and click-to-select points on the daily graph.
   - **Bottom Report Area:** Persistent side-by-side panels showing the **Selected-Period Summary Report** (remains visible as selected day changes, including selector links when Max/Min ties span multiple dates) and **Current Selected-Day Details**.
   - **Status Bar & Logging:** Live progress bar/status text for background jobs; concise error banners/dialogs for the user while technical diagnostics and exceptions write to a rotating local log file.

---

### 1.3 Proposed Folder & File Structure

Aligned with Section 20 of the specification, organized as a standard installable/runnable Python package with top-level project configuration and separated automated tests:

```text
Trunk Analyzer/
├── IMPLEMENTATION_PLAN.md              # This architectural & phased implementation plan
├── TrunkTB_Requirements.md             # Requirements specification
├── pyproject.toml                      # Project metadata, Python >=3.15.2 constraint, tool/test config
├── requirements.txt                    # Explicit runtime third-party dependencies for pip review
├── TrunkTB.py                          # Convenience entry script for double-click / CLI launch
│
├── trunktb/                            # Main application package
│   ├── __init__.py                     # Package version and metadata
│   ├── __main__.py                     # Allows launching via `python -m trunktb`
│   ├── main.py                         # Application bootstrap (logging init, Tk root, App startup)
│   ├── settings.py                     # Constants (CSV columns, default capacity=50, providers, TZ) & config models
│   ├── logging_config.py               # Rotating file logger setup & safe GUI/thread error logging
│   ├── time_utils.py                   # Aware timestamp parsing, America/New_York conversion, DST-safe day boundaries
│   ├── provider_filter.py              # Exact case-insensitive post-@ domain & signaling host matching
│   ├── csv_loader.py                   # Streaming CSV reader, header validation, dedup, diagnostics, CallRecord builder
│   ├── concurrency.py                  # Half-open [start, end) splitting, event sweep, daily peaks & intraday steps
│   ├── report_models.py                # Dataclasses, filtering, ceiling thresholds, period & selected-day summaries
│   ├── charts.py                       # Matplotlib OO figures for Daily Peak Graph & Selected-Day Intraday Step Graph
│   ├── date_picker.py                  # Lightweight pure-Tkinter/ttk date entry + stdlib calendar popup widget
│   └── gui.py                          # Main Tkinter/ttk window, layout, background worker orchestration, event wiring
│
└── tests/                              # Automated unit & integration test suite (headless)
    ├── __init__.py
    ├── test_provider_filter.py         # Exact post-@ matching, case-insensitivity, partial-domain rejection, multi-host
    ├── test_time_conversion.py         # +0000 parsing, EST/EDT, Spring-forward & Fall-back DST transitions, bad timestamps
    ├── test_csv_loader.py              # Missing columns, whitespace/BOM, dedup, zero-duration, End<Start, malformed rows
    ├── test_concurrency.py             # Overlaps, adjacent calls, zero-duration, cross-midnight, peak periods & steps
    ├── test_daily_peaks.py             # Empty/zero days, thresholds (50 & 40), mutually exclusive buckets, mean/median/ties
    └── test_filters.py                 # Date range, weekday exclusions (e.g., Tuesdays), outcome & termination filters
```

> **Note on additions beyond Section 20's baseline list:**
> - `time_utils.py` isolates timezone/DST parsing and midnight boundary logic cleanly so `csv_loader.py` and `concurrency.py` stay small and focused.
> - `date_picker.py` provides a reliable Windows date-selection control using only Python's standard library (`tkinter`/`ttk` + `calendar`), avoiding extra third-party GUI dependencies like `tkcalendar`.
> - `test_csv_loader.py` adds dedicated automated coverage for CSV schema validation, deduplication, and malformed-record handling alongside the five test modules named in Section 20.

---

## 2. Phased Implementation Plan

### Phase 1: Project Skeleton, Environment Verification & Core Models
**Goal:** Establish a clean, runnable package layout, verify Python 3.15.2 compatibility of approved dependencies, and define shared data contracts.

- Confirm local Python **3.15.2** environment and install approved third-party dependencies in a dedicated virtual environment (only after your approval).
- Create project scaffolding (`pyproject.toml`, `requirements.txt`, `TrunkTB.py`, `trunktb/`, `tests/`).
- Implement `settings.py`:
  - Constants for required & optional CSV column names, default trunk capacity (`50`), default provider SIP domain (`ims.rr.com`), default signaling host (`10.10.1.40`), target timezone (`America/New_York`), and threshold percentages (`80`, `95`, `100`).
  - Immutable configuration models (`ProviderConfig`, `FilterCriteria`, `AppSettings`).
- Implement `logging_config.py`:
  - Rotating local log file under `%LOCALAPPDATA%\TrunkTB\logs\` (with local fallback), structured timestamps, and helpers that log full tracebacks to disk while returning concise messages for the GUI.
- Define core immutable dataclasses in `report_models.py` (`CallRecord`, `ImportDiagnostics`, `PeakPeriod`, `DayResult`, `IntradaySeries`, `ThresholdSummary`, `PeriodSummary`).
- **Exit Criteria:** Package imports cleanly under Python 3.15.2; `ZoneInfo("America/New_York")` resolves correctly; Matplotlib `TkAgg` backend initializes without error.

---

### Phase 2: Time-Zone Engine, Provider Filtering & Streaming CSV Loader
**Goal:** Build and thoroughly test the data-ingestion pipeline from raw CSV files to normalized, deduplicated, timezone-aware `CallRecord` collections and complete import diagnostics.

- Implement `time_utils.py`:
  - Parse timestamps containing explicit timezone offsets (such as `+0000` / ISO-8601 offsets); reject missing or naive timestamps cleanly.
  - Convert all timestamps to `America/New_York` using `zoneinfo`.
  - Provide DST-safe Eastern Time local day start/end boundary helpers.
- Implement `provider_filter.py`:
  - Extract exact trimmed, lowercased domain/host following the final `@`.
  - Match records only when (`Caller` OR `Callee` matches a configured provider SIP domain) **AND** (`Caller Call Id` OR `Callee Call Id` matches a configured provider signaling host).
  - Support multiple configured domains and hosts cleanly.
- Implement `csv_loader.py`:
  - Stream CSV files line-by-line (`utf-8-sig` handling, clear errors for unreadable/corrupt/empty files).
  - Normalize headers by stripping leading/trailing whitespace; halt immediately with a clear list of missing columns if any of the 8 required columns are absent.
  - Track and populate all diagnostic metrics: total records read, qualifying provider-facing records, non-provider excluded, exact duplicates excluded (`Session ID`, `Start Time`, `End Time`), zero-duration qualifying records excluded from concurrency, invalid/missing timestamps excluded, invalid intervals (`End < Start`) excluded, and unrecognized `Status` values.
  - Collect distinct `Termination Reason` values and earliest/latest local calendar dates present.
  - Support an optional progress callback (bytes read / total file size) and cooperative cancellation flag for UI responsiveness.
- Write unit tests in `tests/test_time_conversion.py`, `tests/test_provider_filter.py`, and `tests/test_csv_loader.py`.
- **Exit Criteria:** All ingestion, timezone/DST, and provider-filtering tests pass; loader handles malformed rows gracefully without aborting valid data.

---

### Phase 3: Concurrency Sweep Engine, Filtering & Statistical Reporting
**Goal:** Implement exact concurrency calculations, all reporting filters, capacity-threshold categorization, and summary statistics, verified against every scenario in Section 21.

- Implement `concurrency.py`:
  - Clip half-open `[Start Time, End Time)` intervals across Eastern Time calendar-day boundaries so cross-midnight calls contribute to every spanned day without double-counting.
  - Execute the $O(N \log N)$ event sweep sorting equal timestamps with end (`-1`) before start (`+1`).
  - Record for every calendar day (including zero-use days with peak `0`): daily peak concurrent trunks, first local timestamp reached, all peak intervals & durations, per-day session counts (qualifying, successful, failed, zero-duration excluded), and on-demand exact step-plot coordinates for any selected date.
  - Cache base daily concurrency results keyed by call-level filter state (`Call Outcome` + `Termination Reason` selection).
- Complete `report_models.py`:
  - Apply reporting-period date-range validation/filtering (inclusive, within available CSV bounds) and weekday filtering (Mon–Sun; reject empty selection cleanly).
  - Apply `Call Outcome` (`All`, `Successful`, `Failed`) and multi-select `Termination Reason` filtering.
  - Validate integer capacity (`>= 1`) and compute exact ceiling thresholds (`80%`, `95%`, `100%`), mutually exclusive 5-bucket classifications, and cumulative counts/percentages.
  - Compute `PeriodSummary`: reporting context, Maximum (with percentage, remaining/over trunks, first local time, and full list of tied dates), arithmetic Mean of daily peaks, Median of daily peaks, Minimum (with tied dates), and formatted number/date helpers.
- Write unit tests in `tests/test_concurrency.py`, `tests/test_daily_peaks.py`, and `tests/test_filters.py` covering all 11 mandatory scenarios in Section 21 (21.1–21.11) plus edge cases (multi-day ties, DST day lengths, capacity = 1, unrecognized statuses).
- **Exit Criteria:** 100% of unit tests pass; capacity-only recalculation executes without touching raw CSV records or rerunning the event sweep.

---

### Phase 4: Matplotlib Chart Components
**Goal:** Build clean, interactive, publication-readable Matplotlib figures decoupled from Tkinter layout code.

- Implement `charts.py`:
  - **Daily Peak Graph:**
    - Plots one point/bar per selected calendar day (including `0`-peak days), respecting all active filters.
    - Visually highlights threshold tiers and makes over-capacity days unmistakable.
    - Draws labeled horizontal reference lines for `80%`, `95%`, and `100%` capacity (showing percentage and whole-number trunk count).
    - Automatically scales date axis ticks (`AutoDateLocator` / concise formatting) for multi-month or multi-year spans without omitting data points.
    - Supports direct mouse click selection of any day, invoking a callback to update the selected-day detail and intraday graph.
  - **Selected-Day Intraday Graph:**
    - Renders an exact step graph (`where="post"`) from actual start/end event timestamps across `12:00 AM`–`12:00 AM` Eastern Time (no 1-minute averaging or resampling).
    - Displays selected date title, daily peak value, first peak timestamp marker/callout, `80%` / `95%` / `100%` reference lines, and shaded highlighting over any intervals exceeding capacity.
    - Handles Fall-back DST transitions cleanly without backward-looping lines.
    - Handles zero-call days with a flat zero baseline and clear informational message.
  - Provide fast reference-line / style update methods when only configured capacity changes.
- **Exit Criteria:** Both charts render accurately across edge cases (single day, 365+ days, empty day, over-capacity day, DST transition day) and expose clean click-selection hooks.

---

### Phase 5: Windows Desktop GUI, Threading & Error Handling
**Goal:** Assemble the complete Tkinter/ttk Windows 11 desktop interface with non-blocking file loading and seamless interactive filtering.

- Implement `date_picker.py`:
  - Validated `YYYY-MM-DD` date entry paired with a lightweight pure-Tkinter calendar popup constrained to the imported CSV's available local date range.
- Implement `gui.py` and `main.py`:
  - **Top Control Area:** Select CSV dialog (supporting local and network paths), loaded file name, available Eastern Time date range, Start/End date controls, validated integer Capacity input (`50` default), Call Outcome selector (`All` default), Mon–Sun weekday checkboxes + `Select All Days`, `Weekdays Only`, `Weekends Only`, `Clear All` buttons, Apply/Refresh button, and collapsible **Advanced Settings** section (editable Provider SIP Domains & Signaling Hosts, multi-select Termination Reason list with `All termination reasons`, and full Import Diagnostics summary).
  - **Graph Area:** `ttk.Notebook` with **Daily Peak Graph** (default) and **Selected-Day Intraday Graph** tabs, embedded via `FigureCanvasTkAgg` (with standard zoom/pan navigation toolbar), synchronized with a Selected Date dropdown/picker and quick-jump controls for tied Maximum/Minimum dates.
  - **Bottom Report Area:** Always-visible **Period Summary Report** alongside **Selected-Day Details** (all 10 required fields from Section 16.3, plus all tied peak periods and durations).
  - **Responsiveness & Thread Safety:** Background worker thread for CSV loading and heavy recalculations communicating via `queue.Queue` polled on the Tk main thread via `root.after(...)`, driving a live status label and `ttk.Progressbar`.
  - **Validation & Error UX:** Clear, specific messages for every error case listed in Section 18; zero raw tracebacks exposed in the GUI.
- **Exit Criteria:** End-to-end interactive workflow functions smoothly on Windows 11 without UI freezes or unhandled exceptions.

---

### Phase 6: Large-File Performance Verification & Acceptance Sign-Off
**Goal:** Validate performance, accuracy, and stability against realistic large CSV datasets and confirm every requirement in Section 22.

- Benchmark CSV loading, memory usage, filter recomputation, and capacity-change latency using the supplied ~31 MB / 77,454-row sample CSV (or an equivalent synthetic benchmark until the sample file is placed in the workspace).
- Verify behavior on local and network-drive paths, malformed records, empty filters, zero-use days, DST boundaries, and multi-date ties.
- Run the entire automated test suite and verify every item in the **23-point Acceptance Criteria checklist (Section 22)**.
- Verify that none of the explicitly deferred features (Section 23) were accidentally introduced.
- **Exit Criteria:** All automated tests pass, all 23 acceptance criteria are confirmed, and performance meets responsiveness expectations on 77k+ row datasets.

---

## 3. Third-Party Python Packages for Review

In keeping with Section 2.1 ("Avoid adding large application frameworks or unnecessary dependencies"), the application relies almost entirely on Python 3.15.2's standard library (`tkinter`, `ttk`, `csv`, `datetime`, `zoneinfo`, `statistics`, `pathlib`, `calendar`, `threading`, `queue`, `logging`, `dataclasses`).

Only **two direct runtime third-party packages** (and **one optional dev/test package**) are planned:

### 3.1 Direct Runtime Dependencies

| Package | Purpose | Python 3.15.2 Windows Support Status | Notes |
|---|---|---|---|
| **`matplotlib`** (`>=3.11.2`) | Renders the embedded Daily Peak and Selected-Day Intraday step graphs in Tkinter (`FigureCanvasTkAgg`). Explicitly preferred in Section 2.1. | **Verified Supported** — PyPI publishes pre-compiled `cp315-win_amd64` binary wheels (`matplotlib-3.11.2-cp315-cp315-win_amd64.whl`), requiring no local C++ compilation. | Automatically installs its standard transitive dependencies (listed below). |
| **`tzdata`** (`>=2025.1`) | Supplies the IANA time-zone database required by Python's built-in `zoneinfo.ZoneInfo("America/New_York")` on Windows. | **Verified Supported** — Pure-data universal wheel (`py2.py3-none-any`) maintained by the Python core `zoneinfo` team (PEP 615). Contains no C extensions. | **Required on Windows** because Windows does not ship an IANA timezone database; without it, `ZoneInfo("America/New_York")` raises `ZoneInfoNotFoundError`. |

### 3.2 Transitive Dependencies (Pulled in Automatically by `matplotlib`)

For complete visibility, installing `matplotlib` on Windows pulls in its standard dependency tree — all of which have Python 3.15 support:

- **Compiled wheels (verified Python 3.15 Windows wheel support):** `numpy`, `pillow`, `contourpy` (`>=1.4.0`), `kiwisolver` (`>=1.5.1`)
- **Pure-Python packages:** `cycler`, `fonttools`, `packaging`, `pyparsing`, `python-dateutil`, `six`

### 3.3 Optional Development / Testing Dependency

| Package | Purpose | Python 3.15.2 Support Status | Alternative |
|---|---|---|---|
| **`pytest`** (`>=8.3` / latest) | Runs the automated unit test suite cleanly with concise assertion diffs and parametrized test cases. | **Verified Supported** — Official Python 3.15 support on PyPI. | **Zero-dependency option:** If you prefer zero third-party dev dependencies, all tests can be written with Python's built-in `unittest` module instead. |

### 3.4 Packages Deliberately Avoided

- **No `pandas` / `polars`:** Unnecessary heavyweight dependency; sequential `csv.reader` + lightweight dataclasses meets the 77,454-row performance target with lower memory overhead and faster startup.
- **No `tkcalendar` / `babel`:** Avoided in favor of a lightweight pure-`tkinter`/`ttk` + stdlib `calendar` date picker to prevent third-party Tk widget compatibility issues on Python 3.15.
- **No web frameworks / ORMs / export libraries:** Excluded per Sections 2 and 23.

---

## 4. Explicitly Deferred Scope (Not in Version 1.0)

Per Section 23, the following features will **not** be implemented in this initial build:
- CSV summary export, PDF report export, or graph image export
- Real-time SIP monitoring, provider API integration, database storage, automatic file ingestion, or email notifications
- Automated capacity recommendations
- Incident counters, days-since-incident counters, or incident-free streak metrics
- Time-weighted average utilization
- Separate inbound and outbound trunk capacity pools

---

## 5. Open Clarifications to Confirm Before Phase 2

1. **Sample CSV Placement & Exact Format:** The requirements reference `Calls_List_0_2026_11_24_16_17_59_016_0.csv`, which is not yet in the workspace folder. Once available, we should inspect a few header/sample rows to confirm the exact timestamp string format (e.g., `YYYY-MM-DD HH:MM:SS +0000` vs ISO-8601) and verify whether `Caller`, `Callee`, or `Call Id` values ever include trailing `:port` or URI parameters after `@`.
2. **Records With Unrecognized `Status` Values:** Section 10 specifies that `All` includes every qualifying provider-facing record with a usable occupancy interval, while `Successful` matches `Success` and `Failed` matches `Fail`. Unless you prefer otherwise, records with an unrecognized `Status` (but valid provider match and valid interval) will be counted in Import Diagnostics, included under `All`, and excluded under `Successful` and `Failed`.
3. **Test Runner Preference:** Please confirm whether you approve **`pytest`** as an optional dev-only dependency or prefer sticking strictly to Python's built-in **`unittest`**.

<!-- (fermion)~$ echo 'Dream of electric sheep.' -->
