package com.example.springboot.storage;

import java.io.IOException;
import java.io.InputStream;
import java.math.BigDecimal;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.OffsetDateTime;
import java.time.format.DateTimeParseException;
import java.util.ArrayList;
import java.util.List;

import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Component;

import com.example.springboot.domain.ManifestDocument;
import com.example.springboot.error.ApiException;
import tools.jackson.core.JacksonException;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.ObjectMapper;

@Component
public class ManifestReader {

  private static final long MAX_MANIFEST_BYTES = 10L * 1024 * 1024;

  private final ObjectMapper objectMapper;

  public ManifestReader(ObjectMapper objectMapper) {
    this.objectMapper = objectMapper;
  }

  public ManifestDocument read(Path path) {
    if (!Files.isRegularFile(path)) {
      throw new ApiException(HttpStatus.NOT_FOUND, "MANIFEST_NOT_FOUND",
          "manifest.json is missing for this experiment.");
    }
    try {
      if (Files.size(path) > MAX_MANIFEST_BYTES) {
        throw invalid("manifest.json is too large.");
      }
      JsonNode root;
      try (InputStream input = Files.newInputStream(path)) {
        root = objectMapper.readTree(input);
      }
      if (root == null || !root.isObject()) {
        throw invalid("manifest.json must contain a JSON object.");
      }
      String schemaVersion = requiredText(root, "schema_version");
      if (!CsvSchemas.SCHEMA_VERSION.equals(schemaVersion)) {
        throw invalid("unsupported manifest schema_version " + schemaVersion + ".");
      }
      String runId = requiredText(root, "run_id");
      String status = requiredText(root, "status");
      String startedUtc = requiredUtc(root, "started_utc");
      String endedUtc = requiredUtc(root, "ended_utc");
      BigDecimal durationSeconds = optionalDecimal(root, "duration_seconds");
      JsonNode counts = root.get("counts");
      if (counts != null && !counts.isObject() && !counts.isNull()) {
        throw invalid("manifest counts must be an object when present.");
      }
      return new ManifestDocument(
          root,
          schemaVersion,
          runId,
          status,
          startedUtc,
          endedUtc,
          durationSeconds,
          counts,
          stringArray(root, "warnings"),
          stringArray(root, "errors"),
          stringArray(root, "output_validation"));
    } catch (ApiException exception) {
      throw exception;
    } catch (JacksonException exception) {
      throw invalid("manifest.json could not be read as UTF-8 JSON.");
    } catch (IOException exception) {
      throw invalid("manifest.json could not be read as UTF-8 JSON.");
    }
  }

  private static String requiredText(JsonNode root, String field) {
    JsonNode value = root.get(field);
    if (value == null || !value.isTextual() || value.asText().isBlank()) {
      throw invalid("manifest field " + field + " must be a non-empty string.");
    }
    return value.asText();
  }

  private static String requiredUtc(JsonNode root, String field) {
    String value = requiredText(root, field);
    try {
      if (OffsetDateTime.parse(value).getOffset().getTotalSeconds() != 0) {
        throw invalid("manifest field " + field + " must use a UTC offset.");
      }
    } catch (DateTimeParseException exception) {
      throw invalid("manifest field " + field + " must be ISO-8601 with a UTC offset.");
    }
    return value;
  }

  private static BigDecimal optionalDecimal(JsonNode root, String field) {
    JsonNode value = root.get(field);
    if (value == null || value.isNull()) {
      return null;
    }
    if (!value.isNumber()) {
      throw invalid("manifest field " + field + " must be numeric when present.");
    }
    return value.decimalValue();
  }

  private static List<String> stringArray(JsonNode root, String field) {
    JsonNode value = root.get(field);
    if (value == null || value.isNull()) {
      return List.of();
    }
    if (!value.isArray()) {
      throw invalid("manifest field " + field + " must be an array when present.");
    }
    List<String> items = new ArrayList<>();
    for (JsonNode item : value) {
      if (!item.isTextual()) {
        throw invalid("manifest field " + field + " must contain only strings.");
      }
      items.add(item.asText());
    }
    return List.copyOf(items);
  }

  private static ApiException invalid(String message) {
    return new ApiException(HttpStatus.UNPROCESSABLE_ENTITY, "INVALID_MANIFEST", message);
  }
}
