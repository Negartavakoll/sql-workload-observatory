"""OS and SQL Server monitoring for a single experiment run.

Python and SQL Server are assumed to run on the same machine, so the PID from
SERVERPROPERTY('ProcessID') can be inspected with psutil. The PID is verified by
process name before any value is reported as a SQL Server metric; an unverified
PID reports nulls and an Error note instead of a wrong number.

A monitoring failure never terminates the workload: per-sample errors are
written to the Error column and published as null metrics.
"""
from __future__ import annotations

import csv
import logging
import math
import time
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from threading import Lock
from typing import Callable, Dict, Optional

import psutil

from config import load_settings, require_pyodbc, sanitize_error
from storage import CSV_ENCODING, MONITOR_OS_COLUMNS, MONITOR_SQL_COLUMNS, SCHEMA_VERSION

MIB = 1024 ** 2
DEFAULT_INTERVAL_SECONDS = 1.0
GAP_THRESHOLD_FACTOR = 1.5
SQLSERVER_PROCESS_NAME = "sqlservr"
RESOLVE_RETRY_SECONDS = 5.0

NO_PROCESS_ERROR = "NoSuchProcess: the expected SQL Server process is gone"
ACCESS_DENIED_ERROR = "AccessDenied: SQL Server process metrics are not readable"

SQL_SAMPLE_QUERY = """
SELECT
    (SELECT physical_memory_in_use_kb / 1024.0
     FROM sys.dm_os_process_memory) AS SQLMemoryMiB,
    (SELECT cntr_value
     FROM sys.dm_os_performance_counters
     WHERE RTRIM(object_name) = N'SQLServer:SQL Statistics'
       AND RTRIM(counter_name) = N'Batch Requests/sec'
       AND RTRIM(instance_name) = N'') AS BatchCounter,
    (SELECT cntr_value
     FROM sys.dm_os_performance_counters
     WHERE RTRIM(object_name) = N'SQLServer:Buffer Manager'
       AND RTRIM(counter_name) = N'Page life expectancy'
       AND RTRIM(instance_name) = N'') AS PageLifeExpectancy;
"""

SERVER_INFO_QUERY = """
SELECT CONVERT(int, SERVERPROPERTY('ProcessID')),
       DB_NAME(),
       CONVERT(nvarchar(256), SERVERPROPERTY('ProductVersion'));
"""


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


class SampleStore:
    """Latest monitor sample per group, readable by the live Snapshot source."""

    def __init__(self) -> None:
        self._lock = Lock()
        self._data: Dict[str, Dict[str, object]] = {}

    def update(self, group: str, values: Dict[str, object]) -> None:
        payload = dict(values)
        payload["_monotonic"] = time.monotonic()
        with self._lock:
            self._data[group] = payload

    def snapshot(self, group: str) -> Optional[Dict[str, object]]:
        with self._lock:
            values = self._data.get(group)
            return None if values is None else dict(values)

    def metrics(self, group: str) -> Optional[Dict[str, object]]:
        values = self.snapshot(group)
        if values is None:
            return None
        age = max(0.0, time.monotonic() - float(values.pop("_monotonic", time.monotonic())))
        values["sample_age_seconds"] = round(age, 3)
        return values


def sample_ticks(started: float, stop_event, interval_seconds: float = DEFAULT_INTERVAL_SECONDS):
    """Yield (perf_counter, utc_string) on a fixed schedule until stopped.

    Missed slots are skipped rather than back-filled, so a slow sample shows up
    as a Gap in the CSV instead of a burst of identical timestamps.
    """
    if interval_seconds <= 0:
        raise ValueError("interval_seconds must be greater than zero")
    slot = 1
    while True:
        target = started + slot * interval_seconds
        if stop_event.wait(max(0.0, target - time.perf_counter())):
            return
        sampled = time.perf_counter()
        yield sampled, utc_now_iso()
        elapsed = time.perf_counter() - started
        slot = max(slot + 1, int(math.floor(elapsed / interval_seconds)) + 1)


def time_values(run_id, sampled_utc, sampled, started, previous, interval_seconds):
    interval = None if previous is None else sampled - previous
    gap = int(interval is not None and interval > interval_seconds * GAP_THRESHOLD_FACTOR)
    return [
        SCHEMA_VERSION,
        run_id,
        sampled_utc,
        round(sampled - started, 3),
        None if interval is None else round(interval, 3),
        gap,
    ]


