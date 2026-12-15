package com.example.springboot.config;

import java.nio.file.Path;
import java.time.Duration;

import org.springframework.boot.context.properties.ConfigurationProperties;

@ConfigurationProperties(prefix = "db-workload.experiments")
public class ExperimentStorageProperties {

  private Path directory = Path.of("../python-project/results");
  private Path stagingDirectory;
  private Duration livePollInterval = Duration.ofMillis(500);
  private Duration liveTimeout = Duration.ofMinutes(30);
  private int liveMaxConnections = 16;

  public Path getDirectory() {
    return directory;
  }

  public void setDirectory(Path directory) {
    this.directory = directory;
  }

  public Path getStagingDirectory() {
    if (stagingDirectory != null) {
      return stagingDirectory;
    }
    Path absolute = directory.toAbsolutePath().normalize();
    Path parent = absolute.getParent();
    return (parent == null ? absolute : parent).resolve(".staging");
  }

  public void setStagingDirectory(Path stagingDirectory) {
    this.stagingDirectory = stagingDirectory;
  }

  public Duration getLivePollInterval() {
    return livePollInterval;
  }

  public void setLivePollInterval(Duration livePollInterval) {
    this.livePollInterval = livePollInterval;
  }

  public Duration getLiveTimeout() {
    return liveTimeout;
  }

  public void setLiveTimeout(Duration liveTimeout) {
    this.liveTimeout = liveTimeout;
  }

  public int getLiveMaxConnections() {
    return liveMaxConnections;
  }

  public void setLiveMaxConnections(int liveMaxConnections) {
    this.liveMaxConnections = liveMaxConnections;
  }
}
