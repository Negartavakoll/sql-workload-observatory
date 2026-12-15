"""Entry point for the DB Workload Analyzer experiment engine.

One run executes 3 workloads x 5 concurrency levels x 3 repeats = 45 measurement
windows, each preceded by a warm-up phase and followed by a cooldown. Execution
order is shuffled per repeat with a fixed seed so the run is reproducible.

All outputs are written to a staging directory, validated, given a manifest.json
and only then published to results/experiment_<run_id>/. results/latest.json is
updated afterwards and only for completed experiments.

Exit codes: 0 completed, 2 configuration error, 3 experiment failed.
"""
from __future__ import annotations

import logging
import math
import random
import sys
import time
import psutil
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path
from threading import Barrier, Event, Lock
from typing import Callable, Dict, List, Optional, Sequence

import config
import live_metrics
import monitor_split
import storage
from metrics import RequestAccountant, RequestRecord, compute_window_statistics
from workload import QUERIES, WORKLOAD_NAMES

WORKLOADS = WORKLOAD_NAMES
LEVELS = (1, 2, 4, 8, 16)
REPEATS = 3
SEED = 20261128
WARMUP_SECONDS = 10
MEASURE_SECONDS = 60
COOLDOWN_SECONDS = 10
MONITOR_INTERVAL_SECONDS = 1.0
MONITOR_SETTLE_SECONDS = 15
LIVE_INTERVAL_SECONDS = 5.0

RESULTS_DIR = Path(__file__).resolve().parent / "results"

EXPECTED_WINDOWS = len(WORKLOADS) * len(LEVELS) * REPEATS

EXIT_OK = 0
EXIT_CONFIG_ERROR = 2
EXIT_EXPERIMENT_FAILED = 3

LOGGER = logging.getLogger("experiment")


@dataclass(frozen=True)
class ExperimentDesign:
    """Immutable description of one experiment design."""

    workloads: Sequence[str]
    levels: Sequence[int]
    repeats: int
    seed: int
    warmup_seconds: float
    measure_seconds: float
    cooldown_seconds: float
    monitor_interval_seconds: float
    monitor_settle_seconds: float
    live_interval_seconds: float

    @property
    def expected_windows(self) -> int:
        return len(self.workloads) * len(self.levels) * self.repeats

    @property
    def expected_summary_rows(self) -> int:
        return len(self.workloads) * len(self.levels)

    def validate(self) -> "ExperimentDesign":
        if not self.workloads:
            raise config.ConfigError("At least one workload is required.")
        unknown = [name for name in self.workloads if name not in QUERIES]
        if unknown:
            raise config.ConfigError("Unknown workloads: " + ", ".join(unknown))
        if not self.levels:
            raise config.ConfigError("At least one concurrency level is required.")
        for level in self.levels:
            if not isinstance(level, int) or level <= 0:
                raise config.ConfigError("Concurrency levels must be positive integers.")
        if len(set(self.levels)) != len(self.levels):
            raise config.ConfigError("Concurrency levels must be unique.")
        if not isinstance(self.repeats, int) or self.repeats <= 0:
            raise config.ConfigError("Repeats must be a positive integer.")
        for name in ("warmup_seconds", "measure_seconds"):
            value = getattr(self, name)
            if (
                not isinstance(value, (int, float))
                or not math.isfinite(value)
                or value <= 0
            ):
                raise config.ConfigError(f"{name} must be a positive finite number.")
        if not math.isfinite(self.cooldown_seconds) or self.cooldown_seconds < 0:
            raise config.ConfigError(
                "cooldown_seconds must be a finite number zero or greater."
            )
        for name in ("monitor_interval_seconds", "live_interval_seconds"):
            value = getattr(self, name)
            if (
                not isinstance(value, (int, float))
                or not math.isfinite(value)
                or value <= 0
            ):
                raise config.ConfigError(f"{name} must be a positive finite number.")
        if (
            not math.isfinite(self.monitor_settle_seconds)
            or self.monitor_settle_seconds < 0
        ):
            raise config.ConfigError(
                "monitor_settle_seconds must be a finite number zero or greater."
            )
        return self

    def as_manifest(self) -> Dict[str, object]:
        return {
            "workloads": list(self.workloads),
            "concurrency_levels": list(self.levels),
            "repeats": self.repeats,
            "seed": self.seed,
            "warmup_seconds": self.warmup_seconds,
            "measure_seconds": self.measure_seconds,
            "cooldown_seconds": self.cooldown_seconds,
            "monitor_interval_seconds": self.monitor_interval_seconds,
            "monitor_settle_seconds": self.monitor_settle_seconds,
            "live_interval_seconds": self.live_interval_seconds,
            "expected_windows": self.expected_windows,
            "expected_summary_rows": self.expected_summary_rows,
        }


