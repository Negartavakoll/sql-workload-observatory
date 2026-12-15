# Backend API (Phase 2)

Read-only REST and Server-Sent Events API for the Python workload engine's file
outputs. The backend never runs SQL, never connects to SQL Server, and never
recomputes metrics. It parses and serves `manifest.json`, the five CSV reports,
and `live_snapshots.jsonl` exactly as Python wrote them.

This document reflects the implemented behaviour. The canonical data contract is
`python-project/docs/CSV_CONTRACT.md`; the Java column definitions are in
`src/main/java/com/example/springboot/storage/CsvSchemas.java`.

## Base URL and conventions

- Base URL: `http://localhost:8080` (`server.port` default).
- All endpoints except `/live` return JSON with UTF-8 encoding.
- `/live` returns `text/event-stream`.
- Envelope fields use camelCase. CSV row objects keep the exact Python
  PascalCase names such as SchemaVersion, RunId, and P95Ms.
- A null or unknown value stays JSON null. It is never replaced with zero.
- Timestamps are returned as the original ISO-8601 strings with a UTC offset.
  The backend validates the UTC offset but does not rewrite the value.
- Phase 2 has no authentication or authorization. Bind the service to localhost
  or a trusted network.

## Error model

Errors are written globally for every endpoint, including the SSE endpoint. The
response has this shape; details is omitted when empty:

```json
{
  "timestamp": "2026-12-01T08:30:00.123+00:00",
  "status": 404,
  "error": "Not Found",
  "code": "EXPERIMENT_NOT_FOUND",
  "message": "Experiment 20261130_101500_123456Z was not found.",
  "path": "/api/experiments/20261130_101500_123456Z"
}
```

`status` is the numeric HTTP status and `error` is the HTTP reason phrase.
Use `code` for programmatic handling.

### Error codes

| Code | HTTP | Meaning |
| --- | --- | --- |
| `INVALID_EXPERIMENT_ID` | 400 | The path segment is not a safe run id. |
| `INVALID_PARAMETER` | 400 | A query parameter has the wrong type. |
| `MISSING_PARAMETER` | 400 | A required parameter is absent. |
| `INVALID_PAGE` | 400 | page is negative. |
| `INVALID_PAGE_SIZE` | 400 | size is outside the range 1 to 1000. |
| `INVALID_WORKLOAD_FILTER` | 400 | workload is blank or longer than 100 characters. |
| `INVALID_CONCURRENCY_FILTER` | 400 | concurrency is below 1. |
| `INVALID_BLOCK_FILTER` | 400 | block is below 1. |
| `INVALID_STATUS_FILTER` | 400 | status is not exactly Success or Failed. |
| `INVALID_WINDOW_FILTER` | 400 | windowIndex is below 1. |
| `INVALID_LAST_EVENT_ID` | 400 | Last-Event-ID is not a non-negative integer. |
| `INVALID_SEQUENCE` | 400 | afterSequence is negative. |
| `EXPERIMENT_NOT_FOUND` | 404 | No matching experiment directory exists. |
| `MANIFEST_NOT_FOUND` | 404 | manifest.json is missing. |
| `REPORT_FILE_NOT_FOUND` | 404 | The requested CSV is missing. |
| `LIVE_SNAPSHOTS_NOT_FOUND` | 404 | live_snapshots.jsonl is missing. |
| `NOT_FOUND` | 404 | Unknown route. |
| `NOT_ACCEPTABLE` | 406 | No acceptable response representation. |
| `EXPERIMENT_NOT_PUBLISHED` | 409 | CSV reports are not available while staging. |
| `INVALID_MANIFEST` | 422 | manifest.json is malformed or has the wrong contract. |
| `INVALID_CSV` | 422 | A CSV header, row, type, schema version, or run id is invalid. |
| `LIVE_CAPACITY_EXHAUSTED` | 503 | All live-stream reader slots are busy. |
| `STORAGE_UNAVAILABLE` | 500 | The experiment storage root could not be read. |
| `REPORT_READ_FAILED` | 500 | A CSV could not be read after it was opened. |
| `LIVE_STREAM_FAILED` | 500 | The snapshot file could not be opened. |
| `INTERNAL_ERROR` | 500 | Any other unexpected failure. |

## Experiment discovery

