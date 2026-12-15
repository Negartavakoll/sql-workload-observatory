"""Concurrent accounting and live rolling-window semantics."""
import unittest
from threading import Thread

from metrics import RequestAccountant, RequestRecord


def record_at(ended, duration_ms=1.0, error=""):
    """Build a record that ends at a deterministic perf-counter value."""
    return RequestRecord(ended - duration_ms / 1000.0, ended, error)


class RequestAccountantTests(unittest.TestCase):
    def _begin(self, accountant, deadline=10_000.0, window_seconds=60.0,
               started=0.0, workload="SelectiveRead", concurrency=8, repeat=1,
               window_index=1):
        accountant.begin_window(
            workload=workload,
            concurrency=concurrency,
            repeat=repeat,
            window_index=window_index,
            window_seconds=window_seconds,
            deadline=deadline,
            started=started,
        )

    def test_concurrent_records_are_exact(self):
        accountant = RequestAccountant(
            rolling_window_seconds=10_000.0, rolling_sample_cap=64
        )
        self._begin(accountant)
        workers = 8
        per_worker = 500

        def work(worker_id):
            for index in range(per_worker):
                ended = worker_id * per_worker + index + 0.5
                accountant.record(record_at(ended, 500.0))

        threads = [Thread(target=work, args=(worker,)) for worker in range(workers)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()

        snapshot = accountant.snapshot(now=4001.0)
        total = workers * per_worker
        self.assertEqual(snapshot["admitted_requests"], total)
        self.assertEqual(snapshot["successful_requests"], total)
        self.assertEqual(snapshot["failed_requests"], 0)
        self.assertEqual(snapshot["completed_requests"], total)
        self.assertEqual(snapshot["successful_within_window"], total)
        self.assertEqual(snapshot["completed_after_window"], 0)
        self.assertEqual(snapshot["rolling_latency_ms"]["sample_count"], 64)
        self.assertEqual(snapshot["success_rate"], 1.0)
        self.assertEqual(snapshot["error_rate"], 0.0)

    def test_mixed_outcomes_and_late_completions(self):
        accountant = RequestAccountant()
        self._begin(accountant, deadline=5.0, window_seconds=10.0)
        accountant.record(record_at(1.0))
        accountant.record(record_at(2.0, error="42000"))
        accountant.record(record_at(9.0))

        snapshot = accountant.snapshot(now=9.0)
        self.assertEqual(snapshot["admitted_requests"], 3)
        self.assertEqual(snapshot["completed_requests"], 3)
        self.assertEqual(snapshot["successful_requests"], 2)
        self.assertEqual(snapshot["failed_requests"], 1)
        self.assertEqual(snapshot["successful_within_window"], 1)
        self.assertEqual(snapshot["completed_after_window"], 1)
        self.assertAlmostEqual(snapshot["throughput_req_sec"], 0.1)
        self.assertAlmostEqual(snapshot["error_rate"], round(1 / 3, 6))
        self.assertAlmostEqual(snapshot["success_rate"], round(2 / 3, 6))

    def test_admitted_counts_in_flight_requests(self):
        accountant = RequestAccountant()
        self._begin(accountant)
        accountant.admit()
        snapshot = accountant.snapshot(now=1.0)
        self.assertEqual(snapshot["admitted_requests"], 1)
        self.assertEqual(snapshot["completed_requests"], 0)
        self.assertIsNone(snapshot["success_rate"])
        self.assertIsNone(snapshot["error_rate"])

        accountant.record(record_at(1.0), count_admission=False)
        snapshot = accountant.snapshot(now=1.0)
        self.assertEqual(snapshot["admitted_requests"], 1)
        self.assertEqual(snapshot["completed_requests"], 1)
        self.assertEqual(snapshot["successful_requests"], 1)
        self.assertEqual(snapshot["success_rate"], 1.0)

    def test_rolling_metrics_use_last_ten_seconds(self):
        accountant = RequestAccountant(rolling_window_seconds=10.0)
        self._begin(accountant, deadline=100.0, window_seconds=60.0, started=0.0)
        accountant.record(record_at(1.0, duration_ms=100.0))
        accountant.record(record_at(2.0, duration_ms=200.0))
        accountant.record(record_at(11.0, duration_ms=10.0))
        accountant.record(record_at(12.0, duration_ms=20.0))

        snapshot = accountant.snapshot(now=12.5)
        rolling = snapshot["rolling_latency_ms"]
        self.assertEqual(rolling["sample_count"], 2)
        self.assertAlmostEqual(rolling["mean"], 15.0)
        self.assertAlmostEqual(rolling["median"], 15.0)
        self.assertAlmostEqual(rolling["p95"], 19.5)
        self.assertAlmostEqual(snapshot["rolling_throughput_req_sec"], 0.2)
        self.assertAlmostEqual(snapshot["rolling_window_seconds"], 10.0)
        self.assertAlmostEqual(snapshot["rolling_span_seconds"], 10.0)
        self.assertAlmostEqual(snapshot["throughput_req_sec"], round(4 / 60, 3))

    def test_rolling_throughput_early_uses_observed_span(self):
        accountant = RequestAccountant(rolling_window_seconds=10.0)
        self._begin(accountant, started=0.0)
        accountant.record(record_at(1.0))
        snapshot = accountant.snapshot(now=2.0)
        self.assertAlmostEqual(snapshot["rolling_span_seconds"], 2.0)
        self.assertAlmostEqual(snapshot["rolling_throughput_req_sec"], 0.5)
        self.assertEqual(snapshot["rolling_latency_ms"]["sample_count"], 1)

    def test_snapshot_invariants_hold_while_writing(self):
        accountant = RequestAccountant()
        self._begin(accountant, deadline=1_000_000.0)
        violations = []
        stop = []

        def writer():
            for index in range(2_000):
                error = "" if index % 7 else "Timeout"
                accountant.record(record_at(float(index) + 0.25, 250.0, error))

        def reader():
            while not stop:
                snap = accountant.snapshot(now=2000.0)
                if snap["admitted_requests"] != (
                    snap["successful_requests"] + snap["failed_requests"]
                ):
                    violations.append("admitted != success + failed")
                if snap["successful_within_window"] > snap["successful_requests"]:
                    violations.append("within > successful")
                if snap["completed_after_window"] > snap["completed_requests"]:
                    violations.append("after > completed")

        write_thread = Thread(target=writer)
        read_thread = Thread(target=reader)
        read_thread.start()
        write_thread.start()
        write_thread.join()
        stop.append(True)
        read_thread.join()

        self.assertEqual(violations, [])
        snapshot = accountant.snapshot(now=2000.0)
        self.assertEqual(snapshot["admitted_requests"], 2_000)
        self.assertEqual(snapshot["completed_requests"], 2_000)

    def test_begin_window_resets_totals(self):
        accountant = RequestAccountant()
        self._begin(accountant)
        accountant.record(record_at(1.0))
        self._begin(accountant)
        snapshot = accountant.snapshot(now=2.0)
        self.assertEqual(snapshot["admitted_requests"], 0)
        self.assertEqual(snapshot["completed_requests"], 0)
        self.assertEqual(snapshot["rolling_latency_ms"]["sample_count"], 0)

    def test_records_before_begin_window_are_counted(self):
        accountant = RequestAccountant()
        accountant.record(record_at(1.0))
        snapshot = accountant.snapshot(now=1.0)
        self.assertEqual(snapshot["admitted_requests"], 1)
        self.assertEqual(snapshot["completed_requests"], 1)
        self.assertEqual(snapshot["successful_within_window"], 1)
        self.assertIsNone(snapshot["rolling_throughput_req_sec"])

    def test_unavailable_rolling_metrics_are_null(self):
        snapshot = RequestAccountant().snapshot(now=1.0)
        self.assertEqual(snapshot["admitted_requests"], 0)
        self.assertEqual(snapshot["completed_requests"], 0)
        self.assertIsNone(snapshot["success_rate"])
        self.assertIsNone(snapshot["error_rate"])
        self.assertIsNone(snapshot["throughput_req_sec"])
        self.assertIsNone(snapshot["rolling_throughput_req_sec"])
        self.assertIsNone(snapshot["rolling_span_seconds"])
        self.assertIsNone(snapshot["rolling_latency_ms"]["p95"])

    def test_invalid_rolling_configuration(self):
        for value in (0, -1, float("nan"), float("inf")):
            with self.assertRaises(ValueError):
                RequestAccountant(rolling_window_seconds=value)
        with self.assertRaises(ValueError):
            RequestAccountant(rolling_sample_cap=0)