DEFAULT_DESIGN = ExperimentDesign(
    workloads=WORKLOADS,
    levels=LEVELS,
    repeats=REPEATS,
    seed=SEED,
    warmup_seconds=WARMUP_SECONDS,
    measure_seconds=MEASURE_SECONDS,
    cooldown_seconds=COOLDOWN_SECONDS,
    monitor_interval_seconds=MONITOR_INTERVAL_SECONDS,
    monitor_settle_seconds=MONITOR_SETTLE_SECONDS,
    live_interval_seconds=LIVE_INTERVAL_SECONDS,
)


def error_code(error: object) -> str:
    """SQLSTATE when the driver provides one, otherwise the exception class name.

    The raw driver message is deliberately not stored: it can contain the
    connection string. This matches the historical CSV behaviour.
    """
    args = getattr(error, "args", ())
    if args:
        state = str(args[0])
        if len(state) == 5:
            return state
    return type(error).__name__


def plan_windows(rng: random.Random, design: ExperimentDesign) -> List[Dict[str, object]]:
    """Shuffle the (workload, concurrency) order once per repeat.

    Reproducible: the same seed always yields the same 45-window plan.
    """
    plan: List[Dict[str, object]] = []
    index = 0
    for repeat in range(1, design.repeats + 1):
        order = [(name, level) for name in design.workloads for level in design.levels]
        rng.shuffle(order)
        for position, (workload, concurrency) in enumerate(order, 1):
            index += 1
            plan.append(
                {
                    "window_index": index,
                    "repeat": repeat,
                    "order_in_block": position,
                    "workload": workload,
                    "concurrency": concurrency,
                }
            )
    return plan


def run_phase(
    query: str,
    concurrency: int,
    duration_seconds: float,
    *,
    connection_string: str,
    connect_timeout_seconds: int,
    query_timeout_seconds: int,
    accountant: Optional[RequestAccountant] = None,
    collect: bool = True,
    on_start: Optional[Callable[[Dict[str, object]], None]] = None,
):
    """Run one bounded phase with `concurrency` synchronized workers.

    A request is admitted only when it starts before the deadline. Returns
    (timing, records); timing holds the UTC start and the perf_counter deadline.
    """
    pyodbc = config.require_pyodbc()
    timing: Dict[str, object] = {}

    def start_clock() -> None:
        timing["utc"] = storage.utc_now()
        timing["start"] = time.perf_counter()
        timing["deadline"] = timing["start"] + duration_seconds
        if on_start is not None:
            on_start(timing)

    barrier = Barrier(concurrency, action=start_clock)

    def worker() -> List[RequestRecord]:
        records: List[RequestRecord] = []
        barrier.wait()
        deadline = timing["deadline"]
        while True:
            started = time.perf_counter()
            if started >= deadline:
                break
            if accountant is not None:
                accountant.admit()
            error = ""
            try:
                connection = pyodbc.connect(
                    connection_string, timeout=connect_timeout_seconds
                )
                try:
                    connection.timeout = query_timeout_seconds
                    cursor = connection.cursor()
                    try:
                        cursor.execute(query)
                        cursor.fetchall()
                    finally:
                        cursor.close()
                finally:
                    connection.close()
            except Exception as exc:
                error = error_code(exc)
            record = RequestRecord(started=started, ended=time.perf_counter(), error=error)
            if collect:
                records.append(record)
            if accountant is not None:
                accountant.record(record, count_admission=False)
        return records

    pool = ThreadPoolExecutor(max_workers=concurrency)
    futures = [pool.submit(worker) for _ in range(concurrency)]
    try:
        outcomes = [future.result() for future in futures]
    finally:
        pool.shutdown(wait=True)

    records = [record for outcome in outcomes for record in outcome]
    return timing, records