The backend lists directories; it does not use `latest.json`.

- Published: `experiments-dir/experiment_<run_id>/`
- Failed: `experiments-dir/failed/experiment_<run_id>/`
- Staging: `staging-dir/experiment_<run_id>/`

Only directories named `experiment_*` whose suffix matches
`[A-Za-z0-9][A-Za-z0-9_-]{0,127}` are considered. Symlinks are not followed.
Published takes priority over failed, and failed over staging, when the same id
appears more than once. Results are sorted by `experimentId` descending. A
missing storage root is treated as empty and is not created.

## Status semantics

Status is derived from files, never invented.

1. If `manifest.json` parses and its `run_id` matches the directory, status is
   `manifest.status` and `statusSource` is `manifest`. `isFinal` is true for every
   status except the literal value `running`.
2. Otherwise, if `live_snapshots.jsonl` has a valid last complete line, status is
   the snapshot's `experiment_status`, `statusSource` is `live_snapshot`, and
   `isFinal` is the snapshot's `is_final`.
3. Otherwise status is `unknown`, `statusSource` is `unavailable`, and `isFinal` is
   null.

`manifestValid` is true only when the manifest was parsed and passed the
run-id check. `manifestPresent` is true whenever the file exists, even if invalid.

## Enumerating experiments

`GET /api/experiments`

Returns every discovered experiment. The envelope is
`{"experiments": [...]}`. Each item is an `ExperimentMetadata`:

| Field | Type | Notes |
| --- | --- | --- |
| experimentId | string | Run id without the experiment_ prefix. |
| directoryName | string | experiment_<run_id>. |
| storageLocation | string | published, failed, or staging. |
| status | string | See status semantics. |
| statusSource | string | manifest, live_snapshot, or unavailable. |
| isFinal | boolean/null | Null only for unknown. |
| manifestPresent | boolean | File existence. |
| manifestValid | boolean | Parsed and run id matched. |
| liveSnapshotsPresent | boolean | File existence. |
| latestSequence | number/null | Sequence of the last complete line when valid. |
| latestSnapshotTimestampUtc | string/null | Timestamp of that snapshot. |
| startedUtc | string/null | From a valid manifest. |
| endedUtc | string/null | From a valid manifest. |
| durationSeconds | number/null | From a valid manifest. |
| counts | object/null | Raw manifest counts object. |
| warnings | string[] | Manifest warnings; empty without a manifest. |
| errors | string[] | Manifest errors; empty without a manifest. |
| outputValidation | string[] | Manifest output_validation; empty without a manifest. |
| problems | string[] | Backend diagnostics; see below. |

`problems` can contain `manifest_missing` for a published or failed directory
without a manifest, `invalid_manifest: <detail>` when parsing or validation
fails, `manifest_run_id_mismatch: expected <id> but manifest contains <id>`,
or `invalid_live_snapshot` when the last complete snapshot line cannot be parsed.

Example (trimmed):

```json
{
  "experiments": [
    {
      "experimentId": "20261130_101500_123456Z",
      "directoryName": "experiment_20261130_101500_123456Z",
      "storageLocation": "published",
      "status": "completed",
      "statusSource": "manifest",
      "isFinal": true,
      "manifestPresent": true,
      "manifestValid": true,
      "liveSnapshotsPresent": true,
      "latestSequence": 2,
      "latestSnapshotTimestampUtc": "2026-11-30T10:15:25.000+00:00",
      "startedUtc": "2026-11-30T10:15:00.000+00:00",
      "endedUtc": "2026-11-30T11:15:00.000+00:00",
      "durationSeconds": 3600.0,
      "counts": {"expected_windows": 45, "completed_windows": 45},
      "warnings": [],
      "errors": [],
      "outputValidation": [],
      "problems": []
    }
  ]
}
```

Errors: `STORAGE_UNAVAILABLE` (500) if a root exists but cannot be read. Missing
roots are not an error.

## Experiment metadata

`GET /api/experiments/{experimentId}`

Returns one `ExperimentMetadata` with the same fields as above.

Errors: `INVALID_EXPERIMENT_ID` (400), `EXPERIMENT_NOT_FOUND` (404).

## Experiment status

`GET /api/experiments/{experimentId}/status`

Returns a compact status view:

