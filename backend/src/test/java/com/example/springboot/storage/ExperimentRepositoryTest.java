package com.example.springboot.storage;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.catchThrowableOfType;

import java.nio.file.Files;
import java.nio.file.Path;
import java.util.List;

import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;
import org.springframework.http.HttpStatus;

import com.example.springboot.config.ExperimentStorageProperties;
import com.example.springboot.domain.ExperimentLocation;
import com.example.springboot.error.ApiException;
import com.example.springboot.live.LiveSnapshotCodec;
import com.example.springboot.support.TestFixtures;

import tools.jackson.databind.json.JsonMapper;

class ExperimentRepositoryTest {

  @TempDir
  Path temporaryDirectory;

  @Test
  void listsPublishedFailedAndStagingExperimentsSeparately() throws Exception {
    Path results = temporaryDirectory.resolve("results");
    Path staging = temporaryDirectory.resolve("staging");
    TestFixtures.createPublishedExperiment(results);
    TestFixtures.createFailedExperiment(results);
    TestFixtures.createStagingExperiment(staging);
    ExperimentRepository repository = repository(results, staging);

    var experiments = repository.findAll();

    assertThat(experiments).hasSize(3);
    var published = repository.find(TestFixtures.RUN_ID).orElseThrow();
    assertThat(published.location()).isEqualTo(ExperimentLocation.PUBLISHED);
    assertThat(published.manifest()).isNotNull();
    assertThat(published.manifest().status()).isEqualTo("completed");

    var failed = repository.find(TestFixtures.FAILED_RUN_ID).orElseThrow();
    assertThat(failed.location()).isEqualTo(ExperimentLocation.FAILED);
    assertThat(failed.manifest().status()).isEqualTo("failed");

    var active = repository.find(TestFixtures.STAGING_RUN_ID).orElseThrow();
    assertThat(active.location()).isEqualTo(ExperimentLocation.STAGING);
    assertThat(active.manifestPresent()).isFalse();
    assertThat(active.latestSnapshot()).isNotNull();
    assertThat(active.latestSnapshot().sequence()).isEqualTo(3);
    assertThat(active.latestSnapshot().finalSnapshot()).isTrue();
    assertThat(active.problems()).isEmpty();
  }

  @Test
  void missingStorageRootsListAsEmptyWithoutCreatingDirectories() {
    Path results = temporaryDirectory.resolve("missing-results");
    Path staging = temporaryDirectory.resolve("missing-staging");
    ExperimentRepository repository = repository(results, staging);

    assertThat(repository.findAll()).isEmpty();
    assertThat(Files.exists(results)).isFalse();
    assertThat(Files.exists(staging)).isFalse();
  }

  @Test
  void malformedManifestDoesNotFabricateAStatus() throws Exception {
    Path results = temporaryDirectory.resolve("results");
    Path directory = results.resolve("experiment_" + TestFixtures.RUN_ID);
    Files.createDirectories(directory);
    TestFixtures.writeText(directory.resolve(CsvSchemas.MANIFEST_FILE), "{broken");
    ExperimentRepository repository = repository(results, temporaryDirectory.resolve("staging"));

    var experiment = repository.find(TestFixtures.RUN_ID).orElseThrow();

    assertThat(experiment.manifestPresent()).isTrue();
    assertThat(experiment.manifest()).isNull();
    assertThat(experiment.problems()).anyMatch(problem -> problem.startsWith("invalid_manifest"));
  }

  @Test
  void manifestRunIdMismatchIsNotAcceptedAsEvidence() throws Exception {
    Path results = temporaryDirectory.resolve("results");
    Path directory = results.resolve("experiment_" + TestFixtures.RUN_ID);
    Files.createDirectories(directory);
    TestFixtures.writeText(directory.resolve(CsvSchemas.MANIFEST_FILE),
        TestFixtures.manifest("some_other_run", "completed"));
    ExperimentRepository repository = repository(results, temporaryDirectory.resolve("staging"));

    var experiment = repository.find(TestFixtures.RUN_ID).orElseThrow();

    assertThat(experiment.manifest()).isNull();
    assertThat(experiment.problems()).anyMatch(problem ->
        problem.startsWith("manifest_run_id_mismatch"));
  }

  @Test
  void latestSnapshotIgnoresAnIncompleteTrailingLine() throws Exception {
    Path results = temporaryDirectory.resolve("results");
    Path staging = temporaryDirectory.resolve("staging");
    Path directory = staging.resolve("experiment_" + TestFixtures.STAGING_RUN_ID);
    Files.createDirectories(directory);
    TestFixtures.writeText(directory.resolve(CsvSchemas.LIVE_SNAPSHOTS_FILE),
        TestFixtures.snapshot(TestFixtures.STAGING_RUN_ID, 1, false, "running") + "\n"
            + "{\"schema_version\":\"1.0\",\"sequence\":2");
    ExperimentRepository repository = repository(results, staging);

    var experiment = repository.find(TestFixtures.STAGING_RUN_ID).orElseThrow();

    assertThat(experiment.latestSnapshot()).isNotNull();
    assertThat(experiment.latestSnapshot().sequence()).isEqualTo(1);
  }

  @Test
  void rejectsUnsafeExperimentIdsBeforeTouchingTheFilesystem() {
    ExperimentRepository repository = repository(
        temporaryDirectory.resolve("results"), temporaryDirectory.resolve("staging"));

    ApiException exception = catchThrowableOfType(
        () -> repository.find("../../escape"), ApiException.class);

    assertThat(exception.status()).isEqualTo(HttpStatus.BAD_REQUEST);
    assertThat(exception.code()).isEqualTo("INVALID_EXPERIMENT_ID");
  }

  private ExperimentRepository repository(Path results, Path staging) {
    ExperimentStorageProperties properties = new ExperimentStorageProperties();
    properties.setDirectory(results);
    properties.setStagingDirectory(staging);
    JsonMapper mapper = new JsonMapper();
    return new ExperimentRepository(
        properties,
        new ManifestReader(mapper),
        new LiveSnapshotCodec(mapper));
  }
}