def window_row(*, run_id, seed, window, timing, stats):
    """Build one windows.csv row from a WindowStatistics result."""
    start_utc = timing["utc"]
    return {
        "SchemaVersion": storage.SCHEMA_VERSION,
        "RunId": run_id,
        "Seed": seed,
        "Block": window["repeat"],
        "OrderInBlock": window["order_in_block"],
        "Workload": window["workload"],
        "Concurrency": window["concurrency"],
        "WindowStartUTC": storage.format_utc(start_utc),
        "WindowEndUTC": storage.format_utc(
            start_utc + timedelta(seconds=stats.window_seconds)
        ),
        "WindowSeconds": stats.window_seconds,
        "SuccessfulWithinWindow": stats.successful_within_window,
        "SuccessfulAdmitted": stats.successful_admitted,
        "FailedAdmitted": stats.failed_admitted,
        "CompletedAfterWindow": stats.completed_after_window,
        "DrainSeconds": stats.drain_seconds,
        "ThroughputReqSec": stats.throughput_req_sec,
        "MeanMs": stats.mean_ms,
        "MedianMs": stats.median_ms,
        "P95Ms": stats.p95_ms,
        "WindowIndex": window["window_index"],
    }


def request_rows(run_id, window, timing, records):
    """Yield requests.csv rows for one window, in REQUEST_COLUMNS order."""
    base_utc = timing["utc"]
    started = timing["start"]
    deadline = timing["deadline"]
    for record in records:
        yield [
            storage.SCHEMA_VERSION,
            run_id,
            window["repeat"],
            window["workload"],
            window["concurrency"],
            storage.format_utc(base_utc + timedelta(seconds=record.started - started)),
            storage.format_utc(base_utc + timedelta(seconds=record.ended - started)),
            round(record.duration_ms, 3),
            "Success" if record.succeeded else "Failed",
            record.error,
            int(record.ended <= deadline),
            window["window_index"],
        ]


def csv_row_count(path: Path) -> int:
    """Count data rows in a CSV file, tolerating a missing file."""
    target = Path(path)
    if not target.is_file():
        return 0
    with target.open(encoding=storage.CSV_ENCODING, newline="") as handle:
        return max(0, sum(1 for _ in handle) - 1)


def line_count(path: Path) -> int:
    """Count non-empty lines in a headerless file such as live_snapshots.jsonl."""
    target = Path(path)
    if not target.is_file():
        return 0
    with target.open(encoding="utf-8") as handle:
        return sum(1 for line in handle if line.strip())


def start_monitors(*, archive, settings, design, run_id, started, process, logical_cpus,
                   stop_event, os_store, sql_store):
    """Start both monitor threads. The CSVs already exist with headers."""
    pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="monitor")
    os_task = pool.submit(
        monitor_split.monitor_os,
        archive.path(storage.MONITOR_OS_FILE),
        run_id,
        started,
        stop_event,
        sql_process=process,
        logical_cpus=logical_cpus,
        interval_seconds=design.monitor_interval_seconds,
        store=os_store,
    )
    sql_task = pool.submit(
        monitor_split.monitor_sql,
        archive.path(storage.MONITOR_SQL_FILE),
        run_id,
        started,
        stop_event,
        connection_factory=lambda: monitor_split.open_connection(settings),
        interval_seconds=design.monitor_interval_seconds,
        store=sql_store,
    )
    return pool, os_task, sql_task


def monitor_problems(os_task, sql_task):
    """Return non-fatal monitor failures that have already happened."""
    problems = []
    for name, task in (("os", os_task), ("sql", sql_task)):
        if task is not None and task.done() and task.exception() is not None:
            detail = config.sanitize_error(task.exception(), 300)
            problems.append(f"{name} monitor stopped early: {detail}")
    return problems


def shutdown_monitors(pool, os_task, sql_task, stop_event, timeout: float = 60.0):
    """Stop both monitors and report any failure to finish cleanly."""
    problems = []
    stop_event.set()
    timed_out = False
    for name, task in (("os", os_task), ("sql", sql_task)):
        if task is None:
            continue
        try:
            task.result(timeout=timeout)
        except Exception as exc:
            problems.append(f"{name} monitor failed: {config.sanitize_error(exc, 300)}")
            timed_out = True
    if pool is not None:
        pool.shutdown(wait=not timed_out)
    return problems


