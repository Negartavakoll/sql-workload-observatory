package com.example.springboot.domain;

import java.nio.file.Path;
import java.util.List;

public record ExperimentRecord(
    String experimentId,
    String directoryName,
    Path directory,
    ExperimentLocation location,
    boolean manifestPresent,
    ManifestDocument manifest,
    boolean liveSnapshotsPresent,
    LiveSnapshot latestSnapshot,
    List<String> problems) {

  public boolean isPublished() {
    return location != ExperimentLocation.STAGING;
  }
}
