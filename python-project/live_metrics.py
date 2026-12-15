"""Versioned live Snapshot production for the Python workload engine.

The engine publishes compact, aggregated JSON snapshots while an experiment is
running. Snapshots are approximate rolling measurements and are never used to
compute or overwrite the final CSV results.

A future Spring Boot adapter only has to implement the :class:`Publisher`
protocol; the workload engine never imports an HTTP client and never hard-codes
a backend URL.

Snapshot contract (schema_version 1.0) is documented in README.md. Missing
values are always null, never zero.
"""
from __future__ import annotations

import json
import logging
import math
import threading
import time
from pathlib import Path
from typing import Callable, Dict, Optional, Protocol

from config import ConfigError

SNAPSHOT_SCHEMA_VERSION = "1.0"

STATUS_RUNNING = "running"
STATUS_COMPLETED = "completed"
STATUS_COMPLETED_WITH_WARNINGS = "completed_with_warnings"
STATUS_FAILED = "failed"

COMPLETED_STATUSES = (STATUS_COMPLETED, STATUS_COMPLETED_WITH_WARNINGS)

OS_METRIC_KEYS = (
    "cpu_total_pct",
    "ram_used_mib",
    "ram_available_mib",
    "ram_used_pct",
    "sql_process_cpu_pct_of_vm",
    "sql_process_memory_rss_mib",
    "sql_process_pid",
    "sql_process_identity_ok",
    "sample_age_seconds",
    "error",
)

SQL_METRIC_KEYS = (
    "memory_mib",
    "batch_requests_per_sec",
    "page_life_expectancy_sec",
    "read_duration_ms",
    "sample_age_seconds",
    "error",
)

SNAPSHOT_KEYS = (
    "schema_version",
    "sequence",
    "run_id",
    "timestamp_utc",
    "experiment_status",
    "is_final",
    "current_workload",
    "current_concurrency",
    "current_repeat",
    "current_window",
    "total_windows",
    "window_seconds",
    "elapsed_seconds",
    "measurement_elapsed_seconds",
    "os",
    "sql_server",
    "workload",
    "note",
)


def _metric(value: object, digits: int = 3) -> Optional[float]:
    """Round a numeric metric, passing None through instead of using zero."""
    if value is None:
        return None
    try:
        return round(float(value), digits)
    except (TypeError, ValueError):
        return None


def _metric_block(values: Optional[Dict[str, object]], keys) -> Dict[str, object]:
    values = values or {}
    block: Dict[str, object] = {}
    for key in keys:
        item = values.get(key)
        if key == "error":
            block[key] = item if item else None
        elif key in ("sql_process_pid", "sql_process_identity_ok"):
            block[key] = item
        else:
            block[key] = _metric(item)
    return block


def build_snapshot(
    *,
    run_id: str,
    status: str,
    sequence: int,
    timestamp_utc: str,
    elapsed_seconds: Optional[float] = None,
    measurement_elapsed_seconds: Optional[float] = None,
    window: Optional[Dict[str, object]] = None,
    accounting: Optional[Dict[str, object]] = None,
    os_metrics: Optional[Dict[str, object]] = None,
    sql_metrics: Optional[Dict[str, object]] = None,
    total_windows: Optional[int] = None,
    is_final: bool = False,
    note: Optional[str] = None,
) -> Dict[str, object]:
    """Build one compact Snapshot dictionary. Pure function, easy to test."""
    window = dict(window or {})
    accounting = dict(accounting or {})
    rolling = dict(accounting.get("rolling_latency_ms") or {})

    return {
        "schema_version": SNAPSHOT_SCHEMA_VERSION,
        "sequence": int(sequence),
        "run_id": run_id,
        "timestamp_utc": timestamp_utc,
        "experiment_status": status,
        "is_final": bool(is_final),
        "current_workload": window.get("workload"),
        "current_concurrency": window.get("concurrency"),
        "current_repeat": window.get("repeat"),
        "current_window": window.get("window_index"),
        "total_windows": total_windows,
        "window_seconds": _metric(window.get("window_seconds")),
        "elapsed_seconds": _metric(elapsed_seconds),
        "measurement_elapsed_seconds": _metric(measurement_elapsed_seconds),
        "os": _metric_block(os_metrics, OS_METRIC_KEYS),
        "sql_server": _metric_block(sql_metrics, SQL_METRIC_KEYS),
        "workload": {
            "active_workers": window.get("concurrency"),
            "admitted_requests": accounting.get("admitted_requests"),
            "successful_requests": accounting.get("successful_requests"),
            "failed_requests": accounting.get("failed_requests"),
            "completed_requests": accounting.get("completed_requests"),
            "successful_within_window": accounting.get("successful_within_window"),
            "completed_after_window": accounting.get("completed_after_window"),
            "throughput_req_sec": _metric(accounting.get("throughput_req_sec")),
            "rolling_throughput_req_sec": _metric(
                accounting.get("rolling_throughput_req_sec")
            ),
            "rolling_window_seconds": _metric(
                accounting.get("rolling_window_seconds")
            ),
            "rolling_span_seconds": _metric(accounting.get("rolling_span_seconds")),
            "success_rate": _metric(accounting.get("success_rate"), 6),
            "error_rate": _metric(accounting.get("error_rate"), 6),
            "rolling_latency_ms": {
                "mean": _metric(rolling.get("mean")),
                "median": _metric(rolling.get("median")),
                "p95": _metric(rolling.get("p95")),
                "sample_count": rolling.get("sample_count"),
            },
        },
        "note": note,
    }


