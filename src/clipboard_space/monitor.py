from __future__ import annotations

import shutil
import subprocess
import time

from PySide6.QtCore import QThread, Signal


MAX_CLIP_BYTES = 2 * 1024 * 1024
PRIMARY_SETTLE_SECONDS = 0.8
POLL_INTERVAL_SECONDS = 0.25


class SelectionDebouncer:
    def __init__(self) -> None:
        self.candidate: str | None = None
        self.changed_at = 0.0
        self.emitted: str | None = None

    def update(self, value: str, now: float) -> str | None:
        if value != self.candidate:
            self.candidate = value
            self.changed_at = now
        if (
            self.candidate
            and not self.candidate.isspace()
            and self.candidate != self.emitted
            and now - self.changed_at >= PRIMARY_SETTLE_SECONDS
        ):
            self.emitted = self.candidate
            return self.candidate
        return None


class ClipboardMonitor(QThread):
    captured = Signal(str, str)
    warning = Signal(str)

    def run(self) -> None:
        if shutil.which("wl-paste") is None:
            self.warning.emit("wl-paste was not found. Install wl-clipboard to monitor clips.")
            return

        last_clipboard: str | None = None
        primary_debouncer = SelectionDebouncer()

        while not self.isInterruptionRequested():
            clipboard = self._read_selection(primary=False)
            if clipboard is not None and clipboard != last_clipboard:
                last_clipboard = clipboard
                if clipboard and not clipboard.isspace():
                    self.captured.emit(clipboard, "clipboard")

            primary = self._read_selection(primary=True)
            if primary is not None:
                stable_selection = primary_debouncer.update(primary, time.monotonic())
                if stable_selection is not None:
                    self.captured.emit(stable_selection, "primary")

            self.msleep(int(POLL_INTERVAL_SECONDS * 1000))

    def _read_selection(self, primary: bool) -> str | None:
        command = ["wl-paste", "--no-newline"]
        if primary:
            command.append("--primary")
        try:
            result = subprocess.run(
                command,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                timeout=0.2,
                check=False,
            )
        except subprocess.TimeoutExpired:
            return None
        except FileNotFoundError:
            self.requestInterruption()
            self.warning.emit("wl-paste is no longer available.")
            return None

        if result.returncode != 0:
            return ""
        if len(result.stdout) > MAX_CLIP_BYTES:
            return ""
        try:
            return result.stdout.decode("utf-8")
        except UnicodeDecodeError:
            return ""
