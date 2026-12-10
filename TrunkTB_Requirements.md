# TrunkTB
## Application Requirements and Coding Specification

## 1. Project Objective

Create a Windows 11 desktop application written in Python that analyzes historical SIP call data from a CSV export.

The application will provide visibility into utilization of a shared pool of SIP trunks. It must determine the highest number of simultaneous provider-facing calls for each calendar day and help evaluate how different configured trunk capacities would have performed historically.

The current SIP trunk capacity is **50 concurrent sessions**, but the application must allow the user to change this value. For example, the user should be able to set the capacity to 40 and see how many historical days reached or exceeded the relevant utilization thresholds.

This is a historical capacity-analysis application. It is not intended to monitor calls in real time.

---

## 2. Supported Environment

The application must:

- Run on Windows 11.
- Be written in Python.
- Target Python version **3.15.2**.
- Run locally as a desktop application.
- Not require a web server, cloud service, or database server.
- Accept CSV files stored on the local computer or an accessible network drive.
- Use common, mature, and well-documented Python modules.
- Favor maintainability and ease of troubleshooting over visual complexity.

Before using any third-party package, verify that it supports Python 3.15.2. If a required package does not support that version, identify the incompatibility clearly rather than silently changing the Python version.

### 2.1 Preferred Technologies

Use the following technologies unless there is a documented compatibility reason not to:

- `tkinter` and `ttk` for the Windows desktop interface.
- Python's `csv` module for reading CSV files.
- `datetime` and `zoneinfo` for date, time, and time-zone processing.
- `matplotlib` for graphs embedded in the GUI.
- `statistics` for mean and median calculations.
- `pathlib` for file handling.

Avoid adding large application frameworks or unnecessary dependencies.

The data-processing logic must be separated from the graphical interface so that calculations can be tested independently.

---

## 3. Input CSV

### 3.1 File Selection

The application must provide a standard Windows file-selection dialog that allows the user to select a `.csv` file.

The application must support large CSV files containing many months or years of call records.

After loading the file, display:

- File name
- Total records read
- Number of qualifying provider-facing records
- Number of excluded records
- Earliest available date
- Latest available date
- Number of invalid records ignored

The sample file is named `Calls_List_0_2026_11_24_16_17_59_016_0.csv`. It contains fields relevant to this application, including `Status`, `Session ID`, `Caller`, `Callee`, `Start Time`, `Connect Time`, `End Time`, `Duration`, `Call Type`, `Link`, `Termination Reason`, `Caller Call Id`, `Callee Call Id`, and `Original Callee URI`.

### 3.2 Required Columns

The application must require these columns:

- `Session ID`
- `Caller`
- `Callee`
- `Start Time`
- `End Time`
- `Status`
- `Caller Call Id`
- `Callee Call Id`

The following columns should be used when present but are not required for the primary concurrency calculation:

- `Connect Time`
- `Duration`
- `Call Type`
- `Link`
- `Termination Reason`
- `Termination Initiator`
- `Original Callee URI`

If a required column is missing, stop the import and display a clear message identifying the missing column or columns.

Column-name matching should ignore leading and trailing spaces but should not silently substitute unrelated columns.

---

## 4. Time-Zone Processing

The timestamps in the sample contain a `+0000` offset and must be treated as timezone-aware values rather than naive local timestamps.

The application must:

1. Parse the time-zone offset present in each timestamp.
2. Convert each timestamp to the `America/New_York` time zone.
3. Use the converted local date and time for:
   - Daily grouping
   - Day-of-week filtering
   - Date-range filtering
   - Peak occurrence times
   - Intraday graphs
4. Correctly handle Eastern Standard Time and Eastern Daylight Time through the `zoneinfo` database.
5. Display local times in the GUI and label them as Eastern Time.

Do not manually subtract four or five hours. Use timezone-aware conversion so daylight-saving transitions are handled correctly.

---

## 5. Qualifying PSTN Trunk Calls

The CSV can contain calls passing through the AudioCodes SBC that do not use the telecommunications provider's PSTN trunk pool. For example, an internal call may pass between Microsoft Teams Phone, the SBC, and Cisco Unified Communications Manager without consuming a provider trunk.

The application must therefore identify and count only the provider-facing call leg.

### 5.1 Default Provider Identifiers

Use these default provider identifiers:

