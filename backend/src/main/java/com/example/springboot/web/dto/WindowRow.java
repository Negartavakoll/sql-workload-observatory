package com.example.springboot.web.dto;

import java.math.BigDecimal;

import com.fasterxml.jackson.annotation.JsonProperty;

public record WindowRow(
    @JsonProperty("SchemaVersion") String schemaVersion,
    @JsonProperty("RunId") String runId,
    @JsonProperty("Seed") long seed,
    @JsonProperty("Block") int block,
    @JsonProperty("OrderInBlock") int orderInBlock,
    @JsonProperty("Workload") String workload,
    @JsonProperty("Concurrency") int concurrency,
    @JsonProperty("WindowStartUTC") String windowStartUtc,
    @JsonProperty("WindowEndUTC") String windowEndUtc,
    @JsonProperty("WindowSeconds") int windowSeconds,
    @JsonProperty("SuccessfulWithinWindow") int successfulWithinWindow,
    @JsonProperty("SuccessfulAdmitted") int successfulAdmitted,
    @JsonProperty("FailedAdmitted") int failedAdmitted,
    @JsonProperty("CompletedAfterWindow") int completedAfterWindow,
    @JsonProperty("DrainSeconds") BigDecimal drainSeconds,
    @JsonProperty("ThroughputReqSec") BigDecimal throughputReqSec,
    @JsonProperty("MeanMs") BigDecimal meanMs,
    @JsonProperty("MedianMs") BigDecimal medianMs,
    @JsonProperty("P95Ms") BigDecimal p95Ms,
    @JsonProperty("WindowIndex") int windowIndex) {
}
