"""Workload definitions for the DB Workload Analyzer experiment.

QUERIES is the single source of truth for the three measured workloads. The SQL
text is intentionally unchanged; changing it would break comparability with
earlier experiments.

The run_test() entry point at the bottom is a legacy fixed-request-count harness.
The active experiment path is run_experiment.py; it imports QUERIES only.
"""
from __future__ import annotations

import csv
import os
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime

from config import build_connection_string, load_settings, require_pyodbc, sanitize_error

CONCURRENCY_LEVELS = [1, 2, 4, 8, 16]
REQUESTS_PER_WORKER = 5

QUERIES = {
    "SelectiveRead": """
        SELECT Value, Visible, PaySubType, Type,
               FicheRef, FicheItemRef
        FROM dbo.PRS_FicheItemValue
        WHERE FicheRef = 506132
          AND CompanyRef = 1;
    """,

    "Aggregation": """
        SELECT Type, PaySubType,
               COUNT_BIG(*) AS RecordCount,
               SUM(Value) AS TotalValue,
               AVG(CAST(Value AS DECIMAL(28,2))) AS AverageValue
        FROM dbo.PRS_FicheItemValue
        WHERE CompanyRef = 1
        GROUP BY Type, PaySubType;
    """,

    "Join": """
        SELECT
            COUNT_BIG(*) AS ItemCount,
            SUM(V.Value) AS TotalValue
        FROM dbo.PRS_Fiche AS F
        INNER JOIN dbo.PRS_FicheItemValue AS V
            ON V.FicheRef = F.Serial
           AND V.CompanyRef = F.CompanyRef
        WHERE F.CompanyRef = 1;
    """
}

WORKLOAD_NAMES = tuple(QUERIES)

RESULTS_DIR = "results"

# Deprecated: kept only so legacy scripts that import it keep working.
# Runtime code must call config.build_connection_string() instead.
CONNECTION_STRING = build_connection_string(require_credentials=False)


def execute_query(workload_name, query, concurrency, request_number):
    """Legacy single-request helper used by run_test() only."""
    pyodbc = require_pyodbc()
    settings = load_settings()
    start_time = datetime.now().isoformat(timespec="milliseconds")
    start = time.perf_counter()
    status = "Success"
    error_message = ""

    try:
        connection = pyodbc.connect(
            settings.connection_string(), timeout=settings.connect_timeout_seconds
        )
        try:
            cursor = connection.cursor()
            try:
                cursor.execute(query)
                cursor.fetchall()
            finally:
                cursor.close()
        finally:
            connection.close()
    except Exception as error:
        status = "Failed"
        error_message = sanitize_error(error, 300)

    end_time = datetime.now().isoformat(timespec="milliseconds")
    elapsed = time.perf_counter() - start

    return {
        "Workload": workload_name,
        "Concurrency": concurrency,
        "RequestNumber": request_number,
        "StartTime": start_time,
        "EndTime": end_time,
        "Status": status,
        "ResponseTimeMs": round(elapsed * 1000, 2),
        "Error": error_message,
    }


def run_test():
    """Legacy fixed-request-count harness. Not used by the active experiment."""
    os.makedirs(RESULTS_DIR, exist_ok=True)
    filename = os.path.join(
        RESULTS_DIR, f"workload_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"
    )

    columns = [
        "Workload",
        "Concurrency",
        "RequestNumber",
        "StartTime",
        "EndTime",
        "Status",
        "ResponseTimeMs",
        "Error",
    ]

    with open(filename, "w", newline="", encoding="utf-8-sig") as file:
        writer = csv.DictWriter(file, fieldnames=columns)
        writer.writeheader()

        for workload_name, query in QUERIES.items():
            print(f"\n========== {workload_name} ==========")

            print("Warm-up...")
            warmup = execute_query(workload_name, query, 1, 0)
            if warmup["Status"] == "Failed":
                print("Warm-up failed:", warmup["Error"])
                continue

            for concurrency in CONCURRENCY_LEVELS:
                print(f"\nConcurrency: {concurrency}")
                total_requests = concurrency * REQUESTS_PER_WORKER
                results = []

                with ThreadPoolExecutor(max_workers=concurrency) as executor:
                    futures = [
                        executor.submit(
                            execute_query, workload_name, query, concurrency, number + 1
                        )
                        for number in range(total_requests)
                    ]
                    for future in as_completed(futures):
                        result = future.result()
                        results.append(result)
                        writer.writerow(result)

                file.flush()
                successful = [row for row in results if row["Status"] == "Success"]
                print(f"Successful: {len(successful)}")
                print(f"Failed: {len(results) - len(successful)}")

    print("\nExperiment completed.")
    print("Results saved to:", filename)


if __name__ == "__main__":
    run_test()
