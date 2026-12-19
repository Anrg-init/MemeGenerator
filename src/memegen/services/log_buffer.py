from __future__ import annotations

import logging
import time
from collections import deque
from dataclasses import dataclass

MAX_LOG_ENTRIES = 250


@dataclass(frozen=True, slots=True)
class LogRecordEntry:
    levelno: int
    line: str


@dataclass(frozen=True, slots=True)
class LogSummary:
    uptime_seconds: int
    warning_count: int
    error_count: int
    buffered_count: int


class RingLogHandler(logging.Handler):
    """In-memory ring buffer capturing recent logs and warning/error counts."""

    def __init__(self, maxlen: int = MAX_LOG_ENTRIES) -> None:
        super().__init__(level=logging.INFO)
        self._entries: deque[LogRecordEntry] = deque(maxlen=maxlen)
        self._started_at: float = time.monotonic()
        self.warning_count: int = 0
        self.error_count: int = 0
        self.setFormatter(
            logging.Formatter(
                fmt="%(asctime)s | %(levelname)-5s | %(name)s | %(message)s",
                datefmt="%H:%M:%S",
            )
        )

    def emit(self, record: logging.LogRecord) -> None:
        if record.levelno >= logging.ERROR:
            self.error_count += 1
        elif record.levelno >= logging.WARNING:
            self.warning_count += 1

        try:
            formatted = self.format(record)
        except Exception:
            formatted = record.getMessage()

        self._entries.append(LogRecordEntry(levelno=record.levelno, line=formatted))

    def recent(self, *, limit: int = 25, min_level: int = logging.INFO) -> list[str]:
        if limit <= 0:
            return []
        matched = [e.line for e in self._entries if e.levelno >= min_level]
        return matched[-limit:]

    def summary(self) -> LogSummary:
        return LogSummary(
            uptime_seconds=max(0, int(time.monotonic() - self._started_at)),
            warning_count=self.warning_count,
            error_count=self.error_count,
            buffered_count=len(self._entries),
        )

    def clear(self) -> None:
        self._entries.clear()
        self._started_at = time.monotonic()
        self.warning_count = 0
        self.error_count = 0


_handler: RingLogHandler | None = None


def get_log_handler() -> RingLogHandler:
    """Return the singleton RingLogHandler instance."""
    global _handler
    if _handler is None:
        _handler = RingLogHandler()
    return _handler


def install_log_buffer() -> RingLogHandler:
    """Attach the ring buffer handler to the root logger idempotently."""
    handler = get_log_handler()
    root_logger = logging.getLogger()
    if handler not in root_logger.handlers:
        root_logger.addHandler(handler)
    return handler


def get_recent_logs(*, limit: int = 25, min_level: int = logging.INFO) -> list[str]:
    """Return up to `limit` recent log lines at or above `min_level`."""
    return get_log_handler().recent(limit=limit, min_level=min_level)


def get_log_summary() -> LogSummary:
    """Return process uptime and warning/error counts."""
    return get_log_handler().summary()


def clear_log_buffer() -> None:
    """Reset the in-memory log buffer (used in tests)."""
    get_log_handler().clear()
