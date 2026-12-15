"""LEGACY / DIAGNOSTIC MODULE - not part of the active experiment path.

Kept for reference only. See README.md section 10. The active entry point is
run_experiment.py. Configuration is read from environment variables, so this
module no longer contains hardcoded credentials.
"""

import pyodbc
import time
from config import SERVER, DATABASE, USERNAME, PASSWORD, DRIVER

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
    SYSDATETIME() AS CaptureTime,
    sm.available_physical_memory_kb / 1024 AS AvailableMemoryMB,
    pm.physical_memory_in_use_kb / 1024 AS SQLPhysicalMemoryMB,
    pc.cntr_value AS BatchRequestsCounter,
    ple.cntr_value AS PageLifeExpectancy,
    cpu.ProcessUtilization AS SQLProcessCPUPercent,
    100 - cpu.SystemIdle AS TotalCPUUsagePercent,
    cpu.CPUSampleTime
FROM sys.dm_os_sys_memory AS sm
CROSS JOIN sys.dm_os_process_memory AS pm
CROSS JOIN
(
    SELECT TOP (1) cntr_value
    FROM sys.dm_os_performance_counters
    WHERE counter_name = 'Batch Requests/sec'
      AND object_name LIKE '%:SQL Statistics%'
) AS pc
CROSS JOIN
(
    SELECT TOP (1) cntr_value
    FROM sys.dm_os_performance_counters
    WHERE counter_name = 'Page life expectancy'
      AND object_name LIKE '%:Buffer Manager%'
) AS ple
OUTER APPLY
(
    SELECT TOP (1)
        rb.record.value(
            '(./Record/SchedulerMonitorEvent/SystemHealth/ProcessUtilization)[1]',
            'int'
        ) AS ProcessUtilization,
        rb.record.value(
            '(./Record/SchedulerMonitorEvent/SystemHealth/SystemIdle)[1]',
            'int'
        ) AS SystemIdle,
        DATEADD(
            ms,
            -1 * (osi.ms_ticks - rb.timestamp),
            SYSDATETIME()
        ) AS CPUSampleTime
    FROM
    (
        SELECT
            timestamp,
            CAST(record AS XML) AS record
        FROM sys.dm_os_ring_buffers
        WHERE ring_buffer_type = 'RING_BUFFER_SCHEDULER_MONITOR'
          AND record LIKE '%<SystemHealth>%'
    ) AS rb
    CROSS JOIN sys.dm_os_sys_info AS osi
    ORDER BY rb.timestamp DESC
) AS cpu;
"""

INSERT = """
INSERT INTO dbo.WorkloadResourceLog
(
    CaptureTime,
    TotalCPUUsagePercent,
    SQLProcessCPUPercent,
    AvailableMemoryMB,
    SQLPhysicalMemoryMB,
    BatchRequestsPerSec,
    PageLifeExpectancy,
    CPUSampleTime
)
VALUES (?, ?, ?, ?, ?, ?, ?, ?);
"""


def main():
    print("Connecting to SQL Server...")

    conn = pyodbc.connect(CONNECTION_STRING, timeout=30)
    cursor = conn.cursor()

    previous_counter = None
    previous_time = None

    print("Monitoring started. Press Ctrl+C to stop.")

    try:
        while True:
            loop_start = time.perf_counter()

            cursor.execute(QUERY)
            row = cursor.fetchone()

            capture_time = row[0]
            available_memory = row[1]
            sql_memory = row[2]
            current_counter = row[3]
            ple = row[4]
            sql_cpu = row[5]
            total_cpu = row[6]
            cpu_sample_time = row[7]

            current_time = time.perf_counter()
            batch_rate = None

            if previous_counter is not None:
                elapsed = current_time - previous_time
                counter_diff = current_counter - previous_counter

                if elapsed > 0 and counter_diff >= 0:
                    batch_rate = counter_diff / elapsed

            cursor.execute(
                INSERT,
                (
                    capture_time,
                    total_cpu,
                    sql_cpu,
                    available_memory,
                    sql_memory,
                    batch_rate,
                    ple,
                    cpu_sample_time
                )
            )

            conn.commit()

            previous_counter = current_counter
            previous_time = current_time

            print(
                f"RAM Available: {available_memory} MB | "
                f"SQL RAM: {sql_memory} MB | "
                f"CPU: {total_cpu}% | "
                f"SQL CPU: {sql_cpu}% | "
                f"Batch/sec: {batch_rate}"
            )

            elapsed_loop = time.perf_counter() - loop_start
            time.sleep(max(0, 1 - elapsed_loop))

    except KeyboardInterrupt:
        print("\nMonitoring stopped.")

    finally:
        cursor.close()
        conn.close()


if __name__ == "__main__":
    main()
