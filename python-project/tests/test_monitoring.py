"""PID verification, per-sample error isolation and monitor CSV writing."""
import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, Thread
from types import SimpleNamespace
from unittest import mock

import psutil

import monitor_split
import storage


class FakeProcess:
    def __init__(self, pid=1234, name="sqlservr.exe", cpu=25.0, rss_mib=1024.0):
        self.pid = pid
        self._name = name
        self._cpu = cpu
        self._rss = rss_mib * 1024 * 1024
        self.name_error = None
        self.cpu_error = None
        self.memory_error = None

    def name(self):
        if self.name_error is not None:
            raise self.name_error
        return self._name

    def cpu_percent(self, interval=None):
        if self.cpu_error is not None:
            raise self.cpu_error
        return self._cpu

    def memory_info(self):
        if self.memory_error is not None:
            raise self.memory_error
        return SimpleNamespace(rss=self._rss)


class FakeCursor:
    def __init__(self, row=None, error=None):
        self.row = row
        self.error = error

    def execute(self, query):
        if self.error is not None:
            raise self.error
        return self

    def fetchone(self):
        return self.row

    def close(self):
        return None


class SqlProcessTests(unittest.TestCase):
    def test_verified_process_reports_metrics(self):
        process = FakeProcess()
        sql = monitor_split.SqlProcess(1234, process_factory=lambda pid: process)
        self.assertTrue(sql.identity_ok)

        sample = sql.sample(logical_cpus=4)
        self.assertAlmostEqual(sample["sql_process_cpu_pct_of_vm"], 6.25)
        self.assertAlmostEqual(sample["sql_process_memory_rss_mib"], 1024.0)
        self.assertEqual(sample["sql_process_pid"], 1234)
        self.assertTrue(sample["sql_process_identity_ok"])
        self.assertEqual(sample["error"], "")

    def test_wrong_process_identity_is_not_reported_as_sql_server(self):
        process = FakeProcess(name="notepad.exe")
        sql = monitor_split.SqlProcess(999, process_factory=lambda pid: process)

        self.assertFalse(sql.identity_ok)
        sample = sql.sample(4)
        self.assertIsNone(sample["sql_process_cpu_pct_of_vm"])
        self.assertIsNone(sample["sql_process_memory_rss_mib"])
        self.assertIn("identity", sample["error"])

    def test_access_denied_on_process_name(self):
        process = FakeProcess()
        process.name_error = psutil.AccessDenied(1234)
        sql = monitor_split.SqlProcess(1234, process_factory=lambda pid: process)

        self.assertFalse(sql.identity_ok)
        self.assertIsNone(sql.sample(1)["sql_process_memory_rss_mib"])
        self.assertTrue(sql.sample(1)["error"])

    def test_missing_process(self):
        def factory(pid):
            raise psutil.NoSuchProcess(pid)

        sql = monitor_split.SqlProcess(1, process_factory=factory)
        self.assertFalse(sql.identity_ok)
        self.assertIn("NoSuchProcess", sql.sample(1)["error"])

    def test_access_denied_on_metrics(self):
        process = FakeProcess()
        process.memory_error = psutil.AccessDenied(1234)
        sql = monitor_split.SqlProcess(1234, process_factory=lambda pid: process)

        sample = sql.sample(1)
        self.assertIsNone(sample["sql_process_memory_rss_mib"])
        self.assertIn("AccessDenied", sample["error"])

    def test_process_restart_re_resolves_the_pid(self):
        first = FakeProcess(pid=111)
        second = FakeProcess(pid=222)
        first.cpu_error = psutil.NoSuchProcess(111)

        def factory(pid):
            return first if pid == 111 else second

        sql = monitor_split.SqlProcess(111, process_factory=factory, resolver=lambda: 222)

        stale = sql.sample(1)
        self.assertIn("NoSuchProcess", stale["error"])
        self.assertEqual(stale["sql_process_pid"], 222)

        fresh = sql.sample(2)
        self.assertEqual(fresh["error"], "")
        self.assertAlmostEqual(fresh["sql_process_memory_rss_mib"], 1024.0)

    def test_none_pid_reports_nulls(self):
        sample = monitor_split.SqlProcess(None).sample(1)
        self.assertIsNone(sample["sql_process_pid"])
        self.assertFalse(sample["sql_process_identity_ok"])


