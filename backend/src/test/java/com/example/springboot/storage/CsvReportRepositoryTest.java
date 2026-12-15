package com.example.springboot.storage;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.catchThrowableOfType;

import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;

import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;
import org.springframework.http.HttpStatus;

import com.example.springboot.domain.RequestFilter;
import com.example.springboot.error.ApiException;
import com.example.springboot.support.TestFixtures;

class CsvReportRepositoryTest {

  private final CsvReportRepository repository = new CsvReportRepository();

  @TempDir
  Path temporaryDirectory;

  @Test
  void readsSummaryWithNullMetricsPreserved() throws Exception {
    Path file = temporaryDirectory.resolve(CsvSchemas.SUMMARY_FILE);
    TestFixtures.writeCsv(file, CsvSchemas.SUMMARY_COLUMNS, List.of(TestFixtures.summaryRow()));

    var rows = repository.readSummary(file, TestFixtures.RUN_ID);

    assertThat(rows).hasSize(1);
    assertThat(rows.get(0).p95Ms()).isEqualByComparingTo("42.5");
    assertThat(rows.get(0).meanVmCpu()).isNull();
    assertThat(rows.get(0).meanSqlReadMs()).isNull();
    assertThat(rows.get(0).meanPleSeconds()).isNull();
    assertThat(rows.get(0).throughputReqSec()).isEqualByComparingTo("0.044");
  }

  @Test
  void readsWindowsFromTheCsvContract() throws Exception {
    Path file = temporaryDirectory.resolve(CsvSchemas.WINDOWS_FILE);
    TestFixtures.writeCsv(file, CsvSchemas.WINDOW_COLUMNS, List.of(TestFixtures.windowRow()));

    var rows = repository.readWindows(file, TestFixtures.RUN_ID);

    assertThat(rows).hasSize(1);
    assertThat(rows.get(0).windowIndex()).isEqualTo(1);
    assertThat(rows.get(0).p95Ms()).isEqualByComparingTo("42.5");
    assertThat(rows.get(0).completedAfterWindow()).isEqualTo(1);
    assertThat(rows.get(0).drainSeconds()).isEqualByComparingTo("2.5");
  }

  @Test
  void filtersAndPagesRequestsWithoutChangingTheAuthoritativeRows() throws Exception {
    Path file = temporaryDirectory.resolve(CsvSchemas.REQUESTS_FILE);
    TestFixtures.writeCsv(file, CsvSchemas.REQUEST_COLUMNS, TestFixtures.requestRows());

    RequestQueryResult result = repository.readRequests(
        file,
        TestFixtures.RUN_ID,
        new RequestFilter("Join", null, null, "Success", null, null),
        1,
        2);

    assertThat(result.totalElements()).isEqualTo(3);
    assertThat(result.items()).hasSize(1);
    assertThat(result.items().get(0).concurrency()).isEqualTo(4);
    assertThat(result.items().get(0).errorType()).isNull();
  }

  @Test
  void acceptsQuotedCommasInTextFields() throws Exception {
    Path file = temporaryDirectory.resolve(CsvSchemas.REQUESTS_FILE);
    var row = List.of("1.0", TestFixtures.RUN_ID, "1", "Join", "8",
        TestFixtures.WINDOW_START, TestFixtures.WINDOW_END, "12.5", "Failed",
        "SQL,error", "1", "1");
    TestFixtures.writeCsv(file, CsvSchemas.REQUEST_COLUMNS, List.of(row));

    var result = repository.readRequests(
        file, TestFixtures.RUN_ID, new RequestFilter(null, null, null, null, null, null), 0, 10);

    assertThat(result.items().get(0).errorType()).isEqualTo("SQL,error");
  }

  @Test
  void rejectsHeaderMismatchWithUsefulError() throws Exception {
    Path file = temporaryDirectory.resolve(CsvSchemas.WINDOWS_FILE);
    var wrongHeader = List.of("SchemaVersion", "RunId", "Block", "Seed", "OrderInBlock",
        "Workload", "Concurrency", "WindowStartUTC", "WindowEndUTC", "WindowSeconds",
        "SuccessfulWithinWindow", "SuccessfulAdmitted", "FailedAdmitted",
        "CompletedAfterWindow", "DrainSeconds", "ThroughputReqSec", "MeanMs", "MedianMs",
        "P95Ms", "WindowIndex");
    TestFixtures.writeCsv(file, wrongHeader, List.of());

    ApiException exception = catchThrowableOfType(
        () -> repository.readWindows(file, TestFixtures.RUN_ID), ApiException.class);

    assertThat(exception.status()).isEqualTo(HttpStatus.UNPROCESSABLE_ENTITY);
    assertThat(exception.code()).isEqualTo("INVALID_CSV");
    assertThat(exception.getMessage()).contains("windows.csv:1").contains("column 3");
  }

