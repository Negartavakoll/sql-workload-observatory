package com.example.springboot.live;

import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.LinkOption;
import java.nio.file.Path;
import java.util.Optional;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Component;

import com.example.springboot.domain.ExperimentRecord;
import com.example.springboot.domain.LiveSnapshot;
import com.example.springboot.error.ApiException;
import com.example.springboot.storage.ExperimentRepository;

@Component
public class FileLiveSnapshotSource implements LiveSnapshotSource {

  private static final Logger LOGGER = LoggerFactory.getLogger(FileLiveSnapshotSource.class);

  private final ExperimentRepository experimentRepository;
  private final LiveSnapshotCodec codec;

  public FileLiveSnapshotSource(ExperimentRepository experimentRepository,
      LiveSnapshotCodec codec) {
    this.experimentRepository = experimentRepository;
    this.codec = codec;
  }

  @Override
  public Optional<LiveSnapshot> latest(String experimentId) {
    Optional<ExperimentRecord> experiment = experimentRepository.find(experimentId);
    if (experiment.isEmpty()) {
      return Optional.empty();
    }
    Path path = experimentRepository.liveSnapshotsFile(experiment.get());
    try {
      return LiveSnapshotFiles.readLatest(path, experimentId, codec);
    } catch (IOException | RuntimeException exception) {
      LOGGER.warn("Could not read latest live snapshot for {}: {}",
          experimentId, exception.getMessage());
      return Optional.empty();
    }
  }

  @Override
  public LiveSnapshotStream openStream(String experimentId, Long afterSequence)
      throws IOException {
    if (afterSequence != null && afterSequence < 0) {
      throw new ApiException(HttpStatus.BAD_REQUEST, "INVALID_SEQUENCE",
          "afterSequence must be zero or greater.");
    }
    ExperimentRecord experiment = experimentRepository.find(experimentId)
        .orElseThrow(() -> new ApiException(HttpStatus.NOT_FOUND, "EXPERIMENT_NOT_FOUND",
            "Experiment " + experimentId + " was not found."));
    Path path = experimentRepository.liveSnapshotsFile(experiment);
    if (!Files.isRegularFile(path, LinkOption.NOFOLLOW_LINKS)) {
      throw new ApiException(HttpStatus.NOT_FOUND, "LIVE_SNAPSHOTS_NOT_FOUND",
          "live_snapshots.jsonl is missing for this experiment.");
    }
    return new FileLiveSnapshotStream(path, codec, experimentId, afterSequence);
  }
}
