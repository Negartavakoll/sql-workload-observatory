package com.example.springboot;

import static org.assertj.core.api.Assertions.assertThat;
import static org.hamcrest.Matchers.contains;
import static org.hamcrest.Matchers.hasSize;
import static org.hamcrest.Matchers.nullValue;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.asyncDispatch;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.request;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;

import org.junit.jupiter.api.AfterAll;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;
import org.springframework.boot.WebApplicationType;
import org.springframework.boot.builder.SpringApplicationBuilder;
import org.springframework.context.ConfigurableApplicationContext;
import org.springframework.http.MediaType;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.MvcResult;
import org.springframework.test.web.servlet.setup.MockMvcBuilders;
import org.springframework.util.FileSystemUtils;
import org.springframework.web.context.WebApplicationContext;

import com.example.springboot.support.TestFixtures;

class BackendApiIntegrationTest {

  private static final Path ROOT = createTemporaryDirectory();
  private static final Path RESULTS = ROOT.resolve("results");
  private static final Path STAGING = ROOT.resolve("staging");

  private static ConfigurableApplicationContext context;
  private static MockMvc mockMvc;

  @BeforeAll
  static void createFixtures() throws IOException {
    TestFixtures.createPublishedExperiment(RESULTS);
    TestFixtures.createFailedExperiment(RESULTS);
    TestFixtures.createIncompleteExperiment(RESULTS);
    TestFixtures.createStagingExperiment(STAGING);
    context = new SpringApplicationBuilder(Application.class)
        .web(WebApplicationType.SERVLET)
        .run(
            "--spring.main.banner-mode=off",
            "--server.port=0",
            "--db-workload.experiments.directory=" + RESULTS,
            "--db-workload.experiments.staging-directory=" + STAGING,
            "--db-workload.experiments.live-poll-interval=20ms",
            "--db-workload.experiments.live-timeout=10s");
    mockMvc = MockMvcBuilders.webAppContextSetup((WebApplicationContext) context).build();
  }

  @AfterAll
  static void removeFixtures() throws IOException {
    if (context != null) {
      context.close();
    }
    FileSystemUtils.deleteRecursively(ROOT);
  }

  @Test
  void listsPublishedFailedAndStagingExperiments() throws Exception {
    mockMvc.perform(get("/api/experiments"))
        .andExpect(status().isOk())
        .andExpect(jsonPath("$.experiments", hasSize(4)))
        .andExpect(jsonPath("$.experiments[?(@.experimentId == '"
            + TestFixtures.RUN_ID + "')].status", contains("completed")))
        .andExpect(jsonPath("$.experiments[?(@.experimentId == '"
            + TestFixtures.RUN_ID + "')].storageLocation", contains("published")))
        .andExpect(jsonPath("$.experiments[?(@.experimentId == '"
            + TestFixtures.STAGING_RUN_ID + "')].storageLocation", contains("staging")))
        .andExpect(jsonPath("$.experiments[?(@.experimentId == '"
            + TestFixtures.STAGING_RUN_ID + "')].statusSource", contains("live_snapshot")));
  }

  @Test
  void incompleteExperimentIsListedWithoutAFabricatedStatus() throws Exception {
    mockMvc.perform(get("/api/experiments/{id}", TestFixtures.INCOMPLETE_RUN_ID))
        .andExpect(status().isOk())
        .andExpect(jsonPath("$.manifestPresent").value(false))
        .andExpect(jsonPath("$.status").value("unknown"))
        .andExpect(jsonPath("$.statusSource").value("unavailable"))
        .andExpect(jsonPath("$.problems[0]").value("manifest_missing"));

    mockMvc.perform(get("/api/experiments/{id}/summary", TestFixtures.INCOMPLETE_RUN_ID))
        .andExpect(status().isNotFound())
        .andExpect(jsonPath("$.code").value("REPORT_FILE_NOT_FOUND"));
  }
  @Test
  void returnsSummaryRowsWithNullMetricsAsNull() throws Exception {
    mockMvc.perform(get("/api/experiments/{id}/summary", TestFixtures.RUN_ID))
        .andExpect(status().isOk())
        .andExpect(jsonPath("$.rows", hasSize(1)))
        .andExpect(jsonPath("$.rows[0].P95Ms").value(42.5))
        .andExpect(jsonPath("$.rows[0].MeanVMCPU").value(nullValue()))
        .andExpect(jsonPath("$.rows[0].MeanSQLReadMs").value(nullValue()))
        .andExpect(jsonPath("$.rows[0].MeanPLESeconds").value(nullValue()));
  }

  @Test
  void returnsWindowRowsAndManifest() throws Exception {
    mockMvc.perform(get("/api/experiments/{id}/windows", TestFixtures.RUN_ID))
        .andExpect(status().isOk())
        .andExpect(jsonPath("$.rows", hasSize(1)))
        .andExpect(jsonPath("$.rows[0].WindowIndex").value(1))
        .andExpect(jsonPath("$.rows[0].P95Ms").value(42.5));

    mockMvc.perform(get("/api/experiments/{id}/manifest", TestFixtures.RUN_ID))
        .andExpect(status().isOk())
        .andExpect(jsonPath("$.run_id").value(TestFixtures.RUN_ID))
        .andExpect(jsonPath("$.status").value("completed"))
        .andExpect(jsonPath("$.counts.completed_windows").value(45));
  }

