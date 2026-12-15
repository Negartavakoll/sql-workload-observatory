package com.example.springboot.live;

import java.time.OffsetDateTime;
import java.time.format.DateTimeParseException;

import org.springframework.stereotype.Component;

import com.example.springboot.domain.LiveSnapshot;
import com.example.springboot.storage.CsvSchemas;
import tools.jackson.core.JacksonException;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.ObjectMapper;

@Component
public class LiveSnapshotCodec {

  private final ObjectMapper objectMapper;

  public LiveSnapshotCodec(ObjectMapper objectMapper) {
    this.objectMapper = objectMapper;
  }

  public LiveSnapshot parse(String line, String expectedRunId) {
    try {
      JsonNode payload = objectMapper.readTree(line);
      if (payload == null || !payload.isObject()) {
        throw invalid("snapshot must be a JSON object");
      }
      if (!CsvSchemas.SCHEMA_VERSION.equals(text(payload, "schema_version"))) {
        throw invalid("unsupported snapshot schema_version");
      }
      JsonNode sequenceNode = payload.get("sequence");
      if (sequenceNode == null || !sequenceNode.isIntegralNumber()
          || !sequenceNode.canConvertToLong() || sequenceNode.asLong() <= 0) {
        throw invalid("sequence must be a positive integer");
      }
      String runId = text(payload, "run_id");
      if (!expectedRunId.equals(runId)) {
        throw invalid("snapshot run_id does not match the experiment");
      }
      String timestamp = text(payload, "timestamp_utc");
      try {
        if (OffsetDateTime.parse(timestamp).getOffset().getTotalSeconds() != 0) {
          throw invalid("timestamp_utc must use a UTC offset");
        }
      } catch (DateTimeParseException exception) {
        throw invalid("timestamp_utc must be ISO-8601 with a UTC offset");
      }
      String status = text(payload, "experiment_status");
      JsonNode finalNode = payload.get("is_final");
      if (finalNode == null || !finalNode.isBoolean()) {
        throw invalid("is_final must be a boolean");
      }
      requireObject(payload, "os");
      requireObject(payload, "sql_server");
      requireObject(payload, "workload");
      return new LiveSnapshot(
          sequenceNode.asLong(),
          runId,
          timestamp,
          status,
          finalNode.asBoolean(),
          payload);
    } catch (LiveSnapshotParseException exception) {
      throw exception;
    } catch (JacksonException exception) {
      throw new LiveSnapshotParseException("snapshot is not valid JSON", exception);
    }
  }

  private static String text(JsonNode root, String field) {
    JsonNode value = root.get(field);
    if (value == null || !value.isTextual() || value.asText().isBlank()) {
      throw invalid(field + " must be a non-empty string");
    }
    return value.asText();
  }

  private static void requireObject(JsonNode root, String field) {
    JsonNode value = root.get(field);
    if (value == null || !value.isObject()) {
      throw invalid(field + " must be an object");
    }
  }

  private static LiveSnapshotParseException invalid(String detail) {
    return new LiveSnapshotParseException(detail);
  }
}
