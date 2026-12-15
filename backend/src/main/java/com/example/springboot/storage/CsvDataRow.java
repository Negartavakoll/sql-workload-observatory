package com.example.springboot.storage;

import java.math.BigDecimal;
import java.nio.file.Path;
import java.time.OffsetDateTime;
import java.time.format.DateTimeParseException;
import java.util.List;

import com.example.springboot.error.ApiException;

public final class CsvDataRow {

  private final Path path;
  private final int lineNumber;
  private final List<String> columns;
  private final List<String> values;

  CsvDataRow(Path path, int lineNumber, List<String> columns, List<String> values) {
    this.path = path;
    this.lineNumber = lineNumber;
    this.columns = columns;
    this.values = List.copyOf(values);
  }

  public String requireSchemaVersion() {
    String value = requiredText(0);
    if (!CsvSchemas.SCHEMA_VERSION.equals(value)) {
      throw invalid("unsupported SchemaVersion " + value + "; expected " + CsvSchemas.SCHEMA_VERSION);
    }
    return value;
  }

  public String requiredText(int index) {
    String value = values.get(index);
    if (value.isEmpty()) {
      throw invalid("required field " + columns.get(index) + " is empty");
    }
    return value;
  }

  public String optionalText(int index) {
    String value = values.get(index);
    return value.isEmpty() ? null : value;
  }

  public int requiredInt(int index) {
    String value = values.get(index);
    if (value.isEmpty()) {
      throw invalid("required field " + columns.get(index) + " is empty");
    }
    try {
      return new BigDecimal(value).intValueExact();
    } catch (ArithmeticException | NumberFormatException exception) {
      throw invalid("field " + columns.get(index) + " must be an integer but was " + value);
    }
  }

  public long requiredLong(int index) {
    String value = values.get(index);
    if (value.isEmpty()) {
      throw invalid("required field " + columns.get(index) + " is empty");
    }
    try {
      return new BigDecimal(value).longValueExact();
    } catch (ArithmeticException | NumberFormatException exception) {
      throw invalid("field " + columns.get(index) + " must be an integer but was " + value);
    }
  }

  public Integer optionalInt(int index) {
    return values.get(index).isEmpty() ? null : requiredInt(index);
  }

  public BigDecimal requiredDecimal(int index) {
    String value = values.get(index);
    if (value.isEmpty()) {
      throw invalid("required field " + columns.get(index) + " is empty");
    }
    return parseDecimal(index, value);
  }

  public BigDecimal optionalDecimal(int index) {
    String value = values.get(index);
    return value.isEmpty() ? null : parseDecimal(index, value);
  }

  public String requiredUtc(int index) {
    String value = requiredText(index);
    try {
      OffsetDateTime parsed = OffsetDateTime.parse(value);
      if (parsed.getOffset().getTotalSeconds() != 0) {
        throw invalid("field " + columns.get(index) + " must use a UTC offset");
      }
    } catch (DateTimeParseException exception) {
      throw invalid("field " + columns.get(index) + " must be ISO-8601 with a UTC offset");
    }
    return value;
  }

  public void requireRunId(String expectedRunId) {
    String actual = requiredText(1);
    if (!expectedRunId.equals(actual)) {
      throw invalid("RunId " + actual + " does not match experiment " + expectedRunId);
    }
  }

  private BigDecimal parseDecimal(int index, String value) {
    try {
      return new BigDecimal(value);
    } catch (NumberFormatException exception) {
      throw invalid("field " + columns.get(index) + " must be decimal but was " + value);
    }
  }

  private ApiException invalid(String detail) {
    return CsvSupport.invalid(path, lineNumber, detail);
  }
}