| Field | Type |
| --- | --- |
| experimentId | string |
| status | string |
| statusSource | string |
| isFinal | boolean/null |
| manifestPresent | boolean |
| manifestValid | boolean |
| latestSequence | number/null |
| latestSnapshotTimestampUtc | string/null |

Example:

```json
{
  "experimentId": "20261130_101500_123456Z",
  "status": "completed",
  "statusSource": "manifest",
  "isFinal": true,
  "manifestPresent": true,
  "manifestValid": true,
  "latestSequence": 2,
  "latestSnapshotTimestampUtc": "2026-11-30T10:15:25.000+00:00"
}
```

Errors: `INVALID_EXPERIMENT_ID` (400), `EXPERIMENT_NOT_FOUND` (404).

## Manifest

`GET /api/experiments/{experimentId}/manifest`

Returns the raw `manifest.json` object unchanged, including fields the backend
does not interpret, such as experiment, configuration, environment, sql_server,
outputs, and publication.

The manifest must be a JSON object with `schema_version` equal to 1.0, a
non-empty `run_id`, `status`, `started_utc`, and `ended_utc` (both ISO-8601
UTC), an optional numeric `duration_seconds`, and optional `counts` object plus
`warnings`, `errors`, and `output_validation` string arrays. `run_id` must
equal the experiment id.

Errors: `INVALID_EXPERIMENT_ID` (400), `EXPERIMENT_NOT_FOUND` (404),
`MANIFEST_NOT_FOUND` (404), `INVALID_MANIFEST` (422).

## Summary report

`GET /api/experiments/{experimentId}/summary`

Returns `{"experimentId": ..., "rows": [...]}` from `experiment_summary.csv`.
Rows are returned as Python wrote them; P95 is never recomputed and window P95
values are never averaged. Each row keeps the CSV column names:

```json
{
  "experimentId": "20261130_101500_123456Z",
  "rows": [
    {
      "SchemaVersion": "1.0",
      "RunId": "20261130_101500_123456Z",
      "Seed": 20261128,
      "Workload": "Join",
      "Concurrency": 8,
      "Repetitions": 3,
      "MeasurementSeconds": 180.0,
      "TotalAdmittedRequests": 10,
      "TotalSuccessfulAdmitted": 9,
      "TotalFailedAdmitted": 1,
      "TotalSuccessfulWithinWindow": 8,
      "TotalCompletedAfterWindow": 1,
      "ThroughputReqSec": 0.044,
      "MeanMs": 12.5,
      "MedianMs": 12.0,
      "P95Ms": 42.5,
      "LatencySampleCount": 9,
      "MaxDrainSeconds": 2.5,
      "OSSamples": 180,
      "OSGaps": 1,
      "MeanVMCPU": null,
      "MeanSQLProcessCPU": null,
      "MeanAvailableRAMMiB": 4096.5,
      "MeanRamUsedMiB": 8192.0,
      "SQLSamples": 180,
      "SQLGaps": 0,
      "SQLReadErrors": 2,
      "MeanSQLReadMs": null,
      "MeanBatchRequestsPerSec": 25.5,
      "MeanPLESeconds": null
    }
  ]
}
```

Required fields are SchemaVersion, RunId, Seed, Workload, Concurrency,
Repetitions, MeasurementSeconds, the six Total counters, LatencySampleCount,
OSSamples, OSGaps, SQLSamples, SQLGaps, and SQLReadErrors. ThroughputReqSec,
MeanMs, MedianMs, P95Ms, MaxDrainSeconds, MeanVMCPU, MeanSQLProcessCPU,
MeanAvailableRAMMiB, MeanRamUsedMiB, MeanSQLReadMs, MeanBatchRequestsPerSec, and
MeanPLESeconds may be null.

Errors: `INVALID_EXPERIMENT_ID` (400), `EXPERIMENT_NOT_FOUND` (404),
`EXPERIMENT_NOT_PUBLISHED` (409, staging), `REPORT_FILE_NOT_FOUND` (404),
`INVALID_CSV` (422).

## Window report

`GET /api/experiments/{experimentId}/windows`

Returns `{"experimentId": ..., "rows": [...]}` from `windows.csv`.

