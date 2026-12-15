"""CSV schemas, experiment finalization and historical file management.

One experiment owns one directory. Data is written into a staging directory,
validated, given a manifest.json, and only then moved atomically into
``results/experiment_<run_id>/``. ``results/latest.json`` is rewritten only after
a complete experiment has been published, using a temp file plus os.replace so a
reader never sees a partial document.

Failed runs are preserved under ``results/failed/experiment_<run_id>/`` so a
failed attempt can never be mistaken for a completed experiment.

Every CSV carries SchemaVersion as its first column. New columns are appended so
the historical column order stays readable.
"""
from __future__ import annotations

import csv
import json
import os
import platform
import shutil
import statistics
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

from config import sanitize_error
from live_metrics import COMPLETED_STATUSES, STATUS_FAILED
from metrics import pooled_latency_statistics

SCHEMA_VERSION = "1.0"

CSV_ENCODING = "utf-8-sig"
CSV_NEWLINE = ""

MONITOR_TIME_COLUMNS = (
    "SchemaVersion",
    "RunId",
    "SampleTimeUTC",
    "ElapsedSec",
    "SampleIntervalSec",
    "Gap",
)

MONITOR_OS_COLUMNS = MONITOR_TIME_COLUMNS + (
    "TotalCpuPct",
    "SqlProcessCpuPctOfVM",
    "AvailableRamMiB",
    "RamUsedMiB",
    "RamUsedPct",
    "SqlProcessMemoryRssMiB",
    "SqlProcessPid",
    "SqlProcessIdentityOk",
    "Error",
)

MONITOR_SQL_COLUMNS = MONITOR_TIME_COLUMNS + (
    "SqlReadEndUTC",
    "SqlReadMs",
    "SqlMemoryMiB",
    "BatchCounter",
    "BatchRequestsPerSec",
    "PageLifeExpectancySec",
    "Error",
)

REQUEST_COLUMNS = (
    "SchemaVersion",
    "RunId",
    "Block",
    "Workload",
    "Concurrency",
    "StartTimeUTC",
    "EndTimeUTC",
    "ResponseTimeMs",
    "Status",
    "ErrorType",
    "CompletedWithinWindow",
    "WindowIndex",
)

WINDOW_COLUMNS = (
    "SchemaVersion",
    "RunId",
    "Seed",
    "Block",
    "OrderInBlock",
    "Workload",
    "Concurrency",
    "WindowStartUTC",
    "WindowEndUTC",
    "WindowSeconds",
    "SuccessfulWithinWindow",
    "SuccessfulAdmitted",
    "FailedAdmitted",
    "CompletedAfterWindow",
    "DrainSeconds",
    "ThroughputReqSec",
    "MeanMs",
    "MedianMs",
    "P95Ms",
    "WindowIndex",
)

SUMMARY_COLUMNS = (
    "SchemaVersion",
    "RunId",
    "Seed",
    "Workload",
    "Concurrency",
    "Repetitions",
    "MeasurementSeconds",
    "TotalAdmittedRequests",
    "TotalSuccessfulAdmitted",
    "TotalFailedAdmitted",
    "TotalSuccessfulWithinWindow",
    "TotalCompletedAfterWindow",
    "ThroughputReqSec",
    "MeanMs",
    "MedianMs",
    "P95Ms",
    "LatencySampleCount",
    "MaxDrainSeconds",
    "OSSamples",
    "OSGaps",
    "MeanVMCPU",
    "MeanSQLProcessCPU",
    "MeanAvailableRAMMiB",
    "MeanRamUsedMiB",
    "SQLSamples",
    "SQLGaps",
    "SQLReadErrors",
    "MeanSQLReadMs",
    "MeanBatchRequestsPerSec",
    "MeanPLESeconds",
)

MONITOR_OS_FILE = "monitor_os.csv"
MONITOR_SQL_FILE = "monitor_sql.csv"
REQUESTS_FILE = "requests.csv"
WINDOWS_FILE = "windows.csv"
SUMMARY_FILE = "experiment_summary.csv"
LIVE_SNAPSHOTS_FILE = "live_snapshots.jsonl"
MANIFEST_FILE = "manifest.json"
LATEST_FILE = "latest.json"

REQUIRED_OUTPUTS = (
    MONITOR_OS_FILE,
    MONITOR_SQL_FILE,
    REQUESTS_FILE,
    WINDOWS_FILE,
    SUMMARY_FILE,
)

