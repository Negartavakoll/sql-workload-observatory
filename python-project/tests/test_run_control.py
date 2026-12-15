"""Final status resolution and the failure path of a whole run."""
import json
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import config
import live_metrics
import run_experiment
import storage

MISSING_ENV_FILE = Path(tempfile.gettempdir()) / "bpc-analyzer-missing.env"


def make_state(windows=0, errors=None, warnings=None):
    return {
        "errors": list(errors or []),
        "warnings": list(warnings or []),
        "writer": SimpleNamespace(window_rows=[{} for _ in range(windows)]),
    }


class StatusResolutionTests(unittest.TestCase):
    def test_zero_windows_is_failed(self):
        status, error = run_experiment.resolve_status(
            make_state(windows=0), run_experiment.DEFAULT_DESIGN
        )
        self.assertEqual(status, live_metrics.STATUS_FAILED)
        self.assertIn("0 of 45", error)

    def test_missing_windows_is_failed(self):
        status, error = run_experiment.resolve_status(
            make_state(windows=44), run_experiment.DEFAULT_DESIGN
        )
        self.assertEqual(status, live_metrics.STATUS_FAILED)
        self.assertIn("44 of 45", error)

    def test_all_windows_with_warnings(self):
        status, error = run_experiment.resolve_status(
            make_state(windows=45, warnings=["monitor stopped"]),
            run_experiment.DEFAULT_DESIGN,
        )
        self.assertEqual(status, live_metrics.STATUS_COMPLETED_WITH_WARNINGS)
        self.assertIsNone(error)

    def test_all_windows_clean(self):
        status, error = run_experiment.resolve_status(
            make_state(windows=45), run_experiment.DEFAULT_DESIGN
        )
        self.assertEqual(status, live_metrics.STATUS_COMPLETED)
        self.assertIsNone(error)

    def test_errors_win_over_windows(self):
        status, error = run_experiment.resolve_status(
            make_state(windows=45, errors=["boom"]), run_experiment.DEFAULT_DESIGN
        )
        self.assertEqual(status, live_metrics.STATUS_FAILED)
        self.assertIsNone(error)

    def test_design_expects_45_windows(self):
        self.assertEqual(run_experiment.DEFAULT_DESIGN.expected_windows, 45)
        self.assertEqual(run_experiment.EXPECTED_WINDOWS, 45)


class DesignValidationTests(unittest.TestCase):
    def test_invalid_levels(self):
        design = run_experiment.ExperimentDesign(
            workloads=("SelectiveRead",), levels=(0,), repeats=1, seed=1,
            warmup_seconds=1, measure_seconds=1, cooldown_seconds=0,
            monitor_interval_seconds=1, monitor_settle_seconds=0,
            live_interval_seconds=1,
        )
        with self.assertRaises(config.ConfigError):
            design.validate()

    def test_unknown_workload(self):
        design = run_experiment.ExperimentDesign(
            workloads=("NotAWorkload",), levels=(1,), repeats=1, seed=1,
            warmup_seconds=1, measure_seconds=1, cooldown_seconds=0,
            monitor_interval_seconds=1, monitor_settle_seconds=0,
            live_interval_seconds=1,
        )
        with self.assertRaises(config.ConfigError):
            design.validate()

    def test_duplicate_levels(self):
        design = run_experiment.ExperimentDesign(
            workloads=("SelectiveRead",), levels=(1, 1), repeats=1, seed=1,
            warmup_seconds=1, measure_seconds=1, cooldown_seconds=0,
            monitor_interval_seconds=1, monitor_settle_seconds=0,
            live_interval_seconds=1,
        )
        with self.assertRaises(config.ConfigError):
            design.validate()

    def test_window_plan_is_reproducible(self):
        import random
        first = run_experiment.plan_windows(
            random.Random(run_experiment.SEED), run_experiment.DEFAULT_DESIGN
        )
        second = run_experiment.plan_windows(
            random.Random(run_experiment.SEED), run_experiment.DEFAULT_DESIGN
        )
        self.assertEqual(first, second)
        self.assertEqual(len(first), 45)


class FailedRunIntegrationTests(unittest.TestCase):
    def test_missing_credentials_publish_a_failed_experiment(self):
        with tempfile.TemporaryDirectory() as folder:
            results = Path(folder) / "results"
            with mock.patch.dict(os.environ, {}, clear=False), mock.patch.object(
                config, "ENV_FILE", MISSING_ENV_FILE
            ), mock.patch.object(run_experiment, "RESULTS_DIR", results), self.assertLogs(
                "experiment", level="ERROR"
            ):
                os.environ.pop("BPC_SQL_USERNAME", None)
                os.environ.pop("BPC_SQL_PASSWORD", None)
                code = run_experiment.main()

            self.assertEqual(code, run_experiment.EXIT_EXPERIMENT_FAILED)
            self.assertFalse((results / "latest.json").exists())
            failed = list((results / "failed").glob("experiment_*"))
            self.assertEqual(len(failed), 1)

            manifest = json.loads(
                (failed[0] / "manifest.json").read_text(encoding="utf-8")
            )
            self.assertEqual(manifest["status"], "failed")
            self.assertTrue(manifest["errors"])
            self.assertFalse((results / ("experiment_" + manifest["run_id"])).exists())
            for name in storage.REQUIRED_OUTPUTS:
                self.assertTrue((failed[0] / name).is_file(), name)
            self.assertTrue(
                any(
                    item.startswith("rows:windows.csv:")
                    for item in manifest["output_validation"]
                )
            )
            self.assertTrue(
                any(
                    item.startswith("rows:experiment_summary.csv:")
                    for item in manifest["output_validation"]
                )
            )

    def test_failed_run_leaves_no_staging_directory(self):
        with tempfile.TemporaryDirectory() as folder:
            results = Path(folder) / "results"
            with mock.patch.dict(os.environ, {}, clear=False), mock.patch.object(
                config, "ENV_FILE", MISSING_ENV_FILE
            ), mock.patch.object(run_experiment, "RESULTS_DIR", results), self.assertLogs(
                "experiment", level="ERROR"
            ):
                os.environ.pop("BPC_SQL_USERNAME", None)
                os.environ.pop("BPC_SQL_PASSWORD", None)
                run_experiment.main()

            staging = Path(folder) / ".staging"
            leftovers = list(staging.glob("experiment_*")) if staging.exists() else []
            self.assertEqual(leftovers, [])
