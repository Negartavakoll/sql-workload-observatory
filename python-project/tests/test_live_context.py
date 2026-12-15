"""The runner-to-publisher live context must be atomic and lock-safe."""
import threading
import time
import unittest
from types import SimpleNamespace

import run_experiment
from metrics import RequestAccountant, RequestRecord

WINDOW_A = {
    "workload": "SelectiveRead",
    "concurrency": 1,
    "repeat": 1,
    "window_index": 1,
}
WINDOW_B = {
    "workload": "Join",
    "concurrency": 16,
    "repeat": 2,
    "window_index": 2,
}
VALID = {
    (WINDOW_A["workload"], WINDOW_A["concurrency"], WINDOW_A["repeat"], WINDOW_A["window_index"]),
    (WINDOW_B["workload"], WINDOW_B["concurrency"], WINDOW_B["repeat"], WINDOW_B["window_index"]),
}
DESIGN = SimpleNamespace(expected_windows=45)


class EmptyStore:
    def metrics(self, group):
        return None


def make_state(context, os_store=None, sql_store=None, accountant=None):
    return {
        "run_id": "R1",
        "started": time.perf_counter(),
        "live_context": context,
        "accountant": accountant or RequestAccountant(),
        "os_store": os_store or EmptyStore(),
        "sql_store": sql_store or EmptyStore(),
    }


