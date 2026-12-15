package com.example.springboot.storage;

import java.io.IOException;
import java.nio.file.DirectoryStream;
import java.nio.file.Files;
import java.nio.file.LinkOption;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.regex.Pattern;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Repository;

import com.example.springboot.config.ExperimentStorageProperties;
import com.example.springboot.domain.ExperimentLocation;
import com.example.springboot.domain.ExperimentRecord;
import com.example.springboot.domain.LiveSnapshot;
import com.example.springboot.domain.ManifestDocument;
import com.example.springboot.error.ApiException;
import com.example.springboot.live.LiveSnapshotCodec;
import com.example.springboot.live.LiveSnapshotFiles;

@Repository
public class ExperimentRepository {

  private static final Logger LOGGER = LoggerFactory.getLogger(ExperimentRepository.class);
  private static final String DIRECTORY_PREFIX = "experiment_";
  private static final Pattern SAFE_RUN_ID = Pattern.compile("[A-Za-z0-9][A-Za-z0-9_-]{0,127}");

  private final Path resultsRoot;
  private final Path stagingRoot;
  private final ManifestReader manifestReader;
  private final LiveSnapshotCodec liveSnapshotCodec;

  public ExperimentRepository(
      ExperimentStorageProperties properties,
      ManifestReader manifestReader,
      LiveSnapshotCodec liveSnapshotCodec) {
    this.resultsRoot = properties.getDirectory().toAbsolutePath().normalize();
    this.stagingRoot = properties.getStagingDirectory().toAbsolutePath().normalize();
    this.manifestReader = manifestReader;
    this.liveSnapshotCodec = liveSnapshotCodec;
  }

  public List<ExperimentRecord> findAll() {
    Map<String, ExperimentRecord> records = new LinkedHashMap<>();
    scan(resultsRoot, ExperimentLocation.PUBLISHED, records);
    scan(resultsRoot.resolve("failed"), ExperimentLocation.FAILED, records);
    scan(stagingRoot, ExperimentLocation.STAGING, records);
    return records.values().stream()
        .sorted(Comparator.comparing(ExperimentRecord::experimentId).reversed())
        .toList();
  }

  public Optional<ExperimentRecord> find(String experimentId) {
    requireSafeId(experimentId);
    Path published = resultsRoot.resolve(DIRECTORY_PREFIX + experimentId);
    if (isDirectory(published)) {
      return Optional.of(toRecord(experimentId, published, ExperimentLocation.PUBLISHED));
    }
    Path failed = resultsRoot.resolve("failed").resolve(DIRECTORY_PREFIX + experimentId);
    if (isDirectory(failed)) {
      return Optional.of(toRecord(experimentId, failed, ExperimentLocation.FAILED));
    }
    Path staging = stagingRoot.resolve(DIRECTORY_PREFIX + experimentId);
    if (isDirectory(staging)) {
      return Optional.of(toRecord(experimentId, staging, ExperimentLocation.STAGING));
    }
    return Optional.empty();
  }

  public Path reportFile(ExperimentRecord experiment, String fileName) {
    Path file = experiment.directory().resolve(fileName).normalize();
    if (!file.startsWith(experiment.directory())) {
      throw new ApiException(HttpStatus.BAD_REQUEST, "INVALID_FILE_NAME", "Invalid report file name.");
    }
    if (!Files.isRegularFile(file, LinkOption.NOFOLLOW_LINKS)) {
      throw new ApiException(HttpStatus.NOT_FOUND, "REPORT_FILE_NOT_FOUND",
          fileName + " is missing for this experiment.");
    }
    return file;
  }

  public Path liveSnapshotsFile(ExperimentRecord experiment) {
    return experiment.directory().resolve(CsvSchemas.LIVE_SNAPSHOTS_FILE);
  }

  public Path manifestFile(ExperimentRecord experiment) {
    return experiment.directory().resolve(CsvSchemas.MANIFEST_FILE);
  }

  private void scan(Path root, ExperimentLocation location, Map<String, ExperimentRecord> records) {
    if (!Files.isDirectory(root, LinkOption.NOFOLLOW_LINKS)) {
      return;
    }
    try (DirectoryStream<Path> entries = Files.newDirectoryStream(root)) {
      for (Path entry : entries) {
        String name = entry.getFileName().toString();
        if (!name.startsWith(DIRECTORY_PREFIX) || !isDirectory(entry)) {
          continue;
        }
        String experimentId = name.substring(DIRECTORY_PREFIX.length());
        if (!SAFE_RUN_ID.matcher(experimentId).matches()) {
          continue;
        }
        records.putIfAbsent(experimentId, toRecord(experimentId, entry, location));
      }
    } catch (IOException exception) {
      throw new ApiException(HttpStatus.INTERNAL_SERVER_ERROR, "STORAGE_UNAVAILABLE",
          "The experiment storage directory could not be read.");
    }
  }

  private ExperimentRecord toRecord(String experimentId, Path directory, ExperimentLocation location) {
    List<String> problems = new ArrayList<>();
    Path manifestPath = directory.resolve(CsvSchemas.MANIFEST_FILE);
    boolean manifestPresent = Files.isRegularFile(manifestPath, LinkOption.NOFOLLOW_LINKS);
    ManifestDocument manifest = null;
    if (manifestPresent) {
      try {
        manifest = manifestReader.read(manifestPath);
        if (!experimentId.equals(manifest.runId())) {
          problems.add("manifest_run_id_mismatch: expected " + experimentId
              + " but manifest contains " + manifest.runId());
          manifest = null;
        }
      } catch (ApiException exception) {
        problems.add("invalid_manifest: " + exception.getMessage());
      }
    } else if (location != ExperimentLocation.STAGING) {
      problems.add("manifest_missing");
    }

    Path livePath = directory.resolve(CsvSchemas.LIVE_SNAPSHOTS_FILE);
    boolean livePresent = Files.isRegularFile(livePath, LinkOption.NOFOLLOW_LINKS);
    LiveSnapshot latest = null;
    if (livePresent) {
      try {
        latest = LiveSnapshotFiles.readLatest(livePath, experimentId, liveSnapshotCodec)
            .orElse(null);
      } catch (IOException | RuntimeException exception) {
        LOGGER.warn("Ignoring invalid latest live snapshot for {}: {}",
            experimentId, exception.getMessage());
        problems.add("invalid_live_snapshot");
      }
    }

    return new ExperimentRecord(
        experimentId,
        directory.getFileName().toString(),
        directory.toAbsolutePath().normalize(),
        location,
        manifestPresent,
        manifest,
        livePresent,
        latest,
        List.copyOf(problems));
  }

  private static boolean isDirectory(Path path) {
    return Files.isDirectory(path, LinkOption.NOFOLLOW_LINKS);
  }

  private static void requireSafeId(String experimentId) {
    if (experimentId == null || !SAFE_RUN_ID.matcher(experimentId).matches()) {
      throw new ApiException(HttpStatus.BAD_REQUEST, "INVALID_EXPERIMENT_ID",
          "experimentId must contain only letters, digits, underscores, or hyphens.");
    }
  }
}