```json
{
  "experimentId": "20261130_101500_123456Z",
  "rows": [
    {
      "SchemaVersion": "1.0",
      "RunId": "20261130_101500_123456Z",
      "Seed": 20261128,
      "Block": 1,
      "OrderInBlock": 1,
      "Workload": "Join",
      "Concurrency": 8,
      "WindowStartUTC": "2026-11-30T10:15:00.000+00:00",
      "WindowEndUTC": "2026-11-30T10:16:00.000+00:00",
      "WindowSeconds": 60,
      "SuccessfulWithinWindow": 8,
      "SuccessfulAdmitted": 9,
      "FailedAdmitted": 1,
      "CompletedAfterWindow": 1,
      "DrainSeconds": 2.5,
      "ThroughputReqSec": 0.133,
      "MeanMs": 12.5,
      "MedianMs": 12.0,
      "P95Ms": 42.5,
      "WindowIndex": 1
    }
  ]
}
```

`DrainSeconds` is required (Python writes 0 when nothing is late).
`ThroughputReqSec`, `MeanMs`, `MedianMs`, and `P95Ms` may be null when no
successful admitted request exists.

Errors: `INVALID_EXPERIMENT_ID` (400), `EXPERIMENT_NOT_FOUND` (404),
`EXPERIMENT_NOT_PUBLISHED` (409, staging), `REPORT_FILE_NOT_FOUND` (404),
`INVALID_CSV` (422).

## Request detail

`GET /api/experiments/{experimentId}/requests`

Returns one page of `requests.csv`.

### Query parameters

| Parameter | Default | Rules |
| --- | --- | --- |
| page | 0 | Zero or greater. |
| size | 100 | 1 to 1000. |
| workload | none | Exact, case-sensitive match; 1 to 100 characters. |
| concurrency | none | Exact match; one or greater. |
| block | none | Exact match; one or greater. |
| status | none | Exact Success or Failed. |
| windowIndex | none | Exact match; one or greater. |
| completedWithinWindow | none | true matches 1, false matches 0. |

Filters are applied before pagination. Matching rows keep CSV file order. A page
beyond the end returns an empty items array with the real totalElements.
totalPages is 0 when there are no matches, otherwise ceil(totalElements / size).

```json
{
  "experimentId": "20261130_101500_123456Z",
  "items": [
    {
      "SchemaVersion": "1.0",
      "RunId": "20261130_101500_123456Z",
      "Block": 1,
      "Workload": "Join",
      "Concurrency": 8,
      "StartTimeUTC": "2026-11-30T10:15:00.000+00:00",
      "EndTimeUTC": "2026-11-30T10:16:00.000+00:00",
      "ResponseTimeMs": 12.5,
      "Status": "Success",
      "ErrorType": null,
      "CompletedWithinWindow": 1,
      "WindowIndex": 1
    }
  ],
  "page": 0,
  "size": 100,
  "totalElements": 1,
  "totalPages": 1
}
```

`ErrorType` may be null. Every other field is required.

Errors: `INVALID_EXPERIMENT_ID` (400), `EXPERIMENT_NOT_FOUND` (404),
`EXPERIMENT_NOT_PUBLISHED` (409, staging), `REPORT_FILE_NOT_FOUND` (404),
`INVALID_CSV` (422), plus `INVALID_PAGE`, `INVALID_PAGE_SIZE`,
`INVALID_WORKLOAD_FILTER`, `INVALID_CONCURRENCY_FILTER`, `INVALID_BLOCK_FILTER`,
`INVALID_STATUS_FILTER`, `INVALID_WINDOW_FILTER`, `INVALID_PARAMETER`, and
`MISSING_PARAMETER` (400).

## Live snapshots over SSE

`GET /api/experiments/{experimentId}/live`

Streams `live_snapshots.jsonl` as Server-Sent Events. The endpoint works for
published, failed, and staging experiments when the file exists.

### Resume cursor

- `Last-Event-ID: <n>` header, or
- `?afterSequence=<n>` query parameter.

The header takes precedence when both are present. Both must be non-negative
integers. Snapshot sequence numbers start at 1. The server emits only snapshots
with sequence greater than the cursor; duplicate or lower sequences are
suppressed.

### Response

- Content-Type: `text/event-stream`
- Cache-Control: `no-cache`
- X-Accel-Buffering: `no`

