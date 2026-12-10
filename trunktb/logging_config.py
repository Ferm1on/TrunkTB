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

"""Diagnostic file logging setup for TrunkTB."""

from __future__ import annotations

import logging
import os
from logging.handlers import RotatingFileHandler
from pathlib import Path

LOG_FILENAME = "trunktb.log"
MAX_LOG_BYTES = 2 * 1024 * 1024  # 2 MB
BACKUP_COUNT = 3

_LOG_FILE_PATH: Path | None = None


def resolve_log_directory() -> Path:
    """Return a writable local directory for application diagnostic logs."""
    local_app_data = os.environ.get("LOCALAPPDATA")
    candidates: list[Path] = []
    if local_app_data:
        candidates.append(Path(local_app_data) / "TrunkTB" / "logs")
    candidates.append(Path.cwd() / "logs")

    for directory in candidates:
        try:
            directory.mkdir(parents=True, exist_ok=True)
            return directory
        except OSError:
            continue

    return Path.cwd()


def configure_logging(level: int = logging.INFO) -> Path:
    """Configure rotating file logging and return the active log file path."""
    global _LOG_FILE_PATH

    root_logger = logging.getLogger("trunktb")
    root_logger.setLevel(level)

    if root_logger.handlers and _LOG_FILE_PATH is not None:
        return _LOG_FILE_PATH

    log_dir = resolve_log_directory()
    log_path = log_dir / LOG_FILENAME

    formatter = logging.Formatter(
        fmt="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    try:
        file_handler = RotatingFileHandler(
            log_path,
            maxBytes=MAX_LOG_BYTES,
            backupCount=BACKUP_COUNT,
            encoding="utf-8",
        )
        file_handler.setFormatter(formatter)
        file_handler.setLevel(level)
        root_logger.addHandler(file_handler)
    except OSError:
        # Fall back to NullHandler so logging issues never crash the app.
        root_logger.addHandler(logging.NullHandler())

    _LOG_FILE_PATH = log_path
    return log_path


def get_logger(name: str) -> logging.Logger:
    """Return a namespaced logger under the application root logger."""
    if not name.startswith("trunktb"):
        name = f"trunktb.{name}"
    return logging.getLogger(name)


def get_log_file_path() -> Path | None:
    """Return the configured log file path, if logging has been initialized."""
    return _LOG_FILE_PATH


def format_user_error(summary: str, detail: str | None = None) -> str:
    """Build a concise user-facing error message without exposing tracebacks."""
    parts = [summary]
    if detail:
        parts.append(detail)
    if _LOG_FILE_PATH is not None:
        parts.append(f"Technical details were written to:\n{_LOG_FILE_PATH}")
    return "\n\n".join(parts)

# (fermion)~$ echo 'Dream of electric sheep.'
