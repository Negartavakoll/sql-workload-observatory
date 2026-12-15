import type { ExperimentMetadata, SummaryRow } from "../api/types";

export interface ExperimentStats {
  total: number;
  completed: number;
  running: number;
  failed: number;
  staging: number;
  unknown: number;
  withProblems: number;
}

export function isCompletedStatus(status: string): boolean {
  return status === "completed" || status === "completed_with_warnings";
}

export function computeExperimentStats(experiments: ExperimentMetadata[]): ExperimentStats {
  return experiments.reduce<ExperimentStats>(
    (stats, experiment) => {
      stats.total += 1;
      if (isCompletedStatus(experiment.status)) {
        stats.completed += 1;
      } else if (experiment.status === "running") {
        stats.running += 1;
      } else if (experiment.status === "failed") {
        stats.failed += 1;
      } else {
        stats.unknown += 1;
      }
      if (experiment.storageLocation === "staging") {
        stats.staging += 1;
      }
      if (experiment.problems.length > 0) {
        stats.withProblems += 1;
      }
      return stats;
    },
    {
      total: 0,
      completed: 0,
      running: 0,
      failed: 0,
      staging: 0,
      unknown: 0,
      withProblems: 0,
    },
  );
}

export interface AggregatedSummary {
  experimentId: string;
  rowCount: number;
  workloads: string[];
  measurementSeconds: number;
  successfulWithinWindow: number;
  admittedRequests: number;
  failedAdmitted: number;
  throughputReqSec: number | null;
  meanLatencyMs: number | null;
  medianOfMediansMs: number | null;
  averageP95Ms: number | null;
  latencySamples: number;
  cpuPct: number | null;
  sqlProcessCpuPct: number | null;
  memoryUsedMiB: number | null;
  memoryAvailableMiB: number | null;
  sqlBatchRequestsPerSec: number | null;
  maxDrainSeconds: number | null;
}

interface WeightedValue {
  value: number | null;
  weight: number;
}

function weightedAverage(values: WeightedValue[]): number | null {
  let weightedTotal = 0;
  let totalWeight = 0;
  values.forEach(({ value, weight }) => {
    if (value !== null && Number.isFinite(value) && weight > 0) {
      weightedTotal += value * weight;
      totalWeight += weight;
    }
  });
  return totalWeight > 0 ? weightedTotal / totalWeight : null;
}

function maxValue(values: Array<number | null>): number | null {
  const finite = values.filter((value): value is number => value !== null && Number.isFinite(value));
  return finite.length > 0 ? Math.max(...finite) : null;
}

export function aggregateSummary(experimentId: string, rows: SummaryRow[]): AggregatedSummary {
  const measurementSeconds = rows.reduce((total, row) => total + row.MeasurementSeconds, 0);
  const successfulWithinWindow = rows.reduce(
    (total, row) => total + row.TotalSuccessfulWithinWindow,
    0,
  );
  const latencySamples = rows.reduce((total, row) => total + row.LatencySampleCount, 0);

  return {
    experimentId,
    rowCount: rows.length,
    workloads: Array.from(new Set(rows.map((row) => row.Workload))).sort(),
    measurementSeconds,
    successfulWithinWindow,
    admittedRequests: rows.reduce((total, row) => total + row.TotalAdmittedRequests, 0),
    failedAdmitted: rows.reduce((total, row) => total + row.TotalFailedAdmitted, 0),
    throughputReqSec: measurementSeconds > 0 ? successfulWithinWindow / measurementSeconds : null,
    meanLatencyMs: weightedAverage(
      rows.map((row) => ({ value: row.MeanMs, weight: row.LatencySampleCount })),
    ),
    medianOfMediansMs: weightedAverage(
      rows.map((row) => ({ value: row.MedianMs, weight: row.LatencySampleCount })),
    ),
    averageP95Ms: weightedAverage(
      rows.map((row) => ({ value: row.P95Ms, weight: row.LatencySampleCount })),
    ),
    latencySamples,
    cpuPct: weightedAverage(rows.map((row) => ({ value: row.MeanVMCPU, weight: row.OSSamples }))),
    sqlProcessCpuPct: weightedAverage(
      rows.map((row) => ({ value: row.MeanSQLProcessCPU, weight: row.OSSamples })),
    ),
    memoryUsedMiB: weightedAverage(
      rows.map((row) => ({ value: row.MeanRamUsedMiB, weight: row.OSSamples })),
    ),
    memoryAvailableMiB: weightedAverage(
      rows.map((row) => ({ value: row.MeanAvailableRAMMiB, weight: row.OSSamples })),
    ),
    sqlBatchRequestsPerSec: weightedAverage(
      rows.map((row) => ({ value: row.MeanBatchRequestsPerSec, weight: row.SQLSamples })),
    ),
    maxDrainSeconds: maxValue(rows.map((row) => row.MaxDrainSeconds)),
  };
}