class OsSampleTests(unittest.TestCase):
    def test_psutil_failure_is_isolated(self):
        stub = SimpleNamespace(cpu_percent=mock.Mock(side_effect=RuntimeError("boom")))
        sample = monitor_split.collect_os_sample(logical_cpus=2, psutil_module=stub)

        self.assertIsNone(sample["cpu_total_pct"])
        self.assertIn("cpu", sample["error"])

    def test_memory_values_are_reported(self):
        stub = SimpleNamespace(
            cpu_percent=lambda **kwargs: 50.0,
            virtual_memory=lambda: SimpleNamespace(
                total=8 * 1024 ** 3, available=2 * 1024 ** 3, percent=75.0
            ),
        )
        sample = monitor_split.collect_os_sample(logical_cpus=2, psutil_module=stub)

        self.assertEqual(sample["cpu_total_pct"], 50.0)
        self.assertEqual(sample["ram_used_mib"], 6144.0)
        self.assertEqual(sample["ram_available_mib"], 2048.0)
        self.assertEqual(sample["ram_used_pct"], 75.0)
        self.assertEqual(sample["error"], "")

    def test_broken_sql_process_object_is_isolated(self):
        class Boom:
            def sample(self, cores):
                raise RuntimeError("no access")

        stub = SimpleNamespace(
            cpu_percent=lambda **kwargs: 10.0,
            virtual_memory=lambda: SimpleNamespace(total=1, available=1, percent=0.0),
        )
        sample = monitor_split.collect_os_sample(
            sql_process=Boom(), logical_cpus=1, psutil_module=stub
        )
        self.assertIsNone(sample["sql_process_cpu_pct_of_vm"])
        self.assertIn("sqlprocess", sample["error"])

    def test_sql_process_merge_preserves_os_memory_values(self):
        process = FakeProcess()
        sql_process = monitor_split.SqlProcess(
            1234, process_factory=lambda pid: process
        )
        stub = SimpleNamespace(
            cpu_percent=lambda **kwargs: 50.0,
            virtual_memory=lambda: SimpleNamespace(
                total=8 * 1024 ** 3, available=2 * 1024 ** 3, percent=75.0
            ),
        )

        sample = monitor_split.collect_os_sample(
            sql_process=sql_process, logical_cpus=4, psutil_module=stub
        )

        self.assertEqual(sample["cpu_total_pct"], 50.0)
        self.assertEqual(sample["ram_available_mib"], 2048.0)
        self.assertEqual(sample["ram_used_mib"], 6144.0)
        self.assertEqual(sample["ram_used_pct"], 75.0)
        self.assertAlmostEqual(sample["sql_process_cpu_pct_of_vm"], 6.25)
        self.assertAlmostEqual(sample["sql_process_memory_rss_mib"], 1024.0)
        self.assertEqual(sample["error"], "")


class SqlSampleTests(unittest.TestCase):
    def test_counter_delta_becomes_a_rate(self):
        state = monitor_split.SqlSampleState()
        first = state.update(100.0, 1000, 500, counter_time=10.0)
        self.assertIsNone(first["batch_requests_per_sec"])

        second = state.update(120.0, 1400, 510, counter_time=12.0)
        self.assertAlmostEqual(second["batch_requests_per_sec"], 200.0)
        self.assertEqual(second["memory_mib"], 120.0)
        self.assertEqual(second["page_life_expectancy_sec"], 510)

    def test_counter_reset_produces_null_rate(self):
        state = monitor_split.SqlSampleState()
        state.update(1.0, 1000, 1, counter_time=10.0)
        values = state.update(1.0, 10, 1, counter_time=11.0)
        self.assertIsNone(values["batch_requests_per_sec"])

    def test_missing_dmv_values_are_recorded_as_errors(self):
        values = monitor_split.collect_sql_sample(
            FakeCursor(row=(None, None, None)), monitor_split.SqlSampleState()
        )
        self.assertIsNone(values["memory_mib"])
        self.assertIsNone(values["batch_requests_per_sec"])
        self.assertTrue(values["error"])

    def test_cursor_failure_is_sanitized(self):
        cursor = FakeCursor(error=RuntimeError("connection reset;PWD=plain-text-secret"))
        values = monitor_split.collect_sql_sample(cursor, monitor_split.SqlSampleState())
        self.assertIn("connection reset", values["error"])
        self.assertNotIn("plain-text-secret", values["error"])


