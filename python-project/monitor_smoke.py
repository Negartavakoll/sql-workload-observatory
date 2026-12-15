"""LEGACY / DIAGNOSTIC MODULE - not part of the active experiment path.

Kept for reference only. See README.md section 10. The active entry point is
run_experiment.py. Configuration is read from environment variables, so this
module no longer contains hardcoded credentials.
"""
import csv
import time
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

import psutil
import pyodbc

from config import DATABASE, DRIVER, PASSWORD, SERVER, USERNAME


DURATION_SECONDS = 420
INTERVAL_SECONDS = 1.0
GAP_THRESHOLD_SECONDS = 1.5
MIB = 1024 ** 2

CONNECTION_STRING = (
    f"DRIVER={{{DRIVER}}};"
    f"SERVER={SERVER};"
    f"DATABASE={DATABASE};"
    f"UID={USERNAME};"
    f"PWD={PASSWORD};"
    "TrustServerCertificate=yes;"
)

QUERY = """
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

COLUMNS = [
    "SampleTimeUTC",
    "ElapsedSec",
    "SampleIntervalSec",
    "Gap",
    "SqlReadMs",
    "TotalCpuPct",
    "SqlProcessCpuPctOfVM",
    "AvailableRamMiB",
    "SqlMemoryMiB",
    "BatchCounter",
    "BatchRequestsPerSec",
    "PageLifeExpectancySec",
]


def main():
    results_dir = Path(__file__).resolve().parent / "results"
    results_dir.mkdir(exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S_%fZ")
    output_path = results_dir / f"monitor_smoke_{stamp}.csv"

    with closing(pyodbc.connect(
        CONNECTION_STRING, timeout=10, autocommit=True
    )) as connection:
        connection.timeout = 5

        with closing(connection.cursor()) as cursor:
            pid, database = cursor.execute(
                "SELECT CONVERT(int, SERVERPROPERTY('ProcessID')), DB_NAME();"
            ).fetchone()

            sql_process = psutil.Process(pid)
            logical_cpus = psutil.cpu_count() or 1
            psutil.cpu_percent(interval=None)
            sql_process.cpu_percent(interval=None)

            print(f"Database={database} | SQL PID={pid} | vCPU={logical_cpus}")

            with output_path.open("x", newline="", encoding="utf-8-sig") as file:
                writer = csv.DictWriter(file, fieldnames=COLUMNS)
                writer.writeheader()

                started = time.perf_counter()
                deadline = started + DURATION_SECONDS
                next_sample = started + INTERVAL_SECONDS
                previous_sample = started
                previous_sql_time = None
                previous_batch = None
                samples = 0
                gaps = 0

                while next_sample <= deadline:
                    time.sleep(max(0, next_sample - time.perf_counter()))
                    sampled = time.perf_counter()
                    sampled_utc = datetime.now(timezone.utc)
                    interval = sampled - previous_sample
                    gap = interval > GAP_THRESHOLD_SECONDS

                    total_cpu = psutil.cpu_percent(interval=None)
                    sql_cpu = sql_process.cpu_percent(interval=None) / logical_cpus
                    available_ram = psutil.virtual_memory().available / MIB

                    sql_started = time.perf_counter()
                    sql_memory, batch, ple = cursor.execute(QUERY).fetchone()
                    sql_finished = time.perf_counter()
                    sql_sample_time = (sql_started + sql_finished) / 2

                    if batch is None or ple is None:
                        raise RuntimeError(
                            "Batch Requests/sec or Page Life Expectancy is missing."
                        )

                    batch_rate = None
                    if previous_batch is not None and batch >= previous_batch:
                        batch_rate = (batch - previous_batch) / (
                            sql_sample_time - previous_sql_time
                        )

                    writer.writerow({
                        "SampleTimeUTC": sampled_utc.isoformat(timespec="milliseconds"),
                        "ElapsedSec": round(sampled - started, 3),
                        "SampleIntervalSec": round(interval, 3),
                        "Gap": int(gap),
                        "SqlReadMs": round((sql_finished - sql_started) * 1000, 2),
                        "TotalCpuPct": total_cpu,
                        "SqlProcessCpuPctOfVM": round(sql_cpu, 2),
                        "AvailableRamMiB": round(available_ram, 2),
                        "SqlMemoryMiB": round(float(sql_memory), 2),
                        "BatchCounter": batch,
                        "BatchRequestsPerSec": (
                            round(batch_rate, 3) if batch_rate is not None else None
                        ),
                        "PageLifeExpectancySec": ple,
                    })
                    file.flush()

                    samples += 1
                    gaps += int(gap)
                    previous_sample = sampled
                    previous_sql_time = sql_sample_time
                    previous_batch = batch

                    next_sample += INTERVAL_SECONDS
                    if next_sample <= sql_finished:
                        next_sample = sql_finished + INTERVAL_SECONDS

    print(f"Samples={samples} | Gaps={gaps}")
    print(f"CSV={output_path}")


if __name__ == "__main__":
    main()