package com.example.springboot.web.dto;

import java.math.BigDecimal;

import com.fasterxml.jackson.annotation.JsonProperty;

public record SummaryRow(
    @JsonProperty("SchemaVersion") String schemaVersion,
    @JsonProperty("RunId") String runId,
    @JsonProperty("Seed") long seed,
    @JsonProperty("Workload") String workload,
    @JsonProperty("Concurrency") int concurrency,
    @JsonProperty("Repetitions") int repetitions,
    @JsonProperty("MeasurementSeconds") BigDecimal measurementSeconds,
    @JsonProperty("TotalAdmittedRequests") int totalAdmittedRequests,
    @JsonProperty("TotalSuccessfulAdmitted") int totalSuccessfulAdmitted,
    @JsonProperty("TotalFailedAdmitted") int totalFailedAdmitted,
    @JsonProperty("TotalSuccessfulWithinWindow") int totalSuccessfulWithinWindow,
    @JsonProperty("TotalCompletedAfterWindow") int totalCompletedAfterWindow,
    @JsonProperty("ThroughputReqSec") BigDecimal throughputReqSec,
    @JsonProperty("MeanMs") BigDecimal meanMs,
    @JsonProperty("MedianMs") BigDecimal medianMs,
    @JsonProperty("P95Ms") BigDecimal p95Ms,
    @JsonProperty("LatencySampleCount") int latencySampleCount,
    @JsonProperty("MaxDrainSeconds") BigDecimal maxDrainSeconds,
    @JsonProperty("OSSamples") int osSamples,
    @JsonProperty("OSGaps") int osGaps,
    @JsonProperty("MeanVMCPU") BigDecimal meanVmCpu,
    @JsonProperty("MeanSQLProcessCPU") BigDecimal meanSqlProcessCpu,
    @JsonProperty("MeanAvailableRAMMiB") BigDecimal meanAvailableRamMib,
    @JsonProperty("MeanRamUsedMiB") BigDecimal meanRamUsedMib,
    @JsonProperty("SQLSamples") int sqlSamples,
    @JsonProperty("SQLGaps") int sqlGaps,
    @JsonProperty("SQLReadErrors") int sqlReadErrors,
    @JsonProperty("MeanSQLReadMs") BigDecimal meanSqlReadMs,
    @JsonProperty("MeanBatchRequestsPerSec") BigDecimal meanBatchRequestsPerSec,
    @JsonProperty("MeanPLESeconds") BigDecimal meanPleSeconds) {
}
