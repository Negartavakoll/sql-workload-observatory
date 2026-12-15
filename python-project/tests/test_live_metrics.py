"""Snapshot contract and the bounded, failure-isolated publish loop."""
import json
import threading
import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import config
import live_metrics
from metrics import RequestAccountant, RequestRecord


def base_snapshot(**overrides):
    kwargs = dict(
        run_id="R1",
        status=live_metrics.STATUS_RUNNING,
        sequence=1,
        timestamp_utc="2026-11-30T10:00:00.000+00:00",
        total_windows=45,
    )
    kwargs.update(overrides)
    return live_metrics.build_snapshot(**kwargs)


def wait_for(predicate, timeout=3.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.005)
    return predicate()


class RecordingPublisher:
    name = "recording"

    def __init__(self, failures=0, delay=0.0):
        self.failures = failures
        self.delay = delay
        self.snapshots = []
        self.closed = False
        self._lock = threading.Lock()

    def publish(self, snapshot):
        if self.delay:
            time.sleep(self.delay)
        with self._lock:
            if self.failures > 0:
                self.failures -= 1
                raise RuntimeError("publisher unavailable")
            self.snapshots.append(snapshot)

    def close(self):
        self.closed = True


class SnapshotSchemaTests(unittest.TestCase):
    def test_version_and_keys(self):
        snapshot = base_snapshot()
        self.assertEqual(snapshot["schema_version"], live_metrics.SNAPSHOT_SCHEMA_VERSION)
        self.assertEqual(set(snapshot), set(live_metrics.SNAPSHOT_KEYS))

    def test_identity_fields(self):
        snapshot = base_snapshot(
            window={"workload": "Join", "concurrency": 8, "repeat": 2, "window_index": 17},
            elapsed_seconds=12.5,
            measurement_elapsed_seconds=3.25,
        )
        self.assertEqual(snapshot["current_workload"], "Join")
        self.assertEqual(snapshot["current_concurrency"], 8)
        self.assertEqual(snapshot["current_repeat"], 2)
        self.assertEqual(snapshot["current_window"], 17)
        self.assertEqual(snapshot["total_windows"], 45)
        self.assertEqual(snapshot["elapsed_seconds"], 12.5)
        self.assertEqual(snapshot["measurement_elapsed_seconds"], 3.25)
        self.assertFalse(snapshot["is_final"])

    def test_unavailable_metrics_are_null(self):
        snapshot = base_snapshot()
        for value in snapshot["os"].values():
            self.assertIsNone(value)
        for value in snapshot["sql_server"].values():
            self.assertIsNone(value)
        self.assertIsNone(snapshot["workload"]["throughput_req_sec"])
        self.assertIsNone(snapshot["workload"]["rolling_throughput_req_sec"])
        self.assertIsNone(snapshot["workload"]["success_rate"])
        self.assertIsNone(snapshot["workload"]["error_rate"])
        self.assertIsNone(snapshot["workload"]["admitted_requests"])
        self.assertIsNone(snapshot["workload"]["completed_requests"])
        self.assertIsNone(snapshot["workload"]["rolling_latency_ms"]["sample_count"])

    def test_partial_metrics_keep_nulls(self):
        snapshot = base_snapshot(os_metrics={"cpu_total_pct": 12.345, "error": ""})
        self.assertEqual(snapshot["os"]["cpu_total_pct"], 12.345)
        self.assertIsNone(snapshot["os"]["ram_used_mib"])
        self.assertIsNone(snapshot["os"]["error"])

    def test_workload_counters_come_from_the_accountant(self):
        accountant = RequestAccountant()
        accountant.begin_window(
            workload="Join", concurrency=4, repeat=1, window_index=1,
            window_seconds=60.0, deadline=100.0, started=0.0,
        )
        accountant.record(RequestRecord(0.0, 1.0))
        accountant.record(RequestRecord(0.0, 2.0, "Timeout"))
        snapshot = base_snapshot(
            sequence=9,
            accounting=accountant.snapshot(now=1.0),
            window={"concurrency": 4, "window_seconds": 60.0},
        )
        self.assertEqual(snapshot["sequence"], 9)
        self.assertEqual(snapshot["workload"]["admitted_requests"], 2)
        self.assertEqual(snapshot["workload"]["successful_requests"], 1)
        self.assertEqual(snapshot["workload"]["failed_requests"], 1)
        self.assertEqual(snapshot["workload"]["completed_requests"], 2)
        self.assertEqual(snapshot["workload"]["successful_within_window"], 1)
        self.assertEqual(snapshot["workload"]["completed_after_window"], 0)
        self.assertEqual(snapshot["workload"]["active_workers"], 4)
        self.assertAlmostEqual(snapshot["workload"]["error_rate"], 0.5)
        self.assertAlmostEqual(snapshot["workload"]["success_rate"], 0.5)
        self.assertAlmostEqual(snapshot["workload"]["throughput_req_sec"], 0.017)
        self.assertEqual(snapshot["workload"]["rolling_latency_ms"]["sample_count"], 1)
        self.assertAlmostEqual(snapshot["workload"]["rolling_latency_ms"]["mean"], 1000.0)
        self.assertAlmostEqual(snapshot["workload"]["rolling_throughput_req_sec"], 1.0)
        self.assertAlmostEqual(snapshot["workload"]["rolling_span_seconds"], 1.0)


