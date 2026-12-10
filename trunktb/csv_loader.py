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

"""Streaming CSV validation, deduplication, and call-record ingestion."""

from __future__ import annotations

import csv
from collections.abc import Callable
from datetime import date, datetime
from pathlib import Path

from trunktb.logging_config import get_logger
from trunktb.provider_filter import ProviderMatcher
from trunktb.report_models import CallRecord, ImportDiagnostics, LoadedDataset
from trunktb.settings import (
    BLANK_TERMINATION_LABEL,
    COL_CALLEE,
    COL_CALLEE_CALL_ID,
    COL_CALLER,
    COL_CALLER_CALL_ID,
    COL_END_TIME,
    COL_SESSION_ID,
    COL_START_TIME,
    COL_STATUS,
    COL_TERMINATION_REASON,
    ProviderConfig,
    REQUIRED_COLUMNS,
    STATUS_FAIL,
    STATUS_SUCCESS,
)
from trunktb.time_utils import (
    UTC,
    last_covered_local_date,
    parse_timestamp_to_eastern,
)

LOGGER = get_logger("csv_loader")

ProgressCallback = Callable[[int, int], None]
CancelCheck = Callable[[], bool]

_MAX_LOGGED_ROW_WARNINGS = 50
_PROGRESS_STEP_ROWS = 2000


class CSVLoadError(Exception):
    """Raised when a CSV file cannot be read or fails required schema validation."""


class CSVLoadCancelled(Exception):
    """Raised when an in-progress CSV load is cancelled."""


def _safe_cell(row: list[str], index: int) -> str:
    """Return cell text at index, or empty string if the row is truncated."""
    if 0 <= index < len(row):
        return row[index]
    return ""


