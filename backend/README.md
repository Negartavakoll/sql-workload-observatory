# DB Workload Analyzer Backend (Phase 2)

Spring Boot REST backend for the Phase 1 Python workload engine. The backend
reads the engine's file-based outputs and live Snapshot JSONL stream. It does
**not** execute SQL workloads and does **not** connect to SQL Server.

Phase 2 scope is limited to:

- Experiment discovery and metadata.
- Manifest and status retrieval.
- Read-only CSV report APIs.
- Server-Sent Events (SSE) delivery of Python Live Snapshots.
- API validation, error handling, tests, and documentation.

Angular is Phase 3 and is not part of this project.

## Architecture

```text
Python engine -> CSV files + manifest.json + live_snapshots.jsonl
                     |
                     v
              Spring Boot backend (this project)
                     |
                     v
              Angular dashboard (Phase 3)
```

Python remains the authority for workload execution, measurement, monitoring,
CSV aggregation, P95 calculation, and manifest generation. The backend only
parses and serves those files. The `experiment_summary.csv` rows are returned
as written by Python; the backend never recomputes or averages P95 values.

## Requirements

- Java 17 or newer. The project targets Java 17 and is tested locally with JDK 21.
- Maven 3.9 or newer, or the Maven wrapper.
- No SQL Server, ODBC driver, database, Redis, Kafka, or other service is needed.

## Build and Run

Set JAVA_HOME to a JDK 17 or newer installation, then run the Maven wrapper commands. If Maven is installed globally, replace mvnw.cmd with mvn.

```powershell
mvnw.cmd test
mvnw.cmd package
mvnw.cmd spring-boot:run
```

The application starts on port 8080 by default. Set the storage variables before starting the packaged jar:

```text
JAVA_HOME=C:\path\to\jdk-21
DB_WORKLOAD_EXPERIMENTS_DIR=D:\data\results
DB_WORKLOAD_STAGING_DIR=D:\data\.staging
```

Start the jar with:

```text
java -jar target\db-workload-analyzer-0.0.1-SNAPSHOT.jar
```

The backend can start with a missing experiment directory. It treats missing storage roots as empty and does not create them.

## Offline Build Profile

This workspace has an offline-junit5 profile that pins JUnit Jupiter 5.10.3 and Surefire 3.2.5 to versions available in the local Maven cache and disables Spring Boot executable repackaging. The repackage plugin dependencies are not present in that cache. The Maven wrapper is configured for Maven 3.9.16; if that distribution is not cached, the wrapper needs network access to download it. In an offline environment, use an installed Maven 3.9 or newer instead.

```powershell
mvnw.cmd -o -Poffline-junit5 test
mvnw.cmd -o -Poffline-junit5 package
```

The offline package produces a plain jar at
`target\db-workload-analyzer-0.0.1-SNAPSHOT.jar`. It is not an executable
Spring Boot jar. Use an online `mvnw.cmd package` or a complete Maven cache when
you need the runnable jar for `java -jar`.

## Configuration

Default configuration is in src/main/resources/application.yml.

| Setting | Default | Purpose |
| --- | --- | --- |
| DB_WORKLOAD_EXPERIMENTS_DIR | ../python-project/results | Parent of published and failed experiment directories. |
| DB_WORKLOAD_STAGING_DIR | ../python-project/.staging | Parent of active staging directories. |
| db-workload.experiments.live-poll-interval | 500ms | How often the backend tails the live JSONL file. This is not the Python measurement interval. |
| db-workload.experiments.live-timeout | 30m | Maximum lifetime of one SSE connection. |
| db-workload.experiments.live-max-connections | 16 | Maximum concurrent SSE reader tasks. |
| server.port | 8080 | Standard Spring Boot HTTP port. |
| DB_WORKLOAD_RNDB_ENABLED | false | Opt-in read-only RNDB access. When false no RNDB DataSource or JdbcTemplate is created. |
| BPC_SQL_SERVER | localhost | RNDB host; accepts `host`, `host\instance` or `host,port`. Shared with Python. |
| BPC_SQL_DATABASE | RNDB | Database name. |
| BPC_SQL_AUTH_MODE | sql | `sql` or `windows` (Windows auth also needs the mssql-jdbc_auth DLL on the PATH). |
| BPC_SQL_USERNAME / BPC_SQL_PASSWORD | (empty) | SQL login, required for sql mode. Supply through the environment; never commit real values. |
| BPC_SQL_ENCRYPT / BPC_SQL_TRUST_SERVER_CERTIFICATE | false / true | TLS settings passed to the JDBC driver. |
| BPC_SQL_CONNECT_TIMEOUT_SECONDS / BPC_SQL_QUERY_TIMEOUT_SECONDS | 10 / 60 | Login and query timeouts. |

Spring Boot's own DataSource auto-configuration is excluded. The RNDB `JdbcTemplate` bean exists only when `DB_WORKLOAD_RNDB_ENABLED=true`, so the backend starts and its tests run without SQL Server. Credentials come only from the environment, matching the Python engine.

The Python publisher interval is controlled separately by BPC_LIVE_INTERVAL_SECONDS in the Python project. Its default is 5 seconds. The backend does not introduce a competing publication timer; it only polls for new complete lines in live_snapshots.jsonl.

Override a setting with a command-line argument, for example:

```text
java -jar target\db-workload-analyzer-0.0.1-SNAPSHOT.jar --db-workload.experiments.live-poll-interval=1s --server.port=9090
```

## Storage Layout

