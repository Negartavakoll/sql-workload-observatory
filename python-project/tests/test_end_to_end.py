"""End-to-end publication using synthetic data (no SQL Server involved)."""
import csv
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import storage
from tests.test_csv_contract import make_os_row, make_sql_row, make_window
from tests.test_manifest import make_manifest, new_archive

SECOND_START = "2026-11-30T10:02:00.000+00:00"
SECOND_END = "2026-11-30T10:03:00.000+00:00"


class EndToEndPublicationTests(unittest.TestCase):
    def test_synthetic_experiment_is_published_with_summary(self):
        with TemporaryDirectory() as folder:
            archive = new_archive(folder)
            writer = storage.ExperimentWriter(archive)
            writer.open_detail_files()

            storage.write_csv(
                archive.path(storage.MONITOR_OS_FILE),
                storage.MONITOR_OS_COLUMNS,
                [
                    make_os_row("2026-11-30T10:00:10.000+00:00", TotalCpuPct=10.0),
                    make_os_row("2026-11-30T10:00:20.000+00:00", TotalCpuPct=30.0, Gap=1),
                ],
            )
            storage.write_csv(
                archive.path(storage.MONITOR_SQL_FILE),
                storage.MONITOR_SQL_COLUMNS,
                [make_sql_row("2026-11-30T10:00:15.000+00:00")],
            )

            writer.add_latencies("SelectiveRead", 1, [12.5] * 10)
            writer.write_window(make_window(index=1, Block=1))
            writer.add_latencies("SelectiveRead", 1, [12.5] * 10)
            writer.write_window(
                make_window(
                    index=2,
                    Block=2,
                    WindowStartUTC=SECOND_START,
                    WindowEndUTC=SECOND_END,
                )
            )
            writer.write_request(
                [storage.SCHEMA_VERSION, "R1", 1, "SelectiveRead", 1,
                 "2026-11-30T10:00:01.000+00:00", "2026-11-30T10:00:01.100+00:00",
                 100.0, "Success", "", 1, 1]
            )

            destination = writer.finalize(
                "completed",
                make_manifest(expected_windows=2, expected_summary_rows=1),
            )

            summary_path = destination / storage.SUMMARY_FILE
            with summary_path.open(encoding="utf-8-sig", newline="") as handle:
                rows = list(csv.DictReader(handle))

            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["Repetitions"], "2")
            self.assertEqual(rows[0]["MeasurementSeconds"], "120.0")
            self.assertEqual(rows[0]["TotalSuccessfulWithinWindow"], "20")
            self.assertEqual(rows[0]["OSSamples"], "2")
            self.assertEqual(rows[0]["OSGaps"], "1")
            self.assertEqual(rows[0]["MeanVMCPU"], "20.0")
            self.assertEqual(rows[0]["SQLSamples"], "1")
            self.assertEqual(rows[0]["MeanMs"], "12.5")
            self.assertEqual(rows[0]["P95Ms"], "12.5")

            latest = json.loads(
                (Path(folder) / "results" / "latest.json").read_text(encoding="utf-8")
            )
            self.assertEqual(latest["experiment_path"], "experiment_R1")
            self.assertEqual(latest["status"], "completed")

            manifest = json.loads(
                (destination / "manifest.json").read_text(encoding="utf-8")
            )
            self.assertEqual(manifest["output_validation"], [])
            self.assertEqual(manifest["outputs"], list(storage.REQUIRED_OUTPUTS))

