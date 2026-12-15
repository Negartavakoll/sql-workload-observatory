# DB Workload Analyzer

**Experimental analysis of operating-system resource consumption under controlled SQL Server workloads**

DB Workload Analyzer is an experimental platform for studying how database workload type and request concurrency affect **host operating-system resources** and database request performance.

The project runs controlled SQL Server workloads, measures CPU and memory usage alongside request-level performance, stores each experiment as a reproducible dataset, and presents both live progress and completed results through a web dashboard.

> **Research focus:** Operating-system behavior under database load. SQL Server is the workload source and an additional measurement layer; the main objective is to understand how resource pressure on the host relates to throughput and response time.

---

## Table of contents

- [Research objective](#research-objective)
- [How it works](#how-it-works)
- [System architecture](#system-architecture)
- [Experimental design](#experimental-design)
- [Metrics](#metrics)
- [Data and output files](#data-and-output-files)
- [Dashboard capabilities](#dashboard-capabilities)
- [Technology stack](#technology-stack)
- [Setup and configuration](#setup-and-configuration)
- [Running an experiment](#running-an-experiment)
- [Reproducibility and data quality](#reproducibility-and-data-quality)
- [Example observations](#example-observations)
- [Limitations and future work](#limitations-and-future-work)
- [Repository structure](#repository-structure)
- [Security and data handling](#security-and-data-handling)

## Research objective

Database workloads compete for finite host resources. Increasing the number of concurrent requests may improve throughput, increase waiting time, or eventually reduce the number of requests completed per second. Different query patterns can also produce very different resource-usage profiles.

This project investigates the relationship between:

1. **Workload type** — selective reads, aggregations, and joins.
2. **Concurrency** — the number of simultaneous requesters.
3. **Operating-system resources** — host CPU utilization and available memory.
4. **Database activity** — SQL Server process CPU and selected SQL Server performance counters.
5. **Request performance** — throughput, latency distribution, and failures.

The goal is to create a structured dataset that connects experiment settings, resource measurements, and request outcomes over the same measurement windows.

## How it works

The workflow starts with an experiment configuration and ends with interactive analysis of the recorded results.

1. **Configure the experiment.** Select workload types, concurrency levels, repetitions, timing, and monitoring settings.
2. **Prepare the environment.** Configure SQL Server connectivity and ensure the required database and schema are available.
3. **Generate workload.** The Python worker sends concurrent SQL requests to SQL Server.
4. **Measure the host and database.** During each run, the worker samples operating-system and SQL Server metrics and records request outcomes and response times.
5. **Publish live progress.** Intermediate snapshots are written as JSON Lines (JSONL) while the experiment is running.
6. **Finalize experiment artifacts.** Structured CSV files and a manifest are written for later inspection.
7. **Serve experiment data.** The Spring Boot backend discovers and validates experiment artifacts and exposes them through REST endpoints. It also streams live snapshots using Server-Sent Events (SSE).
8. **Explore results.** The React dashboard displays live measurements, completed-run details, charts, and comparisons.

### End-to-end data flow

```mermaid
flowchart TD
    A[Experiment configuration] --> B[Python workload and monitoring worker]
    B --> C[Concurrent SQL requests]
    C <--> D[(SQL Server)]
    B --> E[Host OS monitoring]
    B --> F[Request and SQL metrics]
    B --> G[Live JSONL snapshots]
    B --> H[Final CSV files and manifest]

    G --> I[Spring Boot live snapshot reader]
    I --> J[SSE]
    J --> K[React live dashboard]

    H --> L[Spring Boot artifact discovery and validation]
    L --> M[REST API]
    M --> N[React results, details and comparisons]
```

**Important execution boundary:** the experiment is started by running the Python worker. The Spring Boot backend serves recorded experiment data and live updates; it is not the workload orchestrator and does not start the Python experiment through a backend start endpoint.

## System architecture

The application is divided into three main parts.

| Component | Responsibility |
|---|---|
| **Python worker** | Executes the workload, controls experiment timing and concurrency, monitors host and SQL Server metrics, calculates request statistics, and writes experiment artifacts. |
| **Spring Boot backend** | Discovers experiment output, validates and serves stored results through REST APIs, and streams live JSONL updates through SSE. It follows a file-oriented design and does not require a direct SQL Server connection for serving experiment results. |
| **React dashboard** | Provides the user interface for dashboard summaries, live monitoring, completed-run inspection, comparisons, and the available database explorer views. |

### Live and completed-result paths

The dashboard uses two data paths:

- **During execution:** Python writes JSONL snapshots → Spring Boot reads the growing JSONL stream → SSE sends updates → React displays live progress and measurements.
- **After completion:** Python finalizes CSV files and a manifest → Spring Boot discovers and validates the artifacts → REST APIs provide data → React displays run details and comparisons.

This separation keeps experiment execution and measurement in Python while keeping data delivery and visualization in the web application.

## Experimental design

The documented experiment uses a controlled factorial-style workload sweep:

| Dimension | Values |
|---|---|
| Workloads | `SelectiveRead`, `Aggregation`, `Join` |
| Concurrent requesters | `1`, `2`, `4`, `8`, `16` |
| Repetitions | `3` per workload/concurrency combination |
| Warm-up | 10 seconds |
| Measurement | 60 seconds |
| Cooldown | 10 seconds |

This produces:

**3 workloads × 5 concurrency levels × 3 repetitions = 45 measurement windows.**

Each repetition contains the same 15 workload/concurrency combinations. The documented experiment records seed `20261128` to make the execution order reproducible.

### Workload profiles

- **SelectiveRead:** filtered read queries.
- **Aggregation:** aggregate and summary queries.
- **Join:** queries that combine data across tables.

The comparison is performed in two stages:

1. Compare concurrency levels within the same workload, using concurrency `1` as the baseline.
2. Compare different workloads at matching concurrency levels.

For each setting, the three repetitions are summarized using the median and their observed range. This helps distinguish a consistent trend from variation between repetitions.

## Metrics

The measurements are organized into three related layers.

### Operating-system metrics

- **Total CPU utilization (%):** overall host/VM CPU usage.
- **Available memory (MiB):** memory available on the host.
- **Used memory (MiB):** host memory usage.
- **SQL Server process CPU:** CPU attributed to the SQL Server process, as collected by the worker.

These metrics are central to the research question: they show how the host responds as workload type and concurrency change.

### SQL Server metrics

- **Batch Requests/sec:** SQL Server batch request activity.
- **Page Life Expectancy (PLE):** a SQL Server buffer-pool indicator, reported in seconds.
- **SQL Server process CPU:** process-level CPU usage collected alongside host measurements.

SQL Server counters provide context for interpreting host-resource behavior. Batch Requests/sec is not the same as the workload worker's successful request throughput.

### Request-performance metrics

- **Throughput (requests/sec):** successful requests completed within the measurement window divided by the measurement duration.
- **Mean latency:** average request response time.
- **Median latency:** the 50th-percentile response time.
- **P95 latency:** the response-time threshold at or below which 95% of requests complete.
- **Failed requests:** requests that ended in an error.
- **Late completions:** requests that completed after the measurement window; these are tracked separately and are not counted as within-window throughput.

Reading these three layers together helps identify when resource pressure coincides with slower requests or reduced throughput. High CPU utilization alone is not sufficient to prove a specific bottleneck.

## Data and output files

Each experiment is stored as a collection of structured artifacts.

| File | Contents |
|---|---|
| `manifest.json` | Run identity, experiment settings, metadata, and artifact inventory. |
| `requests.csv` | Per-request outcomes and response-time measurements. |
| `windows.csv` | Performance metrics aggregated for each measurement window. |
| `experiment_summary.csv` | Summary metrics by workload and concurrency, including resource summaries and diagnostics. |
| `monitor_os.csv` | Timestamped host CPU and memory samples. |
| `monitor_sql.csv` | Timestamped SQL Server process/counter samples. |
| `live_snapshots.jsonl` | Intermediate progress and metric snapshots published during execution. |

The run identifier and experiment settings connect the request records, measurement windows, monitoring samples, and summary results. This makes it possible to inspect a run after execution and compare repeated settings without relying only on dashboard screenshots.

For the detailed file schema, see [`python-project/docs/CSV_CONTRACT.md`](python-project/docs/CSV_CONTRACT.md) if that file is present in your checkout.

## Dashboard capabilities

The web interface is organized around the experiment lifecycle:

- **Dashboard:** overview of available experiment information.
- **Live Monitoring:** progress and incoming measurements while a run is executing.
- **Run Details:** inspection of a completed experiment and its recorded measurements.
- **Compare Runs:** comparison of recorded experiments and measurement windows.
- **RNDB Explorer:** database-exploration interface included in the frontend.

The dashboard is a presentation and analysis layer. Experiment execution and the creation of measurement files remain the responsibility of the Python worker.

## Technology stack

| Layer | Technologies |
|---|---|
| Workload generation and monitoring | Python, `pyodbc`, `psutil` |
| Backend | Java, Spring Boot |
| Frontend | React, TypeScript, Vite |
| Database under test | Microsoft SQL Server |
| Backend/frontend communication | REST API, Server-Sent Events (SSE) |
| Experiment storage | CSV, JSONL, JSON manifest |

## Setup and configuration

The project has environment-specific requirements. In particular, a compatible SQL Server instance, the expected database/schema, and local connection settings must be prepared before running an experiment.

### Prerequisites

- Windows environment for the documented host/process monitoring setup.
- A compatible Microsoft SQL Server instance with the required database and schema.
- Microsoft ODBC Driver supported by the installed `pyodbc` environment.
- Python and `pip`.
- A Java Development Kit compatible with the backend project configuration.
- Node.js and npm for the frontend.

### Configure SQL Server access

Use the example environment file as a template:

```powershell
Copy-Item python-project\.env.example python-project\.env
```

Set the SQL Server connection values in the local environment file according to `python-project/.env.example` and the configuration definitions in `python-project/config.py`.

Do not commit the real `.env` file or place credentials directly in source code. The actual database backup is not part of the source repository and must be obtained and restored separately when required.

Before running the full experiment, verify that:

- The SQL Server instance is reachable from the machine running the Python worker.
- The configured database exists.
- The tables and columns referenced by the workload queries are present.
- The configured account has the permissions required by the workload and monitoring queries.
- The required ODBC driver is installed.

### Install Python dependencies

From the Python project directory:

```powershell
cd python-project
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
```

If the repository provides a separate development requirements file, install it only when you need the development/test dependencies.

### Install frontend dependencies

```powershell
cd frontend
npm install
```

### Backend

Build and run the Spring Boot backend using the Maven or Gradle wrapper and the instructions/configuration included in the `backend` directory. The backend reads experiment artifacts from its configured data location; make sure that location is aligned with the Python worker's output directory.

> Exact backend commands and required local paths can vary with the checked-out project configuration. Refer to the backend build files and configuration rather than assuming a default database or results path.

## Running an experiment

The Python experiment entry point is:

```text
python-project/run_experiment.py
```

Run it from the Python project directory with the required local SQL Server configuration in place. Check the entry point's current command-line options and `python-project/config.py` before selecting or overriding experiment settings.

A typical end-to-end session is:

1. Start the configured SQL Server instance.
2. Confirm database connectivity and schema compatibility.
3. Activate the Python virtual environment and configure the local environment variables.
4. Run the Python experiment entry point.
5. While the experiment is running, open the dashboard's Live Monitoring view to observe JSONL/SSE updates.
6. After the run is finalized, open Run Details to inspect the CSV-backed results.
7. Use Compare Runs to compare workload and concurrency settings.

The backend and frontend are started separately from their respective project directories. The experiment itself is started through the Python worker.

## Reproducibility and data quality

A useful experiment record should preserve more than the final throughput number. This project records run identity, settings, request outcomes, monitoring samples, and measurement-window summaries.

When reproducing or extending an experiment:

- Keep the SQL Server version, database, schema, dataset, and host configuration documented.
- Preserve the workload definitions, concurrency levels, timing, random seed, and execution order.
- Keep the same warm-up, measurement, and cooldown protocol when comparing runs.
- Repeat each workload/concurrency combination.
- Inspect failed requests and late completions separately.
- Check for missing OS or SQL monitoring samples before interpreting resource trends.
- Compare repeated measurements using both their median and range.

A documented demonstration run, `20261204_113239_516351Z`, contained 45 of 45 measurement windows, 1,444,295 request records, and 725 live snapshots.

## Example observations

The pilot analysis in the project presentation illustrates why workload type and concurrency must be considered together:

- **SelectiveRead** gained substantially when moving from one to two concurrent requesters, but throughput gains became limited at higher concurrency while P95 latency increased.
- **Aggregation** and **Join** showed lower median throughput at the highest tested concurrency than at the single-requester baseline, alongside much higher tail latency.
- **Aggregation** operated at approximately 99–100% VM CPU utilization across the tested concurrency sweep in that pilot.

These are observations from a specific pilot run and environment, not universal SQL Server performance claims. High CPU utilization indicates resource pressure, but additional wait, I/O, and scheduling evidence is needed before assigning a definitive bottleneck.

## Limitations and future work

The current experiment emphasizes CPU and memory. Several areas would strengthen the analysis:

- Add disk and network I/O measurements.
- Collect page-fault and additional memory-pressure indicators.
- Record process/thread counts and CPU scheduling behavior.
- Repeat experiments on different hardware and SQL Server configurations.
- Control and document initial cache state.
- Collect SQL Server wait and I/O evidence to support bottleneck analysis.
- Extend correlation analysis between resource measurements and request-performance outcomes.

The current evidence represents a controlled experiment in one environment; results should not be generalized to all hardware, databases, or production workloads.

## Repository structure

The repository is organized into three main application areas:

```text
db-workload-analyzer/
├── backend/       # Spring Boot REST and SSE services
├── frontend/      # React + TypeScript + Vite dashboard
├── python-project/  # Workload execution, monitoring, metrics and storage
└── README.md
```

See each component's own build/configuration files for its detailed internal structure.

## Security and data handling

- Never commit `.env` files, passwords, API tokens, private keys, or machine-specific connection details.
- Do not commit database backups or real database exports.
- Keep local experiment data separate from source code unless the data has been reviewed and explicitly approved for publication.
- Use placeholder values in example configuration files.
- Review Git history and all branches/tags before making a repository public; removing a secret from the current files does not remove it from Git history.
- Rotate any credential that has previously been exposed in source code or repository history.

---

## Project

**DB Workload Analyzer**  
Research theme: *Operating-system resource usage under controlled SQL Server workloads.*

The project combines controlled workload generation, host-resource monitoring, structured experiment data, and an interactive dashboard to make concurrency-related performance and resource trade-offs measurable and inspectable.