EXPECTED_HEADERS = {
    MONITOR_OS_FILE: MONITOR_OS_COLUMNS,
    MONITOR_SQL_FILE: MONITOR_SQL_COLUMNS,
    REQUESTS_FILE: REQUEST_COLUMNS,
    WINDOWS_FILE: WINDOW_COLUMNS,
    SUMMARY_FILE: SUMMARY_COLUMNS,
}


class PublicationError(RuntimeError):
    """Raised when an experiment cannot be published safely."""


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def format_utc(value: Optional[datetime] = None) -> str:
    moment = value or utc_now()
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(timezone.utc).isoformat(timespec="milliseconds")


def parse_utc(text: str) -> datetime:
    """Parse an ISO-8601 timestamp and normalize it to aware UTC."""
    moment = datetime.fromisoformat(str(text).strip())
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(timezone.utc)


def new_run_id(moment: Optional[datetime] = None) -> str:
    stamp = (moment or utc_now()).astimezone(timezone.utc)
    return stamp.strftime("%Y%m%d_%H%M%S_%fZ")


def csv_value(value: object) -> object:
    """Map a Python value to a CSV cell. None means unknown and stays empty."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, datetime):
        return format_utc(value)
    return value


def to_float(value: object) -> Optional[float]:
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def to_int(value: object, default: int = 0) -> int:
    number = to_float(value)
    return default if number is None else int(number)


def mean_of(rows: Iterable[Dict[str, object]], column: str) -> Optional[float]:
    """Mean of the present values in a column. Missing values are skipped."""
    values = [number for number in (to_float(row.get(column)) for row in rows)
              if number is not None]
    return round(statistics.mean(values), 3) if values else None


def read_monitor_rows(path: Path) -> List[Dict[str, object]]:
    """Read a monitor CSV and attach a parsed UTC datetime under ``_utc``."""
    with Path(path).open(encoding=CSV_ENCODING, newline=CSV_NEWLINE) as handle:
        rows = list(csv.DictReader(handle))
    for row in rows:
        row["_utc"] = parse_utc(row["SampleTimeUTC"])
    return rows


def _window_samples(window: Dict[str, object], rows: Sequence[Dict[str, object]]):
    """Rows whose SampleTimeUTC falls in [WindowStartUTC, WindowEndUTC)."""
    start = parse_utc(window["WindowStartUTC"])
    end = parse_utc(window["WindowEndUTC"])
    return [row for row in rows if start <= row["_utc"] < end]


def summary_rows(
    windows: Sequence[Dict[str, object]],
    *,
    latencies: Optional[Dict[Tuple[str, int], Sequence[float]]] = None,
    os_rows: Sequence[Dict[str, object]] = (),
    sql_rows: Sequence[Dict[str, object]] = (),
) -> List[Dict[str, object]]:
    """Build one aggregate row per (workload, concurrency) combination.

    windows.csv keeps one row per measurement window (45 for a complete run).
    experiment_summary.csv pools the three repetitions: totals are summed,
    throughput uses the summed measurement duration, and mean/median/P95 come
    from the raw successful request latencies, never from averaging window P95s.
    """
    groups: Dict[Tuple[str, int], List[Dict[str, object]]] = {}
    for window in windows:
        key = (str(window["Workload"]), int(window["Concurrency"]))
        groups.setdefault(key, []).append(window)

    latency_map = latencies or {}
    rows: List[Dict[str, object]] = []
    for key in sorted(groups):
        group = groups[key]
        workload, concurrency = key
        measurement_seconds = sum(
            float(window.get("WindowSeconds") or 0) for window in group
        )
        total_success = sum(
            to_int(window.get("SuccessfulAdmitted")) for window in group
        )
        total_failed = sum(to_int(window.get("FailedAdmitted")) for window in group)
        total_within = sum(
            to_int(window.get("SuccessfulWithinWindow")) for window in group
        )
        total_after = sum(
            to_int(window.get("CompletedAfterWindow")) for window in group
        )
        drains = [
            value
            for value in (to_float(window.get("DrainSeconds")) for window in group)
            if value is not None
        ]
        pooled = pooled_latency_statistics(latency_map.get(key, ()))

        os_samples: List[Dict[str, object]] = []
        sql_samples: List[Dict[str, object]] = []
        for window in group:
            os_samples.extend(_window_samples(window, os_rows))
            sql_samples.extend(_window_samples(window, sql_rows))

        first = group[0]
        rows.append(
            {
                "SchemaVersion": SCHEMA_VERSION,
                "RunId": first.get("RunId"),
                "Seed": first.get("Seed"),
                "Workload": workload,
                "Concurrency": concurrency,
                "Repetitions": len(group),
                "MeasurementSeconds": round(measurement_seconds, 3),
                "TotalAdmittedRequests": total_success + total_failed,
                "TotalSuccessfulAdmitted": total_success,
                "TotalFailedAdmitted": total_failed,
                "TotalSuccessfulWithinWindow": total_within,
                "TotalCompletedAfterWindow": total_after,
                "ThroughputReqSec": (
                    round(total_within / measurement_seconds, 3)
                    if measurement_seconds > 0
                    else None
                ),
                "MeanMs": pooled["mean_ms"],
                "MedianMs": pooled["median_ms"],
                "P95Ms": pooled["p95_ms"],
                "LatencySampleCount": pooled["sample_count"],
                "MaxDrainSeconds": round(max(drains), 3) if drains else None,
                "OSSamples": len(os_samples),
                "OSGaps": sum(to_int(sample.get("Gap")) for sample in os_samples),
                "MeanVMCPU": mean_of(os_samples, "TotalCpuPct"),
                "MeanSQLProcessCPU": mean_of(os_samples, "SqlProcessCpuPctOfVM"),
                "MeanAvailableRAMMiB": mean_of(os_samples, "AvailableRamMiB"),
                "MeanRamUsedMiB": mean_of(os_samples, "RamUsedMiB"),
                "SQLSamples": len(sql_samples),
                "SQLGaps": sum(to_int(sample.get("Gap")) for sample in sql_samples),
                "SQLReadErrors": sum(
                    1 for sample in sql_samples if str(sample.get("Error") or "").strip()
                ),
                "MeanSQLReadMs": mean_of(sql_samples, "SqlReadMs"),
                "MeanBatchRequestsPerSec": mean_of(
                    sql_samples, "BatchRequestsPerSec"
                ),
                "MeanPLESeconds": mean_of(sql_samples, "PageLifeExpectancySec"),
            }
        )
    return rows


def write_csv(path: Path, columns: Sequence[str], rows: Iterable[Dict[str, object]]) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding=CSV_ENCODING, newline=CSV_NEWLINE) as handle:
        writer = csv.DictWriter(handle, fieldnames=list(columns), extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow({column: csv_value(row.get(column)) for column in columns})


def write_json(path: Path, payload: object) -> None:
    """Write JSON atomically: temp file first, then os.replace."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + ".tmp")
    temp.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
                     encoding="utf-8")
    os.replace(str(temp), str(path))


