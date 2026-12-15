# CSV and manifest contract (schema_version 1.0)

These files are the interface between the Python engine and the Spring Boot
backend. Column names are stable; new columns are appended, never inserted.

## Common rules

- Encoding: UTF-8 with BOM. Parsers should read UTF-8 and strip the BOM.
- Delimiter: comma. Line ending: CRLF as written by the csv module.
- SchemaVersion: the first column of every file, currently 1.0.
- Timestamps: ISO-8601 with an explicit +00:00 offset, always UTC.
- Null: an empty cell means unknown or not applicable. It never means zero.
- Error text: single line, truncated, credential-free.
- Booleans: lowercase true or false.
- Numbers: decimal point, no thousands separator, no currency symbol.

## monitor_os.csv

One row per OS sampling tick, written every second by default.

| Column | Type | Unit | Notes |
| --- | --- | --- | --- |
| SchemaVersion | text | - | 1.0 |
| RunId | text | - | experiment identifier |
| SampleTimeUTC | timestamp | UTC | tick time |
| ElapsedSec | decimal | s | seconds since monitor start |
| SampleIntervalSec | decimal | s | gap to the previous sample, empty for the first |
| Gap | int | 0/1 | 1 when the previous gap exceeded 1.5 x the interval |
| TotalCpuPct | decimal | % | whole-machine CPU, 0-100 |
| SqlProcessCpuPctOfVM | decimal | % | SQL Server process CPU normalised by logical cores |
| AvailableRamMiB | decimal | MiB | free physical memory |
| RamUsedMiB | decimal | MiB | total minus available |
| RamUsedPct | decimal | % | OS reported usage percentage |
| SqlProcessMemoryRssMiB | decimal | MiB | RSS of the verified SQL Server process |
| SqlProcessPid | int | - | PID that produced the process metrics |
| SqlProcessIdentityOk | bool | - | true only when the process name matched SQL Server |
| Error | text | - | sampling error, empty on success |

## monitor_sql.csv

One row per server-side DMV sampling tick. These are SQL Server values, not
Python host values.

| Column | Type | Unit | Notes |
| --- | --- | --- | --- |
| SchemaVersion | text | - | 1.0 |
| RunId | text | - | experiment identifier |
| SampleTimeUTC | timestamp | UTC | tick time |
| ElapsedSec | decimal | s | seconds since monitor start |
| SampleIntervalSec | decimal | s | gap to the previous sample |
| Gap | int | 0/1 | 1 when the previous gap exceeded 1.5 x the interval |
| SqlReadEndUTC | timestamp | UTC | when the DMV read finished |
| SqlReadMs | decimal | ms | duration of the DMV read |
| SqlMemoryMiB | decimal | MiB | physical memory in use by SQL Server |
| BatchCounter | int | count | cumulative Batch Requests counter |
| BatchRequestsPerSec | decimal | req/s | derived from the counter delta |
| PageLifeExpectancySec | int | s | Page life expectancy |
| Error | text | - | sampling error, empty on success |

BatchRequestsPerSec is empty for the first sample, and after an error or a
counter reset, because a rate cannot be derived from a single observation.

## requests.csv

One row per admitted request. This is the authoritative per-request detail.

| Column | Type | Unit | Notes |
| --- | --- | --- | --- |
| SchemaVersion | text | - | 1.0 |
| RunId | text | - | experiment identifier |
| Block | int | - | repeat number, 1 to 3 |
| Workload | text | - | SelectiveRead, Aggregation or Join |
| Concurrency | int | - | worker count for the window |
| StartTimeUTC | timestamp | UTC | request start |
| EndTimeUTC | timestamp | UTC | request end |
| ResponseTimeMs | decimal | ms | full attempt, including connect and close |
| Status | text | - | Success or Failed |
| ErrorType | text | - | SQLSTATE or exception class, no message text |
| CompletedWithinWindow | int | 0/1 | 1 when the request ended before the deadline |
| WindowIndex | int | - | 1 to 45, joins to windows.csv |

CompletedWithinWindow is a timing indicator, not a success indicator. Combine
Status = Success with CompletedWithinWindow = 1 for successful completions inside
the window.

## windows.csv

One row per measurement window, 45 rows for a complete run.

| Column | Type | Unit | Notes |
| --- | --- | --- | --- |
| SchemaVersion | text | - | 1.0 |
| RunId | text | - | experiment identifier |
| Seed | int | - | 20261128 |
| Block | int | - | repeat number, 1 to 3 |
| OrderInBlock | int | - | execution position inside the repeat |
| Workload | text | - | workload name |
| Concurrency | int | - | worker count |
| WindowStartUTC | timestamp | UTC | measurement start |
| WindowEndUTC | timestamp | UTC | measurement deadline |
| WindowSeconds | int | s | configured measurement duration |
| SuccessfulWithinWindow | int | count | successful and finished before the deadline |
| SuccessfulAdmitted | int | count | successful, including late completions |
| FailedAdmitted | int | count | failed admitted requests |
| CompletedAfterWindow | int | count | finished after the deadline, any status |
| DrainSeconds | decimal | s | deadline to last completion, 0 when none late |
| ThroughputReqSec | decimal | req/s | SuccessfulWithinWindow / WindowSeconds |
| MeanMs | decimal | ms | mean of successful admitted latencies |
| MedianMs | decimal | ms | median of successful admitted latencies |
| P95Ms | decimal | ms | linearly interpolated P95 of the same sample |
| WindowIndex | int | - | 1 to 45, joins to requests.csv |

