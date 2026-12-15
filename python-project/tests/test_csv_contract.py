"""CSV schemas, null handling, BOM and window/sample matching."""
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import storage

WINDOW_START = "2026-11-30T10:00:00.000+00:00"
WINDOW_END = "2026-11-30T10:01:00.000+00:00"


def make_window(index=1, **overrides):
    row = {column: None for column in storage.WINDOW_COLUMNS}
    row.update(
        {
            "SchemaVersion": storage.SCHEMA_VERSION,
            "RunId": "R1",
            "Seed": 20261128,
            "Block": 1,
            "OrderInBlock": 1,
            "Workload": "SelectiveRead",
            "Concurrency": 1,
            "WindowStartUTC": WINDOW_START,
            "WindowEndUTC": WINDOW_END,
            "WindowSeconds": 60,
            "SuccessfulWithinWindow": 10,
            "SuccessfulAdmitted": 10,
            "FailedAdmitted": 0,
            "CompletedAfterWindow": 0,
            "DrainSeconds": 0.0,
            "ThroughputReqSec": 0.167,
            "MeanMs": 12.5,
            "MedianMs": 12.0,
            "P95Ms": 20.0,
            "WindowIndex": index,
        }
    )
    row.update(overrides)
    return row


def make_os_row(when, **overrides):
    row = {column: "" for column in storage.MONITOR_OS_COLUMNS}
    row.update(
        {
            "SchemaVersion": storage.SCHEMA_VERSION,
            "RunId": "R1",
            "SampleTimeUTC": when,
            "ElapsedSec": 1.0,
            "SampleIntervalSec": 1.0,
            "Gap": 0,
            "TotalCpuPct": 40.0,
            "SqlProcessCpuPctOfVM": 20.0,
            "AvailableRamMiB": 1000.0,
            "RamUsedMiB": 2000.0,
            "RamUsedPct": 66.6,
        }
    )
    row.update(overrides)
    return row


def make_sql_row(when, **overrides):
    row = {column: "" for column in storage.MONITOR_SQL_COLUMNS}
    row.update(
        {
            "SchemaVersion": storage.SCHEMA_VERSION,
            "RunId": "R1",
            "SampleTimeUTC": when,
            "ElapsedSec": 1.0,
            "SampleIntervalSec": 1.0,
            "Gap": 0,
            "SqlReadEndUTC": when,
            "SqlReadMs": 5.0,
            "SqlMemoryMiB": 512.0,
            "BatchCounter": 100,
            "BatchRequestsPerSec": 50.0,
            "PageLifeExpectancySec": 900,
        }
    )
    row.update(overrides)
    return row


class SchemaTests(unittest.TestCase):
    def test_every_file_starts_with_schema_version(self):
        for name, columns in storage.EXPECTED_HEADERS.items():
            self.assertEqual(columns[0], "SchemaVersion", name)

    def test_required_outputs_cover_all_files(self):
        self.assertEqual(set(storage.REQUIRED_OUTPUTS), set(storage.EXPECTED_HEADERS))

    def test_summary_columns_are_the_aggregate_contract(self):
        for column in (
            "Workload",
            "Concurrency",
            "Repetitions",
            "MeasurementSeconds",
            "TotalAdmittedRequests",
            "TotalSuccessfulAdmitted",
            "TotalFailedAdmitted",
            "TotalSuccessfulWithinWindow",
            "TotalCompletedAfterWindow",
            "ThroughputReqSec",
            "MeanMs",
            "MedianMs",
            "P95Ms",
            "LatencySampleCount",
            "MaxDrainSeconds",
        ):
            self.assertIn(column, storage.SUMMARY_COLUMNS)
        self.assertNotIn("WindowIndex", storage.SUMMARY_COLUMNS)
        self.assertNotIn("Block", storage.SUMMARY_COLUMNS)
        self.assertEqual(storage.SUMMARY_COLUMNS[0], "SchemaVersion")

    def test_request_columns_are_stable(self):
        for column in (
            "RunId",
            "Block",
            "Workload",
            "Concurrency",
            "StartTimeUTC",
            "EndTimeUTC",
            "ResponseTimeMs",
            "Status",
            "ErrorType",
            "CompletedWithinWindow",
        ):
            self.assertIn(column, storage.REQUEST_COLUMNS)

    def test_new_columns_are_appended(self):
        self.assertEqual(storage.REQUEST_COLUMNS[-1], "WindowIndex")
        self.assertEqual(storage.WINDOW_COLUMNS[-1], "WindowIndex")


