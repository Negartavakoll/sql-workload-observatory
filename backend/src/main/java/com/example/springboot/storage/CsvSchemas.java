package com.example.springboot.storage;

import java.util.List;

public final class CsvSchemas {

  public static final String SCHEMA_VERSION = "1.0";
  public static final String REQUESTS_FILE = "requests.csv";
  public static final String WINDOWS_FILE = "windows.csv";
  public static final String SUMMARY_FILE = "experiment_summary.csv";
  public static final String LIVE_SNAPSHOTS_FILE = "live_snapshots.jsonl";
  public static final String MANIFEST_FILE = "manifest.json";

  public static final List<String> REQUEST_COLUMNS = List.of(
      "SchemaVersion",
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
      "WindowIndex");

  public static final List<String> WINDOW_COLUMNS = List.of(
      "SchemaVersion",
      "RunId",
      "Seed",
      "Block",
      "OrderInBlock",
      "Workload",
      "Concurrency",
      "WindowStartUTC",
      "WindowEndUTC",
      "WindowSeconds",
      "SuccessfulWithinWindow",
      "SuccessfulAdmitted",
      "FailedAdmitted",
      "CompletedAfterWindow",
      "DrainSeconds",
      "ThroughputReqSec",
      "MeanMs",
      "MedianMs",
      "P95Ms",
      "WindowIndex");

  public static final List<String> SUMMARY_COLUMNS = List.of(
      "SchemaVersion",
      "RunId",
      "Seed",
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
      "OSSamples",
      "OSGaps",
      "MeanVMCPU",
      "MeanSQLProcessCPU",
      "MeanAvailableRAMMiB",
      "MeanRamUsedMiB",
      "SQLSamples",
      "SQLGaps",
      "SQLReadErrors",
      "MeanSQLReadMs",
      "MeanBatchRequestsPerSec",
      "MeanPLESeconds");

  private CsvSchemas() {
  }
}