class LiveContextTests(unittest.TestCase):
    def test_capture_is_a_defensive_copy(self):
        context = run_experiment.LiveContext()
        source = dict(WINDOW_A)
        context.begin_window(source)
        source["workload"] = "ChangedAfterCapture"
        captured = context.capture()
        self.assertEqual(captured["window"]["workload"], "SelectiveRead")

        captured["window"]["workload"] = "MutatedCopy"
        self.assertEqual(context.capture()["window"]["workload"], "SelectiveRead")

    def test_window_and_measurement_start_are_captured_together(self):
        context = run_experiment.LiveContext()
        context.begin_window(WINDOW_A)
        context.start_measurement(12.5)
        captured = context.capture()
        self.assertEqual(captured["window"], WINDOW_A)
        self.assertEqual(captured["measurement_start"], 12.5)

        context.begin_window(WINDOW_B)
        captured = context.capture()
        self.assertEqual(captured["window"], WINDOW_B)
        self.assertIsNone(captured["measurement_start"])

    def test_transition_never_mixes_identifiers(self):
        context = run_experiment.LiveContext()
        context.begin_window(WINDOW_A)
        stop = threading.Event()
        reader_ready = threading.Event()
        captured = []
        errors = []

        def writer():
            reader_ready.wait(1.0)
            try:
                for index in range(5000):
                    context.begin_window(WINDOW_A if index % 2 else WINDOW_B)
            finally:
                stop.set()

        def reader():
            reader_ready.set()
            try:
                while not stop.is_set():
                    captured.append(context.capture())
            except Exception as exc:
                errors.append(exc)

        writer_thread = threading.Thread(target=writer)
        reader_thread = threading.Thread(target=reader)
        writer_thread.start()
        reader_thread.start()
        writer_thread.join()
        reader_thread.join()

        self.assertEqual(errors, [])
        self.assertTrue(captured)
        for item in captured:
            window = item["window"]
            key = (
                window["workload"],
                window["concurrency"],
                window["repeat"],
                window["window_index"],
            )
            self.assertIn(key, VALID)
        sequences = [item["sequence"] for item in captured]
        self.assertEqual(sequences, sorted(sequences))
        self.assertEqual(len(sequences), len(set(sequences)))

    def test_snapshot_uses_the_captured_window(self):
        context = run_experiment.LiveContext()
        context.begin_window(WINDOW_A)
        context.start_measurement(time.perf_counter())
        state = make_state(context)

        first = run_experiment.build_live_snapshot(state, DESIGN)
        self.assertEqual(first["current_workload"], "SelectiveRead")
        self.assertEqual(first["current_concurrency"], 1)
        self.assertEqual(first["current_repeat"], 1)
        self.assertEqual(first["current_window"], 1)
        self.assertEqual(first["sequence"], 1)

        context.begin_window(WINDOW_B)
        second = run_experiment.build_live_snapshot(state, DESIGN)
        self.assertEqual(second["current_workload"], "Join")
        self.assertEqual(second["current_concurrency"], 16)
        self.assertEqual(second["current_repeat"], 2)
        self.assertEqual(second["current_window"], 2)
        self.assertEqual(second["sequence"], 2)
        self.assertEqual(first["current_workload"], "SelectiveRead")

    def test_metrics_are_collected_outside_the_context_lock(self):
        context = run_experiment.LiveContext()
        context.begin_window(WINDOW_A)

        class ReenteringStore:
            def __init__(self):
                self.called = False

            def metrics(self, group):
                self.called = True
                context.begin_window(WINDOW_B)
                return None

        store = ReenteringStore()
        state = make_state(context, os_store=store, sql_store=store)
        result = {}

        def build():
            result["snapshot"] = run_experiment.build_live_snapshot(state, DESIGN)

        thread = threading.Thread(target=build, daemon=True)
        thread.start()
        thread.join(2.0)

        self.assertFalse(thread.is_alive(), "context lock was held during metrics")
        self.assertTrue(store.called)
        self.assertEqual(result["snapshot"]["current_workload"], "SelectiveRead")
        self.assertEqual(context.capture()["window"]["workload"], "Join")

    def test_final_snapshot_marks_is_final(self):
        context = run_experiment.LiveContext()
        context.begin_window(WINDOW_A)
        snapshot = run_experiment.build_live_snapshot(
            make_state(context),
            DESIGN,
            is_final=True,
            status="completed",
        )
        self.assertTrue(snapshot["is_final"])
        self.assertEqual(snapshot["experiment_status"], "completed")

    def test_snapshot_uses_measurement_window_seconds(self):
        context = run_experiment.LiveContext()
        accountant = RequestAccountant()
        context.begin_window(
            WINDOW_A, accountant=accountant, window_seconds=10.0, deadline=100.0
        )
        context.start_measurement(
            time.perf_counter(),
            accountant=accountant,
            window_seconds=60.0,
            deadline=100.0,
        )
        snapshot = run_experiment.build_live_snapshot(
            make_state(context, accountant=accountant), DESIGN
        )
        self.assertEqual(snapshot["window_seconds"], 60.0)
        self.assertEqual(snapshot["current_window"], 1)
        self.assertIsNotNone(snapshot["measurement_elapsed_seconds"])

    def test_capture_keeps_accounting_with_the_same_window(self):
        context = run_experiment.LiveContext()
        accountant = RequestAccountant()
        context.begin_window(
            WINDOW_A, accountant=accountant, window_seconds=10.0, deadline=100.0
        )
        accountant.record(RequestRecord(0.0, 0.1))
        first = context.capture(accountant)
        self.assertEqual(first["window"]["window_index"], 1)
        self.assertEqual(first["accounting"]["context"]["window_index"], 1)
        self.assertEqual(first["accounting"]["admitted_requests"], 1)

        context.begin_window(
            WINDOW_B, accountant=accountant, window_seconds=60.0, deadline=200.0
        )
        second = context.capture(accountant)
        self.assertEqual(second["window"]["window_index"], 2)
        self.assertEqual(second["accounting"]["context"]["window_index"], 2)
        self.assertEqual(second["accounting"]["admitted_requests"], 0)
        self.assertIsNone(second["measurement_start"])

    def test_transition_never_mixes_window_and_accounting(self):
        context = run_experiment.LiveContext()
        accountant = RequestAccountant()
        context.begin_window(
            WINDOW_A,
            accountant=accountant,
            window_seconds=60.0,
            deadline=float("inf"),
        )
        accountant.record(RequestRecord(0.0, 0.001))
        stop = threading.Event()
        reader_ready = threading.Event()
        captured = []
        errors = []

        def writer():
            reader_ready.wait(1.0)
            try:
                for index in range(2000):
                    window = WINDOW_A if index % 2 else WINDOW_B
                    context.begin_window(
                        window,
                        accountant=accountant,
                        window_seconds=60.0,
                        deadline=float("inf"),
                    )
                    if window is WINDOW_A:
                        accountant.record(RequestRecord(0.0, 0.001))
            finally:
                stop.set()

        def reader():
            reader_ready.set()
            try:
                while not stop.is_set():
                    captured.append(context.capture(accountant))
            except Exception as exc:
                errors.append(exc)

        writer_thread = threading.Thread(target=writer)
        reader_thread = threading.Thread(target=reader)
        writer_thread.start()
        reader_thread.start()
        writer_thread.join()
        reader_thread.join()

        self.assertEqual(errors, [])
        self.assertTrue(captured)
        for item in captured:
            window = item["window"]
            accounting = item["accounting"]["context"]
            self.assertEqual(window["window_index"], accounting["window_index"])
            self.assertEqual(window["workload"], accounting["workload"])
            if window["window_index"] == WINDOW_B["window_index"]:
                self.assertEqual(item["accounting"]["admitted_requests"], 0)