class PublisherTests(unittest.TestCase):
    def test_jsonl_publisher_writes_one_object_per_line(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "live_snapshots.jsonl"
            publisher = live_metrics.JsonlFilePublisher(path)
            publisher.publish(base_snapshot(sequence=1))
            publisher.publish(base_snapshot(sequence=2))
            publisher.close()

            lines = path.read_text(encoding="utf-8").splitlines()
            self.assertEqual(len(lines), 2)
            self.assertEqual(json.loads(lines[0])["sequence"], 1)
            self.assertEqual(json.loads(lines[1])["sequence"], 2)
            self.assertEqual(publisher.count, 2)

    def test_factory_returns_expected_transports(self):
        self.assertIsInstance(
            live_metrics.create_publisher("none"), live_metrics.NullPublisher
        )
        with TemporaryDirectory() as folder:
            publisher = live_metrics.create_publisher("jsonl", Path(folder) / "a.jsonl")
            self.assertIsInstance(publisher, live_metrics.JsonlFilePublisher)

    def test_factory_rejects_unknown_transport(self):
        with self.assertRaises(config.ConfigError):
            live_metrics.create_publisher("redis", Path("nowhere.jsonl"))

    def test_jsonl_requires_a_path(self):
        with self.assertRaises(config.ConfigError):
            live_metrics.create_publisher("jsonl", None)


class LivePublisherLoopTests(unittest.TestCase):
    def test_periodic_publishing(self):
        publisher = RecordingPublisher()
        live = live_metrics.LiveMetricsPublisher(
            base_snapshot, publisher, interval_seconds=0.01
        )
        live.start()
        try:
            self.assertTrue(wait_for(lambda: len(publisher.snapshots) >= 3))
        finally:
            live.stop()

        self.assertGreaterEqual(live.snapshots_published, 3)
        self.assertEqual(live.publisher_errors, 0)
        self.assertTrue(publisher.closed)

    def test_publisher_failure_is_isolated(self):
        publisher = RecordingPublisher(failures=2)
        live = live_metrics.LiveMetricsPublisher(
            base_snapshot, publisher, interval_seconds=0.01
        )
        live.start()
        try:
            recovered = wait_for(lambda: len(publisher.snapshots) >= 2)
        finally:
            live.stop()

        self.assertTrue(recovered)
        self.assertGreaterEqual(live.publisher_errors, 2)
        self.assertGreaterEqual(live.snapshots_published, 2)

    def test_final_snapshot_is_published_exactly_once(self):
        publisher = RecordingPublisher()
        live = live_metrics.LiveMetricsPublisher(
            base_snapshot, publisher, interval_seconds=0.01
        )
        live.start()
        time.sleep(0.05)
        final = base_snapshot(
            status=live_metrics.STATUS_COMPLETED, is_final=True, sequence=999
        )
        live.stop(final)

        finals = [item for item in publisher.snapshots if item["is_final"]]
        self.assertEqual(len(finals), 1)
        self.assertEqual(finals[0]["experiment_status"], live_metrics.STATUS_COMPLETED)
        self.assertEqual(publisher.snapshots[-1]["sequence"], 999)
        self.assertTrue(publisher.closed)

    def test_slow_publisher_does_not_buffer_unboundedly(self):
        publisher = RecordingPublisher(delay=0.05)
        live = live_metrics.LiveMetricsPublisher(
            base_snapshot, publisher, interval_seconds=0.01
        )
        live.start()
        time.sleep(0.35)
        live.stop()

        # 350ms at 50ms per publish is a handful of snapshots, not 35 queued ones.
        self.assertLessEqual(len(publisher.snapshots), 12)

    def test_stop_without_start_releases_the_publisher(self):
        publisher = RecordingPublisher()
        live = live_metrics.LiveMetricsPublisher(
            base_snapshot, publisher, interval_seconds=1.0
        )
        live.stop()
        self.assertEqual(live.snapshots_published, 0)
        self.assertTrue(publisher.closed)

    def test_default_interval_is_five_seconds(self):
        live = live_metrics.LiveMetricsPublisher(base_snapshot, RecordingPublisher())
        self.assertEqual(live.interval_seconds, 5.0)

    def test_invalid_interval(self):
        for value in (0, -1, float("nan"), float("inf")):
            with self.assertRaises(ValueError):
                live_metrics.LiveMetricsPublisher(
                    base_snapshot, RecordingPublisher(), value
                )