Invariants that must hold for every row:

- SuccessfulAdmitted + FailedAdmitted equals the number of requests.csv rows
  with the same WindowIndex.
- SuccessfulWithinWindow is at most SuccessfulAdmitted.
- CompletedAfterWindow equals the count of rows with CompletedWithinWindow = 0.
- ThroughputReqSec equals SuccessfulWithinWindow / WindowSeconds.
- MeanMs, MedianMs and P95Ms are empty when no successful admitted request exists.

## experiment_summary.csv

One row per (Workload, Concurrency) pair, pooling the three repetitions. A
complete run has exactly 15 data rows. If there are no windows the file still
contains its header and no data rows.

Monitor samples are matched to each window with start inclusive and end
exclusive on SampleTimeUTC in UTC, then pooled across the repetitions of the
group. Mean, Median and P95 in this file are computed from the pooled raw
successful request latencies. P95 is never the average of windows.csv P95
values.

| Column | Type | Unit | Notes |
| --- | --- | --- | --- |
| SchemaVersion | text | - | 1.0 |
| RunId | text | - | experiment identifier |
| Seed | int | - | 20261128 |
| Workload | text | - | workload name |
| Concurrency | int | - | worker count |
| Repetitions | int | count | windows pooled for this row (3 in a full run) |
| MeasurementSeconds | decimal | s | sum of WindowSeconds for the group |
| TotalAdmittedRequests | int | count | SuccessfulAdmitted + FailedAdmitted, summed |
| TotalSuccessfulAdmitted | int | count | successful admitted requests, summed |
| TotalFailedAdmitted | int | count | failed admitted requests, summed |
| TotalSuccessfulWithinWindow | int | count | successful in-window completions, summed |
| TotalCompletedAfterWindow | int | count | late completions, summed |
| ThroughputReqSec | decimal | req/s | TotalSuccessfulWithinWindow / MeasurementSeconds |
| MeanMs | decimal | ms | pooled mean of successful admitted latencies |
| MedianMs | decimal | ms | pooled median of successful admitted latencies |
| P95Ms | decimal | ms | pooled linear P95; never an average of window P95 values |
| LatencySampleCount | int | count | pooled successful latency observations |
| MaxDrainSeconds | decimal | s | largest DrainSeconds in the group |
| OSSamples | int | count | monitor_os samples across the pooled windows |
| OSGaps | int | count | pooled samples flagged with Gap = 1 |
| MeanVMCPU | decimal | % | mean TotalCpuPct, empty when no sample |
| MeanSQLProcessCPU | decimal | % | mean SqlProcessCpuPctOfVM |
| MeanAvailableRAMMiB | decimal | MiB | mean AvailableRamMiB |
| MeanRamUsedMiB | decimal | MiB | mean RamUsedMiB |
| SQLSamples | int | count | monitor_sql samples across the pooled windows |
| SQLGaps | int | count | pooled samples flagged with Gap = 1 |
| SQLReadErrors | int | count | samples with a non-empty Error |
| MeanSQLReadMs | decimal | ms | mean DMV read duration |
| MeanBatchRequestsPerSec | decimal | req/s | mean BatchRequestsPerSec |
| MeanPLESeconds | decimal | s | mean Page life expectancy |

A complete run has exactly 15 summary rows. If the window list is empty the file
still contains its header and no data rows.

## manifest.json

Written into the experiment folder before publication. Fields:

- schema_version, run_id, status
- started_utc, ended_utc, duration_seconds
- experiment: workloads, concurrency_levels, repeats, seed, phase durations,
  monitor intervals, the effective live interval, expected_windows and
  expected_summary_rows
- configuration: server, database, driver, trust flag, timeouts, live publisher,
  live interval, and whether credentials were configured. No username or
  password is ever written.
- environment: python version and implementation, executable, platform details,
  logical CPU count, total RAM, dependency versions
- sql_server: process_id, database, product version, inspection error
- counts: expected_windows, expected_summary_rows, completed_windows,
  summary_rows, request_rows, os_samples, sql_samples, live_snapshots
- outputs: the five required CSV file names
- errors and warnings: sanitized single-line text
- output_validation: list of problems found while validating outputs; a
  completed run must have 45 windows.csv rows and 15 experiment_summary.csv rows
- publication: mode (atomic_rename or copy_fallback) and timestamp
