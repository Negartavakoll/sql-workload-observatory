"""LEGACY / DIAGNOSTIC MODULE - not part of the active experiment path.

Kept for reference only. See README.md section 10. The active entry point is
run_experiment.py. Configuration is read from environment variables, so this
module no longer contains hardcoded credentials.
"""

import pyodbc
import csv
import time
import os
from datetime import datetime
from concurrent.futures import ThreadPoolExecutor, as_completed

from config import SERVER, DATABASE, USERNAME, PASSWORD, DRIVER

# ???????????????????
CONCURRENCY_LEVELS = [1, 2, 4, 8, 16]
REQUESTS_PER_WORKER = 5

CONNECTION_STRING = (
    f"DRIVER={{{DRIVER}}};"
    f"SERVER={SERVER};"
    f"DATABASE={DATABASE};"
    f"UID={USERNAME};"
    f"PWD={PASSWORD};"
    "TrustServerCertificate=yes;"
)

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

RESULTS_DIR = "results"
os.makedirs(RESULTS_DIR, exist_ok=True)

def execute_query(workload_name, query, concurrency, request_number):
    start = time.perf_counter()

    try:
        with pyodbc.connect(CONNECTION_STRING, timeout=30) as conn:
            cursor = conn.cursor()
            cursor.execute(query)
            cursor.fetchall()

        elapsed = time.perf_counter() - start

        return {
            "Workload": workload_name,
            "Concurrency": concurrency,
            "RequestNumber": request_number,
            "Status": "Success",
            "ResponseTimeMs": round(elapsed * 1000, 2),
            "Error": ""
        }

    except Exception as error:
        elapsed = time.perf_counter() - start

        return {
            "Workload": workload_name,
            "Concurrency": concurrency,
            "RequestNumber": request_number,
            "Status": "Failed",
            "ResponseTimeMs": round(elapsed * 1000, 2),
            "Error": str(error)
        }


def run_test():
    filename = os.path.join(
        RESULTS_DIR,
        f"workload_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"
    )

    columns = [
        "Workload",
        "Concurrency",
        "RequestNumber",
        "Status",
        "ResponseTimeMs",
        "Error"
    ]

    with open(filename, "w", newline="", encoding="utf-8-sig") as file:
        writer = csv.DictWriter(file, fieldnames=columns)
        writer.writeheader()

        for workload_name, query in QUERIES.items():

            print(f"\n========== {workload_name} ==========")

            # ?????????? ??????????????????? ???? ?????????? ?????? ???????????????
            print("Warm-up...")
            warmup = execute_query(workload_name, query, 1, 0)

            if warmup["Status"] == "Failed":
                print("Warm-up failed:", warmup["Error"])
                continue

            for concurrency in CONCURRENCY_LEVELS:

                print(f"\nConcurrency: {concurrency}")

                total_requests = concurrency * REQUESTS_PER_WORKER
                results = []

                with ThreadPoolExecutor(
                    max_workers=concurrency
                ) as executor:

                    futures = [
                        executor.submit(
                            execute_query,
                            workload_name,
                            query,
                            concurrency,
                            i + 1
                        )
                        for i in range(total_requests)
                    ]

                    for future in as_completed(futures):
                        result = future.result()
                        results.append(result)
                        writer.writerow(result)

                file.flush()

                successful = [
                    r for r in results
                    if r["Status"] == "Success"
                ]

                failed = len(results) - len(successful)

                if successful:
                    times = sorted(
                        r["ResponseTimeMs"] for r in successful
                    )

                    avg = sum(times) / len(times)
                    p95 = times[int(0.95 * (len(times) - 1))]

                    print(f"Successful: {len(successful)}")
                    print(f"Failed: {failed}")
                    print(f"Average response: {avg:.2f} ms")
                    print(f"P95 response: {p95:.2f} ms")
                else:
                    print("No successful requests.")
                    print(f"Failed: {failed}")

    print("\nExperiment completed.")
    print("Results saved to:", filename)


if __name__ == "__main__":
    run_test()
