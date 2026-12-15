"""Runner-to-publisher integration without SQL Server."""
import csv
import json
import threading
import time
import unittest
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import mock

import config
import live_metrics
import run_experiment
import storage
from metrics import RequestAccountant, RequestRecord


def read_csv(path):
    with Path(path).open(encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def synthetic_phase(query, concurrency, duration, *, connection_string,
                    connect_timeout_seconds, query_timeout_seconds,
                    accountant=None, collect=True, on_start=None):
    """Deterministic two-success/one-failure phase, including a late success."""
    time.sleep(0.02)
    start = time.perf_counter()
    deadline = start + max(float(duration), 0.001)
    timing = {"utc": storage.utc_now(), "start": start, "deadline": deadline}
    if on_start is not None:
        on_start(timing)
    if accountant is None:
        return timing, [RequestRecord(start, start + 0.001)]

    records = [
        RequestRecord(start, start + 0.002),
        RequestRecord(start, start + 0.003, "42000"),
        RequestRecord(start + 0.001, deadline + 0.001),
    ]
    for record in records:
        accountant.admit()
        accountant.record(record, count_admission=False)
    return timing, records


def warmup_only_phase(query, concurrency, duration, *, connection_string,
                      connect_timeout_seconds, query_timeout_seconds,
                      accountant=None, collect=True, on_start=None):
    if accountant is not None:
        raise RuntimeError("measurement exploded")
    start = time.perf_counter()
    return (
        {"utc": storage.utc_now(), "start": start, "deadline": start + 0.01},
        [RequestRecord(start, start + 0.001)],
    )


class FailingPublisher:
    name = "failing"

    def publish(self, snapshot):
        raise RuntimeError("publisher unavailable")

    def close(self):
        pass


class RunnerPublisherIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.settings = config.Settings(
            server="localhost",
            database="TestDb",
            username="test_user",
            password="test_password",
            connect_timeout_seconds=1,
            query_timeout_seconds=1,
            live_publisher="jsonl",
            live_interval_seconds=0.01,
        )
        self.design = self._design(repeats=1, live_interval=0.01)

    def _design(self, repeats=1, live_interval=0.01):
        return run_experiment.ExperimentDesign(
            workloads=("SelectiveRead",),
            levels=(1,),
            repeats=repeats,
            seed=1,
            warmup_seconds=0.01,
            measure_seconds=0.01,
            cooldown_seconds=0,
            monitor_interval_seconds=0.01,
            monitor_settle_seconds=0,
            live_interval_seconds=live_interval,
        ).validate()

    def _run(self, folder, *, phase=synthetic_phase, publisher=None):
        results = Path(folder) / "results"
        patches = [
            mock.patch.object(run_experiment, "RESULTS_DIR", results),
            mock.patch.object(run_experiment, "run_phase", side_effect=phase),
            mock.patch.object(
                run_experiment.monitor_split,
                "inspect_server",
                return_value=run_experiment.monitor_split.ServerInfo(
                    database="TestDb"
                ),
            ),
            mock.patch.object(
                run_experiment, "start_monitors", return_value=(None, None, None)
            ),
        ]
        if publisher is not None:
            patches.append(
                mock.patch.object(
                    live_metrics, "create_publisher", return_value=publisher
                )
            )
        with patches[0], patches[1], patches[2], patches[3]:
            if len(patches) == 5:
                with patches[4]:
                    code = run_experiment.execute_experiment(self.settings, self.design)
            else:
                code = run_experiment.execute_experiment(self.settings, self.design)
        return code, results

    def _latest(self, results):
        return json.loads((results / "latest.json").read_text(encoding="utf-8"))

    def _destination(self, results):
        return results / self._latest(results)["experiment_path"]

    def test_runner_initializes_publisher_and_publishes_final_snapshot(self):
        with TemporaryDirectory() as folder:
            code, results = self._run(folder)
            self.assertEqual(code, run_experiment.EXIT_OK)
            destination = self._destination(results)

            windows = read_csv(destination / storage.WINDOWS_FILE)
            self.assertEqual(len(windows), 1)
            self.assertEqual(windows[0]["SuccessfulAdmitted"], "2")
            self.assertEqual(windows[0]["FailedAdmitted"], "1")
            self.assertEqual(windows[0]["SuccessfulWithinWindow"], "1")
            self.assertEqual(windows[0]["CompletedAfterWindow"], "1")

            summary = read_csv(destination / storage.SUMMARY_FILE)
            self.assertEqual(len(summary), 1)
            self.assertEqual(summary[0]["Repetitions"], "1")
            self.assertEqual(summary[0]["TotalSuccessfulAdmitted"], "2")
            self.assertEqual(summary[0]["TotalFailedAdmitted"], "1")
            self.assertEqual(summary[0]["TotalSuccessfulWithinWindow"], "1")
            self.assertEqual(summary[0]["TotalCompletedAfterWindow"], "1")
            self.assertEqual(summary[0]["LatencySampleCount"], "2")

            snapshots = [
                json.loads(line)
                for line in (destination / storage.LIVE_SNAPSHOTS_FILE)
                .read_text(encoding="utf-8")
                .splitlines()
                if line.strip()
            ]
            self.assertGreaterEqual(len(snapshots), 2)
            sequences = [item["sequence"] for item in snapshots]
            self.assertEqual(sequences, sorted(sequences))
            self.assertEqual(len(sequences), len(set(sequences)))
            self.assertTrue(snapshots[-1]["is_final"])
            self.assertEqual(snapshots[-1]["experiment_status"], "completed")
            self.assertEqual(snapshots[-1]["current_window"], 1)
            self.assertEqual(snapshots[-1]["current_workload"], "SelectiveRead")

            manifest = json.loads(
                (destination / "manifest.json").read_text(encoding="utf-8")
            )
            self.assertEqual(manifest["status"], "completed")
            self.assertEqual(manifest["counts"]["summary_rows"], 1)
            self.assertEqual(manifest["counts"]["expected_summary_rows"], 1)
            self.assertEqual(manifest["output_validation"], [])
            self.assertEqual(manifest["experiment"]["live_interval_seconds"], 0.01)
            self.assertEqual(
                manifest["configuration"]["live_interval_seconds"], 0.01
            )
            self.assertEqual(manifest["configuration"]["live_publisher"], "jsonl")

    def test_window_transitions_reach_subsequent_snapshots(self):
        with TemporaryDirectory() as folder:
            self.design = self._design(repeats=2, live_interval=0.001)
            self.settings = replace(self.settings, live_interval_seconds=0.001)
            code, results = self._run(folder)
            self.assertEqual(code, run_experiment.EXIT_OK)
            destination = self._destination(results)

            snapshots = [
                json.loads(line)
                for line in (destination / storage.LIVE_SNAPSHOTS_FILE)
                .read_text(encoding="utf-8")
                .splitlines()
                if line.strip()
            ]
            seen = {
                item["current_window"]
                for item in snapshots
                if item["current_window"] is not None
            }
            self.assertEqual(seen, {1, 2})
            self.assertEqual(
                {item["current_repeat"] for item in snapshots if item["current_repeat"]},
                {1, 2},
            )
            self.assertEqual(
                {item["current_concurrency"] for item in snapshots if item["current_concurrency"]},
                {1},
            )
            sequences = [item["sequence"] for item in snapshots]
            self.assertEqual(sequences, sorted(sequences))
            self.assertTrue(snapshots[-1]["is_final"])

    def test_publisher_failure_does_not_corrupt_outputs(self):
        with TemporaryDirectory() as folder:
            code, results = self._run(folder, publisher=FailingPublisher())
            self.assertEqual(code, run_experiment.EXIT_OK)
            destination = self._destination(results)
            self.assertEqual(len(read_csv(destination / storage.WINDOWS_FILE)), 1)
            self.assertEqual(len(read_csv(destination / storage.SUMMARY_FILE)), 1)
            manifest = json.loads(
                (destination / "manifest.json").read_text(encoding="utf-8")
            )
            self.assertEqual(manifest["status"], "completed")
            self.assertEqual(manifest["output_validation"], [])

    def test_failed_run_does_not_update_latest(self):
        with TemporaryDirectory() as folder:
            code, results = self._run(folder, phase=warmup_only_phase)
            self.assertEqual(code, run_experiment.EXIT_EXPERIMENT_FAILED)
            self.assertFalse((results / "latest.json").exists())
            failed = list((results / "failed").glob("experiment_*"))
            self.assertEqual(len(failed), 1)
            manifest = json.loads(
                (failed[0] / "manifest.json").read_text(encoding="utf-8")
            )
            self.assertEqual(manifest["status"], "failed")
            self.assertTrue(manifest["errors"])
            for name in storage.REQUIRED_OUTPUTS:
                self.assertTrue((failed[0] / name).is_file(), name)

    def test_run_phase_counts_in_flight_admissions(self):
        accountant = RequestAccountant()
        accountant.begin_window(
            workload="SelectiveRead",
            concurrency=1,
            repeat=1,
            window_index=1,
            window_seconds=1.0,
            deadline=time.perf_counter() + 60.0,
        )
        entered = threading.Event()
        release = threading.Event()

        class FakeCursor:
            def __init__(self):
                self.first = True

            def execute(self, query):
                if self.first:
                    self.first = False
                    entered.set()
                    release.wait(1.0)

            def fetchall(self):
                return []

            def close(self):
                pass

        class FakeConnection:
            timeout = None

            def cursor(self):
                return FakeCursor()

            def close(self):
                pass

        fake_pyodbc = SimpleNamespace(
            connect=lambda *args, **kwargs: FakeConnection()
        )

        with mock.patch.object(config, 'require_pyodbc', return_value=fake_pyodbc):
            worker = threading.Thread(
                target=run_experiment.run_phase,
                args=('SELECT 1', 1, 0.05),
                kwargs={
                    'connection_string': 'fake',
                    'connect_timeout_seconds': 1,
                    'query_timeout_seconds': 1,
                    'accountant': accountant,
                    'collect': False,
                },
            )
            worker.start()
            self.assertTrue(entered.wait(2.0))
            in_flight = accountant.snapshot(now=time.perf_counter())
            self.assertEqual(in_flight['admitted_requests'], 1)
            self.assertEqual(in_flight['completed_requests'], 0)
            release.set()
            worker.join(2.0)

        self.assertFalse(worker.is_alive())
        final = accountant.snapshot(now=time.perf_counter())
        self.assertGreaterEqual(final['completed_requests'], 1)
        self.assertEqual(final['admitted_requests'], final['completed_requests'])