def read_json(path: Path) -> object:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def csv_data_row_count(path: Path) -> int:
    """Count CSV data rows, excluding the header; a missing file counts as zero."""
    target = Path(path)
    if not target.is_file():
        return 0
    with target.open(encoding=CSV_ENCODING, newline=CSV_NEWLINE) as handle:
        return max(0, sum(1 for _ in handle) - 1)


def validate_outputs(
    folder: Path, expected_rows: Optional[Dict[str, int]] = None
) -> List[str]:
    """Return a list of problems with a folder's CSV outputs. Empty means valid."""
    folder = Path(folder)
    problems: List[str] = []
    expected_rows = expected_rows or {}
    for name in REQUIRED_OUTPUTS:
        path = folder / name
        if not path.is_file():
            problems.append(f"missing:{name}")
            continue
        if path.stat().st_size == 0:
            problems.append(f"empty:{name}")
            continue
        with path.open(encoding=CSV_ENCODING, newline=CSV_NEWLINE) as handle:
            header = next(csv.reader(handle), [])
        if tuple(header) != tuple(EXPECTED_HEADERS[name]):
            problems.append(f"header:{name}")
        if name in expected_rows:
            actual = csv_data_row_count(path)
            expected = int(expected_rows[name])
            if actual != expected:
                problems.append(f"rows:{name}:{actual}!={expected}")
    return problems


def move_directory(source: Path, destination: Path) -> str:
    """Publish a staging directory atomically, falling back to a copy."""
    source = Path(source)
    destination = Path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.exists():
        raise PublicationError(f"Refusing to overwrite existing directory: {destination}")
    try:
        os.replace(str(source), str(destination))
        return "atomic_rename"
    except OSError:
        shutil.copytree(str(source), str(destination))
        shutil.rmtree(str(source), ignore_errors=True)
        return "copy_fallback"