def run_window(state, design, connection_string, window):
    """Warm up, measure, persist and log exactly one of the 45 windows."""
    writer = state["writer"]
    accountant = state["accountant"]
    live_context = state["live_context"]
    query = QUERIES[window["workload"]]

    LOGGER.info(
        "Window %s/%s | repeat %s | %s | C=%s",
        window["window_index"], design.expected_windows, window["repeat"],
        window["workload"], window["concurrency"],
    )
    live_context.begin_window(
        window,
        accountant=accountant,
        window_seconds=design.warmup_seconds,
        deadline=float("inf"),
    )

    phase_kwargs = {
        "connection_string": connection_string,
        "connect_timeout_seconds": state["connect_timeout_seconds"],
        "query_timeout_seconds": state["query_timeout_seconds"],
    }

    _, warm_records = run_phase(
        query, window["concurrency"], design.warmup_seconds, collect=True, **phase_kwargs
    )
    if not any(record.succeeded for record in warm_records):
        raise RuntimeError(
            f"No successful warm-up requests: {window['workload']}, "
            f"C={window['concurrency']}"
        )

    def on_start(timing):
        live_context.start_measurement(
            timing["start"],
            accountant=accountant,
            window_seconds=design.measure_seconds,
            deadline=timing["deadline"],
        )

    timing, records = run_phase(
        query, window["concurrency"], design.measure_seconds,
        accountant=accountant, collect=True, on_start=on_start, **phase_kwargs
    )

    stats = compute_window_statistics(
        records, deadline=timing["deadline"], window_seconds=design.measure_seconds
    )
    for row in request_rows(state["run_id"], window, timing, records):
        writer.write_request(row)
    writer.add_latencies(
        window["workload"],
        window["concurrency"],
        [record.duration_ms for record in records if record.succeeded],
    )
    row = window_row(
        run_id=state["run_id"], seed=design.seed, window=window, timing=timing, stats=stats
    )
    writer.write_window(row)
    writer.flush()

    live_context.clear_measurement()
    LOGGER.info(
        "  throughput=%s req/s | p95=%s ms | failed=%s | late=%s",
        stats.throughput_req_sec, stats.p95_ms, stats.failed_admitted,
        stats.completed_after_window,
    )
    if design.cooldown_seconds:
        time.sleep(design.cooldown_seconds)


class LiveContext:
    """Thread-safe, atomically replaced window context for live Snapshots.

    Window identity, measurement start and accounting reset are replaced in one
    locked operation. capture() copies the window and the accounting snapshot
    together, so a Snapshot cannot combine identifiers from one window with
    counters from another. OS and SQL metrics are collected after the lock is
    released.
    """

    def __init__(self) -> None:
        self._lock = Lock()
        self._window: Optional[Dict[str, object]] = None
        self._measurement_start: Optional[float] = None
        self._sequence = 0

    def begin_window(
        self,
        window: Optional[Dict[str, object]],
        *,
        accountant: Optional[RequestAccountant] = None,
        window_seconds: Optional[float] = None,
        deadline: Optional[float] = None,
    ) -> None:
        snapshot = None if window is None else dict(window)
        if snapshot is not None and window_seconds is not None:
            snapshot["window_seconds"] = float(window_seconds)
        with self._lock:
            self._window = snapshot
            self._measurement_start = None
            self._begin_accounting_locked(
                accountant, snapshot, window_seconds, deadline
            )

    def start_measurement(
        self,
        started: float,
        *,
        accountant: Optional[RequestAccountant] = None,
        window_seconds: Optional[float] = None,
        deadline: Optional[float] = None,
    ) -> None:
        with self._lock:
            self._measurement_start = float(started)
            if window_seconds is not None and self._window is not None:
                self._window = dict(self._window)
                self._window["window_seconds"] = float(window_seconds)
            self._begin_accounting_locked(
                accountant,
                self._window,
                window_seconds,
                deadline,
                started=self._measurement_start,
            )

    def clear_measurement(self) -> None:
        with self._lock:
            self._measurement_start = None

    @staticmethod
    def _begin_accounting_locked(
        accountant: Optional[RequestAccountant],
        window: Optional[Dict[str, object]],
        window_seconds: Optional[float],
        deadline: Optional[float],
        *,
        started: Optional[float] = None,
    ) -> None:
        if accountant is None:
            return
        if window is None or window_seconds is None or deadline is None:
            raise ValueError('accounting context is incomplete')
        accountant.begin_window(
            workload=window["workload"],
            concurrency=window["concurrency"],
            repeat=window["repeat"],
            window_index=window["window_index"],
            window_seconds=float(window_seconds),
            deadline=float(deadline),
            started=started,
        )

    def capture(
        self, accountant: Optional[RequestAccountant] = None
    ) -> Dict[str, object]:
        with self._lock:
            self._sequence += 1
            return {
                "sequence": self._sequence,
                "window": None if self._window is None else dict(self._window),
                "measurement_start": self._measurement_start,
                "accounting": None if accountant is None else accountant.snapshot(),
            }