class CsvSink:
    """Minimal CSV writer wrapper exposing writerow() and flush()."""

    def __init__(self, handle) -> None:
        self._handle = handle
        self._writer = csv.writer(handle)

    def writerow(self, row) -> None:
        self._writer.writerow(row)

    def flush(self) -> None:
        self._handle.flush()


@contextmanager
def monitor_writer(path, columns):
    """Append to a monitor CSV, writing the header only for a new/empty file.

    The runner pre-creates both monitor CSVs with headers, so a monitor that dies
    before its first sample still leaves a valid, readable file behind.
    """
    target = Path(path)
    is_new = not target.exists() or target.stat().st_size == 0
    handle = target.open("a", newline="", encoding=CSV_ENCODING)
    try:
        sink = CsvSink(handle)
        if is_new:
            sink.writerow(columns)
        yield sink
    finally:
        handle.flush()
        handle.close()

class SqlProcess:
    """Tracks and verifies the local SQL Server process."""

    def __init__(
        self,
        pid: Optional[int],
        *,
        process_factory: Optional[Callable[[int], object]] = None,
        resolver: Optional[Callable[[], Optional[int]]] = None,
        logger: Optional[logging.Logger] = None,
    ) -> None:
        self._factory = process_factory or (lambda value: psutil.Process(value))
        self._resolver = resolver
        self._logger = logger or logging.getLogger(__name__)
        self.pid = pid
        self.identity_ok = False
        self.error = ""
        self._process = None
        self._last_resolution = 0.0
        if pid is not None:
            self._attach(int(pid))

    def _attach(self, pid: int) -> bool:
        self.error = ""
        self.identity_ok = False
        self.pid = pid
        try:
            process = self._factory(pid)
        except psutil.NoSuchProcess:
            self._process = None
            self.error = NO_PROCESS_ERROR
            return False
        except psutil.AccessDenied:
            self._process = None
            self.error = ACCESS_DENIED_ERROR
            return False
        except Exception as exc:
            self._process = None
            self.error = sanitize_error(exc, 200)
            return False

        name = ""
        try:
            name = str(process.name())
        except psutil.NoSuchProcess:
            self._process = None
            self.error = NO_PROCESS_ERROR
            return False
        except psutil.AccessDenied:
            self.error = ACCESS_DENIED_ERROR
        except Exception as exc:
            self.error = sanitize_error(exc, 200)

        self._process = process
        self.pid = int(getattr(process, "pid", pid))
        if not name:
            self.identity_ok = False
            self.error = self.error or ACCESS_DENIED_ERROR
            return False
        self.identity_ok = SQLSERVER_PROCESS_NAME in name.lower()
        if not self.identity_ok:
            self.error = f"unexpected process name for pid {self.pid}; identity not verified"
            self._logger.debug("PID %s is %r, not SQL Server", self.pid, name)
            return False
        try:
            process.cpu_percent(interval=None)
        except Exception:
            pass
        return True


    def _try_resolve(self) -> bool:
        """Re-resolve the PID after a restart, at most once per retry window."""
        if self._resolver is None:
            return False
        now = time.monotonic()
        if now - self._last_resolution < RESOLVE_RETRY_SECONDS:
            return False
        self._last_resolution = now
        try:
            pid = self._resolver()
        except Exception as exc:
            self.error = sanitize_error(exc, 200)
            return False
        if pid is None:
            return False
        return self._attach(int(pid))

    def _empty(self) -> Dict[str, object]:
        return {
            "sql_process_cpu_pct_of_vm": None,
            "sql_process_memory_rss_mib": None,
            "sql_process_pid": self.pid,
            "sql_process_identity_ok": self.identity_ok,
            "error": self.error,
        }

    def sample(self, logical_cpus: int = 1) -> Dict[str, object]:
        """Return SQL Server process metrics, or nulls when they are not trusted."""
        if self._process is None:
            self._try_resolve()
        if self._process is None or not self.identity_ok:
            return self._empty()
        try:
            cpu_percent = float(self._process.cpu_percent(interval=None))
            rss = float(self._process.memory_info().rss)
        except psutil.NoSuchProcess:
            self._process = None
            self.identity_ok = False
            self._try_resolve()
            self.error = NO_PROCESS_ERROR
            return self._empty()
        except psutil.AccessDenied:
            self.error = ACCESS_DENIED_ERROR
            return self._empty()
        except Exception as exc:
            self.error = sanitize_error(exc, 200)
            return self._empty()

        self.error = ""
        cores = max(1, int(logical_cpus or 1))
        return {
            "sql_process_cpu_pct_of_vm": round(cpu_percent / cores, 3),
            "sql_process_memory_rss_mib": round(rss / MIB, 2),
            "sql_process_pid": self.pid,
            "sql_process_identity_ok": True,
            "error": "",
        }


