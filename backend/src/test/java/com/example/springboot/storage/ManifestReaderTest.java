package com.example.springboot.storage;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.catchThrowableOfType;

import java.nio.file.Path;

import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;
import org.springframework.http.HttpStatus;

import com.example.springboot.error.ApiException;
import com.example.springboot.support.TestFixtures;

import tools.jackson.databind.json.JsonMapper;

class ManifestReaderTest {

  private final ManifestReader reader = new ManifestReader(new JsonMapper());

  @TempDir
  Path temporaryDirectory;

  @Test
  void parsesExactManifestEvidence() throws Exception {
    Path manifest = temporaryDirectory.resolve("manifest.json");
    TestFixtures.writeText(manifest,
        TestFixtures.manifest(TestFixtures.RUN_ID, "completed_with_warnings"));

    var document = reader.read(manifest);

    assertThat(document.schemaVersion()).isEqualTo("1.0");
    assertThat(document.runId()).isEqualTo(TestFixtures.RUN_ID);
    assertThat(document.status()).isEqualTo("completed_with_warnings");
    assertThat(document.durationSeconds()).isEqualByComparingTo("3600.0");
    assertThat(document.counts().get("completed_windows").asInt()).isEqualTo(45);
    assertThat(document.warnings()).isEmpty();
    assertThat(document.errors()).isEmpty();
    assertThat(document.outputValidation()).isEmpty();
  }

  @Test
  void reportsMissingManifestAsNotFound() {
    ApiException exception = catchThrowableOfType(
        () -> reader.read(temporaryDirectory.resolve("manifest.json")), ApiException.class);

    assertThat(exception.status()).isEqualTo(HttpStatus.NOT_FOUND);
    assertThat(exception.code()).isEqualTo("MANIFEST_NOT_FOUND");
  }

  @Test
  void reportsInvalidJsonAsUnprocessableEntity() throws Exception {
    Path manifest = temporaryDirectory.resolve("manifest.json");
    TestFixtures.writeText(manifest, "{\"schema_version\": \"1.0\",");

    ApiException exception = catchThrowableOfType(() -> reader.read(manifest), ApiException.class);

    assertThat(exception.status()).isEqualTo(HttpStatus.UNPROCESSABLE_ENTITY);
    assertThat(exception.code()).isEqualTo("INVALID_MANIFEST");
  }

  @Test
  void rejectsUnknownManifestSchema() throws Exception {
    Path manifest = temporaryDirectory.resolve("manifest.json");
    TestFixtures.writeText(manifest, TestFixtures.manifest(TestFixtures.RUN_ID, "completed")
        .replace("\"schema_version\": \"1.0\"", "\"schema_version\": \"2.0\""));

    ApiException exception = catchThrowableOfType(() -> reader.read(manifest), ApiException.class);

    assertThat(exception.code()).isEqualTo("INVALID_MANIFEST");
    assertThat(exception.getMessage()).contains("unsupported manifest schema_version");
  }

  @Test
  void rejectsWrongFieldTypes() throws Exception {
    Path manifest = temporaryDirectory.resolve("manifest.json");
    TestFixtures.writeText(manifest, TestFixtures.manifest(TestFixtures.RUN_ID, "completed")
        .replace("\"warnings\": []", "\"warnings\": {}"));

    ApiException exception = catchThrowableOfType(() -> reader.read(manifest), ApiException.class);

    assertThat(exception.code()).isEqualTo("INVALID_MANIFEST");
    assertThat(exception.getMessage()).contains("warnings");
  }
}
