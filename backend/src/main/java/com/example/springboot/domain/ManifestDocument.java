package com.example.springboot.domain;

import java.math.BigDecimal;
import java.util.List;

import tools.jackson.databind.JsonNode;

public record ManifestDocument(
    JsonNode raw,
    String schemaVersion,
    String runId,
    String status,
    String startedUtc,
    String endedUtc,
    BigDecimal durationSeconds,
    JsonNode counts,
    List<String> warnings,
    List<String> errors,
    List<String> outputValidation) {
}
