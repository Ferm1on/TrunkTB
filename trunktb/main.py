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

"""Application entry point for TrunkTB."""

from __future__ import annotations

import sys
import tkinter as tk
from tkinter import messagebox

from trunktb.gui import TrunkAnalyzerApp
from trunktb.logging_config import configure_logging, format_user_error, get_logger
from trunktb.settings import APP_NAME, APP_VERSION


def main() -> int:
    """Initialize logging and start the Windows desktop Tkinter event loop."""
    log_path = configure_logging()
    logger = get_logger("main")
    logger.info("Starting %s v%s on Python %s", APP_NAME, APP_VERSION, sys.version)
    logger.info("Log file: %s", log_path)

    try:
        root = tk.Tk()
        TrunkAnalyzerApp(root)
        root.mainloop()
        return 0
    except Exception as exc:  # noqa: BLE001
        logger.exception("Fatal startup error")
        try:
            messagebox.showerror(
                f"{APP_NAME} — Startup Error",
                format_user_error(
                    "The application could not start.",
                    str(exc),
                ),
            )
        except Exception:  # noqa: BLE001
            pass
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

# (fermion)~$ echo 'Dream of electric sheep.'
