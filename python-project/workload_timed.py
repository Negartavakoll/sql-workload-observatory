"""LEGACY / DIAGNOSTIC MODULE - not part of the active experiment path.

Kept for reference only. See README.md section 10. The active entry point is
run_experiment.py. Configuration is read from environment variables, so this
module no longer contains hardcoded credentials.
"""
import csv
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
from threading import Barrier, Lock

import pyodbc

from workload import CONNECTION_STRING, QUERIES


LEVELS = (1, 16)
WARMUP_SECONDS = 10
MEASURE_SECONDS = 60
COOLDOWN_SECONDS = 10
QUERY = QUERIES["SelectiveRead"]
RESULTS = Path(__file__).resolve().parent / "results"

REQUEST_COLUMNS = [
    "RunId", "Workload", "Concurrency", "WorkerId", "RequestNumber",
    "StartTimeUTC", "EndTimeUTC", "Status", "ResponseTimeMs",
    "CompletedWithinWindow", "ErrorType",
]
WINDOW_COLUMNS = [
    "RunId", "Workload", "Concurrency", "WindowStartUTC", "WindowEndUTC",
    "WindowSeconds", "SuccessfulWithinWindow", "FailedWithinWindow",
    "CompletedAfterWindow", "SuccessfulRequestsPerSec",
]


def utc_text(value):
    return value.isoformat(timespec="microseconds")


def execute_request():
    try:
        with closing(pyodbc.connect(CONNECTION_STRING, timeout=10)) as connection:
            connection.timeout = 10
            with closing(connection.cursor()) as cursor:
                cursor.execute(QUERY)
                cursor.fetchall()
        return "Success", ""
    except pyodbc.Error as error:
        sqlstate = str(error.args[0]) if error.args else ""
        return "Failed", sqlstate if len(sqlstate) == 5 else type(error).__name__


def run_phase(concurrency, duration, run_id, writer=None):
    write_lock = Lock()

    def start_phase():
        clock_start = time.perf_counter()
        utc_start = datetime.now(timezone.utc)
        phase_start.extend((clock_start, utc_start))

    phase_start = []
    barrier = Barrier(concurrency, action=start_phase)

    def worker(worker_id):
        barrier.wait()
        clock_start, utc_start = phase_start
        deadline = clock_start + duration
        successful = failed = late = request_number = 0
        batch = []

        while True:
            request_start = time.perf_counter()
            if request_start >= deadline:
                break

            status, error_type = execute_request()
            request_end = time.perf_counter()
            within_window = request_end <= deadline
            request_number += 1

            if not within_window:
                late += 1
            elif status == "Success":
                successful += 1
            else:
                failed += 1

            if writer is not None:
                start_utc = utc_start + timedelta(seconds=request_start - clock_start)
                end_utc = utc_start + timedelta(seconds=request_end - clock_start)
                batch.append([
                    run_id, "SelectiveRead", concurrency, worker_id, request_number,
                    utc_text(start_utc), utc_text(end_utc), status,
                    round((request_end - request_start) * 1000, 3),
                    int(within_window), error_type,
                ])
                if len(batch) == 128:
                    with write_lock:
                        writer.writerows(batch)
                    batch.clear()

        if batch:
            with write_lock:
                writer.writerows(batch)

        return successful, failed, late

    with ThreadPoolExecutor(max_workers=concurrency) as executor:
        futures = [
            executor.submit(worker, worker_id)
            for worker_id in range(1, concurrency + 1)
        ]
        counts = [future.result() for future in futures]

    _, utc_start = phase_start
    utc_end = utc_start + timedelta(seconds=duration)
    successful, failed, late = map(sum, zip(*counts))
    return utc_start, utc_end, successful, failed, late


def main():
    RESULTS.mkdir(exist_ok=True)
    run_id = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S_%fZ")
    request_path = RESULTS / f"workload_timed_{run_id}.csv"
    window_path = RESULTS / f"workload_windows_{run_id}.csv"

    with (
        request_path.open("x", newline="", encoding="utf-8-sig") as request_file,
        window_path.open("x", newline="", encoding="utf-8-sig") as window_file,
    ):
        request_writer = csv.writer(request_file)
        window_writer = csv.writer(window_file)
        request_writer.writerow(REQUEST_COLUMNS)
        window_writer.writerow(WINDOW_COLUMNS)

        for index, concurrency in enumerate(LEVELS):
            if index:
                print(f"Cooldown: {COOLDOWN_SECONDS}s", flush=True)
                time.sleep(COOLDOWN_SECONDS)

            print(f"C={concurrency} | Warm-up: {WARMUP_SECONDS}s", flush=True)
            _, _, warm_success, _, _ = run_phase(
                concurrency, WARMUP_SECONDS, run_id
            )
            if warm_success == 0:
                raise RuntimeError(f"No successful warm-up requests at C={concurrency}")

            print(f"C={concurrency} | Measurement: {MEASURE_SECONDS}s", flush=True)
            start, end, success, failed, late = run_phase(
                concurrency, MEASURE_SECONDS, run_id, request_writer
            )
            throughput = success / MEASURE_SECONDS
            window_writer.writerow([
                run_id, "SelectiveRead", concurrency,
                utc_text(start), utc_text(end), MEASURE_SECONDS,
                success, failed, late, round(throughput, 3),
            ])
            request_file.flush()
            window_file.flush()

            print(
                f"C={concurrency} | Success={success} | Failed={failed} | "
                f"Completed after window={late} | Throughput={throughput:.2f} req/s",
                flush=True,
            )

    print(f"Requests CSV={request_path}")
    print(f"Windows CSV={window_path}")


if __name__ == "__main__":
    main()