OS_VALUE_KEYS = (
    "cpu_total_pct",
    "sql_process_cpu_pct_of_vm",
    "ram_available_mib",
    "ram_used_mib",
    "ram_used_pct",
    "sql_process_memory_rss_mib",
    "sql_process_pid",
    "sql_process_identity_ok",
)

SQL_PROCESS_VALUE_KEYS = (
    "sql_process_cpu_pct_of_vm",
    "sql_process_memory_rss_mib",
    "sql_process_pid",
    "sql_process_identity_ok",
)


def collect_os_sample(
    *,
    sql_process: Optional[SqlProcess] = None,
    logical_cpus: int = 1,
    psutil_module=None,
) -> Dict[str, object]:
    """Collect one OS sample. Never raises; failures become nulls plus an Error."""
    module = psutil_module if psutil_module is not None else psutil
    sample: Dict[str, object] = {key: None for key in OS_VALUE_KEYS}
    errors = []

    try:
        sample["cpu_total_pct"] = round(float(module.cpu_percent(interval=None)), 3)
    except Exception as exc:
        errors.append("cpu: " + sanitize_error(exc, 150))

    try:
        memory = module.virtual_memory()
        total = float(memory.total)
        available = float(memory.available)
        sample["ram_available_mib"] = round(available / MIB, 2)
        sample["ram_used_mib"] = round((total - available) / MIB, 2)
        sample["ram_used_pct"] = round(float(memory.percent), 3)
    except Exception as exc:
        errors.append("memory: " + sanitize_error(exc, 150))

    if sql_process is not None:
        try:
            sql_values = sql_process.sample(logical_cpus)
        except Exception as exc:
            sql_values = {"error": sanitize_error(exc, 150)}
        for key in SQL_PROCESS_VALUE_KEYS:
            sample[key] = sql_values.get(key)
        if sql_values.get("error"):
            errors.append("sqlprocess: " + sanitize_error(sql_values["error"], 150))

    sample["error"] = " | ".join(errors)
    return sample


def monitor_os(
    path: Path,
    run_id: str,
    started: float,
    stop_event,
    *,
    sql_process: Optional[SqlProcess] = None,
    logical_cpus: int = 1,
    interval_seconds: float = DEFAULT_INTERVAL_SECONDS,
    store: Optional[SampleStore] = None,
) -> int:
    """Write monitor_os.csv until stopped and return the sample count."""
    try:
        psutil.cpu_percent(interval=None)
    except Exception:
        pass

    samples = 0
    previous = None
    with monitor_writer(path, MONITOR_OS_COLUMNS) as writer:
        for sampled, sampled_utc in sample_ticks(started, stop_event, interval_seconds):
            values = collect_os_sample(sql_process=sql_process, logical_cpus=logical_cpus)
            writer.writerow(
                time_values(run_id, sampled_utc, sampled, started, previous, interval_seconds)
                + [values[key] for key in OS_VALUE_KEYS]
                + [values["error"] or None]
            )
            writer.flush()
            if store is not None:
                store.update("os", values)
            previous = sampled
            samples += 1
    return samples


class SqlSampleState:
    """Converts the cumulative batch counter into a per-second rate."""

    def __init__(self) -> None:
        self.previous_batch: Optional[float] = None
        self.previous_time: Optional[float] = None

    def reset(self) -> None:
        self.previous_batch = None
        self.previous_time = None

    def update(self, memory_mib, batch_counter, page_life_expectancy, counter_time):
        rate = None
        if batch_counter is None:
            self.reset()
        else:
            if (
                self.previous_batch is not None
                and self.previous_time is not None
                and batch_counter >= self.previous_batch
            ):
                interval = counter_time - self.previous_time
                if interval > 0:
                    rate = round((batch_counter - self.previous_batch) / interval, 3)
            self.previous_batch = batch_counter
            self.previous_time = counter_time
        return {
            "memory_mib": None if memory_mib is None else round(float(memory_mib), 2),
            "batch_counter": batch_counter,
            "batch_requests_per_sec": rate,
            "page_life_expectancy_sec": page_life_expectancy,
        }