def environment_info() -> Dict[str, object]:
    """Capture runtime environment details for the experiment manifest."""
    info: Dict[str, object] = {
        "python_version": platform.python_version(),
        "python_implementation": platform.python_implementation(),
        "python_executable": sys.executable,
        "platform": platform.system(),
        "platform_release": platform.release(),
        "platform_version": platform.version(),
        "machine": platform.machine(),
        "cpu_count_logical": None,
        "total_ram_mib": None,
        "dependencies": {},
    }
    try:
        import psutil

        info["cpu_count_logical"] = psutil.cpu_count(logical=True)
        info["total_ram_mib"] = round(psutil.virtual_memory().total / (1024 ** 2), 1)
        info["dependencies"]["psutil"] = getattr(psutil, "__version__", None)
    except Exception as exc:
        info["dependencies"]["psutil"] = None
        info["psutil_error"] = sanitize_error(exc, 200)
    try:
        import pyodbc

        info["dependencies"]["pyodbc"] = getattr(pyodbc, "version", None)
    except Exception:
        info["dependencies"]["pyodbc"] = None
    return info


def build_manifest(
    *,
    run_id: str,
    status: str,
    started_utc: str,
    ended_utc: str,
    design: Dict[str, object],
    configuration: Dict[str, object],
    sql_server: Dict[str, object],
    counts: Dict[str, object],
    outputs: Sequence[str],
    errors: Optional[Sequence[object]] = None,
    warnings: Optional[Sequence[object]] = None,
    notes: Optional[Sequence[str]] = None,
) -> Dict[str, object]:
    """Assemble manifest.json content. Error strings are always sanitized."""
    started = parse_utc(started_utc)
    ended = parse_utc(ended_utc)
    return {
        "schema_version": SCHEMA_VERSION,
        "run_id": run_id,
        "status": status,
        "started_utc": format_utc(started),
        "ended_utc": format_utc(ended),
        "duration_seconds": round((ended - started).total_seconds(), 3),
        "experiment": dict(design),
        "configuration": dict(configuration),
        "environment": environment_info(),
        "sql_server": dict(sql_server),
        "counts": dict(counts),
        "outputs": list(outputs),
        "errors": [sanitize_error(item) for item in (errors or [])],
        "warnings": [sanitize_error(item) for item in (warnings or [])],
        "notes": list(notes or []),
    }


class ExperimentArchive:
    """Owns the staging and final directories of one experiment."""

    def __init__(self, results_dir: Path, run_id: str, staging_root: Optional[Path] = None) -> None:
        self.results_dir = Path(results_dir)
        self.run_id = run_id
        self.name = f"experiment_{run_id}"
        root = Path(staging_root) if staging_root is not None else self.results_dir.parent / ".staging"
        self.staging_root = root
        self.staging = self.staging_root / self.name
        self.completed_path = self.results_dir / self.name
        self.failed_path = self.results_dir / "failed" / self.name

    def prepare(self) -> Path:
        if self.staging.exists():
            raise PublicationError(f"Staging directory already exists: {self.staging}")
        self.staging.mkdir(parents=True, exist_ok=False)
        return self.staging

    def path(self, name: str) -> Path:
        return self.staging / name

    def destination(self, status: str) -> Path:
        return self.completed_path if status in COMPLETED_STATUSES else self.failed_path


    def publish(self, status: str, manifest: Dict[str, object],
                strict: Optional[bool] = None,
                expected_rows: Optional[Dict[str, int]] = None) -> Path:
        """Validate, write the manifest, then move staging into its final home."""
        if status not in COMPLETED_STATUSES and status != STATUS_FAILED:
            raise PublicationError(f"Unsupported experiment status: {status!r}")
        destination = self.destination(status)
        if destination.exists():
            raise PublicationError(f"Refusing to overwrite existing directory: {destination}")
        problems = validate_outputs(self.staging, expected_rows=expected_rows)
        is_strict = (status in COMPLETED_STATUSES) if strict is None else strict
        if is_strict and problems:
            raise PublicationError("Experiment output is incomplete: " + ", ".join(problems))
        payload = dict(manifest)
        payload["status"] = status
        payload["output_validation"] = list(problems)
        write_json(self.staging / MANIFEST_FILE, payload)
        mode = move_directory(self.staging, destination)
        payload["publication"] = {"mode": mode, "published_at_utc": format_utc(utc_now())}
        write_json(destination / MANIFEST_FILE, payload)
        return destination

    def write_latest(self, status: str) -> Path:
        """Publish latest.json atomically. Refuses incomplete experiment statuses."""
        if status not in COMPLETED_STATUSES:
            raise PublicationError("latest.json may only reference a completed experiment.")
        payload = {
            "schema_version": SCHEMA_VERSION,
            "run_id": self.run_id,
            "experiment_path": self.name,
            "status": status,
            "published_at_utc": format_utc(utc_now()),
        }
        target = self.results_dir / LATEST_FILE
        write_json(target, payload)
        return target

    def cleanup_staging(self) -> None:
        if self.staging.exists():
            shutil.rmtree(str(self.staging), ignore_errors=True)


