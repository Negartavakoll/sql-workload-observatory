package com.example.springboot.support;

import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.List;

import com.example.springboot.storage.CsvSchemas;

public final class TestFixtures {

  public static final String RUN_ID = "20261130_101500_123456Z";
  public static final String STAGING_RUN_ID = "20261130_111500_123456Z";
  public static final String FAILED_RUN_ID = "20261130_121500_123456Z";
  public static final String INCOMPLETE_RUN_ID = "20261130_131500_123456Z";
  public static final String WINDOW_START = "2026-11-30T10:15:00.000+00:00";
  public static final String WINDOW_END = "2026-11-30T10:16:00.000+00:00";

  private TestFixtures() {
  }

  public static Path createPublishedExperiment(Path results) throws IOException {
    Path directory = results.resolve("experiment_" + RUN_ID);
    Files.createDirectories(directory);
    writeCsv(directory.resolve(CsvSchemas.SUMMARY_FILE), CsvSchemas.SUMMARY_COLUMNS,
        List.of(summaryRow()));
    writeCsv(directory.resolve(CsvSchemas.WINDOWS_FILE), CsvSchemas.WINDOW_COLUMNS,
        List.of(windowRow()));
    writeCsv(directory.resolve(CsvSchemas.REQUESTS_FILE), CsvSchemas.REQUEST_COLUMNS,
        requestRows());
    writeText(directory.resolve(CsvSchemas.MANIFEST_FILE), manifest(RUN_ID, "completed"));
    writeText(directory.resolve(CsvSchemas.LIVE_SNAPSHOTS_FILE),
        snapshot(RUN_ID, 1, false, "running") + "\n"
            + snapshot(RUN_ID, 2, true, "completed") + "\n");
    return directory;
  }

  public static Path createFailedExperiment(Path results) throws IOException {
    Path directory = results.resolve("failed").resolve("experiment_" + FAILED_RUN_ID);
    Files.createDirectories(directory);
    writeCsv(directory.resolve(CsvSchemas.SUMMARY_FILE), CsvSchemas.SUMMARY_COLUMNS, List.of());
    writeCsv(directory.resolve(CsvSchemas.WINDOWS_FILE), CsvSchemas.WINDOW_COLUMNS, List.of());
    writeCsv(directory.resolve(CsvSchemas.REQUESTS_FILE), CsvSchemas.REQUEST_COLUMNS, List.of());
    writeText(directory.resolve(CsvSchemas.MANIFEST_FILE), manifest(FAILED_RUN_ID, "failed"));
    return directory;
  }

  public static Path createIncompleteExperiment(Path results) throws IOException {
    Path directory = results.resolve("experiment_" + INCOMPLETE_RUN_ID);
    Files.createDirectories(directory);
    return directory;
  }
  public static Path createStagingExperiment(Path staging) throws IOException {
    Path directory = staging.resolve("experiment_" + STAGING_RUN_ID);
    Files.createDirectories(directory);
    writeText(directory.resolve(CsvSchemas.LIVE_SNAPSHOTS_FILE),
        snapshot(STAGING_RUN_ID, 1, false, "running") + "\n"
            + snapshot(STAGING_RUN_ID, 2, false, "running") + "\n"
            + snapshot(STAGING_RUN_ID, 3, true, "completed") + "\n");
    return directory;
  }

  public static void writeCsv(Path path, List<String> header, List<List<String>> rows)
      throws IOException {
    StringBuilder content = new StringBuilder("\uFEFF");
    content.append(csv(header)).append("\r\n");
    for (List<String> row : rows) {
      content.append(csv(row)).append("\r\n");
    }
    writeText(path, content.toString());
  }

  public static void writeText(Path path, String content) throws IOException {
    Files.createDirectories(path.getParent());
    Files.writeString(path, content, StandardCharsets.UTF_8);
  }