def collect_sql_sample(cursor, state: SqlSampleState) -> Dict[str, object]:
    """Read one DMV sample. Errors are recorded, never raised."""
    read_started = time.perf_counter()
    memory = batch = ple = None
    error = ""
    try:
        row = cursor.execute(SQL_SAMPLE_QUERY).fetchone()
        if row is None or any(value is None for value in row):
            raise ValueError("One or more DMV values are missing.")
        memory, batch, ple = row
    except Exception as exc:
        error = sanitize_error(exc, 300)
        state.reset()

    read_finished = time.perf_counter()
    counter_time = (read_started + read_finished) / 2
    if error:
        values = {
            "memory_mib": None,
            "batch_counter": None,
            "batch_requests_per_sec": None,
            "page_life_expectancy_sec": None,
        }
    else:
        values = state.update(memory, batch, ple, counter_time)
    values["read_duration_ms"] = round((read_finished - read_started) * 1000, 2)
    values["read_end_utc"] = utc_now_iso()
    values["error"] = error
    return values


def monitor_sql(
    path: Path,
    run_id: str,
    started: float,
    stop_event,
    *,
    connection_factory: Optional[Callable[[], object]] = None,
    interval_seconds: float = DEFAULT_INTERVAL_SECONDS,
    store: Optional[SampleStore] = None,
) -> int:
    """Write monitor_sql.csv until stopped and return the sample count."""
    factory = connection_factory or open_connection
    state = SqlSampleState()
    samples = 0
    previous = None
    connection = factory()
    try:
        cursor = connection.cursor()
        try:
            with monitor_writer(path, MONITOR_SQL_COLUMNS) as writer:
                for sampled, sampled_utc in sample_ticks(started, stop_event, interval_seconds):
                    values = collect_sql_sample(cursor, state)
                    writer.writerow(
                        time_values(run_id, sampled_utc, sampled, started, previous, interval_seconds)
                        + [
                            values["read_end_utc"],
                            values["read_duration_ms"],
                            values["memory_mib"],
                            values["batch_counter"],
                            values["batch_requests_per_sec"],
                            values["page_life_expectancy_sec"],
                            values["error"] or None,
                        ]
                    )
                    writer.flush()
                    if store is not None:
                        store.update("sql", values)
                    previous = sampled
                    samples += 1
        finally:
            cursor.close()
    finally:
        connection.close()
    return samples


def open_connection(settings=None, *, timeout: Optional[int] = None, autocommit: bool = True):
    """Open a monitoring connection using the centralized connection string."""
    pyodbc = require_pyodbc()
    active = settings or load_settings()
    connection = pyodbc.connect(
        active.connection_string(),
        timeout=active.connect_timeout_seconds,
        autocommit=autocommit,
    )
    connection.timeout = timeout if timeout is not None else 5
    return connection


@dataclass
class ServerInfo:
    """Identity of the SQL Server instance under test."""

    process_id: Optional[int] = None
    database: str = ""
    version: Optional[str] = None
    error: str = ""

    def as_manifest(self) -> Dict[str, object]:
        return {
            "process_id": self.process_id,
            "database": self.database or None,
            "version": self.version,
            "error": self.error or None,
        }


def inspect_server(settings=None) -> ServerInfo:
    """Read PID, database and product version. Never raises; errors are reported."""
    info = ServerInfo()
    row = None
    try:
        connection = open_connection(settings)
        try:
            cursor = connection.cursor()
            try:
                row = cursor.execute(SERVER_INFO_QUERY).fetchone()
            finally:
                cursor.close()
        finally:
            connection.close()
    except Exception as exc:
        info.error = sanitize_error(exc)
        return info

    if row:
        info.process_id = None if row[0] is None else int(row[0])
        info.database = str(row[1] or "")
        info.version = None if row[2] is None else str(row[2])
    return info


def make_pid_resolver(settings=None) -> Callable[[], Optional[int]]:
    """Resolver used to recover from a SQL Server restart that changes the PID."""

    def resolve() -> Optional[int]:
        return inspect_server(settings).process_id

    return resolve