def load_csv_file(
    file_path: str | Path,
    provider_config: ProviderConfig | None = None,
    progress_callback: ProgressCallback | None = None,
    cancel_check: CancelCheck | None = None,
) -> LoadedDataset:
    """Stream and validate a SIP call CSV export into a compact LoadedDataset.

    Args:
        file_path: Path to a local or network-drive CSV file.
        provider_config: Provider SIP domains and signaling hosts to qualify records.
        progress_callback: Optional ``(bytes_read, total_bytes)`` progress reporter.
        cancel_check: Optional callable returning True to abort loading early.

    Returns:
        A ``LoadedDataset`` containing normalized qualifying records and full diagnostics.

    Raises:
        CSVLoadError: If the file cannot be opened, is invalid/empty, or misses required columns.
        CSVLoadCancelled: If ``cancel_check`` returns True during loading.
    """
    path = Path(file_path)
    config = provider_config or ProviderConfig()
    matcher = ProviderMatcher(config)

    if not path.exists():
        raise CSVLoadError(f"The selected file does not exist:\n{path}")
    if not path.is_file():
        raise CSVLoadError(f"The selected path is not a file:\n{path}")

    try:
        total_bytes = path.stat().st_size
    except OSError as exc:
        LOGGER.exception("Failed to stat CSV file %s", path)
        raise CSVLoadError(f"Could not access the selected file:\n{path}") from exc

    if total_bytes == 0:
        raise CSVLoadError("The selected CSV file is empty.")

    # Quick binary / NUL-byte check on the leading chunk
    try:
        with path.open("rb") as raw_probe:
            head_chunk = raw_probe.read(8192)
        if b"\x00" in head_chunk:
            raise CSVLoadError(
                "The selected file appears to be a binary file rather than a valid CSV file."
            )
    except OSError as exc:
        LOGGER.exception("Failed to open CSV file %s", path)
        raise CSVLoadError(f"Could not open the selected file:\n{path}") from exc

    records: list[CallRecord] = []
    seen_provider_keys: set[tuple[str, datetime, datetime]] = set()
    termination_reasons_set: set[str] = set()

    total_records_read = 0
    qualifying_provider_records = 0
    usable_concurrency_records = 0
    non_provider_excluded = 0
    duplicate_excluded = 0
    zero_duration_excluded = 0
    invalid_timestamp_excluded = 0
    invalid_interval_excluded = 0
    unrecognized_status_count = 0
    logged_warnings = 0

    earliest_date: date | None = None
    latest_date: date | None = None

    try:
        with path.open("r", encoding="utf-8-sig", newline="") as handle:
            reader = csv.reader(handle)
            try:
                raw_header = next(reader)
            except StopIteration as exc:
                raise CSVLoadError("The selected CSV file is empty.") from exc

            if not raw_header or all(not col.strip() for col in raw_header):
                raise CSVLoadError("The selected CSV file has an empty header row.")

            header_map: dict[str, int] = {}
            for idx, col_name in enumerate(raw_header):
                cleaned = col_name.strip()
                if cleaned and cleaned not in header_map:
                    header_map[cleaned] = idx

            missing_columns = [col for col in REQUIRED_COLUMNS if col not in header_map]
            if missing_columns:
                missing_list = ", ".join(missing_columns)
                raise CSVLoadError(
                    "The CSV file cannot be imported because the following required "
                    f"column(s) are missing:\n{missing_list}"
                )

            idx_session_id = header_map[COL_SESSION_ID]
            idx_caller = header_map[COL_CALLER]
            idx_callee = header_map[COL_CALLEE]
            idx_start = header_map[COL_START_TIME]
            idx_end = header_map[COL_END_TIME]
            idx_status = header_map[COL_STATUS]
            idx_caller_cid = header_map[COL_CALLER_CALL_ID]
            idx_callee_cid = header_map[COL_CALLEE_CALL_ID]
            idx_term_reason = header_map.get(COL_TERMINATION_REASON, -1)

            for row_number, row in enumerate(reader, start=2):
                if cancel_check is not None and (row_number % _PROGRESS_STEP_ROWS == 0):
                    if cancel_check():
                        raise CSVLoadCancelled("CSV loading was cancelled.")

                if not row or all(not cell.strip() for cell in row):
                    continue

                total_records_read += 1

                if progress_callback is not None and (total_records_read % _PROGRESS_STEP_ROWS == 0):
                    try:
                        bytes_read = handle.buffer.tell() if hasattr(handle, "buffer") else 0
                    except OSError:
                        bytes_read = 0
                    progress_callback(min(bytes_read, total_bytes), total_bytes)

                caller = _safe_cell(row, idx_caller)
                callee = _safe_cell(row, idx_callee)
                caller_cid = _safe_cell(row, idx_caller_cid)
                callee_cid = _safe_cell(row, idx_callee_cid)

                if not matcher.matches(caller, callee, caller_cid, callee_cid):
                    non_provider_excluded += 1
                    continue

                start_raw = _safe_cell(row, idx_start)
                end_raw = _safe_cell(row, idx_end)
                if not start_raw.strip() or not end_raw.strip():
                    invalid_timestamp_excluded += 1
                    if logged_warnings < _MAX_LOGGED_ROW_WARNINGS:
                        LOGGER.warning(
                            "Row %d skipped: missing Start Time or End Time.", row_number
                        )
                        logged_warnings += 1
                    continue

                try:
                    start_et = parse_timestamp_to_eastern(start_raw)
                    end_et = parse_timestamp_to_eastern(end_raw)
                except ValueError as exc:
                    invalid_timestamp_excluded += 1
                    if logged_warnings < _MAX_LOGGED_ROW_WARNINGS:
                        LOGGER.warning("Row %d skipped: %s", row_number, exc)
                        logged_warnings += 1
                    continue

                start_utc = start_et.astimezone(UTC)
                end_utc = end_et.astimezone(UTC)
                session_id = _safe_cell(row, idx_session_id).strip()
                dedup_key = (session_id, start_utc, end_utc)
                if dedup_key in seen_provider_keys:
                    duplicate_excluded += 1
                    continue
                seen_provider_keys.add(dedup_key)

                if end_utc < start_utc:
                    invalid_interval_excluded += 1
                    if logged_warnings < _MAX_LOGGED_ROW_WARNINGS:
                        LOGGER.warning(
                            "Row %d skipped: End Time (%s) is earlier than Start Time (%s).",
                            row_number,
                            end_raw,
                            start_raw,
                        )
                        logged_warnings += 1
                    continue

                status_norm = _safe_cell(row, idx_status).strip().lower()
                if status_norm not in (STATUS_SUCCESS, STATUS_FAIL):
                    unrecognized_status_count += 1
                    if logged_warnings < _MAX_LOGGED_ROW_WARNINGS:
                        LOGGER.warning(
                            "Row %d has unrecognized Status value: %r",
                            row_number,
                            _safe_cell(row, idx_status),
                        )
                        logged_warnings += 1

                term_reason = (
                    _safe_cell(row, idx_term_reason).strip() if idx_term_reason >= 0 else ""
                )
                if not term_reason:
                    term_reason = BLANK_TERMINATION_LABEL
                termination_reasons_set.add(term_reason)

                qualifying_provider_records += 1
                is_zero = end_utc == start_utc
                if is_zero:
                    zero_duration_excluded += 1
                    rec_first_date = start_et.date()
                    rec_last_date = rec_first_date
                else:
                    usable_concurrency_records += 1
                    rec_first_date = start_et.date()
                    rec_last_date = last_covered_local_date(end_et)

                if earliest_date is None or rec_first_date < earliest_date:
                    earliest_date = rec_first_date
                if latest_date is None or rec_last_date > latest_date:
                    latest_date = rec_last_date

                records.append(
                    CallRecord(
                        start_et=start_et,
                        end_et=end_et,
                        status=status_norm,
                        termination_reason=term_reason,
                    )
                )

    except CSVLoadError:
        raise
    except CSVLoadCancelled:
        raise
    except UnicodeDecodeError as exc:
        LOGGER.exception("Encoding error while reading CSV file %s", path)
        raise CSVLoadError(
            "The selected file is not a valid UTF-8 CSV file and could not be decoded."
        ) from exc
    except csv.Error as exc:
        LOGGER.exception("CSV parse error while reading %s", path)
        raise CSVLoadError(
            f"The selected file is not a valid CSV file: {exc}"
        ) from exc
    except OSError as exc:
        LOGGER.exception("I/O error while reading CSV file %s", path)
        raise CSVLoadError(f"Could not read the selected file:\n{path}") from exc

    if total_records_read == 0:
        raise CSVLoadError("The selected CSV file contains headers but no call records.")

    if progress_callback is not None:
        progress_callback(total_bytes, total_bytes)

    diagnostics = ImportDiagnostics(
        total_records_read=total_records_read,
        qualifying_provider_records=qualifying_provider_records,
        usable_concurrency_records=usable_concurrency_records,
        non_provider_excluded=non_provider_excluded,
        duplicate_excluded=duplicate_excluded,
        zero_duration_excluded=zero_duration_excluded,
        invalid_timestamp_excluded=invalid_timestamp_excluded,
        invalid_interval_excluded=invalid_interval_excluded,
        unrecognized_status_count=unrecognized_status_count,
    )

    LOGGER.info(
        "Loaded %s: read=%d qualifying=%d usable=%d non_provider=%d dup=%d zero=%d invalid_ts=%d invalid_iv=%d",
        path.name,
        diagnostics.total_records_read,
        diagnostics.qualifying_provider_records,
        diagnostics.usable_concurrency_records,
        diagnostics.non_provider_excluded,
        diagnostics.duplicate_excluded,
        diagnostics.zero_duration_excluded,
        diagnostics.invalid_timestamp_excluded,
        diagnostics.invalid_interval_excluded,
    )

    return LoadedDataset(
        file_path=path,
        file_name=path.name,
        provider_config=config,
        records=tuple(records),
        diagnostics=diagnostics,
        available_termination_reasons=tuple(sorted(termination_reasons_set)),
        earliest_date=earliest_date,
        latest_date=latest_date,
    )

# (fermion)~$ echo 'Dream of electric sheep.'
