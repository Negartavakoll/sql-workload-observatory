"""Atomic publication, manifests, latest.json and failed-run preservation."""
import json
import unittest
from unittest import mock
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

import storage


def new_archive(folder, run_id="R1"):
    results = Path(folder) / "results"
    archive = storage.ExperimentArchive(
        results, run_id, staging_root=Path(folder) / ".staging"
    )
    archive.prepare()
    return archive


def write_outputs(archive, include_monitors=True):
    if include_monitors:
        storage.write_csv(archive.path(storage.MONITOR_OS_FILE), storage.MONITOR_OS_COLUMNS, [])
        storage.write_csv(archive.path(storage.MONITOR_SQL_FILE), storage.MONITOR_SQL_COLUMNS, [])
    storage.write_csv(archive.path(storage.REQUESTS_FILE), storage.REQUEST_COLUMNS, [])
    storage.write_csv(archive.path(storage.WINDOWS_FILE), storage.WINDOW_COLUMNS, [])
    storage.write_csv(archive.path(storage.SUMMARY_FILE), storage.SUMMARY_COLUMNS, [])


def make_manifest(run_id="R1", status="completed", expected_windows=45,
                  expected_summary_rows=15):
    return storage.build_manifest(
        run_id=run_id,
        status=status,
        started_utc=storage.format_utc(),
        ended_utc=storage.format_utc(),
        design={
            "expected_windows": expected_windows,
            "expected_summary_rows": expected_summary_rows,
        },
        configuration={"database": "TestDb"},
        sql_server={"process_id": 1234, "version": "16.0", "database": "TestDb"},
        counts={"expected_windows": 45, "completed_windows": 45},
        outputs=list(storage.REQUIRED_OUTPUTS),
    )


class PublicationTests(unittest.TestCase):
    def test_completed_publish_moves_staging_and_writes_manifest(self):
        with TemporaryDirectory() as folder:
            archive = new_archive(folder)
            write_outputs(archive)

            destination = archive.publish("completed", make_manifest())

            self.assertEqual(destination, Path(folder) / "results" / "experiment_R1")
            self.assertTrue((destination / "manifest.json").is_file())
            self.assertFalse(archive.staging.exists())
            manifest = json.loads((destination / "manifest.json").read_text(encoding="utf-8"))
            self.assertEqual(manifest["status"], "completed")
            self.assertEqual(manifest["schema_version"], storage.SCHEMA_VERSION)
            self.assertEqual(manifest["publication"]["mode"], "atomic_rename")
            self.assertEqual(manifest["output_validation"], [])

    def test_expected_row_counts_are_enforced_for_completed(self):
        with TemporaryDirectory() as folder:
            archive = new_archive(folder)
            write_outputs(archive)
            with self.assertRaises(storage.PublicationError):
                archive.publish(
                    "completed",
                    make_manifest(),
                    expected_rows={
                        storage.WINDOWS_FILE: 45,
                        storage.SUMMARY_FILE: 15,
                    },
                )

    def test_expected_row_counts_are_recorded_for_failed(self):
        with TemporaryDirectory() as folder:
            archive = new_archive(folder)
            write_outputs(archive)
            destination = archive.publish(
                "failed",
                make_manifest(status="failed"),
                expected_rows={
                    storage.WINDOWS_FILE: 45,
                    storage.SUMMARY_FILE: 15,
                },
            )
            payload = json.loads(
                (destination / "manifest.json").read_text(encoding="utf-8")
            )
            self.assertTrue(
                any(item.startswith("rows:windows.csv:") for item in payload["output_validation"])
            )
            self.assertTrue(
                any(
                    item.startswith("rows:experiment_summary.csv:")
                    for item in payload["output_validation"]
                )
            )

    def test_incomplete_output_cannot_be_published_as_completed(self):
        with TemporaryDirectory() as folder:
            archive = new_archive(folder)
            write_outputs(archive, include_monitors=False)

            with self.assertRaises(storage.PublicationError):
                archive.publish("completed", make_manifest())

            self.assertTrue(archive.staging.exists())
            self.assertFalse((Path(folder) / "results" / "experiment_R1").exists())

    def test_header_mismatch_is_detected(self):
        with TemporaryDirectory() as folder:
            archive = new_archive(folder)
            write_outputs(archive)
            archive.path(storage.WINDOWS_FILE).write_text(
                "Wrong,Header\n", encoding="utf-8-sig"
            )
            problems = storage.validate_outputs(archive.staging)
            self.assertIn("header:" + storage.WINDOWS_FILE, problems)

    def test_failed_publish_is_preserved_and_marked(self):
        with TemporaryDirectory() as folder:
            archive = new_archive(folder)
            write_outputs(archive, include_monitors=False)

            destination = archive.publish("failed", make_manifest(status="failed"))

            self.assertEqual(destination, Path(folder) / "results" / "failed" / "experiment_R1")
            manifest = json.loads((destination / "manifest.json").read_text(encoding="utf-8"))
            self.assertEqual(manifest["status"], "failed")
            self.assertIn("missing:" + storage.MONITOR_OS_FILE, manifest["output_validation"])
            self.assertFalse((Path(folder) / "results" / "latest.json").exists())

    def test_existing_experiment_is_never_overwritten(self):
        with TemporaryDirectory() as folder:
            archive = new_archive(folder)
            write_outputs(archive)
            archive.publish("completed", make_manifest())

            second = new_archive(folder, "R1")
            write_outputs(second)
            with self.assertRaises(storage.PublicationError):
                second.publish("completed", make_manifest())

    def test_unknown_status_is_rejected(self):
        with TemporaryDirectory() as folder:
            archive = new_archive(folder)
            write_outputs(archive)
            with self.assertRaises(storage.PublicationError):
                archive.publish("running", make_manifest())