class Publisher(Protocol):
    """Boundary a future Spring Boot exporter implements.

    publish() may raise; the publisher thread isolates and counts failures so a
    broken transport can never stop the workload or corrupt the experiment.
    """

    name: str

    def publish(self, snapshot: Dict[str, object]) -> None:
        ...

    def close(self) -> None:
        ...


class NullPublisher:
    """Discards every snapshot. Useful when live metrics are disabled."""

    name = "none"

    def publish(self, snapshot: Dict[str, object]) -> None:
        return None

    def close(self) -> None:
        return None


class JsonlFilePublisher:
    """Local JSONL publisher used for tests, smoke runs and offline replay."""

    name = "jsonl"

    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self.count = 0
        self._lock = threading.Lock()
        self._handle = None

    def publish(self, snapshot: Dict[str, object]) -> None:
        line = json.dumps(snapshot, ensure_ascii=False, separators=(",", ":"))
        with self._lock:
            if self._handle is None:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                self._handle = self.path.open("a", encoding="utf-8", newline="\n")
            self._handle.write(line + "\n")
            self._handle.flush()
            self.count += 1

    def close(self) -> None:
        with self._lock:
            if self._handle is not None:
                self._handle.flush()
                self._handle.close()
                self._handle = None


def create_publisher(name: str, path: Optional[Path] = None) -> Publisher:
    """Factory used by the runner so transport choice stays configurable."""
    normalized = (name or "none").strip().lower()
    if normalized == "none":
        return NullPublisher()
    if normalized == "jsonl":
        if path is None:
            raise ConfigError("A jsonl publisher requires an output path.")
        return JsonlFilePublisher(path)
    raise ConfigError(f"Unknown live publisher: {name!r}")


class LiveMetricsPublisher:
    """Periodic Snapshot producer with a bounded, coalescing publish loop.

    There is no queue: the loop publishes synchronously in its own thread and
    skips missed ticks when a publish is slow. Memory use is therefore constant
    and a slow or failing publisher can never build a backlog or block workers.
    """

    def __init__(
        self,
        snapshot_source: Callable[[], Optional[Dict[str, object]]],
        publisher: Publisher,
        interval_seconds: float = 5.0,
        logger: Optional[logging.Logger] = None,
    ) -> None:
        if not math.isfinite(interval_seconds) or interval_seconds <= 0:
            raise ValueError("interval_seconds must be a positive finite number")
        self.snapshot_source = snapshot_source
        self.publisher = publisher
        self.interval_seconds = float(interval_seconds)
        self.logger = logger or logging.getLogger(__name__)
        self.snapshots_published = 0
        self.publisher_errors = 0
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._final_snapshot: Optional[Dict[str, object]] = None

    def start(self) -> None:
        if self._thread is not None:
            return
        self._thread = threading.Thread(
            target=self._run, name="live-metrics", daemon=True
        )
        self._thread.start()

    def stop(self, final_snapshot: Optional[Dict[str, object]] = None,
             timeout: float = 10.0) -> None:
        """Stop the loop, publish one final Snapshot, then close the publisher."""
        self._final_snapshot = final_snapshot
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout)
            if self._thread.is_alive():
                self.logger.warning("Live metrics thread did not stop in time.")
            self._thread = None
            return

        # Never started: release the publisher here so nothing leaks.
        if final_snapshot is not None:
            self._publish_once(final_snapshot)
        try:
            self.publisher.close()
        except Exception as exc:
            self.publisher_errors += 1
            self.logger.warning("Closing live publisher failed: %s", exc)

    def _publish_once(self, snapshot: Optional[Dict[str, object]] = None) -> None:
        try:
            payload = snapshot if snapshot is not None else self.snapshot_source()
            if payload is None:
                return
            self.publisher.publish(payload)
            self.snapshots_published += 1
        except Exception as exc:
            self.publisher_errors += 1
            self.logger.warning("Live snapshot publish failed: %s", exc)

    def _run(self) -> None:
        interval = self.interval_seconds
        next_tick = time.monotonic() + interval
        while True:
            if self._stop.wait(max(0.0, next_tick - time.monotonic())):
                break
            self._publish_once()
            next_tick += interval
            now = time.monotonic()
            if next_tick <= now:
                next_tick = now + interval

        if self._final_snapshot is not None:
            self._publish_once(self._final_snapshot)

        try:
            self.publisher.close()
        except Exception as exc:
            self.publisher_errors += 1
            self.logger.warning("Closing live publisher failed: %s", exc)