- Provider SIP domain: `ims.rr.com`
- Provider signaling host: `10.10.1.40`

These values must be editable under an **Advanced Settings** section.

The settings should allow multiple domains or signaling hosts to be entered in the future.

### 5.2 Provider-Facing Record Rule

A CSV record qualifies as a provider-facing PSTN session when both of these conditions are true:

1. The provider SIP domain appears as the exact domain following the final `@` in either:
   - `Caller`
   - `Callee`

2. The provider signaling host appears as the exact host following the final `@` in either:
   - `Caller Call Id`
   - `Callee Call Id`

Using the default values, the rule is:

```text
Caller or Callee has the exact domain "ims.rr.com"

AND

Caller Call Id or Callee Call Id has the exact host "10.10.1.40"
```

The comparison must:

- Be case-insensitive.
- Remove leading and trailing whitespace.
- Examine only the value after the final `@`.
- Require an exact domain or host match.
- Not use an unrestricted substring search.

For example, `ims.rr.com.example.net` must not match `ims.rr.com`.

### 5.3 Internal Records

Records that do not satisfy the provider-facing rule must not count toward PSTN trunk utilization.

Examples of internal or non-provider identities observed in the sample include:

- `10.10.1.10`
- `10.10.1.20`
- `sip.pstnhub.microsoft.com`
- `m800.teams.college.edu`

A call between these systems must not count toward the PSTN trunk total unless a corresponding provider-facing record independently satisfies the provider-identification rule.

### 5.4 Shared Trunk Pool

Inbound and outbound provider-facing calls use one shared concurrent-session pool.

The concurrency calculation must therefore combine qualifying inbound and outbound sessions. Do not calculate separate capacity limits for inbound and outbound calls.

### 5.5 Avoiding Duplicate Call Legs

Count only the provider-facing CSV session, not every internal leg associated with the same overall call.

Each qualifying CSV record should normally represent one provider-facing trunk session. Do not combine an internal leg and a provider-facing leg into two trunk usages.

If exact duplicate rows exist with the same `Session ID`, start time, and end time, process only one copy and report the number of duplicate records ignored.

---

## 6. Trunk-Occupancy Interval

For each qualifying provider-facing record, consider the SIP trunk occupied from:

```text
Start Time
```

through:

```text
End Time
```

Do not use `Connect Time` as the beginning of the interval.

This is required because the trunk may be occupied while a call is:

- Ringing
- Being established
- Unanswered
- Rejected
- Failing
- Connected

A missing `Connect Time` must not automatically exclude the record.

### 6.1 Interval Boundary Rule

Use half-open intervals:

```text
[Start Time, End Time)
```

This means:

- A call counts beginning at its start timestamp.
- A call stops counting at its end timestamp.
- If one call ends at exactly 10:00:00 and another begins at exactly 10:00:00, they are not counted as overlapping.

When processing equal timestamps, process end events before start events.

This prevents a false concurrency increase when one session releases a trunk at the same instant another session begins.

### 6.2 Zero-Duration Records

If `Start Time` and `End Time` are identical, the record has no measurable occupancy interval and must not increase concurrent usage.

The record should still be included in the import diagnostics as a qualifying zero-duration attempt.

Display the following diagnostic value after import:

```text
Qualifying zero-duration records excluded from concurrency: [count]
```

### 6.3 Invalid Intervals

If the end time is earlier than the start time:

- Do not include the record in concurrency calculations.
- Increment the invalid-record count.
- Continue processing the remaining records.

One invalid record must not cause the entire import to fail.

---

## 7. Calendar-Day Definition

A reporting day is a local calendar day in the `America/New_York` time zone.

A day begins at:

```text
12:00:00 AM
```

and ends immediately before:

```text
12:00:00 AM on the following date
```

The smallest reporting unit is one calendar day.

### 7.1 Calls Crossing Midnight

A call that overlaps two or more local calendar days must participate in the concurrency calculation for every day it overlaps.

Example:

```text
Start: July 15 at 11:58 PM Eastern Time
End:   July 16 at 12:15 AM Eastern Time
```

The session must count toward:

- The July 15 daily peak
- The July 16 daily peak

It remains one call and must not be counted twice at the same instant.

### 7.2 Days With No Calls

Every included calendar date must receive a daily peak value.

If a selected date contains no qualifying provider-facing calls:

```text
Daily peak concurrent trunks = 0
```