  public static String manifest(String runId, String status) {
    return """
        {
          "schema_version": "1.0",
          "run_id": "%s",
          "status": "%s",
          "started_utc": "2026-11-30T10:15:00.000+00:00",
          "ended_utc": "2026-11-30T11:15:00.000+00:00",
          "duration_seconds": 3600.0,
          "experiment": {
            "workloads": ["SelectiveRead", "Aggregation", "Join"],
            "concurrency_levels": [1, 2, 4, 8, 16],
            "repeats": 3,
            "seed": 20261128,
            "expected_windows": 45,
            "expected_summary_rows": 15
          },
          "configuration": {"database": "TestDb", "credentials_configured": false},
          "environment": {},
          "sql_server": {"process_id": null, "database": "TestDb", "inspection_error": null},
          "counts": {"expected_windows": 45, "completed_windows": 45,
                     "summary_rows": 1, "request_rows": 5},
          "outputs": ["monitor_os.csv", "monitor_sql.csv", "requests.csv",
                      "windows.csv", "experiment_summary.csv"],
          "errors": [],
          "warnings": [],
          "notes": [],
          "output_validation": [],
          "publication": {"mode": "atomic_rename",
                          "published_at_utc": "2026-11-30T11:15:01.000+00:00"}
        }
        """.formatted(runId, status);
  }

  public static String snapshot(String runId, long sequence, boolean isFinal, String status) {
    return """
        {"schema_version":"1.0","sequence":%d,"run_id":"%s",
         "timestamp_utc":"2026-11-30T10:15:25.000+00:00",
         "experiment_status":"%s","is_final":%s,
         "current_workload":"Join","current_concurrency":8,"current_repeat":1,
         "current_window":2,"total_windows":45,"window_seconds":60.0,
         "elapsed_seconds":25.0,"measurement_elapsed_seconds":10.0,
         "os":{"cpu_total_pct":21.5,"ram_used_mib":8192.0,"ram_available_mib":4096.0,
               "ram_used_pct":66.7,"sql_process_cpu_pct_of_vm":null,
               "sql_process_memory_rss_mib":null,"sql_process_pid":null,
               "sql_process_identity_ok":null,"sample_age_seconds":1.2,"error":null},
         "sql_server":{"memory_mib":null,"batch_requests_per_sec":null,
                       "page_life_expectancy_sec":null,"read_duration_ms":null,
                       "sample_age_seconds":null,"error":null},
         "workload":{"active_workers":8,"admitted_requests":12,"successful_requests":10,
                     "failed_requests":1,"completed_requests":11,
                     "successful_within_window":9,"completed_after_window":1,
                     "throughput_req_sec":0.15,"rolling_throughput_req_sec":0.2,
                     "rolling_window_seconds":10.0,"rolling_span_seconds":5.0,
                     "success_rate":0.909091,"error_rate":0.090909,
                     "rolling_latency_ms":{"mean":12.5,"median":12.0,"p95":42.5,
                                           "sample_count":10}},
         "note":null}
        """.formatted(sequence, runId, status, isFinal).replace("\n", "");
  }

  public static List<String> summaryRow() {
    return List.of(
        "1.0", RUN_ID, "20261128", "Join", "8", "3", "180.0", "10", "9", "1",
        "8", "1", "0.044", "12.5", "12.0", "42.5", "9", "2.5", "180", "1",
        "", "", "4096.5", "8192.0", "180", "0", "2", "", "25.5", "");
  }

  public static List<String> windowRow() {
    return List.of(
        "1.0", RUN_ID, "20261128", "1", "1", "Join", "8", WINDOW_START, WINDOW_END,
        "60", "8", "9", "1", "1", "2.5", "0.133", "12.5", "12.0", "42.5", "1");
  }

  public static List<List<String>> requestRows() {
    return List.of(
        List.of("1.0", RUN_ID, "1", "Join", "8", WINDOW_START, WINDOW_END,
            "12.5", "Success", "", "1", "1"),
        List.of("1.0", RUN_ID, "1", "Join", "8", WINDOW_START, WINDOW_END,
            "5.0", "Failed", "Timeout", "1", "1"),
        List.of("1.0", RUN_ID, "1", "Join", "8", WINDOW_START, WINDOW_END,
            "15.0", "Success", "", "0", "1"),
        List.of("1.0", RUN_ID, "1", "SelectiveRead", "1", WINDOW_START, WINDOW_END,
            "3.0", "Success", "", "1", "2"),
        List.of("1.0", RUN_ID, "1", "Join", "4", WINDOW_START, WINDOW_END,
            "4.0", "Success", "", "1", "3"));
  }

  private static String csv(List<String> values) {
    return values.stream().map(TestFixtures::escape).reduce((left, right) -> left + "," + right)
        .orElse("");
  }

  private static String escape(String value) {
    if (value.indexOf(',') >= 0 || value.indexOf('"') >= 0 || value.indexOf('\n') >= 0) {
      return '"' + value.replace("\"", "\"\"") + '"';
    }
    return value;
  }
}