  @Test
  void rejectsMalformedDecimal() throws Exception {
    Path file = temporaryDirectory.resolve(CsvSchemas.REQUESTS_FILE);
    var row = List.of("1.0", TestFixtures.RUN_ID, "1", "Join", "8",
        TestFixtures.WINDOW_START, TestFixtures.WINDOW_END, "not-a-number", "Success",
        "", "1", "1");
    TestFixtures.writeCsv(file, CsvSchemas.REQUEST_COLUMNS, List.of(row));

    ApiException exception = catchThrowableOfType(
        () -> repository.readRequests(
            file, TestFixtures.RUN_ID, new RequestFilter(null, null, null, null, null, null), 0, 10),
        ApiException.class);

    assertThat(exception.code()).isEqualTo("INVALID_CSV");
    assertThat(exception.getMessage()).contains("ResponseTimeMs").contains("not-a-number");
  }

  @Test
  void preservesNullWindowLatencyMetrics() throws Exception {
    Path file = temporaryDirectory.resolve(CsvSchemas.WINDOWS_FILE);
    var row = List.of("1.0", TestFixtures.RUN_ID, "20261128", "1", "1", "Join", "8",
        TestFixtures.WINDOW_START, TestFixtures.WINDOW_END, "60", "8", "9", "1", "1",
        "2.5", "0.133", "", "", "", "1");
    TestFixtures.writeCsv(file, CsvSchemas.WINDOW_COLUMNS, List.of(row));

    var rows = repository.readWindows(file, TestFixtures.RUN_ID);

    assertThat(rows).hasSize(1);
    assertThat(rows.get(0).meanMs()).isNull();
    assertThat(rows.get(0).medianMs()).isNull();
    assertThat(rows.get(0).p95Ms()).isNull();
  }

  @Test
  void filtersIntegerFieldsOutsideTheJvmIntegerCache() throws Exception {
    Path file = temporaryDirectory.resolve(CsvSchemas.REQUESTS_FILE);
    var matching = List.of("1.0", TestFixtures.RUN_ID, "300", "Join", "200",
        TestFixtures.WINDOW_START, TestFixtures.WINDOW_END, "1.0", "Success", "", "1", "400");
    var other = List.of("1.0", TestFixtures.RUN_ID, "301", "Join", "201",
        TestFixtures.WINDOW_START, TestFixtures.WINDOW_END, "1.0", "Success", "", "1", "401");
    TestFixtures.writeCsv(file, CsvSchemas.REQUEST_COLUMNS, List.of(matching, other));

    RequestQueryResult result = repository.readRequests(
        file,
        TestFixtures.RUN_ID,
        new RequestFilter(null, 200, 300, null, 400, true),
        0,
        10);

    assertThat(result.totalElements()).isEqualTo(1);
    assertThat(result.items().get(0).concurrency()).isEqualTo(200);
    assertThat(result.items().get(0).block()).isEqualTo(300);
    assertThat(result.items().get(0).windowIndex()).isEqualTo(400);
  }

  @Test
  void acceptsTrailingColumnsAppendedByANewerCompatibleWriter() throws Exception {
    Path file = temporaryDirectory.resolve(CsvSchemas.REQUESTS_FILE);
    var header = new ArrayList<>(CsvSchemas.REQUEST_COLUMNS);
    header.add("FutureColumn");
    var row = new ArrayList<>(List.of("1.0", TestFixtures.RUN_ID, "1", "Join", "8",
        TestFixtures.WINDOW_START, TestFixtures.WINDOW_END, "1.0", "Success", "", "1", "1"));
    row.add("future-value");
    TestFixtures.writeCsv(file, header, List.of(row));

    var result = repository.readRequests(
        file, TestFixtures.RUN_ID, new RequestFilter(null, null, null, null, null, null), 0, 10);

    assertThat(result.items()).hasSize(1);
    assertThat(result.items().get(0).workload()).isEqualTo("Join");
  }

  @Test
  void missingFileIsReportedAsNotFound() {
    ApiException exception = catchThrowableOfType(
        () -> repository.readSummary(temporaryDirectory.resolve("missing.csv"), TestFixtures.RUN_ID),
        ApiException.class);

    assertThat(exception.status()).isEqualTo(HttpStatus.NOT_FOUND);
    assertThat(exception.code()).isEqualTo("REPORT_FILE_NOT_FOUND");
  }
}