Zero-use days must be included when calculating the mean, median, and minimum daily peak.

---

## 8. Reporting Period

The user must be able to select:

- Start date
- End date

The selected dates must be within the date range available in the imported CSV.

The minimum reporting period is one local calendar day.

The maximum reporting period is the complete local date range represented in the imported file.

The end date is inclusive.

For example:

```text
Available data:
January 1, 2026 through December 31, 2026

Selected reporting period:
July 1, 2026 through July 31, 2026
```

Only the selected dates and enabled weekdays should appear in the summary and graphs.

---

## 9. Day-of-Week Filtering

Provide a checkbox for each day:

- Monday
- Tuesday
- Wednesday
- Thursday
- Friday
- Saturday
- Sunday

Selecting or deselecting a weekday applies to every occurrence of that weekday within the selected date range.

For example, disabling Tuesday must exclude every Tuesday from the report. The user must not need to disable individual Tuesday dates.

Provide these convenience controls:

- Select All Days
- Weekdays Only
- Weekends Only
- Clear All

If no weekdays are selected, do not attempt a calculation. Display a message explaining that at least one weekday must be selected.

Date-range and weekday filtering apply to:

- Daily peak graph
- Summary statistics
- Capacity thresholds
- Current selected-day detail

---

## 10. Call Outcome Filtering

The sample contains `Status` values of `Success` and `Fail`, while every sample record uses `SBC` as its `Call Type`. Therefore, `Status` is the practical primary call-outcome filter.

Provide this filter:

```text
Call Outcome:
- All
- Successful
- Failed
```

The default must be:

```text
All
```

Interpret the values as follows:

- `All`: Include every qualifying provider-facing record with a usable occupancy interval.
- `Successful`: Include records whose normalized `Status` is `Success`.
- `Failed`: Include records whose normalized `Status` is `Fail`.

Status comparisons should be case-insensitive and ignore surrounding whitespace.

Changing the filter must recalculate:

- Daily peak values
- Summary statistics
- Threshold counts
- Daily graph
- Selected-day graph

### 10.1 Termination-Reason Filtering

Provide an optional multiple-selection filter populated from the distinct `Termination Reason` values found in the loaded CSV.

Include an `All termination reasons` option.

The default must include all termination reasons.

This filter is secondary and should be placed in an advanced or expandable filter section so that the main interface remains simple.

---

## 11. Daily Peak Calculation

For every included calendar day, determine the maximum number of qualifying provider-facing sessions active simultaneously at any instant during that day.

Each day must produce one value:

```text
Daily Peak Concurrent Trunks
```

Also retain:

- The first local time at which the peak occurred.
- All additional periods during which the same peak occurred.
- The duration of each peak period, when measurable.

### 11.1 Calculation Method

Use an event-sweep algorithm rather than comparing every call against every other call.

For each qualifying occupancy interval:

- Create a `+1` event at the start time.
- Create a `-1` event at the end time.
- Sort the events by timestamp.
- At equal timestamps, process end events before start events.
- Process events in chronological order while maintaining the current number of active sessions.
- Record the highest value reached during each calendar day.

The calculation must use actual event timestamps. Do not sample concurrency once per minute or at another arbitrary interval.

### 11.2 Daily Peak Example

If the daily results are:

| Date | Daily peak |
|---|---:|
| July 1 | 26 |
| July 2 | 31 |
| July 3 | 47 |
| July 4 | 0 |

then the maximum daily peak for the selected period is 47, and the zero-use day remains part of the statistical calculations.

---

## 12. Configurable SIP Trunk Capacity

Provide an editable integer field:

```text
SIP Trunk Capacity: 50
```

Requirements:

- Default value: `50`
- Minimum accepted value: `1`
- Only whole numbers are permitted.
- Blank, zero, negative, decimal, and nonnumeric values are invalid.
- Display a clear validation message for invalid values.

Changing the configured capacity must update capacity-related values and graph reference lines without rereading the CSV.

### 12.1 Capacity Interpretation

If capacity is 50:

- 49 concurrent calls: below capacity
- 50 concurrent calls: at capacity
- 51 concurrent calls: over capacity

An over-capacity day is a day whose daily peak is greater than the configured capacity.

Do not include an incident-streak counter, days-since counter, or accident-style reset metric.

---

## 13. Utilization Thresholds

Use the configured capacity to calculate these thresholds:

