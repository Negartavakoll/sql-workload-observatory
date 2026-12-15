# DB Workload Analyzer - Python Workload Engine (Phase 1)

The Python side of the DB Workload Analyzer:

```
Python engine  ->  CSV files + live snapshots  ->  Spring Boot  ->  Angular
```

Phase 1 covers the workload engine, monitoring, CSV contract, live Snapshot
production, experiment archival and automated tests. Spring Boot APIs, SSE,
Angular components, Prometheus and any application database are out of scope.

## 1. Requirements

- Windows host where the Python process and SQL Server run on the same machine.
  SQL Server process monitoring resolves the server ProcessID with psutil, so a
  remote SQL Server would report no process metrics.
- Python 3.10 or newer (developed and tested on 3.10.6).
- An ODBC driver for Microsoft SQL Server. The driver name is configurable
  through `BPC_SQL_DRIVER`; the default is `ODBC Driver 17 for SQL Server`.
  Authentication mode is selected with `BPC_SQL_AUTH_MODE` (`sql` or `windows`)
  and encryption with `BPC_SQL_ENCRYPT` / `BPC_SQL_TRUST_SERVER_CERTIFICATE`.
- Runtime packages and their supported version ranges are declared in
  `requirements.txt`.

## 2. Setup

```powershell
python -m pip install -r requirements.txt
Copy-Item .env.example .env
# then fill in the dedicated TEST account
```

`.env` is git-ignored. Credentials are read only from the environment, so no
source file, CSV, snapshot, manifest or log line carries them.

## 3. Running an experiment

```powershell
python run_experiment.py
```

Exit codes: `0` completed, `2` configuration error, `3` experiment failed.

A full run executes 45 measurement windows (3 workloads x 5 concurrency levels x
3 repeats) with 10 s warm-up, 60 s measurement and 10 s cooldown per window, so it
takes roughly one hour plus a 15 s monitor settle delay. Do not run it casually,
and never point it at a production database.

## 4. Experiment design

| Setting | Value |
| --- | --- |
| Workloads | SelectiveRead, Aggregation, Join |
| Concurrency levels | 1, 2, 4, 8, 16 |
| Repeats | 3 |
| Seed | 20261128 |
| Warm-up | 10 s |
| Measurement | 60 s |
| Cooldown | 10 s |
| Windows | 45 |
| Summary rows | 15 |

The (workload, concurrency) order is shuffled independently for each repeat using
the fixed seed, so the same seed always produces the same 45-window plan.

## 5. Measurement semantics

- Admitted: the request started before the measurement deadline.
- SuccessfulAdmitted: successful admitted requests, including late ones.
- FailedAdmitted: failed admitted requests.
- SuccessfulWithinWindow: successful requests finished before the deadline.
- CompletedAfterWindow: every request that finished after the deadline.
- ThroughputReqSec = SuccessfulWithinWindow / measurement seconds.
- Mean, Median and P95 use all successful admitted requests.
- P95 uses linear interpolation between closest ranks.
- DrainSeconds: deadline to the last completion, zero when nothing is late.

Latency spans the whole request attempt: connection establishment, query
execution, result fetching and connection teardown. Every request opens and closes
its own connection. This is the original methodology and is preserved on purpose;
changing it would change the meaning of every historical result.

requests.csv is the per-request detail. CompletedWithinWindow describes when the
request finished, not whether it succeeded, so consumers must combine
Status = Success with CompletedWithinWindow = 1.

experiment_summary.csv pools the raw successful request latencies across the
three repetitions. Its Mean, Median and P95 are computed from those pooled
observations, never by averaging the per-window P95 values.

## 6. Output layout

```
results/
  experiment_<run_id>/
    monitor_os.csv
    monitor_sql.csv
    requests.csv
    windows.csv
    experiment_summary.csv
    live_snapshots.jsonl
    manifest.json
  failed/
    experiment_<run_id>/       (preserved diagnostics of a failed run)
  latest.json                  (pointer to the newest completed experiment)
.staging/                      (work in progress, never consumed)
```

windows.csv has one row per measurement window (45 in a full run).
experiment_summary.csv has one row per workload/concurrency pair (15 in a full
run), pooling the three repetitions.

The engine writes into .staging/experiment_<run_id>/, flushes and closes every
file, writes manifest.json, validates the five required CSV files and only then
renames the directory into results/. On Windows the rename is os.replace; if it
fails (for example across volumes) the engine falls back to a copy and records
copy_fallback in the manifest.

latest.json is rewritten with a temp file plus os.replace, so a reader never sees
a partial document. It is only ever written for a completed experiment and it
records the run id, the relative path and the status.

## 7. Live snapshots

While a run is in progress the engine publishes one compact Snapshot every
BPC_LIVE_INTERVAL_SECONDS seconds (default 5). Snapshots are approximate rolling
measurements; the CSV files remain the authoritative source for a finished run.

There is no queue and no HTTP dependency. The publisher loop runs in its own
thread, publishes synchronously and skips missed ticks when a publish is slow, so
memory stays constant and a slow or failing transport cannot block workers. A
publisher failure increments publisher_errors and is logged; it never stops the
experiment. One final Snapshot with is_final = true and the final status is always
published before the publisher is closed.

