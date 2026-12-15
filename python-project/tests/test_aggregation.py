"""The 45-row detailed report and the 15-row aggregate report."""
import statistics
import unittest

import storage
from metrics import percentile_95
from tests.test_csv_contract import make_os_row, make_window

WORKLOADS = ("SelectiveRead", "Aggregation", "Join")
LEVELS = (1, 2, 4, 8, 16)
REPEATS = 3
LATENCIES = [10.0, 20.0, 30.0, 40.0]


def build_complete_run():
    windows = []
    latencies = {}
    index = 0
    for repeat in range(1, REPEATS + 1):
        for workload in WORKLOADS:
            for concurrency in LEVELS:
                index += 1
                windows.append(
                    make_window(
                        index=index,
                        Block=repeat,
                        Workload=workload,
                        Concurrency=concurrency,
                        SuccessfulAdmitted=4,
                        SuccessfulWithinWindow=4,
                        FailedAdmitted=0,
                        CompletedAfterWindow=0,
                        MeanMs=999.0,
                        MedianMs=999.0,
                        P95Ms=999.0,
                        DrainSeconds=0.5,
                    )
                )
                latencies.setdefault((workload, concurrency), []).extend(LATENCIES)
    return windows, latencies


class AggregateReportTests(unittest.TestCase):
    def test_complete_run_has_45_windows_and_15_aggregate_rows(self):
        windows, latencies = build_complete_run()
        self.assertEqual(len(windows), 45)
        rows = storage.summary_rows(
            windows, latencies=latencies, os_rows=[], sql_rows=[]
        )
        self.assertEqual(len(rows), 15)
        self.assertEqual(
            len({(row["Workload"], row["Concurrency"]) for row in rows}), 15
        )

    def test_each_aggregate_row_pools_three_repetitions(self):
        windows, latencies = build_complete_run()
        rows = storage.summary_rows(
            windows, latencies=latencies, os_rows=[], sql_rows=[]
        )
        for row in rows:
            self.assertEqual(row["Repetitions"], 3)
            self.assertEqual(row["MeasurementSeconds"], 180.0)
            self.assertEqual(row["TotalAdmittedRequests"], 12)
            self.assertEqual(row["TotalSuccessfulAdmitted"], 12)
            self.assertEqual(row["TotalFailedAdmitted"], 0)
            self.assertEqual(row["TotalSuccessfulWithinWindow"], 12)
            self.assertEqual(row["TotalCompletedAfterWindow"], 0)
            self.assertAlmostEqual(row["ThroughputReqSec"], round(12 / 180, 3))
            self.assertEqual(row["LatencySampleCount"], 12)
            self.assertAlmostEqual(row["MeanMs"], 25.0)
            self.assertAlmostEqual(row["MedianMs"], 25.0)
            self.assertAlmostEqual(row["MaxDrainSeconds"], 0.5)

    def test_aggregate_p95_is_pooled_not_an_average_of_window_p95s(self):
        windows, latencies = build_complete_run()
        rows = storage.summary_rows(
            windows, latencies=latencies, os_rows=[], sql_rows=[]
        )
        pooled = [value for values in latencies.values() for value in values]
        expected = round(percentile_95(pooled), 3)
        for row in rows:
            self.assertAlmostEqual(row["P95Ms"], expected)
            self.assertNotAlmostEqual(row["P95Ms"], 999.0)

    def test_aggregate_order_is_stable(self):
        windows, latencies = build_complete_run()
        rows = storage.summary_rows(
            windows, latencies=latencies, os_rows=[], sql_rows=[]
        )
        keys = [(row["Workload"], row["Concurrency"]) for row in rows]
        self.assertEqual(keys, sorted(keys))

    def test_monitor_samples_are_pooled_across_repetitions(self):
        windows = [
            make_window(
                index=1,
                Block=1,
                WindowStartUTC="2026-11-30T10:00:00.000+00:00",
                WindowEndUTC="2026-11-30T10:01:00.000+00:00",
            ),
            make_window(
                index=2,
                Block=2,
                WindowStartUTC="2026-11-30T10:02:00.000+00:00",
                WindowEndUTC="2026-11-30T10:03:00.000+00:00",
            ),
            make_window(
                index=3,
                Block=3,
                WindowStartUTC="2026-11-30T10:04:00.000+00:00",
                WindowEndUTC="2026-11-30T10:05:00.000+00:00",
            ),
        ]
        os_rows = [
            make_os_row("2026-11-30T10:00:10.000+00:00", TotalCpuPct=10.0),
            make_os_row("2026-11-30T10:02:10.000+00:00", TotalCpuPct=20.0, Gap=1),
            make_os_row("2026-11-30T10:04:10.000+00:00", TotalCpuPct=30.0),
        ]
        for row in os_rows:
            row["_utc"] = storage.parse_utc(row["SampleTimeUTC"])
        rows = storage.summary_rows(
            windows, latencies={}, os_rows=os_rows, sql_rows=[]
        )
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["OSSamples"], 3)
        self.assertEqual(rows[0]["OSGaps"], 1)
        self.assertAlmostEqual(rows[0]["MeanVMCPU"], 20.0)