- 80% utilization
- 95% utilization
- 100% utilization

Since trunk usage is a whole number, calculate the 80% and 95% thresholds using ceiling rounding.

Formula:

```text
Threshold = ceiling(Capacity × Percentage)
```

Examples:

| Capacity | 80% threshold | 95% threshold | 100% |
|---:|---:|---:|---:|
| 50 | 40 | 48 | 50 |
| 40 | 32 | 38 | 40 |

Each selected day must be assigned to exactly one of these categories:

1. Below 80%
2. At least 80% but below 95%
3. At least 95% but below 100%
4. At 100% capacity
5. Over capacity

This classification must be mutually exclusive so one day is not counted in multiple summary categories.

Also display cumulative counts for:

- Days at or above 80%
- Days at or above 95%
- Days at 100%
- Days over capacity

---

## 14. Summary Report

The summary must be based on one daily peak value for every selected calendar day.

Display the following information.

### 14.1 Reporting Context

- Loaded file name
- Selected start date
- Selected end date
- Enabled weekdays
- Selected call-outcome filter
- Configured trunk capacity
- Number of selected calendar days

### 14.2 Maximum

- Maximum daily peak concurrent trunks
- Percentage of configured capacity
- Date of the maximum
- Day of the week
- First local time at which the maximum occurred
- Number of trunks remaining at the peak, if below capacity
- Number of trunks over capacity, if above capacity

If the maximum occurred on multiple dates, indicate that there were multiple matching days and provide a way to select or view each one.

### 14.3 Mean

Calculate the arithmetic mean of the daily peak values for all selected days.

Example:

```text
Daily peaks: 20, 25, 30
Mean daily peak: 25
```

This is not a time-weighted average of active calls. It is the average of the selected days' peak values.

### 14.4 Median

Calculate the median of the daily peak values for all selected days.

### 14.5 Minimum

Display:

- Minimum daily peak
- Date or dates on which it occurred
- Day or days of the week

Zero-use days are valid minimum values.

### 14.6 Threshold Summary

Display both a count and percentage for:

- Days below 80%
- Days from 80% through below 95%
- Days from 95% through below 100%
- Days at 100%
- Days over capacity
- Days at or above 80%
- Days at or above 95%

Percentage formula:

```text
Category percentage =
Category day count ÷ Total selected day count × 100
```

### 14.7 Number Formatting

- Trunk counts must be displayed as whole numbers.
- Mean values may be displayed to one or two decimal places.
- Percentages should be displayed to one decimal place.
- Dates and times should use an unambiguous, readable local format.

Example:

```text
Maximum daily peak: 47 of 50 trunks (94.0%)
Date: Tuesday, November 10, 2026
First reached: 10:42:18 AM Eastern Time
Remaining capacity: 3 trunks
```

---

## 15. Daily Peak Graph

The primary graph must show one point or bar for each selected calendar day.

### 15.1 Axes

- X-axis: Local calendar date
- Y-axis: Daily peak concurrent provider-facing sessions

### 15.2 Reference Lines

Show horizontal reference lines for:

- 80% of configured capacity
- 95% of configured capacity
- 100% of configured capacity

Label each line with its percentage and trunk count.

Example for a capacity of 50:

```text
80%: 40 trunks
95%: 48 trunks
Capacity: 50 trunks
```

### 15.3 Daily Values

The graph must:

- Include zero-use days.
- Respect the selected date range.
- Respect weekday filters.
- Respect call-outcome filters.
- Respect termination-reason filters.
- Update when capacity changes.
- Clearly distinguish over-capacity days.
- Remain readable when the selected period includes many months.

If too many dates exist to label every date, reduce the number of displayed date labels without removing daily data points.

### 15.4 Day Selection

The user must be able to select a date from the daily graph or from a date-selection control.

Selecting a day updates the current-day detail section and the intraday graph.

---

## 16. Selected-Day Intraday Graph

The secondary graph must show concurrency throughout the currently selected day.

### 16.1 Axes

- X-axis: Local time of day
- Y-axis: Concurrent provider-facing sessions

### 16.2 Plot Behavior

The graph must show concurrency as a step graph based on actual start and end events.

Do not use one-minute averaging or arbitrary sampling.

The intraday graph must display:

- The selected date
- Daily peak concurrency
- First time the peak was reached
- 80% threshold
- 95% threshold
- 100% capacity line
- Any periods over capacity