Python writes outputs in this layout:

```text
results/
  latest.json
  experiment_<run_id>/
    manifest.json
    requests.csv
    windows.csv
    experiment_summary.csv
    monitor_os.csv
    monitor_sql.csv
    live_snapshots.jsonl
  failed/
    experiment_<run_id>/
      manifest.json
      ... partial outputs ...
.staging/
  experiment_<run_id>/
    live_snapshots.jsonl
    requests.csv
    windows.csv
    ... files being produced ...
```

- Published experiments: results/experiment_<run_id>/.
- Failed experiments: results/failed/experiment_<run_id>/.
- Active experiments: .staging/experiment_<run_id>/.

Only directories named experiment_* with safe run IDs (letters, digits, underscore, hyphen) are listed. manifest.json is authoritative for published and failed runs. A staging run's status comes from its latest complete Snapshot. If neither source exists, the status is unknown; the backend does not invent a completed status.

## API

Full endpoint documentation and examples are in [docs/API.md](docs/API.md).

| Method | Path | Purpose |
| --- | --- | --- |
| GET | /api/experiments | List published, failed, and staging experiments. |
| GET | /api/experiments/{experimentId} | Experiment metadata. |
| GET | /api/experiments/{experimentId}/status | Status from manifest or latest Snapshot. |
| GET | /api/experiments/{experimentId}/manifest | Raw manifest JSON. |
| GET | /api/experiments/{experimentId}/summary | Authoritative summary rows. |
| GET | /api/experiments/{experimentId}/windows | Window rows. |
| GET | /api/experiments/{experimentId}/requests | Paged and filtered request rows. |
| GET | /api/experiments/{experimentId}/live | SSE stream of Live Snapshots. |

CSV report endpoints are available for published and failed runs. Staging runs return 409 EXPERIMENT_NOT_PUBLISHED because their CSVs are still being written. Failed runs may return a missing-file or malformed-CSV error if the failed run did not produce a complete report.

### Data Semantics

- CSV and Snapshot nulls stay null in JSON. They are never replaced with zero.
- CSV column names are preserved exactly as in the Python contract.
- experiment_summary.csv is returned as Python wrote it. P95 is never recomputed and window P95 values are never averaged.
- CSV headers are validated. UTF-8 BOM, quoted commas, CRLF, and null cells are supported.
- Extra trailing CSV columns are accepted and ignored by the backend. This is forward-compatible with the documented append-only column rule.
- Row RunId and SchemaVersion values are validated against the experiment and the supported 1.0 schema.

The canonical CSV contract is python-project/docs/CSV_CONTRACT.md in the main workspace. The Java column definitions are in src/main/java/com/example/springboot/storage/CsvSchemas.java.

## Live SSE Behaviour

The endpoint subscribes to live_snapshots.jsonl:

- It keeps a byte offset and reads only complete new lines.
- An incomplete final line is buffered until its newline arrives.
- Sequence numbers are preserved as the SSE id value.
- Duplicate or lower sequence numbers are not emitted again.
- Invalid JSONL lines are logged and skipped; they are not sent to the client.
- The raw Python Snapshot object is sent unchanged as the data payload.
- The final Snapshot closes the stream.
- Client disconnect or send failure closes the file and stops the reader task.

Reconnect with the standard Last-Event-ID header:

```text
Last-Event-ID: 42
```

Or use ?afterSequence=42. The header takes precedence. If the latest Snapshot is already final and its sequence is less than or equal to the cursor, the endpoint returns 204 No Content.

## Testing

The automated suite uses temporary directories and synthetic fixtures only. It does not require SQL Server, ODBC, the RnDb archive, or network access.

```powershell
mvnw.cmd -o -Poffline-junit5 test
```

Covered areas include manifest parsing, CSV header and type validation, malformed files, null preservation, experiment listing, incomplete directories, summary and window APIs, request pagination and filtering, incremental JSONL reading, incomplete final lines, duplicate suppression, SSE disconnect handling, and missing SQL metrics.

## Mock-Only and Blocked Areas

The following are intentionally not implemented or validated in Phase 2:

- Real SQL Server connectivity, SQL workload execution, and validated SQL metrics.
- Restoring or using the RnDb experiment database and its real archive.
- End-to-end validation against a real completed Python experiment archive.
- Application database, JPA/Hibernate, Flyway/Liquibase, Prometheus, Redis, Kafka, RabbitMQ, Kubernetes, and Grafana.
- Authentication and authorization. Bind the service to localhost or a trusted network until access control is designed.
- Angular frontend work.

Mock and synthetic fixtures are clearly test-only. No fixture is treated as evidence that real SQL integration has been validated.

## Known Contract Ambiguity

The Python documentation says new CSV columns may be appended, while Python's current validate_outputs requires the header to match its expected tuple exactly. Java accepts extra trailing columns and ignores them. This Python validator/documentation mismatch should be resolved in a later change; Phase 2 does not modify the Python engine.

## Project Structure

```text
src/main/java/com/example/springboot/
  config/      Configuration properties and the SSE executor
  domain/      Records and enums for experiments, manifests, snapshots, filters
  error/       Typed API exception
  live/        JSONL tailing, Snapshot parsing, source/stream interfaces
  service/     Experiment, report, and live-metrics orchestration
  storage/     Filesystem discovery and CSV/manifest readers
  web/         REST controllers, DTOs, and JSON error handling
src/test/java/com/example/springboot/
  support/     Synthetic fixtures
  ...          Unit and MockMvc integration tests
```
