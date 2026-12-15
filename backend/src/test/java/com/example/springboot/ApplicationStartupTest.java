package com.example.springboot;

import static org.assertj.core.api.Assertions.assertThat;

import java.nio.file.Files;
import java.nio.file.Path;

import javax.sql.DataSource;

import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;
import org.springframework.boot.WebApplicationType;
import org.springframework.boot.builder.SpringApplicationBuilder;
import org.springframework.context.ConfigurableApplicationContext;

import com.example.springboot.storage.ExperimentRepository;

class ApplicationStartupTest {

  @TempDir
  Path temporaryDirectory;

  @Test
  void startsWithoutSqlServerOrAnExistingExperimentDirectory() {
    Path results = temporaryDirectory.resolve("results-does-not-exist");
    Path staging = temporaryDirectory.resolve("staging-does-not-exist");

    try (ConfigurableApplicationContext context = new SpringApplicationBuilder(Application.class)
        .web(WebApplicationType.NONE)
        .run(
            "--spring.main.banner-mode=off",
            "--db-workload.experiments.directory=" + results,
            "--db-workload.experiments.staging-directory=" + staging)) {
      assertThat(context.getBean(ExperimentRepository.class)).isNotNull();
      assertThat(context.getBeanNamesForType(DataSource.class)).isEmpty();
    }

    assertThat(Files.exists(results)).isFalse();
    assertThat(Files.exists(staging)).isFalse();
  }
}