  @Test
  void pagesAndFiltersRequestDetail() throws Exception {
    mockMvc.perform(get("/api/experiments/{id}/requests", TestFixtures.RUN_ID)
            .param("page", "1")
            .param("size", "2")
            .param("workload", "Join")
            .param("status", "Success"))
        .andExpect(status().isOk())
        .andExpect(jsonPath("$.totalElements").value(3))
        .andExpect(jsonPath("$.totalPages").value(2))
        .andExpect(jsonPath("$.items", hasSize(1)))
        .andExpect(jsonPath("$.items[0].Concurrency").value(4))
        .andExpect(jsonPath("$.items[0].ErrorType").value(nullValue()));
  }

  @Test
  void stagingCsvReportsAreRejectedUntilPublished() throws Exception {
    mockMvc.perform(get("/api/experiments/{id}/summary", TestFixtures.STAGING_RUN_ID))
        .andExpect(status().isConflict())
        .andExpect(jsonPath("$.code").value("EXPERIMENT_NOT_PUBLISHED"));
  }

  @Test
  void unknownAndUnsafeExperimentIdsFailCleanly() throws Exception {
    mockMvc.perform(get("/api/experiments/{id}", "missing_run"))
        .andExpect(status().isNotFound())
        .andExpect(jsonPath("$.code").value("EXPERIMENT_NOT_FOUND"));

    mockMvc.perform(get("/api/experiments/{id}", "bad!id"))
        .andExpect(status().isBadRequest())
        .andExpect(jsonPath("$.code").value("INVALID_EXPERIMENT_ID"));
  }

  @Test
  void streamsMultipleSnapshotsAndPreservesNullSqlMetrics() throws Exception {
    MvcResult pending = mockMvc.perform(get(
            "/api/experiments/{id}/live", TestFixtures.STAGING_RUN_ID)
            .accept(MediaType.TEXT_EVENT_STREAM))
        .andExpect(request().asyncStarted())
        .andReturn();

    pending.getAsyncResult(5000);
    MvcResult completed = mockMvc.perform(asyncDispatch(pending))
        .andExpect(status().isOk())
        .andReturn();
    String content = completed.getResponse().getContentAsString();

    assertThat(content).contains("id:1", "id:2", "id:3", "event:snapshot");
    assertThat(content).contains("\"sequence\":1", "\"sequence\":2", "\"sequence\":3");
    assertThat(content).contains("\"memory_mib\":null", "\"batch_requests_per_sec\":null");
  }

  @Test
  void reconnectAfterFinalSnapshotReturnsNoContent() throws Exception {
    mockMvc.perform(get("/api/experiments/{id}/live", TestFixtures.STAGING_RUN_ID)
            .header("Last-Event-ID", "3")
            .accept(MediaType.TEXT_EVENT_STREAM))
        .andExpect(status().isNoContent());
  }

  @Test
  void invalidLastEventIdIsRejected() throws Exception {
    mockMvc.perform(get("/api/experiments/{id}/live", TestFixtures.STAGING_RUN_ID)
            .header("Last-Event-ID", "not-a-sequence"))
        .andExpect(status().isBadRequest())
        .andExpect(jsonPath("$.code").value("INVALID_LAST_EVENT_ID"));
  }

  @Test
  void invalidLastEventIdWithSseAcceptReturnsJsonError() throws Exception {
    mockMvc.perform(get("/api/experiments/{id}/live", TestFixtures.STAGING_RUN_ID)
            .header("Last-Event-ID", "not-a-sequence")
            .accept(MediaType.TEXT_EVENT_STREAM))
        .andExpect(status().isBadRequest())
        .andExpect(jsonPath("$.code").value("INVALID_LAST_EVENT_ID"));
  }

  @Test
  void validatesQueryParametersAndLiveCursor() throws Exception {
    mockMvc.perform(get("/api/experiments/{id}/requests", TestFixtures.RUN_ID)
            .param("page", "-1"))
        .andExpect(status().isBadRequest())
        .andExpect(jsonPath("$.code").value("INVALID_PAGE"));

    mockMvc.perform(get("/api/experiments/{id}/requests", TestFixtures.RUN_ID)
            .param("size", "0"))
        .andExpect(status().isBadRequest())
        .andExpect(jsonPath("$.code").value("INVALID_PAGE_SIZE"));

    mockMvc.perform(get("/api/experiments/{id}/requests", TestFixtures.RUN_ID)
            .param("status", "success"))
        .andExpect(status().isBadRequest())
        .andExpect(jsonPath("$.code").value("INVALID_STATUS_FILTER"));

    mockMvc.perform(get("/api/experiments/{id}/live", TestFixtures.STAGING_RUN_ID)
            .param("afterSequence", "-1"))
        .andExpect(status().isBadRequest())
        .andExpect(jsonPath("$.code").value("INVALID_SEQUENCE"));
  }

  @Test
  void unknownRouteAndUnsupportedMediaTypeReturnJsonErrors() throws Exception {
    mockMvc.perform(get("/api/unknown"))
        .andExpect(status().isNotFound())
        .andExpect(jsonPath("$.code").value("NOT_FOUND"));

    mockMvc.perform(get("/api/experiments").accept(MediaType.APPLICATION_XML))
        .andExpect(status().isNotAcceptable())
        .andExpect(jsonPath("$.code").value("NOT_ACCEPTABLE"));
  }

  private static Path createTemporaryDirectory() {
    try {
      return Files.createTempDirectory("db-workload-analyzer-test-");
    } catch (IOException exception) {
      throw new ExceptionInInitializerError(exception);
    }
  }
}