The transport is a pluggable boundary:

```python
class Publisher(Protocol):
    name: str
    def publish(self, snapshot: dict) -> None: ...
    def close(self) -> None: ...
```

Built-in implementations: jsonl (writes live_snapshots.jsonl in the experiment
folder) and none. A future Spring Boot exporter implements the same protocol; the
workload engine does not change.

BPC_LIVE_PUBLISHER selects the transport. Missing metrics are always null, never
zero.

Example Snapshot (schema_version 1.0):

```json
{
  "schema_version": "1.0",
  "sequence": 42,
  "run_id": "20261130_101500_123456Z",
  "timestamp_utc": "2026-11-30T10:15:25.000+00:00",
  "experiment_status": "running",
  "is_final": false,
  "current_workload": "Aggregation",
  "current_concurrency": 8,
  "current_repeat": 1,
  "current_window": 7,
  "total_windows": 45,
  "window_seconds": 60.0,
  "elapsed_seconds": 412.5,
  "measurement_elapsed_seconds": 25.0,
  "note": null
}
```

The os, sql_server and workload objects follow the same shape in every Snapshot:

| Object | Fields |
| --- | --- |
| os | cpu_total_pct, ram_used_mib, ram_available_mib, ram_used_pct, sql_process_cpu_pct_of_vm, sql_process_memory_rss_mib, sql_process_pid, sql_process_identity_ok, sample_age_seconds, error |
| sql_server | memory_mib, batch_requests_per_sec, page_life_expectancy_sec, read_duration_ms, sample_age_seconds, error |
| workload | active_workers, admitted_requests, successful_requests, failed_requests, completed_requests, successful_within_window, completed_after_window, throughput_req_sec, rolling_throughput_req_sec, rolling_window_seconds, rolling_span_seconds, success_rate, error_rate, rolling_latency_ms |

rolling_latency_ms contains mean, median, p95 and sample_count over a bounded
rolling sample, and is clearly a rolling approximation rather than a window value.
Window identity and accounting counters are captured together, so one Snapshot
cannot mix the window number with counters from a different window.

## 8. CSV contract

Column names, types, units and null rules for all five CSV files are documented
in docs/CSV_CONTRACT.md. Summary:

- Every file starts with SchemaVersion (currently 1.0).
- All timestamps are ISO-8601 with an explicit +00:00 UTC offset.
- Files are UTF-8 with BOM so Excel opens them correctly; parsers should use
  UTF-8 with BOM removal.
- An empty cell means "unknown or not applicable". It never means zero.
- Error columns are single-line, truncated and credential-free.

## 9. Automated tests

```powershell
python -m unittest discover -s tests -t .
```

The suite needs no SQL Server, no ODBC driver and no network. It covers metric
definitions and invariants, concurrent accounting, configuration and secret
redaction, CSV schemas and BOM, window/sample matching, manifest and atomic
publication, latest.json rules, live Snapshot schema and publisher isolation, PID
verification, monitoring error isolation, and runner-to-publisher integration
including window transitions and in-flight request admission.

pytest also collects these tests if it is installed (see requirements-dev.txt),
but it is not required for the default command above.

## 10. Legacy and diagnostic files

These files are kept for reference and are not imported by the active path:

| File | Status |
| --- | --- |
| monitor.py | legacy single-file monitor, superseded by monitor_split.py |
| monitor_smoke.py | diagnostic monitor smoke script |
| workload_timed.py | early timed-workload prototype |
| OLD/workload.py | previous workload implementation |
| analyze_results.py | ad-hoc pandas analysis of an old results file |
| test_connection.py | read-only connection diagnostic using the shared config; no prompt |

They still import from config, so they now require the same environment
variables instead of hardcoded values. Do not run them as part of a measurement.

## 11. Security

- Credentials come only from the environment or an untracked .env file.
- config.sanitize_error is applied to every error written to a CSV, manifest or
  Snapshot, and it masks PWD/UID fields, URL credentials and the configured
  password value.
- Use a dedicated TEST login with the minimum rights: read access to the three
  workload tables plus VIEW SERVER STATE for the DMVs used by monitor_sql.
  Do not use an administrative login.
- A real credential was previously present in config.py, which is tracked in this
  repository's git history. It was removed from the working tree, but the history
  was not rewritten because that requires explicit approval. Rotate that
  credential and plan a separate, approved history-remediation step.

## 12. Known limitations

- SQL Server process metrics require SQL Server on the same host, the PID to be
  verifiable by process name, and enough rights to read that process. If access
  is denied or the identity cannot be verified, the engine reports nulls plus an
  Error note instead of a wrong number.
- A SQL Server restart is handled by re-resolving the PID at most once every five
  seconds. The OS monitor also reports total machine CPU and memory, which are
  not SQL Server values.
- Live Snapshots are rolling approximations and must not be used to reconstruct
  final results.
- Latency includes connection establishment and teardown by design.
- No HTTP publisher exists yet. Spring Boot integration is Phase 2 and only needs
  to implement the Publisher protocol.
- Windows directory rename is atomic on one volume; on another volume the engine
  falls back to copy and records copy_fallback in the manifest.