class MonitorLoopTests(unittest.TestCase):
    def _run(self, target, timeout=5.0):
        thread = Thread(target=target, daemon=True)
        thread.start()
        time.sleep(0.08)
        return thread

    def test_monitor_os_writes_samples(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / storage.MONITOR_OS_FILE
            storage.write_csv(path, storage.MONITOR_OS_COLUMNS, [])
            stop = Event()
            result = {}

            def run():
                result["count"] = monitor_split.monitor_os(
                    path, "R1", time.perf_counter(), stop,
                    sql_process=None, logical_cpus=2, interval_seconds=0.01,
                )

            thread = self._run(run)
            stop.set()
            thread.join(5)

            rows = storage.read_monitor_rows(path)
            self.assertGreaterEqual(result["count"], 1)
            self.assertEqual(len(rows), result["count"])
            self.assertEqual(rows[0]["RunId"], "R1")

    def test_monitor_sql_writes_samples_without_pyodbc(self):
        class FakeConnection:
            def cursor(self):
                return FakeCursor(row=(512.0, 1000, 900))

            def close(self):
                return None

        with TemporaryDirectory() as folder:
            path = Path(folder) / storage.MONITOR_SQL_FILE
            storage.write_csv(path, storage.MONITOR_SQL_COLUMNS, [])
            stop = Event()
            result = {}

            def run():
                result["count"] = monitor_split.monitor_sql(
                    path, "R1", time.perf_counter(), stop,
                    connection_factory=lambda: FakeConnection(), interval_seconds=0.01,
                )

            thread = self._run(run)
            stop.set()
            thread.join(5)

            rows = storage.read_monitor_rows(path)
            self.assertGreaterEqual(result["count"], 2)
            self.assertEqual(rows[0]["SqlMemoryMiB"], "512.0")
            self.assertNotEqual(rows[-1]["BatchRequestsPerSec"], "")

    def test_monitor_writer_does_not_duplicate_the_header(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "monitor_os.csv"
            storage.write_csv(path, storage.MONITOR_OS_COLUMNS, [])
            with monitor_split.monitor_writer(path, storage.MONITOR_OS_COLUMNS) as sink:
                sink.writerow(["1.0", "R1", "2026-11-30T10:00:00+00:00", 0, None, 0]
                              + [None] * 8 + [None])

            lines = path.read_text(encoding="utf-8-sig").splitlines()
            self.assertEqual(sum(1 for line in lines if line.startswith("SchemaVersion")), 1)
            self.assertEqual(len(lines), 2)


class ContractAlignmentTests(unittest.TestCase):
    def test_os_sample_keys_match_the_snapshot_contract(self):
        import live_metrics

        stub = SimpleNamespace(
            cpu_percent=lambda **kwargs: 1.0,
            virtual_memory=lambda: SimpleNamespace(total=1, available=1, percent=0.0),
        )
        sample = monitor_split.collect_os_sample(logical_cpus=1, psutil_module=stub)

        required = set(live_metrics.OS_METRIC_KEYS) - {"sample_age_seconds"}
        self.assertLessEqual(required, set(sample))
        for key in ("cpu_total_pct", "ram_available_mib", "ram_used_mib", "ram_used_pct"):
            self.assertIn(key, sample)

    def test_sql_sample_keys_match_the_snapshot_contract(self):
        import live_metrics

        values = monitor_split.collect_sql_sample(
            FakeCursor(row=(10.0, 1, 1)), monitor_split.SqlSampleState()
        )
        required = set(live_metrics.SQL_METRIC_KEYS) - {"sample_age_seconds"}
        self.assertLessEqual(required, set(values))

    def test_monitor_csv_columns_match_storage_schema(self):
        self.assertEqual(
            monitor_split.MONITOR_OS_COLUMNS, storage.MONITOR_OS_COLUMNS
        )
        self.assertEqual(
            monitor_split.MONITOR_SQL_COLUMNS, storage.MONITOR_SQL_COLUMNS
        )