class LatestPointerTests(unittest.TestCase):
    def test_latest_refuses_incomplete_status(self):
        with TemporaryDirectory() as folder:
            archive = new_archive(folder)
            with self.assertRaises(storage.PublicationError):
                archive.write_latest("failed")

    def test_latest_is_written_atomically(self):
        with TemporaryDirectory() as folder:
            archive = new_archive(folder)
            target = archive.write_latest("completed")

            payload = json.loads(target.read_text(encoding="utf-8"))
            self.assertEqual(payload["experiment_path"], "experiment_R1")
            self.assertEqual(payload["status"], "completed")
            self.assertEqual(payload["schema_version"], storage.SCHEMA_VERSION)
            leftover = [p.name for p in archive.results_dir.iterdir() if p.name.endswith(".tmp")]
            self.assertEqual(leftover, [])

    def test_latest_is_replaced_by_the_newer_experiment(self):
        with TemporaryDirectory() as folder:
            first = new_archive(folder, "R1")
            first.write_latest("completed")
            second = new_archive(folder, "R2")
            target = second.write_latest("completed_with_warnings")

            payload = json.loads(target.read_text(encoding="utf-8"))
            self.assertEqual(payload["run_id"], "R2")
            self.assertEqual(payload["status"], "completed_with_warnings")


class ExperimentWriterTests(unittest.TestCase):
    def test_zero_windows_still_produces_headers(self):
        with TemporaryDirectory() as folder:
            archive = new_archive(folder)
            writer = storage.ExperimentWriter(archive)
            writer.open_detail_files()
            destination = writer.finalize("failed", make_manifest(status="failed"))

            requests = (destination / storage.REQUESTS_FILE).read_text(encoding="utf-8-sig")
            self.assertEqual(requests.splitlines()[0].split(","), list(storage.REQUEST_COLUMNS))
            summary = (destination / storage.SUMMARY_FILE).read_text(encoding="utf-8-sig")
            self.assertEqual(len(summary.splitlines()), 1)
            self.assertFalse((Path(folder) / "results" / "latest.json").exists())

    def test_zero_windows_cannot_be_published_as_completed(self):
        with TemporaryDirectory() as folder:
            archive = new_archive(folder)
            writer = storage.ExperimentWriter(archive)
            writer.open_detail_files()
            with self.assertRaises(storage.PublicationError):
                writer.finalize("completed", make_manifest())

    def test_window_rows_are_flushed_and_counted(self):
        with TemporaryDirectory() as folder:
            archive = new_archive(folder)
            writer = storage.ExperimentWriter(archive)
            writer.open_detail_files()
            writer.write_window({"SchemaVersion": storage.SCHEMA_VERSION, "WindowIndex": 1})
            writer.flush()
            writer.close()
            self.assertEqual(len(writer.window_rows), 1)
            content = archive.path(storage.WINDOWS_FILE).read_text(encoding="utf-8-sig")
            self.assertEqual(len(content.splitlines()), 2)


    def test_summary_failure_downgrades_completed_run(self):
        with TemporaryDirectory() as folder:
            archive = new_archive(folder)
            write_outputs(archive, include_monitors=False)
            writer = storage.ExperimentWriter(archive)
            with mock.patch.object(
                writer, "write_summary", side_effect=RuntimeError("summary boom")
            ):
                destination = writer.finalize("completed", make_manifest())

            self.assertEqual(
                destination, Path(folder) / "results" / "failed" / "experiment_R1"
            )
            payload = json.loads(
                (destination / "manifest.json").read_text(encoding="utf-8")
            )
            self.assertEqual(payload["status"], "failed")
            self.assertTrue(any("summary boom" in item for item in payload["errors"]))
            self.assertFalse((Path(folder) / "results" / "latest.json").exists())