class ExperimentWriter:
    """Owns the detail CSV writers and the finalization sequence."""

    def __init__(self, archive: ExperimentArchive) -> None:
        self.archive = archive
        self.window_rows: List[Dict[str, object]] = []
        self.group_latencies: Dict[Tuple[str, int], List[float]] = {}
        self.request_writer = None
        self.window_writer = None
        self._request_handle = None
        self._window_handle = None

    def path(self, name: str) -> Path:
        return self.archive.path(name)

    def open_detail_files(self) -> None:
        """Create requests.csv and windows.csv with headers, even if nothing is written."""
        self._request_handle = self.path(REQUESTS_FILE).open(
            "x", encoding=CSV_ENCODING, newline=CSV_NEWLINE
        )
        self.request_writer = csv.writer(self._request_handle)
        self.request_writer.writerow(REQUEST_COLUMNS)

        self._window_handle = self.path(WINDOWS_FILE).open(
            "x", encoding=CSV_ENCODING, newline=CSV_NEWLINE
        )
        self.window_writer = csv.DictWriter(
            self._window_handle, fieldnames=list(WINDOW_COLUMNS), extrasaction="ignore"
        )
        self.window_writer.writeheader()

    def write_window(self, row: Dict[str, object]) -> None:
        self.window_rows.append(dict(row))
        self.window_writer.writerow(
            {column: csv_value(row.get(column)) for column in WINDOW_COLUMNS}
        )

    def write_request(self, row: Sequence[object]) -> None:
        self.request_writer.writerow([csv_value(value) for value in row])

    def flush(self) -> None:
        for handle in (self._request_handle, self._window_handle):
            if handle is not None and not handle.closed:
                handle.flush()

    def close(self) -> None:
        for handle in (self._request_handle, self._window_handle):
            if handle is not None and not handle.closed:
                try:
                    handle.flush()
                    os.fsync(handle.fileno())
                except OSError:
                    pass
                handle.close()
        self._request_handle = None
        self._window_handle = None

    def write_summary(self) -> List[Dict[str, object]]:
        """Aggregate monitor CSVs into experiment_summary.csv rows."""
        os_path = self.path(MONITOR_OS_FILE)
        sql_path = self.path(MONITOR_SQL_FILE)
        os_rows = read_monitor_rows(os_path) if os_path.is_file() else []
        sql_rows = read_monitor_rows(sql_path) if sql_path.is_file() else []
        rows = summary_rows(
            self.window_rows,
            latencies=self.group_latencies,
            os_rows=os_rows,
            sql_rows=sql_rows,
        )
        write_csv(self.path(SUMMARY_FILE), SUMMARY_COLUMNS, rows)
        return rows

    def add_latencies(self, workload: str, concurrency: int,
                      latencies: Sequence[float]) -> None:
        """Retain successful admitted latencies for the aggregate report.

        Values are pooled across the repetitions of one workload/concurrency
        combination so aggregate median and P95 can be exact.
        """
        key = (str(workload), int(concurrency))
        bucket = self.group_latencies.setdefault(key, [])
        bucket.extend(float(value) for value in latencies)

    def summary_group_count(self) -> int:
        """Number of distinct workload/concurrency combinations in the run."""
        return len(
            {
                (row.get("Workload"), row.get("Concurrency"))
                for row in self.window_rows
            }
        )

    def finalize(self, status: str, manifest: Dict[str, object],
                 publish_latest: Optional[bool] = None) -> Path:
        """Close outputs, write the summary, publish the folder, update latest.json.

        If the summary cannot be written the run is downgraded to failed and the
        sanitized error is recorded, so a broken summary is never published as a
        completed experiment.
        """
        self.close()
        try:
            self.write_summary()
        except Exception as exc:
            status = STATUS_FAILED
            publish_latest = False
            manifest.setdefault("errors", [])
            manifest["errors"].append(sanitize_error(exc, 500))
        expected_rows: Dict[str, int] = {}
        design = manifest.get("experiment") or {}
        if design.get("expected_windows") is not None:
            expected_rows[WINDOWS_FILE] = int(design["expected_windows"])
        if design.get("expected_summary_rows") is not None:
            expected_rows[SUMMARY_FILE] = int(design["expected_summary_rows"])
        destination = self.archive.publish(
            status, manifest, expected_rows=expected_rows
        )
        should_publish = status in COMPLETED_STATUSES if publish_latest is None else publish_latest
        if should_publish:
            self.archive.write_latest(status)
        return destination