If the selected day contains no qualifying calls, show an empty zero-value graph and a message stating that no qualifying provider-facing calls occurred on that date.

### 16.3 Selected-Day Summary

Along with the intraday graph, display:

- Selected date
- Day of the week
- Daily peak
- Percentage of configured capacity
- First time peak was reached
- Number of qualifying provider-facing sessions that day
- Number of successful qualifying sessions
- Number of failed qualifying sessions
- Number of zero-duration qualifying records excluded
- Whether the day was:
  - Below 80%
  - At least 80%
  - At least 95%
  - At capacity
  - Over capacity

---

## 17. User Interface Layout

The interface should be functional and easy to understand. Visual polish is secondary.

Use one main application window.

### 17.1 Top Control Area

Include:

- Select CSV button
- Loaded file name
- Available data range
- Start-date control
- End-date control
- SIP trunk capacity field
- Call-outcome filter
- Weekday checkboxes
- Select All Days button
- Weekdays Only button
- Weekends Only button
- Clear All button
- Apply or Refresh Report button
- Expandable Advanced Settings area

### 17.2 Graph Area

The upper portion of the reporting area should contain:

1. Daily peak graph
2. Selected-day intraday graph

The graphs may be displayed:

- One above the other, or
- As two tabs

The daily peak graph should be the default view.

### 17.3 Bottom Report Area

The lower portion of the window must contain:

- Summary report for the selected reporting period
- Current selected-day details

The summary should remain visible while the user changes the selected day.

### 17.4 Status and Progress

For large files, display:

- Loading status
- Processing status
- Progress indicator when practical
- Completion message
- Clear error messages

CSV parsing and report calculations must not make the interface appear permanently frozen.

If processing is performed in a background thread, GUI updates must be returned safely to the Tkinter main thread.

---

## 18. Error Handling and Data Validation

The application must handle errors without crashing.

Provide clear messages for:

- File cannot be opened.
- File is not a valid CSV.
- CSV is empty.
- Required columns are missing.
- A timestamp cannot be parsed.
- Start date is after the end date.
- Selected dates are outside the available data.
- No weekdays are selected.
- No records match the provider criteria.
- No records match the selected filters.
- Capacity is blank or invalid.
- End time is earlier than start time.
- A record has missing start or end time.
- An unexpected status value is found.

Invalid individual records should normally be skipped while valid records continue to be processed.

After import, display a diagnostic summary containing:

- Total records read
- Qualifying provider-facing records
- Non-provider records excluded
- Duplicate records excluded
- Zero-duration records excluded from concurrency
- Invalid timestamp records excluded
- Invalid interval records excluded
- Records with unrecognized status values

Do not expose a full Python traceback to the normal user interface. Log technical details to a local log file while displaying a concise explanation in the GUI.

---

## 19. Performance Requirements

The application must process large CSV files efficiently.

Requirements:

- Read the CSV sequentially rather than loading unnecessary columns into memory.
- Store only the fields needed for filtering, reporting, and graphing.
- Use an event-sweep concurrency algorithm.
- Do not compare each call against every other call.
- Calculate base daily concurrency once after import and reuse results when possible.
- Changing only the configured capacity must not reread the CSV.
- Keep the GUI responsive during long operations.
- Do not recalculate unaffected information unnecessarily.

The application should comfortably handle a CSV at least as large as the supplied sample, which is approximately 31 MB and contains 77,454 records.

---

## 20. Code Organization

Organize the application into clear components.

A recommended structure is:

```text
trunktb/
    main.py
    gui.py
    csv_loader.py
    provider_filter.py
    concurrency.py
    report_models.py
    charts.py
    settings.py
    logging_config.py
    tests/
        test_provider_filter.py
        test_time_conversion.py
        test_concurrency.py
        test_daily_peaks.py
        test_filters.py
```

Responsibilities:

- `main.py`: Application startup
- `gui.py`: Tkinter interface and event handling
- `csv_loader.py`: CSV validation and parsing
- `provider_filter.py`: Provider-facing record identification
- `concurrency.py`: Event generation and concurrency calculations
- `report_models.py`: Daily results and summary calculations
- `charts.py`: Matplotlib graphs
- `settings.py`: Default capacity, provider identifiers, and timezone
- `logging_config.py`: Diagnostic logging