def build_live_snapshot(state, design, is_final=False, status=None):
    """Snapshot source for the live publisher. Reads only thread-safe state."""
    context = state["live_context"].capture(state["accountant"])
    now = time.perf_counter()
    measurement_start = context["measurement_start"]
    active_status = status or (state.get("status") if is_final else live_metrics.STATUS_RUNNING)
    return live_metrics.build_snapshot(
        run_id=state["run_id"],
        status=active_status or live_metrics.STATUS_RUNNING,
        sequence=context["sequence"],
        timestamp_utc=storage.format_utc(),
        elapsed_seconds=now - state["started"],
        measurement_elapsed_seconds=(
            None if measurement_start is None else max(0.0, now - measurement_start)
        ),
        window=context["window"],
        accounting=context["accounting"],
        os_metrics=state["os_store"].metrics("os"),
        sql_metrics=state["sql_store"].metrics("sql"),
        total_windows=design.expected_windows,
        is_final=is_final,
    )


def stop_live(state, design):
    """Publish exactly one final Snapshot, then close the publisher."""
    live = state.get("live")
    if live is None:
        return
    try:
        final = build_live_snapshot(state, design, is_final=True, status=state.get("status"))
        live.stop(final)
    except Exception as exc:
        state["warnings"].append("final live snapshot failed: " + config.sanitize_error(exc, 300))
    LOGGER.info(
        "Live snapshots published=%s errors=%s",
        live.snapshots_published, live.publisher_errors,
    )


def run_experiment_loop(state, settings, design):
    """Start monitors and the live publisher, then execute every planned window."""
    connection_string = settings.connection_string()

    state["sql_info"] = monitor_split.inspect_server(settings)
    if state["sql_info"].error:
        state["warnings"].append("server inspection failed: " + state["sql_info"].error)

    logical_cpus = psutil.cpu_count(logical=True) or 1
    process = monitor_split.SqlProcess(
        state["sql_info"].process_id,
        resolver=monitor_split.make_pid_resolver(settings),
        logger=LOGGER,
    )
    if state["sql_info"].process_id is not None and not process.identity_ok:
        message = "SQL Server process identity not verified: " + process.error
        state["warnings"].append(message)
        LOGGER.warning(message)

    publisher = live_metrics.create_publisher(
        settings.live_publisher, state["archive"].path(storage.LIVE_SNAPSHOTS_FILE)
    )
    live = live_metrics.LiveMetricsPublisher(
        snapshot_source=lambda: build_live_snapshot(state, design),
        publisher=publisher,
        interval_seconds=settings.live_interval_seconds,
        logger=LOGGER,
    )
    state["live"] = live
    live.start()

    state["pool"], state["os_task"], state["sql_task"] = start_monitors(
        archive=state["archive"],
        settings=settings,
        design=design,
        run_id=state["run_id"],
        started=state["started"],
        process=process,
        logical_cpus=logical_cpus,
        stop_event=state["stop_event"],
        os_store=state["os_store"],
        sql_store=state["sql_store"],
    )

    if design.monitor_settle_seconds:
        LOGGER.info("Monitor settle delay %.1fs", design.monitor_settle_seconds)
        time.sleep(design.monitor_settle_seconds)

    seen_problems = set()
    for window in plan_windows(random.Random(design.seed), design):
        for problem in monitor_problems(state["os_task"], state["sql_task"]):
            if problem not in seen_problems:
                seen_problems.add(problem)
                state["warnings"].append(problem)
                LOGGER.warning(problem)
        run_window(state, design, connection_string, window)


def resolve_status(state, design):
    """Decide the final status. Returns (status, blocking_error_or_None)."""
    completed = len(state["writer"].window_rows)
    if state["errors"]:
        return live_metrics.STATUS_FAILED, None
    if completed < design.expected_windows:
        return live_metrics.STATUS_FAILED, (
            f"only {completed} of {design.expected_windows} windows completed"
        )
    if state["warnings"]:
        return live_metrics.STATUS_COMPLETED_WITH_WARNINGS, None
    return live_metrics.STATUS_COMPLETED, None