Each snapshot is sent unchanged as the data payload:

```text
id:1
event:snapshot
data:{"schema_version":"1.0","sequence":1,"run_id":"20261130_111500_123456Z","experiment_status":"running","is_final":false,"os":{},"sql_server":{},"workload":{}}
```

The `id` is the snapshot sequence. The raw Python Snapshot object is validated
only for the fields the stream needs: `schema_version` must be 1.0, `sequence`
must be a positive integer, `run_id` must match the experiment,
`timestamp_utc` must be ISO-8601 UTC, `experiment_status` must be a non-empty
string, `is_final` must be a boolean, and `os`, `sql_server`, and `workload` must
be objects. Other fields pass through untouched.

### Behaviour

- Only complete newline-terminated lines are read. An incomplete final line is
  buffered until its newline arrives.
- Invalid JSONL lines are logged and skipped; they are not sent.
- The final snapshot (`is_final` true) is delivered, then the stream completes.
- The client can disconnect at any time; the reader thread and file close.
- If the file is truncated (length shrinks), the reader restarts from offset 0
  and the cursor still prevents older sequences from being replayed.
- The backend polls for new lines every `live-poll-interval` (default 500ms).
  This is independent of the Python publish interval.
- A connection lives at most `live-timeout` (default 30m).
- At most `live-max-connections` (default 16) streams run concurrently. Each
  stream uses one worker thread; when all are busy the request fails with
  `LIVE_CAPACITY_EXHAUSTED` (503).

### Reconnect after completion

If a cursor is supplied, the latest snapshot is final, and its sequence is less
than or equal to the cursor, the response is 204 No Content. This lets a
reconnecting client stop without opening a stream. Without a cursor, the request
always opens a stream when the file exists.

### Errors

`INVALID_EXPERIMENT_ID` (400), `INVALID_LAST_EVENT_ID` (400),
`INVALID_SEQUENCE` (400, negative `afterSequence`), `EXPERIMENT_NOT_FOUND` (404),
`LIVE_SNAPSHOTS_NOT_FOUND` (404), `LIVE_STREAM_FAILED` (500),
`LIVE_CAPACITY_EXHAUSTED` (503). Errors are JSON, even when the request sends
`Accept: text/event-stream`.

## CSV parsing rules

The same reader is used for `experiment_summary.csv`, `windows.csv`, and
`requests.csv`.

- UTF-8 with an optional BOM. Invalid UTF-8 fails with `INVALID_CSV`.
- Comma delimiter; quoted fields and doubled-quote escapes are supported.
- LF and CRLF line endings are accepted.
- The header must contain the expected columns in order at the start. Extra
  trailing columns are accepted and ignored; a missing or renamed column fails.
- `SchemaVersion` must be 1.0 and every row `RunId` must equal the experiment.
- Blank data rows, rows with too few required columns, and rows with more fields
  than the header fail with `INVALID_CSV` (422).
- Integers are parsed exactly; decimals use BigDecimal and are returned as JSON
  numbers. Empty optional cells become null; empty required cells fail.
- Timestamps must be ISO-8601 with a zero UTC offset.
- A staging experiment returns 409 `EXPERIMENT_NOT_PUBLISHED` before any CSV is
  opened. Published and failed experiments are both readable.

## Configuration

| Setting | Default | Purpose |
| --- | --- | --- |
| DB_WORKLOAD_EXPERIMENTS_DIR | ../python-project/results | Published and failed roots. |
| DB_WORKLOAD_STAGING_DIR | sibling .staging of the results root | Active runs. |
| db-workload.experiments.live-poll-interval | 500ms | Live file poll interval. |
| db-workload.experiments.live-timeout | 30m | Maximum SSE connection lifetime. |
| db-workload.experiments.live-max-connections | 16 | Concurrent SSE workers. |
| server.port | 8080 | HTTP port. |

## Out of scope in Phase 2

- SQL Server connectivity, SQL execution, and validated SQL metrics.
- Application database, JPA/Hibernate, migrations, Prometheus, Redis, Kafka,
  RabbitMQ, Kubernetes, and Grafana.
- Authentication and authorization.
- Angular (Phase 3).

Mock and synthetic fixtures are test-only. They are not evidence that real SQL
Server integration has been validated.