class CsvWritingTests(unittest.TestCase):
    def test_bom_is_written(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "out.csv"
            storage.write_csv(path, storage.WINDOW_COLUMNS, [make_window()])
            raw = path.read_bytes()
            self.assertEqual(raw[:3], b"\xef\xbb\xbf")

    def test_empty_table_still_has_header(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "out.csv"
            storage.write_csv(path, storage.WINDOW_COLUMNS, [])
            lines = path.read_text(encoding="utf-8-sig").splitlines()
            self.assertEqual(len(lines), 1)
            self.assertEqual(lines[0].split(","), list(storage.WINDOW_COLUMNS))

    def test_missing_values_are_empty_not_zero(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "os.csv"
            storage.write_csv(
                path,
                storage.MONITOR_OS_COLUMNS,
                [make_os_row(WINDOW_START, TotalCpuPct=None, SqlProcessPid=None)],
            )
            rows = storage.read_monitor_rows(path)
            self.assertEqual(rows[0]["TotalCpuPct"], "")
            self.assertEqual(rows[0]["SqlProcessPid"], "")

    def test_booleans_are_lowercase(self):
        self.assertEqual(storage.csv_value(True), "true")
        self.assertEqual(storage.csv_value(False), "false")
        self.assertEqual(storage.csv_value(None), "")


class SummaryMatchingTests(unittest.TestCase):
    def test_samples_are_matched_with_start_inclusive_end_exclusive(self):
        windows = [make_window()]
        os_rows = [
            make_os_row("2026-11-30T09:59:59.000+00:00", TotalCpuPct=1.0),
            make_os_row("2026-11-30T10:00:00.000+00:00", TotalCpuPct=10.0),
            make_os_row("2026-11-30T10:00:30.000+00:00", TotalCpuPct=20.0, Gap=1),
            make_os_row("2026-11-30T10:01:00.000+00:00", TotalCpuPct=99.0),
        ]
        for row in os_rows:
            row["_utc"] = storage.parse_utc(row["SampleTimeUTC"])

        rows = storage.summary_rows(
            windows,
            latencies={("SelectiveRead", 1): [12.5] * 10},
            os_rows=os_rows,
            sql_rows=[],
        )
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["Repetitions"], 1)
        self.assertEqual(rows[0]["MeasurementSeconds"], 60.0)
        self.assertEqual(rows[0]["TotalSuccessfulWithinWindow"], 10)
        self.assertAlmostEqual(rows[0]["ThroughputReqSec"], round(10 / 60, 3))
        self.assertAlmostEqual(rows[0]["MeanMs"], 12.5)
        self.assertAlmostEqual(rows[0]["MedianMs"], 12.5)
        self.assertAlmostEqual(rows[0]["P95Ms"], 12.5)
        self.assertEqual(rows[0]["LatencySampleCount"], 10)
        self.assertEqual(rows[0]["OSSamples"], 2)
        self.assertEqual(rows[0]["OSGaps"], 1)
        self.assertAlmostEqual(rows[0]["MeanVMCPU"], 15.0)

    def test_missing_metrics_stay_null(self):
        row = make_os_row(WINDOW_START, TotalCpuPct=None, AvailableRamMiB="")
        row["_utc"] = storage.parse_utc(row["SampleTimeUTC"])
        rows = storage.summary_rows(
            [make_window()], latencies={}, os_rows=[row], sql_rows=[]
        )
        self.assertIsNone(rows[0]["MeanVMCPU"])
        self.assertIsNone(rows[0]["MeanAvailableRAMMiB"])
        self.assertIsNone(rows[0]["MeanMs"])
        self.assertIsNone(rows[0]["MedianMs"])
        self.assertIsNone(rows[0]["P95Ms"])
        self.assertEqual(rows[0]["LatencySampleCount"], 0)

    def test_sql_read_errors_are_counted(self):
        good = make_sql_row(WINDOW_START)
        bad = make_sql_row(WINDOW_START, Error="timeout", SqlReadMs=None)
        for row in (good, bad):
            row["_utc"] = storage.parse_utc(row["SampleTimeUTC"])
        rows = storage.summary_rows(
            [make_window()], latencies={}, os_rows=[], sql_rows=[good, bad]
        )
        self.assertEqual(rows[0]["SQLSamples"], 2)
        self.assertEqual(rows[0]["SQLReadErrors"], 1)
        self.assertAlmostEqual(rows[0]["MeanBatchRequestsPerSec"], 50.0)
        self.assertAlmostEqual(rows[0]["MeanPLESeconds"], 900.0)

    def test_no_windows_returns_empty_list(self):
        self.assertEqual(
            storage.summary_rows([], latencies={}, os_rows=[], sql_rows=[]), []
        )

    def test_no_monitor_samples(self):
        rows = storage.summary_rows(
            [make_window()], latencies={}, os_rows=[], sql_rows=[]
        )
        self.assertEqual(rows[0]["OSSamples"], 0)
        self.assertEqual(rows[0]["SQLSamples"], 0)
        self.assertIsNone(rows[0]["MeanVMCPU"])
        self.assertIsNone(rows[0]["MeanSQLReadMs"])

    def test_summary_aggregates_three_repetitions(self):
        windows = [
            make_window(
                index=1,
                Block=1,
                SuccessfulAdmitted=2,
                SuccessfulWithinWindow=2,
                MeanMs=15.0,
                MedianMs=15.0,
                P95Ms=19.5,
            ),
            make_window(
                index=16,
                Block=2,
                SuccessfulAdmitted=1,
                SuccessfulWithinWindow=1,
                MeanMs=100.0,
                MedianMs=100.0,
                P95Ms=100.0,
            ),
            make_window(
                index=31,
                Block=3,
                SuccessfulAdmitted=1,
                SuccessfulWithinWindow=1,
                MeanMs=1000.0,
                MedianMs=1000.0,
                P95Ms=1000.0,
            ),
        ]
        rows = storage.summary_rows(
            windows,
            latencies={("SelectiveRead", 1): [10.0, 20.0, 100.0, 1000.0]},
            os_rows=[],
            sql_rows=[],
        )
        self.assertEqual(len(rows), 1)
        row = rows[0]
        self.assertEqual(row["Workload"], "SelectiveRead")
        self.assertEqual(row["Concurrency"], 1)
        self.assertEqual(row["Repetitions"], 3)
        self.assertEqual(row["MeasurementSeconds"], 180.0)
        self.assertEqual(row["TotalAdmittedRequests"], 4)
        self.assertEqual(row["TotalSuccessfulAdmitted"], 4)
        self.assertEqual(row["TotalFailedAdmitted"], 0)
        self.assertEqual(row["TotalSuccessfulWithinWindow"], 4)
        self.assertEqual(row["TotalCompletedAfterWindow"], 0)
        self.assertAlmostEqual(row["ThroughputReqSec"], round(4 / 180, 3))
        self.assertAlmostEqual(row["MeanMs"], 282.5)
        self.assertAlmostEqual(row["MedianMs"], 60.0)
        # Pooled linear P95 over [10, 20, 100, 1000] is 865.0.
        # The average of the three window P95 values would be 373.167.
        self.assertAlmostEqual(row["P95Ms"], 865.0)
        self.assertEqual(row["LatencySampleCount"], 4)
        self.assertEqual(row["SchemaVersion"], storage.SCHEMA_VERSION)

    def test_summary_keeps_groups_separate(self):
        windows = [
            make_window(index=1, Workload="SelectiveRead", Concurrency=1),
            make_window(index=2, Workload="Join", Concurrency=16),
        ]
        rows = storage.summary_rows(
            windows, latencies={}, os_rows=[], sql_rows=[]
        )
        self.assertEqual(len(rows), 2)
        self.assertEqual(
            [(row["Workload"], row["Concurrency"]) for row in rows],
            [("Join", 16), ("SelectiveRead", 1)],
        )

    def test_timestamps_are_timezone_aware_utc(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "os.csv"
            storage.write_csv(path, storage.MONITOR_OS_COLUMNS, [make_os_row(WINDOW_START)])
            parsed = storage.read_monitor_rows(path)[0]["_utc"]
            self.assertIsNotNone(parsed.tzinfo)
            self.assertEqual(parsed.utcoffset().total_seconds(), 0)
