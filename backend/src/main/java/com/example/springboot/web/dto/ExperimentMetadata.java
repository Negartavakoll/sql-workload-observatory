package com.example.springboot.web.dto;

import java.math.BigDecimal;
import java.util.List;

import tools.jackson.databind.JsonNode;

public record ExperimentMetadata(
    String experimentId,
    String directoryName,
    String storageLocation,
    String status,
    String statusSource,
    Boolean isFinal,
    boolean manifestPresent,
    boolean manifestValid,
    boolean liveSnapshotsPresent,
    Long latestSequence,
    String latestSnapshotTimestampUtc,
    String startedUtc,
    String endedUtc,
    BigDecimal durationSeconds,
    JsonNode counts,
    List<String> warnings,
    List<String> errors,
    List<String> outputValidation,
    List<String> problems) {
}