Do not place all application logic in a single Python file.

Use:

- Type hints
- Docstrings for public classes and functions
- Descriptive variable names
- Small, testable functions
- Constants for column names and default settings
- No unexplained hard-coded values inside calculation functions

---

## 21. Testing Requirements

Include automated tests for the calculation logic.

At minimum, test the following scenarios.

### 21.1 Overlapping Calls

```text
Call A: 10:00–10:05
Call B: 10:02–10:07
Call C: 10:03–10:04
Expected peak: 3
```

### 21.2 Adjacent Calls

```text
Call A: 10:00–10:05
Call B: 10:05–10:10
Expected peak: 1
```

End events must be processed before start events at the same timestamp.

### 21.3 Failed Unanswered Call

```text
Status: Fail
Start: 10:00
Connect: blank
End: 10:00:20
Expected: Included when outcome filter is All or Failed
```

### 21.4 Successful Unanswered-Looking Call

A qualifying call with `Status = Success`, blank `Connect Time`, and a valid start-to-end interval must still be included under `All` and `Successful`.

### 21.5 Zero-Duration Call

```text
Start: 10:00:00
End: 10:00:00
Expected: Excluded from concurrency
```

### 21.6 Cross-Midnight Call

```text
Start: July 15, 11:58 PM
End: July 16, 12:15 AM
Expected: Contributes to both days
```

### 21.7 Empty Day

A selected date with no qualifying calls must have a daily peak of zero.

### 21.8 Provider Filtering

Test that:

- `@ims.rr.com` plus Call-ID host `@10.10.1.40` is included.
- Internal systems without the provider identifiers are excluded.
- Domain matching is case-insensitive.
- Similar but nonidentical domains are excluded.
- Provider identifiers appearing on the caller or callee side are recognized.

### 21.9 Time-Zone Conversion

Test dates during:

- Eastern Standard Time
- Eastern Daylight Time
- Spring daylight-saving transition
- Fall daylight-saving transition

### 21.10 Capacity Threshold Calculations

For capacity 50:

- 80% threshold must be 40.
- 95% threshold must be 48.
- 50 calls must be at capacity.
- 51 calls must be over capacity.

For capacity 40:

- 80% threshold must be 32.
- 95% threshold must be 38.
- 40 calls must be at capacity.
- 41 calls must be over capacity.

### 21.11 Day-of-Week Filtering

Disabling Tuesday must exclude every Tuesday in the selected reporting period without affecting other weekdays.

---

## 22. Acceptance Criteria

The application is complete when it can:

1. Open the supplied CSV from the Windows interface.
2. Validate the required columns.
3. Convert timestamps to `America/New_York`.
4. Identify provider-facing records using `ims.rr.com` and `10.10.1.40`.
5. Exclude internal SBC call legs.
6. Count both successful and failed provider-facing attempts by default.
7. Calculate exact concurrency from `Start Time` through `End Time`.
8. Correctly handle calls crossing midnight.
9. Assign one maximum-concurrency value to every selected calendar day.
10. Assign zero to selected days without qualifying calls.
11. Filter the report by date range.
12. Filter all occurrences of selected weekdays.
13. Filter by successful, failed, or all calls.
14. Recalculate results for a configurable capacity.
15. Display 80%, 95%, 100%, and over-capacity results.
16. Display the selected-period summary in the GUI.
17. Display the daily peak graph.
18. Display the intraday graph for the selected date.
19. Correctly treat 50 of 50 trunks as at capacity.
20. Correctly treat 51 of 50 trunks as over capacity.
21. Remain usable when processing a CSV comparable in size to the supplied sample.
22. Handle malformed individual records without crashing.
23. Complete all automated tests successfully.

---

## 23. Features Explicitly Deferred

Do not implement these features in the first version:

- CSV summary export
- PDF report export
- Graph image export
- Real-time SIP monitoring
- Provider API integration
- Database storage
- Automatic file ingestion
- Email notifications
- Capacity recommendations
- Incident counters
- Days-since-incident counters
- Incident-free streaks
- Time-weighted average utilization
- Separate inbound and outbound capacity pools

The initial version should focus on producing accurate daily peaks, summary statistics, capacity-threshold counts, and the two GUI graphs. Export features may be added after the core calculations have been verified.

<!-- (fermion)~$ echo 'Dream of electric sheep.' -->
