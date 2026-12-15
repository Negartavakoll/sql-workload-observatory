package com.example.springboot.storage;

import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;

import org.springframework.stereotype.Repository;

import com.example.springboot.domain.RequestFilter;
import com.example.springboot.web.dto.RequestRow;
import com.example.springboot.web.dto.SummaryRow;
import com.example.springboot.web.dto.WindowRow;

@Repository
public class CsvReportRepository {

  public List<SummaryRow> readSummary(Path path, String runId) {
    List<SummaryRow> rows = new ArrayList<>();
    try (CsvTableReader reader = CsvTableReader.open(path, CsvSchemas.SUMMARY_COLUMNS)) {
      CsvDataRow row;
      while ((row = reader.next()) != null) {
        String schemaVersion = row.requireSchemaVersion();
        row.requireRunId(runId);
        rows.add(new SummaryRow(
            schemaVersion,
            runId,
            row.requiredLong(2),
            row.requiredText(3),
            row.requiredInt(4),
            row.requiredInt(5),
            row.requiredDecimal(6),
            row.requiredInt(7),
            row.requiredInt(8),
            row.requiredInt(9),
            row.requiredInt(10),
            row.requiredInt(11),
            row.optionalDecimal(12),
            row.optionalDecimal(13),
            row.optionalDecimal(14),
            row.optionalDecimal(15),
            row.requiredInt(16),
            row.optionalDecimal(17),
            row.requiredInt(18),
            row.requiredInt(19),
            row.optionalDecimal(20),
            row.optionalDecimal(21),
            row.optionalDecimal(22),
            row.optionalDecimal(23),
            row.requiredInt(24),
            row.requiredInt(25),
            row.requiredInt(26),
            row.optionalDecimal(27),
            row.optionalDecimal(28),
            row.optionalDecimal(29)));
      }
    }
    return List.copyOf(rows);
  }

  public List<WindowRow> readWindows(Path path, String runId) {
    List<WindowRow> rows = new ArrayList<>();
    try (CsvTableReader reader = CsvTableReader.open(path, CsvSchemas.WINDOW_COLUMNS)) {
      CsvDataRow row;
      while ((row = reader.next()) != null) {
        String schemaVersion = row.requireSchemaVersion();
        row.requireRunId(runId);
        rows.add(new WindowRow(
            schemaVersion,
            runId,
            row.requiredLong(2),
            row.requiredInt(3),
            row.requiredInt(4),
            row.requiredText(5),
            row.requiredInt(6),
            row.requiredUtc(7),
            row.requiredUtc(8),
            row.requiredInt(9),
            row.requiredInt(10),
            row.requiredInt(11),
            row.requiredInt(12),
            row.requiredInt(13),
            row.requiredDecimal(14),
            row.optionalDecimal(15),
            row.optionalDecimal(16),
            row.optionalDecimal(17),
            row.optionalDecimal(18),
            row.requiredInt(19)));
      }
    }
    return List.copyOf(rows);
  }

  public RequestQueryResult readRequests(
      Path path, String runId, RequestFilter filter, int page, int size) {
    List<RequestRow> items = new ArrayList<>();
    long total = 0;
    long offset = (long) page * size;
    try (CsvTableReader reader = CsvTableReader.open(path, CsvSchemas.REQUEST_COLUMNS)) {
      CsvDataRow row;
      while ((row = reader.next()) != null) {
        String schemaVersion = row.requireSchemaVersion();
        row.requireRunId(runId);
        RequestRow request = new RequestRow(
            schemaVersion,
            runId,
            row.requiredInt(2),
            row.requiredText(3),
            row.requiredInt(4),
            row.requiredUtc(5),
            row.requiredUtc(6),
            row.requiredDecimal(7),
            row.requiredText(8),
            row.optionalText(9),
            row.requiredInt(10),
            row.requiredInt(11));
        if (matches(request, filter)) {
          if (total >= offset && total < offset + size) {
            items.add(request);
          }
          total++;
        }
      }
    }
    return new RequestQueryResult(List.copyOf(items), total);
  }

  private static boolean matches(RequestRow row, RequestFilter filter) {
    if (filter == null) {
      return true;
    }
    if (filter.workload() != null && !filter.workload().equals(row.workload())) {
      return false;
    }
    if (filter.concurrency() != null && filter.concurrency().intValue() != row.concurrency()) {
      return false;
    }
    if (filter.block() != null && filter.block().intValue() != row.block()) {
      return false;
    }
    if (filter.status() != null && !filter.status().equals(row.status())) {
      return false;
    }
    if (filter.windowIndex() != null && filter.windowIndex().intValue() != row.windowIndex()) {
      return false;
    }
    return filter.completedWithinWindow() == null
        || (filter.completedWithinWindow() ? 1 : 0) == row.completedWithinWindow();
  }
}