def finalize_experiment(state, settings, design):
    """Write the manifest and publish the experiment. Returns an exit code."""
    archive = state["archive"]
    writer = state["writer"]
    status = state["status"]
    counts = {
        "expected_windows": design.expected_windows,
        "expected_summary_rows": design.expected_summary_rows,
        "completed_windows": len(writer.window_rows),
        "summary_rows": writer.summary_group_count(),
        "request_rows": csv_row_count(archive.path(storage.REQUESTS_FILE)),
        "os_samples": csv_row_count(archive.path(storage.MONITOR_OS_FILE)),
        "sql_samples": csv_row_count(archive.path(storage.MONITOR_SQL_FILE)),
        "live_snapshots": line_count(archive.path(storage.LIVE_SNAPSHOTS_FILE)),
    }
    design_manifest = design.as_manifest()
    design_manifest["live_interval_seconds"] = settings.live_interval_seconds
    manifest = storage.build_manifest(
        run_id=state["run_id"],
        status=status,
        started_utc=storage.format_utc(state["started_utc"]),
        ended_utc=storage.format_utc(storage.utc_now()),
        design=design_manifest,
        configuration=settings.describe(),
        sql_server=state["sql_info"].as_manifest(),
        counts=counts,
        outputs=list(storage.REQUIRED_OUTPUTS),
        errors=state["errors"],
        warnings=state["warnings"],
    )
    try:
        destination = writer.finalize(status, manifest)
    except Exception as exc:
        LOGGER.error("Publishing the experiment failed: %s", config.sanitize_error(exc, 500))
        return EXIT_EXPERIMENT_FAILED
    LOGGER.info(
        "EXPERIMENT %s | windows=%s | %s", status.upper(), counts["completed_windows"], destination
    )
    if status in live_metrics.COMPLETED_STATUSES:
        return EXIT_OK
    return EXIT_EXPERIMENT_FAILED


def execute_experiment(settings, design):
    """Create the staging folder, run the experiment and publish the result."""
    run_id = storage.new_run_id()
    archive = storage.ExperimentArchive(RESULTS_DIR, run_id)
    archive.prepare()
    writer = storage.ExperimentWriter(archive)
    try:
        writer.open_detail_files()
        storage.write_csv(
            archive.path(storage.MONITOR_OS_FILE), storage.MONITOR_OS_COLUMNS, []
        )
        storage.write_csv(
            archive.path(storage.MONITOR_SQL_FILE), storage.MONITOR_SQL_COLUMNS, []
        )
    except Exception:
        archive.cleanup_staging()
        raise

    state = {
        "run_id": run_id,
        "archive": archive,
        "writer": writer,
        "started_utc": storage.utc_now(),
        "started": time.perf_counter(),
        "connect_timeout_seconds": settings.connect_timeout_seconds,
        "query_timeout_seconds": settings.query_timeout_seconds,
        "os_store": monitor_split.SampleStore(),
        "sql_store": monitor_split.SampleStore(),
        "accountant": RequestAccountant(),
        "stop_event": Event(),
        "live_context": LiveContext(),
        "errors": [],
        "warnings": [],
        "status": live_metrics.STATUS_FAILED,
        "sql_info": monitor_split.ServerInfo(),
        "pool": None,
        "os_task": None,
        "sql_task": None,
        "live": None,
    }
    LOGGER.info(
        "Run %s | expected windows %s | live publisher %s",
        run_id, design.expected_windows, settings.live_publisher,
    )

    try:
        run_experiment_loop(state, settings, design)
    except KeyboardInterrupt:
        state["errors"].append("interrupted by user")
        LOGGER.error("Experiment interrupted by user.")
    except Exception as exc:
        state["errors"].append(config.sanitize_error(exc, 800))
        LOGGER.error("Experiment failed: %s", state["errors"][-1])
    finally:
        state["warnings"].extend(
            shutdown_monitors(
                state["pool"], state["os_task"], state["sql_task"], state["stop_event"]
            )
        )
        status, blocking_error = resolve_status(state, design)
        if blocking_error:
            state["errors"].append(blocking_error)
            LOGGER.error(blocking_error)
        state["status"] = status
        stop_live(state, design)

    return finalize_experiment(state, settings, design)


def main() -> int:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    try:
        design = DEFAULT_DESIGN.validate()
        settings = config.load_settings()
    except config.ConfigError as exc:
        LOGGER.error("Configuration error: %s", exc)
        return EXIT_CONFIG_ERROR

    try:
        return execute_experiment(settings, design)
    except KeyboardInterrupt:
        LOGGER.error("Experiment interrupted by user.")
        return EXIT_EXPERIMENT_FAILED
    except config.ConfigError as exc:
        LOGGER.error("Configuration error: %s", exc)
        return EXIT_CONFIG_ERROR
    except Exception as exc:
        LOGGER.error("Experiment failed: %s", config.sanitize_error(exc, 800))
        return EXIT_EXPERIMENT_FAILED


if __name__ == "__main__":
    sys.exit(main())
