export interface ExperimentMetadata {
  experimentId: string;
  directoryName: string;
  storageLocation: string;
  status: string;
  statusSource: string;
  isFinal: boolean | null;
  manifestPresent: boolean;
  manifestValid: boolean;
  liveSnapshotsPresent: boolean;
  latestSequence: number | null;
  latestSnapshotTimestampUtc: string | null;
  startedUtc: string | null;
  endedUtc: string | null;
  durationSeconds: number | null;
  counts: Record<string, unknown> | null;
  warnings: string[];
  errors: string[];
  outputValidation: string[];
  problems: string[];
}

export interface ExperimentListResponse {
  experiments: ExperimentMetadata[];
}

export interface ExperimentStatusResponse {
  experimentId: string;
  status: string;
  statusSource: string;
  isFinal: boolean | null;
  manifestPresent: boolean;
  manifestValid: boolean;
  latestSequence: number | null;
  latestSnapshotTimestampUtc: string | null;
}

export interface ManifestDocument {
  schema_version: string;
  run_id: string;
  status: string;
  started_utc: string;
  ended_utc: string;
  duration_seconds?: number | null;
  experiment?: unknown;
  configuration?: unknown;
  environment?: unknown;
  sql_server?: unknown;
  counts?: unknown;
  outputs?: unknown;
  errors?: unknown;
  warnings?: unknown;
  output_validation?: unknown;
  publication?: unknown;
  [key: string]: unknown;
}

export interface SummaryRow {
  SchemaVersion: string;
  RunId: string;
  Seed: number;
  Workload: string;
  Concurrency: number;
  Repetitions: number;
  MeasurementSeconds: number;
  TotalAdmittedRequests: number;
  TotalSuccessfulAdmitted: number;
  TotalFailedAdmitted: number;
  TotalSuccessfulWithinWindow: number;
  TotalCompletedAfterWindow: number;
  ThroughputReqSec: number | null;
  MeanMs: number | null;
  MedianMs: number | null;
  P95Ms: number | null;
  LatencySampleCount: number;
  MaxDrainSeconds: number | null;
  OSSamples: number;
  OSGaps: number;
  MeanVMCPU: number | null;
  MeanSQLProcessCPU: number | null;
  MeanAvailableRAMMiB: number | null;
  MeanRamUsedMiB: number | null;
  SQLSamples: number;
  SQLGaps: number;
  SQLReadErrors: number;
  MeanSQLReadMs: number | null;
  MeanBatchRequestsPerSec: number | null;
  MeanPLESeconds: number | null;
}

export interface SummaryResponse {
  experimentId: string;
  rows: SummaryRow[];
}

export interface WindowRow {
  SchemaVersion: string;
  RunId: string;
  Seed: number;
  Block: number;
  OrderInBlock: number;
  Workload: string;
  Concurrency: number;
  WindowStartUTC: string;
  WindowEndUTC: string;
  WindowSeconds: number;
  SuccessfulWithinWindow: number;
  SuccessfulAdmitted: number;
  FailedAdmitted: number;
  CompletedAfterWindow: number;
  DrainSeconds: number;
  ThroughputReqSec: number | null;
  MeanMs: number | null;
  MedianMs: number | null;
  P95Ms: number | null;
  WindowIndex: number;
}

export interface WindowsResponse {
  experimentId: string;
  rows: WindowRow[];
}

export interface RequestRow {
  SchemaVersion: string;
  RunId: string;
  Block: number;
  Workload: string;
  Concurrency: number;
  StartTimeUTC: string;
  EndTimeUTC: string;
  ResponseTimeMs: number;
  Status: string;
  ErrorType: string | null;
  CompletedWithinWindow: number;
  WindowIndex: number;
}

export interface RequestPageResponse {
  experimentId: string;
  items: RequestRow[];
  page: number;
  size: number;
  totalElements: number;
  totalPages: number;
}

export interface RequestQuery {
  page?: number;
  size?: number;
  workload?: string;
  concurrency?: number;
  block?: number;
  status?: "Success" | "Failed";
  windowIndex?: number;
  completedWithinWindow?: boolean;
}

export interface ApiErrorBody {
  timestamp?: string;
  status?: number;
  error?: string;
  code?: string;
  message?: string;
  path?: string;
  details?: string[];
}

export interface LiveLatencyMetrics {
  mean: number | null;
  median: number | null;
  p95: number | null;
  sample_count: number | null;
}

export interface LiveOsMetrics {
  cpu_total_pct: number | null;
  ram_used_mib: number | null;
  ram_available_mib: number | null;
  ram_used_pct: number | null;
  sql_process_cpu_pct_of_vm: number | null;
  sql_process_memory_rss_mib: number | null;
  sql_process_pid: number | null;
  sql_process_identity_ok: boolean | null;
  sample_age_seconds: number | null;
  error: string | null;
}

export interface LiveSqlMetrics {
  memory_mib: number | null;
  batch_requests_per_sec: number | null;
  page_life_expectancy_sec: number | null;
  read_duration_ms: number | null;
  sample_age_seconds: number | null;
  error: string | null;
}

export interface LiveWorkloadMetrics {
  active_workers: number | null;
  admitted_requests: number | null;
  successful_requests: number | null;
  failed_requests: number | null;
  completed_requests: number | null;
  successful_within_window: number | null;
  completed_after_window: number | null;
  throughput_req_sec: number | null;
  rolling_throughput_req_sec: number | null;
  rolling_window_seconds: number | null;
  rolling_span_seconds: number | null;
  success_rate: number | null;
  error_rate: number | null;
  rolling_latency_ms: LiveLatencyMetrics;
}

export interface LiveSnapshot {
  schema_version: string;
  sequence: number;
  run_id: string;
  timestamp_utc: string;
  experiment_status: string;
  is_final: boolean;
  current_workload: string | null;
  current_concurrency: number | null;
  current_repeat: number | null;
  current_window: number | null;
  total_windows: number | null;
  window_seconds: number | null;
  elapsed_seconds: number | null;
  measurement_elapsed_seconds: number | null;
  os: LiveOsMetrics;
  sql_server: LiveSqlMetrics;
  workload: LiveWorkloadMetrics;
  note: string | null;
}