export interface WorkloadPerformance {
  workload: string;
  rowCount: number;
  experimentCount: number;
  p95LatencyMs: number | null;
  meanLatencyMs: number | null;
  throughputReqSec: number | null;
  cpuPct: number | null;
  memoryUsedMiB: number | null;
}

export interface SummaryWithExperiment {
  experimentId: string;
  rows: SummaryRow[];
}

export function aggregateByWorkload(summaries: SummaryWithExperiment[]): WorkloadPerformance[] {
  const groups = new Map<string, SummaryRow[]>();
  const experimentIds = new Map<string, Set<string>>();

  summaries.forEach(({ experimentId, rows }) => {
    rows.forEach((row) => {
      const group = groups.get(row.Workload) ?? [];
      group.push(row);
      groups.set(row.Workload, group);
      const ids = experimentIds.get(row.Workload) ?? new Set<string>();
      ids.add(experimentId);
      experimentIds.set(row.Workload, ids);
    });
  });

  return Array.from(groups.entries())
    .map(([workload, rows]) => {
      const measurementSeconds = rows.reduce((total, row) => total + row.MeasurementSeconds, 0);
      const successfulWithinWindow = rows.reduce(
        (total, row) => total + row.TotalSuccessfulWithinWindow,
        0,
      );
      return {
        workload,
        rowCount: rows.length,
        experimentCount: experimentIds.get(workload)?.size ?? 0,
        p95LatencyMs: weightedAverage(
          rows.map((row) => ({ value: row.P95Ms, weight: row.LatencySampleCount })),
        ),
        meanLatencyMs: weightedAverage(
          rows.map((row) => ({ value: row.MeanMs, weight: row.LatencySampleCount })),
        ),
        throughputReqSec: measurementSeconds > 0 ? successfulWithinWindow / measurementSeconds : null,
        cpuPct: weightedAverage(
          rows.map((row) => ({ value: row.MeanVMCPU, weight: row.OSSamples })),
        ),
        memoryUsedMiB: weightedAverage(
          rows.map((row) => ({ value: row.MeanRamUsedMiB, weight: row.OSSamples })),
        ),
      };
    })
    .sort((left, right) => left.workload.localeCompare(right.workload));
}

export type ComparisonMetric =
  | "meanLatencyMs"
  | "medianOfMediansMs"
  | "averageP95Ms"
  | "throughputReqSec"
  | "cpuPct"
  | "memoryUsedMiB";

export interface ComparisonMetricDefinition {
  key: ComparisonMetric;
  label: string;
  unit: string;
  digits: number;
  higherIsBetter: boolean;
}

export const COMPARISON_METRICS: ComparisonMetricDefinition[] = [
  {
    key: "meanLatencyMs",
    label: "Average latency",
    unit: "ms",
    digits: 2,
    higherIsBetter: false,
  },
  {
    key: "medianOfMediansMs",
    label: "Median latency",
    unit: "ms",
    digits: 2,
    higherIsBetter: false,
  },
  {
    key: "averageP95Ms",
    label: "P95 latency",
    unit: "ms",
    digits: 2,
    higherIsBetter: false,
  },
  {
    key: "throughputReqSec",
    label: "Throughput",
    unit: "req/s",
    digits: 3,
    higherIsBetter: true,
  },
  {
    key: "cpuPct",
    label: "CPU",
    unit: "%",
    digits: 1,
    higherIsBetter: false,
  },
  {
    key: "memoryUsedMiB",
    label: "Memory used",
    unit: "MiB",
    digits: 0,
    higherIsBetter: false,
  },
];
