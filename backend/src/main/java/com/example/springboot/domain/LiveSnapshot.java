package com.example.springboot.domain;

import tools.jackson.databind.JsonNode;

public record LiveSnapshot(
    long sequence,
    String runId,
    String timestampUtc,
    String experimentStatus,
    boolean finalSnapshot,
    JsonNode payload) {
}
