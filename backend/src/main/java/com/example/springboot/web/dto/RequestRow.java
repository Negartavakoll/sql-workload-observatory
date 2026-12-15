package com.example.springboot.web.dto;

import java.math.BigDecimal;

import com.fasterxml.jackson.annotation.JsonProperty;

public record RequestRow(
    @JsonProperty("SchemaVersion") String schemaVersion,
    @JsonProperty("RunId") String runId,
    @JsonProperty("Block") int block,
    @JsonProperty("Workload") String workload,
    @JsonProperty("Concurrency") int concurrency,
    @JsonProperty("StartTimeUTC") String startTimeUtc,
    @JsonProperty("EndTimeUTC") String endTimeUtc,
    @JsonProperty("ResponseTimeMs") BigDecimal responseTimeMs,
    @JsonProperty("Status") String status,
    @JsonProperty("ErrorType") String errorType,
    @JsonProperty("CompletedWithinWindow") int completedWithinWindow,
    @JsonProperty("WindowIndex") int windowIndex) {
}
