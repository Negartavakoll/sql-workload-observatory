package com.example.springboot.web.dto;

public record ExperimentStatusResponse(
    String experimentId,
    String status,
    String statusSource,
    Boolean isFinal,
    boolean manifestPresent,
    boolean manifestValid,
    Long latestSequence,
    String latestSnapshotTimestampUtc) {
}
